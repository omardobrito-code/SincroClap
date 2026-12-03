"""Armado de la línea de tiempo, independiente del formato de exportación.

Cada video ocupa un tramo consecutivo. Debajo van, cada una en su propia pista, las pistas del
grabador principal y las de los grabadores adicionales, ya desplazadas.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction

from .engine import SyncResult
from .groups import AudioGroup
from .media import MediaInfo, frame_duration_for


def floor_to(x: Fraction, step: Fraction) -> Fraction:
    return math.floor(x / step) * step


def ceil_to(x: Fraction, step: Fraction) -> Fraction:
    return math.ceil(x / step) * step


@dataclass
class AudioPlacement:
    media: MediaInfo
    pos: Fraction        # dónde empieza, en segundos desde el inicio del clip de video
    src_in: Fraction     # punto de entrada dentro del archivo de audio (s desde su comienzo)
    dur: Fraction
    source: str          # "principal" | "extra"


@dataclass
class ClipPlacement:
    result: SyncResult
    video: MediaInfo
    vfd: Fraction        # duración de frame del video
    start: Fraction      # posición en la línea de tiempo
    dur: Fraction
    audio: list[AudioPlacement] = field(default_factory=list)
    markers: list[tuple[Fraction, str]] = field(default_factory=list)   # (s desde inicio del clip, texto)

    @property
    def synced(self) -> bool:
        return self.result.offset is not None and self.result.audio is not None


@dataclass
class Layout:
    seq_fd: Fraction
    width: int
    height: int
    clips: list[ClipPlacement]
    duration: Fraction
    n_synced: int


def _place(group_offset: float, group: AudioGroup, m: MediaInfo, clip_dur: Fraction, vfd: Fraction,
           source: str) -> AudioPlacement | None:
    sr = m.sample_rate or 48000
    d = Fraction(round((group_offset - group.member_shift(m)) * sr), sr)  # s del archivo en t=0 del video
    if d >= 0:
        pos, src_in = Fraction(0), d
    else:
        pos = ceil_to(-d, vfd)                 # en la grilla de frames del propio video
        src_in = pos + d
    avail = Fraction(math.floor(m.duration * sr), sr) - src_in
    dur = floor_to(min(clip_dur - pos, avail), vfd)
    if dur <= 0:
        return None
    return AudioPlacement(media=m, pos=pos, src_in=src_in, dur=dur, source=source)


def build_layout(results: list[SyncResult], include_unsynced: bool = True) -> Layout:
    playable = [r for r in results if r.video.error is None and r.video.has_video and r.video.duration > 0]
    synced = [r for r in playable if r.offset is not None and r.audio is not None]
    unsynced = [r for r in playable if r not in synced] if include_unsynced else []
    if not synced and not unsynced:
        raise ValueError("No hay clips para exportar.")

    ref = synced or unsynced
    seq_fd = Counter(frame_duration_for(r.video.fps) for r in ref).most_common(1)[0][0]
    first = next(r.video for r in ref if frame_duration_for(r.video.fps) == seq_fd)

    clips: list[ClipPlacement] = []
    cursor = Fraction(0)
    for r in synced + unsynced:
        v = r.video
        vfd = frame_duration_for(v.fps)
        dur = floor_to(floor_to(v.duration, vfd), seq_fd)
        if dur <= 0:
            continue
        c = ClipPlacement(result=r, video=v, vfd=vfd, start=cursor, dur=dur)
        if c.synced:
            for m in r.audio.members:
                p = _place(r.offset, r.audio, m, dur, vfd, "principal")
                if p:
                    c.audio.append(p)
            for e in r.extras:
                for m in e.audio.members:
                    p = _place(e.offset, e.audio, m, dur, vfd, "extra")
                    if p:
                        c.audio.append(p)
            if r.method.startswith("clap") and r.clap_video_time is not None:
                t = floor_to(Fraction(r.clap_video_time).limit_denominator(100000) + vfd / 2, vfd)
                c.markers.append((t, "Claqueta"))
            if r.status != "ok":
                c.markers.append((Fraction(0), f"REVISAR sincro ({int(r.confidence * 100)} %)"))
        else:
            c.markers.append((Fraction(0), "SIN SINCRONIZAR"))
        clips.append(c)
        cursor += dur
    return Layout(seq_fd=seq_fd, width=first.width or 1920, height=first.height or 1080, clips=clips,
                  duration=cursor, n_synced=sum(c.synced for c in clips))
