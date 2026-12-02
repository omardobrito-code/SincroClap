"""Escritura de la línea de tiempo en FCPXML 1.9 (importable en DaVinci Resolve gratuito y Studio).

Cada video va en la pista principal con su audio de cámara, y el audio del grabador va
conectado debajo, ya desplazado. Los clips que piden revisión llevan un marcador.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .engine import SyncResult
from .media import MediaInfo, frame_duration_for


def _t(x: Fraction) -> str:
    x = Fraction(x)
    if x == 0:
        return "0s"
    if x.denominator == 1:
        return f"{x.numerator}s"
    return f"{x.numerator}/{x.denominator}s"


def _floor_to(x: Fraction, step: Fraction) -> Fraction:
    return math.floor(x / step) * step


def _ceil_to(x: Fraction, step: Fraction) -> Fraction:
    return math.ceil(x / step) * step


def _tc_format(v: MediaInfo) -> str:
    return "DF" if v.is_drop_frame else "NDF"


def write_fcpxml(results: list[SyncResult], path: Path, timeline_name: str = "SincroClap",
                 include_unsynced: bool = True) -> int:
    """Escribe el FCPXML. Devuelve la cantidad de clips sincronizados incluidos."""
    playable = [r for r in results if r.video.error is None and r.video.has_video and r.video.duration > 0]
    synced = [r for r in playable if r.offset is not None and r.audio is not None]
    unsynced = [r for r in playable if r not in synced] if include_unsynced else []
    if not synced and not unsynced:
        raise ValueError("No hay clips para exportar.")

    ref_list = synced or unsynced
    fps_count = Counter(frame_duration_for(r.video.fps) for r in ref_list)
    seq_fd = fps_count.most_common(1)[0][0]
    first = next(r.video for r in ref_list if frame_duration_for(r.video.fps) == seq_fd)

    root = ET.Element("fcpxml", version="1.9")
    resources = ET.SubElement(root, "resources")
    ids = iter(range(1, 100000))

    formats: dict[tuple, str] = {}

    def fmt_id(fd: Fraction, w: int, h: int) -> str:
        key = (fd, w, h)
        if key not in formats:
            rid = f"r{next(ids)}"
            fps = 1 / fd
            ET.SubElement(resources, "format", id=rid, name=f"SincroClap {w}x{h} {float(fps):.3f}",
                          frameDuration=_t(fd), width=str(w or 1920), height=str(h or 1080))
            formats[key] = rid
        return formats[key]

    seq_fmt = fmt_id(seq_fd, first.width, first.height)
    assets: dict[Path, str] = {}

    def asset_id(m: MediaInfo, is_video: bool) -> str:
        if m.path in assets:
            return assets[m.path]
        rid = f"r{next(ids)}"
        attrs = {"id": rid, "name": m.path.stem, "uid": rid}
        if is_video:
            fd = frame_duration_for(m.fps)
            attrs.update(start=_t(m.tc_start), duration=_t(_floor_to(m.duration, fd)), hasVideo="1",
                         format=fmt_id(fd, m.width, m.height), videoSources="1")
        else:
            sr = m.sample_rate or 48000
            attrs.update(start=_t(Fraction(round(m.tc_start * sr), sr)),
                         duration=_t(Fraction(math.floor(m.duration * sr), sr)))
        if m.has_audio:
            attrs.update(hasAudio="1", audioSources="1", audioChannels=str(m.channels or 2),
                         audioRate=str(m.sample_rate or 48000))
        a = ET.SubElement(resources, "asset", **attrs)
        ET.SubElement(a, "media-rep", kind="original-media", src=m.path.resolve().as_uri())
        assets[m.path] = rid
        return rid

    library = ET.SubElement(root, "library")
    event = ET.SubElement(library, "event", name=timeline_name)
    project = ET.SubElement(event, "project", name=timeline_name)
    sequence = ET.SubElement(project, "sequence", format=seq_fmt, tcStart="0s", tcFormat="NDF",
                             audioLayout="stereo", audioRate="48k")
    spine = ET.SubElement(sequence, "spine")

    cursor = Fraction(0)
    for r in synced + unsynced:
        v = r.video
        vfd = frame_duration_for(v.fps)
        v_dur = _floor_to(v.duration, vfd)
        clip_dur = _floor_to(v_dur, seq_fd)
        if clip_dur <= 0:
            continue
        vid = asset_id(v, True)
        clip = ET.SubElement(spine, "asset-clip", ref=vid, name=v.path.stem, offset=_t(cursor),
                             duration=_t(clip_dur), start=_t(v.tc_start), format=fmt_id(vfd, v.width, v.height),
                             tcFormat=_tc_format(v))
        if v.has_audio:
            clip.set("audioRole", "dialogue")

        if r in synced:
            a = r.audio
            sr = a.sample_rate or 48000
            d = Fraction(round(r.offset * sr), sr)
            if d >= 0:
                pos, a_rel = Fraction(0), d
            else:
                pos = _ceil_to(-d, vfd)          # en la grilla de frames del propio clip
                a_rel = pos + d
            a_avail = Fraction(math.floor(a.duration * sr), sr) - a_rel
            a_dur = _floor_to(min(clip_dur - pos, a_avail), vfd)
            if a_dur > 0:
                aid = asset_id(a, False)
                a_start = Fraction(round(a.tc_start * sr), sr) + a_rel
                ET.SubElement(clip, "asset-clip", ref=aid, name=a.path.stem, lane="-1",
                              offset=_t(v.tc_start + pos), duration=_t(a_dur), start=_t(a_start),
                              audioRole="dialogue")
            if r.method.startswith("clap") and r.clap_video_time is not None:
                mt = v.tc_start + _floor_to(Fraction(r.clap_video_time).limit_denominator(100000) + vfd / 2, vfd)
                ET.SubElement(clip, "marker", start=_t(mt), duration=_t(vfd), value="Claqueta")
            if r.status != "ok":
                ET.SubElement(clip, "marker", start=_t(v.tc_start), duration=_t(vfd),
                              value=f"REVISAR sincro ({int(r.confidence * 100)} %)")
        else:
            ET.SubElement(clip, "marker", start=_t(v.tc_start), duration=_t(vfd), value="SIN SINCRONIZAR")
        cursor += clip_dur

    sequence.set("duration", _t(cursor))
    ET.indent(root, space="  ")
    xml = ET.tostring(root, encoding="unicode")
    Path(path).write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + xml + "\n", encoding="utf-8")
    return len(synced)
