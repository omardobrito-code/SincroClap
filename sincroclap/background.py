"""Cálculos de la vista previa en procesos aparte y con prioridad baja.

Buscar la claqueta o armar la forma de onda decodifica mucho video y audio. Si se hace en un
hilo del mismo proceso, compite con la reproducción por el intérprete de Python y el video se
traba. En otro proceso (con prioridad baja) la reproducción no se entera.
Este módulo no importa Qt, así los procesos auxiliares arrancan livianos.
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Optional

import numpy as np

_POOL = None
_LOCK = threading.Lock()


def _low_priority():
    try:
        if sys.platform == "win32":
            import ctypes
            k = ctypes.windll.kernel32
            k.SetPriorityClass(k.GetCurrentProcess(), 0x00004000)     # BELOW_NORMAL_PRIORITY_CLASS
        else:
            os.nice(10)
    except Exception:
        pass


def _pool():
    global _POOL
    with _LOCK:
        if _POOL is None:
            import multiprocessing as mp
            from concurrent.futures import ProcessPoolExecutor
            _POOL = ProcessPoolExecutor(max_workers=2, mp_context=mp.get_context("spawn"),
                                        initializer=_low_priority)
        return _POOL


def submit(fn, *args):
    """Manda el trabajo a un proceso auxiliar. Devuelve un Future, o None si no hay procesos disponibles."""
    try:
        return _pool().submit(fn, *args)
    except Exception:
        _reset()
        return None


def run(fn, *args):
    """Ejecuta en un proceso auxiliar y espera el resultado (llamar desde un hilo, nunca desde la interfaz).
    Si los procesos auxiliares fallan, lo hace en este mismo hilo."""
    fut = submit(fn, *args)
    if fut is not None:
        try:
            return fut.result()
        except Exception as e:
            from concurrent.futures import CancelledError
            if isinstance(e, CancelledError):
                raise
            _reset()
    return fn(*args)


def _reset():
    global _POOL
    with _LOCK:
        p, _POOL = _POOL, None
    if p is not None:
        try:
            p.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass


def shutdown():
    """Al cerrar la app: cancela lo pendiente y termina los procesos auxiliares sin esperar."""
    global _POOL
    with _LOCK:
        p, _POOL = _POOL, None
    if p is None:
        return
    procs = list(getattr(p, "_processes", {}).values())
    try:
        p.shutdown(wait=False, cancel_futures=True)
    except Exception:
        pass
    for pr in procs:
        try:
            pr.terminate()
        except Exception:
            pass


# ---------------------------------------------------------------------- trabajos

def clap_time(path: str, duration: float, has_audio: bool, seconds: float = 45.0) -> Optional[float]:
    """Segundo del golpe de claqueta en el video (imagen, claqueta de cola o audio de cámara)."""
    from . import clapper
    p = Path(path)
    try:
        vc = clapper.detect_clap_video(p, seconds, duration=duration)
        if vc is not None and vc.confidence >= 0.15:
            return vc.time
        if duration > seconds:                           # claqueta de cola
            vt = clapper.detect_clap_video(p, seconds, tail=True, duration=duration)
            if vt is not None and vt.confidence >= 0.15:
                return vt.time
        if has_audio:                                    # el golpe en el audio de cámara
            from .media import load_audio
            ca = clapper.detect_clap_in_signal(load_audio(p, sr=clapper.AUDIO_SR, max_seconds=seconds),
                                               clapper.AUDIO_SR)
            if ca is not None and ca.confidence >= 0.4:
                return ca.time
    except Exception:
        pass
    return None


def audio_clap_time(path: str, duration: float, seconds: float = 45.0) -> Optional[float]:
    """Segundo del golpe de claqueta en un archivo de audio (al principio; si no aparece, al final)."""
    from . import clapper
    from .media import load_audio
    p = Path(path)
    sr = clapper.AUDIO_SR
    try:
        c = clapper.detect_clap_in_signal(load_audio(p, sr=sr, max_seconds=seconds), sr)
        if c is not None and c.confidence >= 0.3:
            return c.time
        if duration > seconds * 1.5:                     # claqueta de cola
            start = max(0.0, duration - seconds)
            ct = clapper.detect_clap_in_signal(load_audio(p, sr=sr, start=start, max_seconds=seconds), sr)
            if ct is not None and ct.confidence >= 0.3 and (c is None or ct.confidence > c.confidence):
                return start + ct.time
        if c is not None and c.confidence >= 0.15:
            return c.time
    except Exception:
        pass
    return None


def peaks(path: str, columns: int = 4000) -> np.ndarray:
    """Envolvente (mín/máx) de la forma de onda, normalizada: matriz (2, n)."""
    from .media import load_audio
    try:
        x = load_audio(Path(path), sr=2000)
    except Exception:
        x = np.zeros(0, dtype=np.float32)
    if x.size == 0:
        return np.zeros((2, 1), dtype=np.float32)
    k = max(1, x.size // columns)
    m = (x.size // k) * k
    blocks = x[:m].reshape(-1, k)
    env = np.stack([blocks.min(axis=1), blocks.max(axis=1)])
    peak = float(np.max(np.abs(env))) or 1.0
    return (env / peak).astype(np.float32)
