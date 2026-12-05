"""Lectura de metadatos, audio y frames usando PyAV (FFmpeg embebido, sin instalar nada aparte)."""

from __future__ import annotations

import datetime as _dt
import os
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Iterator, Optional

import av
import numpy as np

VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mxf", ".avi", ".mkv", ".mts", ".m2ts", ".mpg", ".mpeg", ".wmv", ".3gp"}
AUDIO_EXT = {".wav", ".bwf", ".aif", ".aiff", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".wma"}

# Formatos que FFmpeg no decodifica (crudos propietarios). Se avisan en el informe.
UNSUPPORTED_EXT = {".r3d", ".braw", ".ari", ".crm"}


@dataclass
class MediaInfo:
    path: Path
    duration: Fraction = Fraction(0)
    has_video: bool = False
    has_audio: bool = False
    fps: Optional[Fraction] = None
    width: int = 0
    height: int = 0
    sample_rate: int = 0
    channels: int = 0
    timecode: Optional[str] = None          # "HH:MM:SS:FF" leído del archivo
    tc_start: Fraction = Fraction(0)          # inicio del medio en segundos (timecode o BWF)
    creation_time: Optional[float] = None     # epoch, inicio de grabación estimado
    error: Optional[str] = None
    tags: dict = field(default_factory=dict)
    mic: Optional[str] = None                 # micrófono / pista asignado a mano (Boom 1, Corbatero 2…)
    gamma: Optional[str] = None               # curva de gamma (S-Log3, Rec.709…): detectada o puesta a mano
    colorspace: Optional[str] = None          # espacio de color (S-Gamut3.Cine, Rec.709…)
    color_src: Optional[str] = None           # "metadatos" | "manual"
    _gamma_meta: Optional[str] = None         # lo que dicen los metadatos (para volver de un valor manual)
    _cs_meta: Optional[str] = None
    _trc: Optional[int] = None
    _prim: Optional[int] = None

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def frame_duration(self) -> Fraction:
        return frame_duration_for(self.fps)

    @property
    def is_drop_frame(self) -> bool:
        return bool(self.timecode and ";" in self.timecode)


def frame_duration_for(fps: Optional[Fraction]) -> Fraction:
    """Duración de un frame como fracción exacta (23.976 -> 1001/24000)."""
    if not fps:
        return Fraction(1, 25)
    f = float(fps)
    for n in (24, 30, 48, 60, 120):
        if abs(f - n * 1000 / 1001) < 0.005:
            return Fraction(1001, n * 1000)
    nominal = round(f)
    if nominal and abs(f - nominal) < 0.005:
        return Fraction(1, nominal)
    return Fraction(1) / Fraction(fps).limit_denominator(100000)


def _timecode_to_seconds(tc: str, fps: Optional[Fraction]) -> Fraction:
    """Convierte timecode a segundos (cuenta de frames x duración de frame), con drop-frame."""
    tc = tc.strip()
    drop = ";" in tc
    parts = tc.replace(";", ":").replace(".", ":").split(":")
    if len(parts) != 4:
        return Fraction(0)
    h, m, s, f = (int(p) for p in parts)
    fd = frame_duration_for(fps)
    nominal = round(1 / float(fd)) if fd else 25
    total_frames = ((h * 3600 + m * 60 + s) * nominal) + f
    if drop and nominal in (30, 60):
        drop_per_min = 2 if nominal == 30 else 4
        total_minutes = h * 60 + m
        total_frames -= drop_per_min * (total_minutes - total_minutes // 10)
    return total_frames * fd


def _parse_creation(value: str) -> Optional[float]:
    try:
        v = value.strip().replace("Z", "+00:00")
        dt = _dt.datetime.fromisoformat(v)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_dt.timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def probe(path: Path) -> MediaInfo:
    path = Path(path)
    info = MediaInfo(path=path)
    if path.suffix.lower() in UNSUPPORTED_EXT:
        info.error = "Formato crudo propietario no soportado (exportar proxies o audio a MOV/WAV)."
        return info
    try:
        with av.open(str(path)) as c:
            tags = dict(c.metadata or {})
            vs = c.streams.video[0] if c.streams.video else None
            as_ = c.streams.audio[0] if c.streams.audio else None
            # Las portadas (attached pictures) de mp3/m4a no son video
            if vs is not None:
                try:
                    if vs.disposition & av.stream.Disposition.attached_pic:
                        vs = None
                except Exception:
                    pass
            if vs is not None:
                info.has_video = True
                info.fps = Fraction(vs.average_rate or vs.guessed_rate or vs.base_rate or 25)
                info.width = vs.codec_context.width
                info.height = vs.codec_context.height
                try:
                    info._trc = int(vs.codec_context.color_trc or 0)
                    info._prim = int(vs.codec_context.color_primaries or 0)
                except Exception:
                    pass
                tags.update({k: v for k, v in (vs.metadata or {}).items() if k not in tags})
            if as_ is not None:
                info.has_audio = True
                info.sample_rate = as_.codec_context.sample_rate or as_.sample_rate or 48000
                info.channels = as_.codec_context.channels if hasattr(as_.codec_context, "channels") else as_.channels
                tags.update({k: v for k, v in (as_.metadata or {}).items() if k not in tags})
            for s in c.streams:  # pistas de timecode (tmcd) en MOV
                for k, v in (s.metadata or {}).items():
                    tags.setdefault(k, v)
            if c.duration:
                info.duration = Fraction(c.duration, av.time_base)
            else:
                st = vs or as_
                if st is not None and st.duration and st.time_base:
                    info.duration = st.duration * st.time_base
            info.tags = tags
    except Exception as e:  # archivo corrupto, codec desconocido, etc.
        info.error = f"No se pudo leer: {e}"
        return info

    if info.has_video:
        try:
            from .colorinfo import detect
            g, cs = detect(info.path, info._trc, info._prim)
            info._gamma_meta, info._cs_meta = g, cs
            if g or cs:
                info.gamma, info.colorspace, info.color_src = g, cs, "metadatos"
        except Exception:
            pass

    tc = info.tags.get("timecode")
    if tc and info.has_video:
        info.timecode = tc
        info.tc_start = _timecode_to_seconds(tc, info.fps)
    tref = info.tags.get("time_reference")
    if tref and not info.has_video and info.sample_rate:
        try:
            info.tc_start = Fraction(int(tref), info.sample_rate)
        except ValueError:
            pass

    ct = info.tags.get("creation_time")
    if ct:
        info.creation_time = _parse_creation(ct)
    if info.creation_time is None:
        od, ot = info.tags.get("date") or info.tags.get("origination_date"), info.tags.get("origination_time")
        if od and ot:
            info.creation_time = _parse_creation(f"{od}T{ot.replace('-', ':')}")
    if info.creation_time is None:
        # La fecha de modificación suele marcar el FIN de la grabación.
        try:
            info.creation_time = os.stat(path).st_mtime - float(info.duration)
        except OSError:
            pass
    return info


def load_audio(path: Path, sr: int = 8000, start: float = 0.0, max_seconds: Optional[float] = None) -> np.ndarray:
    """Decodifica la primera pista de audio, mezclada a mono y remuestreada a `sr`."""
    out: list[np.ndarray] = []
    collected = 0
    limit = int(max_seconds * sr) if max_seconds else None
    skip = int(start * sr)
    with av.open(str(path)) as c:
        if not c.streams.audio:
            return np.zeros(0, dtype=np.float32)
        stream = c.streams.audio[0]
        stream.thread_type = "AUTO"
        if start > 1.0 and stream.time_base:
            try:
                c.seek(int((start - 0.5) / stream.time_base), stream=stream, backward=True)
            except Exception:
                pass
        resampler = av.AudioResampler(format="flt", layout="mono", rate=sr)
        first_pts_sec = None
        for frame in c.decode(stream):
            if first_pts_sec is None:
                first_pts_sec = float(frame.pts * stream.time_base) if frame.pts is not None and stream.time_base else 0.0
                skip = max(0, int((start - first_pts_sec) * sr))
            for rf in resampler.resample(frame):
                arr = rf.to_ndarray().reshape(-1)
                out.append(arr)
                collected += arr.size
            if limit is not None and collected >= skip + limit:
                break
        for rf in resampler.resample(None):
            out.append(rf.to_ndarray().reshape(-1))
    if not out:
        return np.zeros(0, dtype=np.float32)
    data = np.concatenate(out).astype(np.float32)
    data = data[skip:]
    if limit is not None:
        data = data[:limit]
    return data


def iter_gray_frames(path: Path, max_seconds: float, width: int = 192, start: float = 0.0) -> Iterator[tuple[float, np.ndarray]]:
    """Recorre frames (tiempo en s relativo al inicio del archivo, imagen gris reducida)."""
    with av.open(str(path)) as c:
        if not c.streams.video:
            return
        vs = c.streams.video[0]
        vs.thread_type = "AUTO"
        if start > 1.0:
            try:
                c.seek(int((start - 1.0) / vs.time_base), stream=vs, backward=True)
            except Exception:
                pass
        t0 = None
        h = None
        for frame in c.decode(vs):
            if frame.pts is None:
                continue
            t = float(frame.pts * vs.time_base)
            if t0 is None:
                t0 = float(vs.start_time * vs.time_base) if vs.start_time is not None else t
            rel = t - t0
            if rel < start - 1e-6:
                continue
            if rel > start + max_seconds:
                break
            if h is None:
                h = max(2, int(round(frame.height * width / frame.width / 2)) * 2)
            img = frame.reformat(width=width, height=h, format="gray").to_ndarray()
            yield rel, img


def grab_frame_rgb(path: Path, t: float, width: int = 480) -> Optional[np.ndarray]:
    """Devuelve el frame más cercano al tiempo t (relativo al inicio) en RGB."""
    best = None
    with av.open(str(path)) as c:
        if not c.streams.video:
            return None
        vs = c.streams.video[0]
        t0 = float(vs.start_time * vs.time_base) if vs.start_time is not None else 0.0
        try:
            c.seek(int(max(0.0, t + t0 - 1.0) / vs.time_base), stream=vs, backward=True)
        except Exception:
            pass
        for frame in c.decode(vs):
            if frame.pts is None:
                continue
            rel = float(frame.pts * vs.time_base) - t0
            if rel >= t - 1e-4:
                h = max(2, int(round(frame.height * width / frame.width / 2)) * 2)
                best = frame.reformat(width=width, height=h, format="rgb24").to_ndarray()
                break
    return best


def scan_folder(folder: Path, kind: str) -> list[Path]:
    exts = VIDEO_EXT | UNSUPPORTED_EXT if kind == "video" else AUDIO_EXT
    files = []
    for root, _dirs, names in os.walk(folder):
        for n in names:
            if n.startswith("._"):  # basura de macOS
                continue
            p = Path(root) / n
            if p.suffix.lower() in exts:
                files.append(p)
    return sorted(files, key=lambda p: (str(p.parent).lower(), p.name.lower()))


def encode_jpeg(rgb: np.ndarray) -> Optional[bytes]:
    """Codifica una imagen RGB a JPEG con el codificador MJPEG de FFmpeg (sin OpenCV)."""
    try:
        h, w = rgb.shape[:2]
        rgb = np.ascontiguousarray(rgb[: h - h % 2, : w - w % 2])
        cc = av.CodecContext.create("mjpeg", "w")
        cc.width, cc.height = rgb.shape[1], rgb.shape[0]
        cc.pix_fmt = "yuvj420p"
        cc.time_base = Fraction(1, 25)
        cc.options = {"qscale": "3"}
        cc.flags |= getattr(av.codec.context.Flags, "qscale", 0)
        frame = av.VideoFrame.from_ndarray(rgb, format="rgb24").reformat(format="yuvj420p")
        packets = list(cc.encode(frame)) + list(cc.encode(None))
        return bytes(packets[0]) if packets else None
    except Exception:
        return None
