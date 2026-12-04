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
from .groups import AudioGroup, device_key, mic_key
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
    slot: tuple = ()     # pista fija en la línea de tiempo: (equipo grabador, n.º de pista del equipo)
    dev: tuple = ()      # equipo que grabó el archivo (carpeta + serie de nombres + formato)
    k: int = 0           # pista dentro de ese equipo (Tr1, Tr2, LR…)


@dataclass
class ClipPlacement:
    result: SyncResult
    video: MediaInfo
    vfd: Fraction        # duración de frame del video
    start: Fraction      # posición en la línea de tiempo
    dur: Fraction
    audio: list[AudioPlacement] = field(default_factory=list)
    markers: list[tuple[Fraction, str]] = field(default_factory=list)   # (s desde inicio del clip, texto)
    gap_before: Fraction = Fraction(0)     # hueco antes del clip (separación entre escenas)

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
    slots: list = field(default_factory=list)   # orden de las pistas de audio externas


def slot_label(p) -> str:
    """Etiqueta del clip: el micrófono asignado (si lo tiene)."""
    return (getattr(p, "media", None) and (p.media.mic or "").strip()) or ""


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


RATING_LABEL = {"buena": "✓ Buena", "revisar": "? Revisar", "no": "✕ No"}


def build_layout(results: list[SyncResult], include_unsynced: bool = True, order: str = "captura",
                 scene_gap: float = 2.0, ratings: set | None = None) -> Layout:
    """order: "captura" (sincronizados primero, en el orden de los archivos) o "escena"
    (por escena / plano / toma, con un hueco de `scene_gap` segundos entre escenas)."""
    playable = [r for r in results if r.video.error is None and r.video.has_video and r.video.duration > 0]
    if ratings is not None:     # filtro por valoración ("sin" = sin marcar)
        playable = [r for r in playable if (r.rating or "sin") in ratings]
    synced = [r for r in playable if (r.offset is not None and r.audio is not None) or r.method == "sin-sincro"]
    unsynced = [r for r in playable if r not in synced] if include_unsynced else []
    if not synced and not unsynced:
        raise ValueError("No hay clips para exportar.")

    ref = synced or unsynced
    ordered = synced + unsynced
    if order == "escena":
        pos = {id(r): i for i, r in enumerate(ordered)}
        ordered = sorted(ordered, key=lambda r: (r.slate.sort_key() if r.slate else (True,), pos[id(r)]))
    seq_fd = Counter(frame_duration_for(r.video.fps) for r in ref).most_common(1)[0][0]
    first = next(r.video for r in ref if frame_duration_for(r.video.fps) == seq_fd)

    clips: list[ClipPlacement] = []
    cursor = Fraction(0)
    gap = floor_to(Fraction(scene_gap).limit_denominator(1000), seq_fd) if order == "escena" else Fraction(0)
    prev_scene = None
    for r in ordered:
        v = r.video
        vfd = frame_duration_for(v.fps)
        dur = floor_to(floor_to(v.duration, vfd), seq_fd)
        if dur <= 0:
            continue
        scene = (r.slate.scene if r.slate and r.slate.scene else None) if order == "escena" else None
        gap_before = gap if (clips and gap and scene != prev_scene) else Fraction(0)
        prev_scene = scene
        cursor += gap_before
        c = ClipPlacement(result=r, video=v, vfd=vfd, start=cursor, dur=dur, gap_before=gap_before)
        if r.method == "sin-sincro":
            pass
        elif c.synced:
            for k, m in enumerate(r.audio.members):
                p = _place(r.offset, r.audio, m, dur, vfd, "principal")
                if p:
                    p.dev, p.k = device_key(r.audio.main), k
                    c.audio.append(p)
            for e in r.extras:
                for k, m in enumerate(e.audio.members):
                    p = _place(e.offset, e.audio, m, dur, vfd, "extra")
                    if p:
                        p.dev, p.k = device_key(e.audio.main), k
                        c.audio.append(p)
            if r.clap_video_time is not None:
                t = floor_to(Fraction(r.clap_video_time).limit_denominator(100000) + vfd / 2, vfd)
                c.markers.append((t, "Claqueta"))
            if r.status != "ok":
                c.markers.append((Fraction(0), f"REVISAR sincro ({int(r.confidence * 100)} %)"))
        else:
            c.markers.append((Fraction(0), "SIN SINCRONIZAR"))
        tag = []
        if r.slate is not None and not r.slate.empty:
            tag.append(r.slate.label() + (" (revisar)" if r.slate.review else ""))
        if r.rating:
            tag.append(RATING_LABEL[r.rating])
        if tag:
            c.markers.append((Fraction(0), " · ".join(tag)))
        # Resolve conserva un solo marcador por frame: se unen los textos del mismo instante
        merged: dict[Fraction, list[str]] = {}
        for t, text in c.markers:
            merged.setdefault(t, []).append(text)
        c.markers = sorted((t, " | ".join(reversed(txts))) for t, txts in merged.items())
        clips.append(c)
        cursor += dur
    # Pistas fijas por equipo grabador: el mismo grabador va siempre a la misma pista (A2 el principal),
    # y un grabador multipista ocupa pistas consecutivas (una por pista del equipo: Tr1, Tr2, LR…).
    # Un equipo distinto (por ejemplo, corbateros grabados aparte) abre las pistas siguientes.
    as_main: Counter = Counter()
    first_seen: dict = {}
    best_mic: dict = {}
    n = 0
    for c in clips:
        for p in c.audio:
            if p.source == "principal" and p.k == 0:
                as_main[p.dev] += 1
            first_seen.setdefault(p.dev, n); n += 1
            if p.media.mic:
                mk = mic_key(p.media)
                best_mic[p.dev] = min(best_mic.get(p.dev, mk), mk)
    devs = sorted(first_seen, key=lambda d: (-as_main[d], best_mic.get(d, (9,)), first_seen[d]))
    for c in clips:
        for p in c.audio:
            p.slot = (devs.index(p.dev), p.k)
    slots = sorted({p.slot for c in clips for p in c.audio})
    return Layout(seq_fd=seq_fd, width=first.width or 1920, height=first.height or 1080, clips=clips,
                  duration=cursor, n_synced=sum(c.synced for c in clips), slots=slots)
