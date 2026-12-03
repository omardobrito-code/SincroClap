"""Exportación en XML de Final Cut Pro 7 (xmeml), el formato que importa Adobe Premiere Pro.

También lo leen DaVinci Resolve y otros editores. Las posiciones van en frames de la secuencia;
además se incluyen los "ticks" de Premiere (254 016 000 000 por segundo) para conservar la
precisión de submuestra en el punto de entrada de cada audio.

Cada canal de audio va como clip mono en su propia pista (A1, A2, …): primero el audio de
cámara, después las pistas del grabador principal y por último las de grabadores adicionales.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from .engine import SyncResult
from .media import MediaInfo, frame_duration_for
from .timeline import build_layout

TICKS = 254016000000


def _rate(parent: ET.Element, fd: Fraction) -> None:
    fps = 1 / fd
    timebase = round(float(fps))
    r = ET.SubElement(parent, "rate")
    ET.SubElement(r, "timebase").text = str(timebase)
    ET.SubElement(r, "ntsc").text = "TRUE" if fps.denominator == 1001 else "FALSE"


def _sub(parent: ET.Element, tag: str, text) -> ET.Element:
    e = ET.SubElement(parent, tag)
    e.text = str(text)
    return e


def _pathurl(p: Path) -> str:
    uri = p.resolve().as_uri()          # file:///C:/… o file:///Users/…
    return "file://localhost" + uri[len("file://"):]


def write_xmeml(results: list[SyncResult], path: Path, timeline_name: str = "SincroClap",
                include_unsynced: bool = True, order: str = "captura",
                ratings: set | None = None) -> int:
    lay = build_layout(results, include_unsynced, order, ratings=ratings)
    fd = lay.seq_fd

    def fr(x: Fraction) -> int:
        return int(round(Fraction(x) / fd))

    # ---------- reparto en pistas: (clip, archivo, canal, pos, in, dur)
    # Pistas fijas: primero los canales de cámara, después cada micrófono / pista (un canal por pista mono)
    cam_tracks = max([max(1, c.video.channels or 1) for c in lay.clips if c.video.has_audio] or [0])
    width = {s: 1 for s in lay.slots}
    for c in lay.clips:
        for p in c.audio:
            width[p.slot] = max(width[p.slot], max(1, p.media.channels or 1))
    base, acc = {}, cam_tracks
    for s in lay.slots:
        base[s] = acc
        acc += width[s]
    audio_items: list[list[tuple]] = [[] for _ in range(acc)]   # por pista
    per_clip_audio: list[list[tuple[int, tuple]]] = []
    for c in lay.clips:
        mine = []
        v = c.video
        if v.has_audio:
            for ch in range(1, max(1, v.channels or 1) + 1):
                it = (c, v, ch, Fraction(0), Fraction(0), c.dur)
                audio_items[ch - 1].append(it); mine.append((ch - 1, it))
        for p in c.audio:
            for ch in range(1, max(1, p.media.channels or 1) + 1):
                it = (c, p.media, ch, p.pos, p.src_in, p.dur)
                k = base[p.slot] + ch - 1
                audio_items[k].append(it); mine.append((k, it))
        per_clip_audio.append(mine)

    # ids
    file_ids: dict[Path, str] = {}
    defined: set[str] = set()
    clip_id: dict[tuple, str] = {}
    clip_index: dict[str, tuple[str, int, int]] = {}   # id -> (tipo, pista, índice en pista)
    n = 0
    for i, c in enumerate(lay.clips):
        n += 1
        cid = f"clipitem-{n}"
        clip_id[("v", i)] = cid
        clip_index[cid] = ("video", 1, i + 1)
    for t, track in enumerate(audio_items, start=1):
        for k, it in enumerate(track, start=1):
            n += 1
            cid = f"clipitem-{n}"
            clip_id[("a", id(it))] = cid
            clip_index[cid] = ("audio", t, k)

    def fid(m: MediaInfo) -> str:
        if m.path not in file_ids:
            file_ids[m.path] = f"file-{len(file_ids) + 1}"
        return file_ids[m.path]

    def file_el(parent: ET.Element, m: MediaInfo) -> None:
        i = fid(m)
        f = ET.SubElement(parent, "file", id=i)
        if i in defined:
            return
        defined.add(i)
        _sub(f, "name", m.path.name)
        _sub(f, "pathurl", _pathurl(m.path))
        own_fd = frame_duration_for(m.fps) if m.has_video else fd
        _rate(f, own_fd)
        _sub(f, "duration", int(m.duration / own_fd))
        media = ET.SubElement(f, "media")
        if m.has_video:
            vv = ET.SubElement(media, "video")
            sc = ET.SubElement(vv, "samplecharacteristics")
            _rate(sc, own_fd)
            _sub(sc, "width", m.width)
            _sub(sc, "height", m.height)
            _sub(sc, "pixelaspectratio", "square")
            _sub(sc, "fielddominance", "none")
        if m.has_audio:
            aa = ET.SubElement(media, "audio")
            sc = ET.SubElement(aa, "samplecharacteristics")
            _sub(sc, "depth", 24 if not m.has_video else 16)
            _sub(sc, "samplerate", m.sample_rate or 48000)
            _sub(aa, "channelcount", max(1, m.channels or 1))

    def links(parent: ET.Element, ci: int) -> None:
        ids = [clip_id[("v", ci)]] + [clip_id[("a", id(it))] for _k, it in per_clip_audio[ci]]
        for lid in ids:
            kind, track, idx = clip_index[lid]
            l = ET.SubElement(parent, "link")
            _sub(l, "linkclipref", lid)
            _sub(l, "mediatype", kind)
            _sub(l, "trackindex", track)
            _sub(l, "clipindex", idx)
            if kind == "audio":
                _sub(l, "groupindex", 1)

    root = ET.Element("xmeml", version="4")
    seq = ET.SubElement(root, "sequence", id="sequence-1")
    _sub(seq, "name", timeline_name)
    _sub(seq, "duration", fr(lay.duration))
    _rate(seq, fd)
    tc = ET.SubElement(seq, "timecode")
    _rate(tc, fd)
    _sub(tc, "string", "00:00:00:00")
    _sub(tc, "frame", 0)
    _sub(tc, "displayformat", "NDF")
    media = ET.SubElement(seq, "media")

    # ---------- video
    video = ET.SubElement(media, "video")
    fmt = ET.SubElement(video, "format")
    sc = ET.SubElement(fmt, "samplecharacteristics")
    _rate(sc, fd)
    _sub(sc, "width", lay.width)
    _sub(sc, "height", lay.height)
    _sub(sc, "pixelaspectratio", "square")
    _sub(sc, "fielddominance", "none")
    vtrack = ET.SubElement(video, "track")
    for i, c in enumerate(lay.clips):
        v = c.video
        ci = ET.SubElement(vtrack, "clipitem", id=clip_id[("v", i)])
        _sub(ci, "name", v.path.stem)
        _sub(ci, "enabled", "TRUE")
        _sub(ci, "duration", fr(v.duration))
        _rate(ci, fd)
        _sub(ci, "start", fr(c.start))
        _sub(ci, "end", fr(c.start + c.dur))
        _sub(ci, "in", 0)
        _sub(ci, "out", fr(c.dur))
        _sub(ci, "pproTicksIn", 0)
        _sub(ci, "pproTicksOut", int(c.dur * TICKS))
        file_el(ci, v)
        links(ci, i)

    # ---------- audio
    audio = ET.SubElement(media, "audio")
    _sub(audio, "numOutputChannels", 2)
    afmt = ET.SubElement(audio, "format")
    asc = ET.SubElement(afmt, "samplecharacteristics")
    _sub(asc, "depth", 16)
    _sub(asc, "samplerate", 48000)
    clip_pos = {id(c): i for i, c in enumerate(lay.clips)}
    for t, track in enumerate(audio_items, start=1):
        at = ET.SubElement(audio, "track", premiereTrackType="Mono")
        for it in track:
            c, m, ch, pos, src_in, dur = it
            ci = ET.SubElement(at, "clipitem", id=clip_id[("a", id(it))], premiereChannelType="mono")
            _sub(ci, "name", m.path.stem)
            _sub(ci, "enabled", "TRUE")
            _sub(ci, "duration", fr(m.duration))
            _rate(ci, fd)
            _sub(ci, "start", fr(c.start + pos))
            _sub(ci, "end", fr(c.start + pos + dur))
            _sub(ci, "in", fr(src_in))
            _sub(ci, "out", fr(src_in + dur))
            _sub(ci, "pproTicksIn", int(round(src_in * TICKS)))
            _sub(ci, "pproTicksOut", int(round((src_in + dur) * TICKS)))
            file_el(ci, m)
            st = ET.SubElement(ci, "sourcetrack")
            _sub(st, "mediatype", "audio")
            _sub(st, "trackindex", ch)
            links(ci, clip_pos[id(c)])
        _sub(at, "enabled", "TRUE")
        _sub(at, "locked", "FALSE")

    # ---------- marcadores de secuencia
    for c in lay.clips:
        for t, text in c.markers:
            mk = ET.SubElement(seq, "marker")
            _sub(mk, "name", text)
            _sub(mk, "comment", c.video.name)
            _sub(mk, "in", fr(c.start + t))
            _sub(mk, "out", -1)

    ET.indent(root, space="  ")
    xml = ET.tostring(root, encoding="unicode")
    Path(path).write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + xml + "\n", encoding="utf-8")
    return lay.n_synced
