"""Detección del golpe de claqueta en el audio y del cierre de la barra en la imagen."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

from .media import iter_gray_frames, load_audio

AUDIO_SR = 16000


@dataclass
class ClapAudio:
    time: float          # segundos desde el inicio del archivo de audio
    confidence: float    # 0..1
    candidates: list[float] = field(default_factory=list)


@dataclass
class ClapVideo:
    time: float          # segundos desde el inicio del clip (tiempo del frame de cierre)
    frame_index: int
    confidence: float
    box: tuple[float, float, float, float] = (0, 0, 1, 1)   # zona del cierre (x, y, w, h) relativa
    candidates: list[float] = field(default_factory=list)
    scored: list[tuple[float, float]] = field(default_factory=list)  # (tiempo, puntaje) incluido el mejor


def _phase_correlate(a: np.ndarray, b: np.ndarray) -> tuple[tuple[float, float], float]:
    """Correlación de fase (equivalente a cv2.phaseCorrelate): corrimiento dominante y su fuerza."""
    A = np.fft.fft2(a - a.mean())
    B = np.fft.fft2(b - b.mean())
    R = B * np.conj(A)
    R /= np.abs(R) + 1e-9
    r = np.fft.ifft2(R).real
    h, w = r.shape
    iy, ix = np.unravel_index(int(np.argmax(r)), r.shape)
    ys = [(iy + k) % h for k in (-1, 0, 1)]
    xs = [(ix + k) % w for k in (-1, 0, 1)]
    resp = float(r[np.ix_(ys, xs)].sum())
    dy = iy - h if iy > h // 2 else iy
    dx = ix - w if ix > w // 2 else ix
    return (float(dx), float(dy)), resp


def _moving_mean(x: np.ndarray, n: int) -> np.ndarray:
    """Media de las n muestras ANTERIORES (sin incluir la actual)."""
    c = np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)])
    idx = np.arange(x.size)
    lo = np.maximum(0, idx - n)
    cnt = np.maximum(1, idx - lo)
    return (c[idx] - c[lo]) / cnt


def detect_clap_in_signal(x: np.ndarray, sr: int = AUDIO_SR, offset: float = 0.0) -> Optional[ClapAudio]:
    if x.size < sr // 4:
        return None
    h = np.diff(x, prepend=x[0])                    # agudos: el golpe es de banda ancha
    hop = max(1, int(0.002 * sr))                  # ventanas de 2 ms
    nh = h.size // hop
    if nh < 60:
        return None
    env = np.sqrt((h[: nh * hop].reshape(nh, hop) ** 2).mean(axis=1)) + 1e-9
    prev = _moving_mean(env, 50) + 1e-9            # 100 ms anteriores
    rise = env / prev
    level = env / env.max()
    # Caída: un golpe decae rápido (dentro de ~60 ms) a diferencia de una vocal sostenida
    later = np.concatenate([env[30:], np.full(30, env[-1])])
    decay = np.clip(env / (later + 1e-9), 1.0, 10.0)
    score = np.log1p(rise) * np.sqrt(level) * np.log1p(decay)
    score[:25] = 0  # ignorar el arranque del archivo

    order = np.argsort(score)[::-1]
    best = int(order[0])
    if score[best] <= 0:
        return None
    sep = int(0.5 / 0.002)
    second = 0.0
    cands = [best]
    for k in order[1:]:
        if all(abs(int(k) - c) > sep for c in cands):
            if second == 0.0:
                second = float(score[k])
            cands.append(int(k))
            if len(cands) >= 4:
                break

    # Ajuste fino a la muestra: primer cruce del 30 % del pico local
    a = max(0, (best - 3) * hop)
    b = min(h.size, (best + 3) * hop)
    seg = np.abs(h[a:b])
    if seg.size:
        thr = 0.3 * seg.max()
        onset = a + int(np.argmax(seg >= thr))
    else:
        onset = best * hop
    ratio = float(score[best] / second) if second > 0 else 5.0
    conf = float(np.clip((ratio - 1.0) / 1.5, 0, 1)) * float(np.clip(rise[best] / 15.0, 0, 1)) ** 0.5
    return ClapAudio(time=offset + onset / sr, confidence=conf,
                     candidates=[offset + c * hop / sr for c in cands[1:]])


def detect_clap_audio(path: Path, search_seconds: float = 45.0, tail: bool = False,
                      duration: float = 0.0) -> Optional[ClapAudio]:
    start = max(0.0, duration - search_seconds) if tail and duration else 0.0
    x = load_audio(path, sr=AUDIO_SR, start=start, max_seconds=search_seconds)
    return detect_clap_in_signal(x, AUDIO_SR, offset=start)


def detect_clap_video(path: Path, search_seconds: float = 45.0, tail: bool = False,
                      duration: float = 0.0, grid: tuple[int, int] = (16, 9)) -> Optional[ClapVideo]:
    """Busca el frame en que la barra se cierra: movimiento localizado fuerte que se frena de golpe."""
    start = max(0.0, duration - search_seconds) if tail and duration else 0.0
    times: list[float] = []
    motion: list[np.ndarray] = []
    frames: list[np.ndarray] = []
    prev = None
    gx, gy = grid
    for t, img in iter_gray_frames(path, max_seconds=search_seconds, start=start):
        f = img.astype(np.float32)
        if prev is not None:
            d = np.abs(f - prev)
            H, W = d.shape
            bh, bw = H // gy, W // gx
            blocks = d[: bh * gy, : bw * gx].reshape(gy, bh, gx, bw).mean(axis=(1, 3))
            motion.append(blocks.reshape(-1))
        else:
            motion.append(np.zeros(gx * gy, dtype=np.float32))
        times.append(t)
        frames.append(img)
        prev = f
    if len(motion) < 6:
        return None
    M = np.stack(motion)                              # [frames, bloques]
    M[0] = 0
    # Compensar movimientos globales (paneos, cambios de luz): restar la mediana por frame
    M = np.maximum(0.0, M - np.median(M, axis=1, keepdims=True))
    nf = M.shape[0]
    base = np.median(M, axis=0) + 1.0                 # actividad habitual de cada bloque

    def shift(k: int) -> np.ndarray:                  # M[i+k] alineado con i (bordes repetidos)
        idx = np.clip(np.arange(nf) + k, 0, nf - 1)
        return M[idx]

    # 1) La barra viene moviéndose: movimiento sostenido en los 3 frames previos al cierre
    pre = np.minimum.reduce([shift(-1), shift(-2)]) * 0.5 + shift(-1) * 0.5
    # 2) En el frame de cierre hay cambio fuerte
    now = M
    # 3) Después del cierre la zona queda quieta varios frames (la claqueta se sostiene)
    after = np.maximum.reduce([shift(1), shift(2), shift(3)])
    S = np.sqrt(np.maximum(now, 0) * np.maximum(pre, 0)) / base
    S *= np.exp(-after / (0.15 * np.maximum(now, 1e-3) + 0.5))
    # 5) El golpe es breve (3-8 frames de movimiento en la misma zona, antes estaba quieta).
    #    Una claqueta que entra o sale, o un actor, mueve esa zona durante muchos frames.
    fps_est = 1.0 / np.median(np.diff(times)) if len(times) > 2 else 25.0
    win = max(8, int(round(0.5 * fps_est)))
    thr = 0.3 * np.maximum(now, 1.0)
    busy = np.zeros_like(M)
    for k in range(1, win + 1):
        busy += shift(-k) > thr
    snap = max(4, int(round(0.25 * fps_est)))       # duración máxima típica del golpe
    S *= np.exp(-np.maximum(0.0, busy - snap) / 2.0)
    # 6) Movimiento pegado al borde del cuadro = algo que entra o sale, no la barra cerrándose
    edge = np.zeros((gy, gx), dtype=bool)
    edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = True
    edge = edge.reshape(-1)
    S[:, edge] *= 0.25
    # Puntaje por frame: suma de los 3 bloques más fuertes (la barra ocupa varios bloques)
    top = np.sort(S, axis=1)[:, -3:]
    frame_score = top.sum(axis=1)
    # 4) La barra es una zona acotada: si se mueve media imagen (entra/sale la claqueta,
    #    paneo, alguien cruza) se penaliza
    moving = (M > np.maximum(3.0, 0.3 * M.max(axis=1, keepdims=True))).sum(axis=1)
    frame_score /= 1.0 + np.maximum(0, moving - 6) / 6.0
    frame_score[:3] = 0
    fps_guess = fps_est
    sep = max(3, int(0.5 * fps_guess))

    def pick(scores: np.ndarray, n: int) -> list[int]:
        out: list[int] = []
        for k in np.argsort(scores)[::-1]:
            if scores[k] <= 0:
                break
            if all(abs(int(k) - c) > sep for c in out):
                out.append(int(k))
                if len(out) >= n:
                    break
        return out

    # 7) Traslación vs. rotación: cuando la claqueta entra o sale, toda la zona en movimiento
    #    se desplaza en bloque (la correlación de fase encuentra un corrimiento claro). En el
    #    golpe, la barra gira sobre una claqueta quieta y no hay un corrimiento dominante.
    H, W = frames[0].shape
    bh, bw = H // gy, W // gx
    relevant = np.where(frame_score > 0.05 * frame_score.max())[0] if frame_score.max() > 0 else []
    for k in relevant[:200]:
        k = int(k)
        blk = M[k].reshape(gy, gx)
        ys, xs = np.where(blk >= max(3.0, 0.3 * blk.max()))
        if ys.size == 0 or k == 0:
            continue
        y0, y1 = max(0, (ys.min() - 1) * bh), min(H, (ys.max() + 2) * bh)
        x0, x1 = max(0, (xs.min() - 1) * bw), min(W, (xs.max() + 2) * bw)
        a = frames[k - 1][y0:y1, x0:x1].astype(np.float32)
        b = frames[k][y0:y1, x0:x1].astype(np.float32)
        if a.shape[0] < 8 or a.shape[1] < 8:
            continue
        (dx, dy), resp = _phase_correlate(a, b)
        if np.hypot(dx, dy) > 3.0 and resp > 0.15:
            frame_score[k] *= 0.3

    cands = pick(frame_score, 5)
    if not cands:
        return None
    best = cands[0]
    second = float(frame_score[cands[1]]) if len(cands) > 1 else 0.0
    ratio = float(frame_score[best] / second) if second > 0 else 5.0
    # Fuerza absoluta: sin claqueta, el mejor "candidato" es ruido o movimiento del actor
    strength = float(np.clip((frame_score[best] - 8.0) / 25.0, 0, 1))
    conf = float(np.clip((ratio - 1.0) / 1.5, 0, 1)) * strength ** 0.5

    # Caja de la zona donde ocurrió el cierre (para el informe)
    blk = S[best].reshape(gy, gx)
    ys, xs = np.where(blk >= blk.max() * 0.4)
    box = (xs.min() / gx, ys.min() / gy, (xs.max() - xs.min() + 1) / gx, (ys.max() - ys.min() + 1) / gy)
    return ClapVideo(time=times[best], frame_index=best, confidence=conf, box=box,
                     candidates=[times[c] for c in cands[1:]],
                     scored=[(times[c], float(frame_score[c])) for c in cands])
