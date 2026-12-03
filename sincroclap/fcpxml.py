"""Escritura de la línea de tiempo en FCPXML 1.9 (importable en DaVinci Resolve gratuito y Studio).

Cada video va en la pista principal con su audio de cámara, y el audio del grabador va
conectado debajo, ya desplazado. Los clips que piden revisión llevan un marcador.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from .engine import SyncResult
from .media import MediaInfo, frame_duration_for
from .timeline import build_layout, floor_to, slot_label


def _t(x: Fraction) -> str:
    x = Fraction(x)
    if x == 0:
        return "0s"
    if x.denominator == 1:
        return f"{x.numerator}s"
    return f"{x.numerator}/{x.denominator}s"


def _tc_format(v: MediaInfo) -> str:
    return "DF" if v.is_drop_frame else "NDF"


def write_fcpxml(results: list[SyncResult], path: Path, timeline_name: str = "SincroClap",
                 include_unsynced: bool = True, order: str = "captura",
                 ratings: set | None = None) -> int:
    """Escribe el FCPXML. Devuelve la cantidad de clips sincronizados incluidos."""
    lay = build_layout(results, include_unsynced, order, ratings=ratings)
    seq_fd = lay.seq_fd

    root = ET.Element("fcpxml", version="1.9")
    resources = ET.SubElement(root, "resources")
    ids = iter(range(1, 100000))
    formats: dict[tuple, str] = {}

    def fmt_id(fd: Fraction, w: int, h: int) -> str:
        key = (fd, w, h)
        if key not in formats:
            rid = f"r{next(ids)}"
            ET.SubElement(resources, "format", id=rid, name=f"SincroClap {w}x{h} {float(1 / fd):.3f}",
                          frameDuration=_t(fd), width=str(w or 1920), height=str(h or 1080))
            formats[key] = rid
        return formats[key]

    seq_fmt = fmt_id(seq_fd, lay.width, lay.height)
    assets: dict[Path, str] = {}

    def asset_id(m: MediaInfo, is_video: bool) -> str:
        if m.path in assets:
            return assets[m.path]
        rid = f"r{next(ids)}"
        attrs = {"id": rid, "name": m.path.stem, "uid": rid}
        if is_video:
            fd = frame_duration_for(m.fps)
            attrs.update(start=_t(m.tc_start), duration=_t(floor_to(m.duration, fd)), hasVideo="1",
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

    for c in lay.clips:
        v = c.video
        if c.gap_before:
            ET.SubElement(spine, "gap", name="Separación de escena", offset=_t(c.start - c.gap_before),
                          duration=_t(c.gap_before), start="0s")
        clip = ET.SubElement(spine, "asset-clip", ref=asset_id(v, True), name=v.path.stem, offset=_t(c.start),
                             duration=_t(c.dur), start=_t(v.tc_start), format=fmt_id(c.vfd, v.width, v.height),
                             tcFormat=_tc_format(v))
        if v.has_audio:
            clip.set("audioRole", "dialogue")
        # Cada pista de audio en su propio carril (lane -1, -2, …) => pistas separadas en Resolve
        for p in c.audio:
            lane = lay.slots.index(p.slot) + 1          # mismo micrófono, misma pista en todas las tomas
            m = p.media
            sr = m.sample_rate or 48000
            label = slot_label(p.slot)
            ET.SubElement(clip, "asset-clip", ref=asset_id(m, False),
                          name=f"{label} · {m.path.stem}" if label else m.path.stem, lane=str(-lane),
                          offset=_t(v.tc_start + p.pos), duration=_t(p.dur),
                          start=_t(Fraction(round(m.tc_start * sr), sr) + p.src_in), audioRole="dialogue")
        for t, text in c.markers:
            ET.SubElement(clip, "marker", start=_t(v.tc_start + t), duration=_t(c.vfd), value=text)

    sequence.set("duration", _t(lay.duration))
    ET.indent(root, space="  ")
    xml = ET.tostring(root, encoding="unicode")
    Path(path).write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + xml + "\n", encoding="utf-8")
    return lay.n_synced
