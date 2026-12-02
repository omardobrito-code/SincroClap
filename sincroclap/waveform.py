"""Sincronización audio-audio por correlación cruzada (GCC-PHAT con ponderación parcial)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SR = 8000  # 8 kHz -> resolución de 0,125 ms, sobra para precisión de frame


@dataclass
class WaveformResult:
    offset: float      # segundos: instante del audio externo que coincide con t=0 del video
    ratio: float       # pico principal / segundo pico (>= 1)
    peak: float        # altura normalizada del pico (0..1 aprox.)
    confidence: float  # 0..1


def _prep(x: np.ndarray) -> np.ndarray:
    if x.size == 0:
        return x
    x = x - x.mean()
    # Preénfasis: atenúa graves (viento, ruido de motor) que confunden la correlación
    x = np.append(x[0], x[1:] - 0.95 * x[:-1])
    peak = np.max(np.abs(x))
    return x / peak if peak > 0 else x


def correlate(cam: np.ndarray, ext: np.ndarray, sr: int = SR, beta: float = 0.75,
              exclusion: float = 0.25) -> WaveformResult | None:
    """Busca d tal que ext(t + d) ≈ cam(t). Devuelve None si no hay señal suficiente."""
    cam = _prep(cam)
    ext = _prep(ext)
    if cam.size < sr // 2 or ext.size < sr // 2:
        return None
    if np.sqrt(np.mean(cam ** 2)) < 1e-4 or np.sqrt(np.mean(ext ** 2)) < 1e-4:
        return None  # pista muda

    n = cam.size + ext.size
    nfft = 1 << (n - 1).bit_length()
    C = np.fft.rfft(cam, nfft)
    E = np.fft.rfft(ext, nfft)
    cross = np.conj(C) * E
    mag = np.abs(cross)
    cross /= np.maximum(mag, 1e-12) ** beta
    cc = np.fft.irfft(cross, nfft)

    # Lags válidos: de -(len(cam)-1) a +(len(ext)-1)
    pos = cc[: ext.size]
    neg = cc[nfft - cam.size + 1:]
    full = np.concatenate([neg, pos])          # índice 0 -> lag -(len(cam)-1)
    lag0 = cam.size - 1
    absf = np.abs(full)
    i = int(np.argmax(full))
    peak_val = full[i]
    if peak_val <= 0:
        return None

    # Segundo pico fuera de la zona de exclusión
    ex = int(exclusion * sr)
    masked = absf.copy()
    masked[max(0, i - ex): i + ex + 1] = 0
    second = float(masked.max()) if masked.size else 0.0
    ratio = float(peak_val / second) if second > 0 else 99.0

    # Interpolación parabólica para precisión sub-muestra
    frac = 0.0
    if 0 < i < full.size - 1:
        a, b, c = full[i - 1], full[i], full[i + 1]
        den = a - 2 * b + c
        if den != 0:
            frac = 0.5 * (a - c) / den
    lag = (i - lag0) + frac
    offset = lag / sr

    noise = float(np.median(absf)) + 1e-12
    peak_norm = float(min(1.0, (peak_val / noise) / 200.0))
    confidence = float(np.clip((ratio - 1.0) / 2.0, 0.0, 1.0))
    return WaveformResult(offset=offset, ratio=ratio, peak=peak_norm, confidence=confidence)


def overlap_ok(offset: float, cam_dur: float, ext_dur: float, min_overlap: float = 1.0) -> bool:
    """Exige que el video y el audio externo se superpongan al menos `min_overlap` segundos."""
    start = max(0.0, offset)
    end = min(ext_dur, offset + cam_dur)
    return (end - start) >= min(min_overlap, cam_dur * 0.5)
