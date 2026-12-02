"""Genera un rodaje sintético con desfases conocidos para probar SincroClap."""
import json, os, sys
from fractions import Fraction
from pathlib import Path

import av
import cv2
import numpy as np

OUT = Path(sys.argv[1])
(OUT / "video").mkdir(parents=True, exist_ok=True)
(OUT / "audio").mkdir(parents=True, exist_ok=True)
SR = 48000
rng = np.random.default_rng(42)
T0 = 1764680000.0           # reloj del grabador
CAM_CLOCK = 37.0            # la cámara adelanta 37 s


def speechlike(dur):
    n = int(dur * SR)
    x = np.zeros(n)
    t = 0.2
    while t < dur - 0.3:
        L = rng.uniform(0.08, 0.35)
        a, b = int(t * SR), min(n, int((t + L) * SR))
        env = np.sin(np.linspace(0, np.pi, b - a)) ** 2
        f0 = rng.uniform(110, 220)
        tt = np.arange(b - a) / SR
        voiced = sum(np.sin(2 * np.pi * f0 * k * tt) / k for k in range(1, 12))
        x[a:b] += env * (0.6 * voiced + 0.4 * rng.standard_normal(b - a)) * rng.uniform(0.2, 0.5)
        t += L + rng.uniform(0.05, 0.4)
    x += 0.01 * rng.standard_normal(n)
    return x


def add_clap(x, t):
    a = int(t * SR)
    L = int(0.08 * SR)
    burst = rng.standard_normal(L) * np.exp(-np.arange(L) / (0.012 * SR))
    x[a:a + L] += 1.8 * burst
    return x


def write_wav(path, x, start_epoch):
    x = np.clip(x / max(1.0, np.abs(x).max() / 0.9), -1, 1)
    st = np.stack([x, x * 0.9]).astype(np.float32)
    with av.open(str(path), "w") as c:
        s = c.add_stream("pcm_s24le", rate=SR, layout="stereo")
        for i in range(0, st.shape[1], 4800):
            fr = av.AudioFrame.from_ndarray(np.ascontiguousarray(st[:, i:i + 4800]), format="fltp", layout="stereo")
            fr.sample_rate = SR
            for p in s.encode(fr):
                c.mux(p)
        for p in s.encode(None):
            c.mux(p)
    os.utime(path, (start_epoch + len(x) / SR, start_epoch + len(x) / SR))


def draw_frame(i, fps, W, H, clap_frame):
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (60 + (np.arange(W) * 60 // W))[None, :, None]
    t = i / fps
    cx = int(W / 2 + W / 4 * np.sin(t * 0.8))
    cv2.circle(img, (cx, int(H * 0.55)), 40, (90, 140, 200), -1)          # "actor"
    if clap_frame is not None:
        rel = i - clap_frame
        if -40 <= rel <= 22:
            ox = int((-30 - rel) * W / 14) if rel < -30 else (0 if rel <= 8 else int((rel - 8) * W / 12))  # entra y sale deslizando
            x0, y0, w, h = int(W * 0.3) + ox, int(H * 0.35), int(W * 0.35), int(H * 0.4)
            cv2.rectangle(img, (x0, y0), (x0 + w, y0 + h), (20, 20, 20), -1)
            cv2.rectangle(img, (x0 + 6, y0 + 6), (x0 + w - 6, y0 + h - 6), (230, 230, 230), 2)
            cv2.putText(img, "SC 3 TK 2", (x0 + 15, y0 + h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (230, 230, 230), 2)
            if rel < -6:
                ang = 28
            elif rel < 0:
                ang = 28 * (-rel) / 6
            else:
                ang = 0
            L = w
            hx, hy = x0, y0 - 4
            ex = int(hx + L * np.cos(np.radians(ang)))
            ey = int(hy - L * np.sin(np.radians(ang)))
            pts = np.array([[hx, hy], [ex, ey], [ex + int(10 * np.sin(np.radians(ang))), ey - 0 + 16], [hx, hy + 16]])
            # barra a franjas
            cv2.line(img, (hx, hy + 8), (ex, ey + 8), (240, 240, 240), 16)
            for k in range(1, 6):
                px = int(hx + L * k / 6 * np.cos(np.radians(ang)))
                py = int(hy + 8 - L * k / 6 * np.sin(np.radians(ang)))
                cv2.circle(img, (px, py), 7, (10, 10, 10), -1)
            cv2.line(img, (x0, y0 + 14), (x0 + w, y0 + 14), (240, 240, 240), 12)  # barra fija
    noise = rng.integers(0, 6, img.shape, dtype=np.uint8)
    return cv2.add(img, noise)


def write_video(path, fps, dur, clap_time=None, audio=None, start_epoch=0.0, tc=None):
    W, H = 640, 360
    nframes = int(round(dur * float(fps)))
    clap_frame = int(round(clap_time * float(fps))) if clap_time is not None else None
    with av.open(str(path), "w") as c:
        vs = c.add_stream("libx264", rate=fps)
        vs.width, vs.height, vs.pix_fmt = W, H, "yuv420p"
        vs.options = {"preset": "ultrafast", "crf": "23"}
        if tc:
            c.metadata["timecode"] = tc
            vs.metadata["timecode"] = tc
        c.metadata["creation_time"] = __import__("datetime").datetime.utcfromtimestamp(start_epoch).strftime("%Y-%m-%dT%H:%M:%S.000000Z")
        aus = None
        if audio is not None:
            aus = c.add_stream("aac", rate=SR, layout="mono")
        for i in range(nframes):
            fr = av.VideoFrame.from_ndarray(draw_frame(i, float(fps), W, H, clap_frame), format="bgr24")
            for p in vs.encode(fr):
                c.mux(p)
        for p in vs.encode(None):
            c.mux(p)
        if aus is not None:
            a = np.clip(audio, -1, 1).astype(np.float32)[None, :]
            for i in range(0, a.shape[1], 1024):
                chunk = np.ascontiguousarray(a[:, i:i + 1024])
                fr = av.AudioFrame.from_ndarray(chunk, format="fltp", layout="mono")
                fr.sample_rate = SR
                fr.pts = i
                for p in aus.encode(fr):
                    c.mux(p)
            for p in aus.encode(None):
                c.mux(p)
    os.utime(path, (start_epoch + dur, start_epoch + dur))


def camera_mic(x):
    # mic de cámara: más ruido, eco y filtrado
    y = np.convolve(x, np.ones(6) / 6, mode="same") * 0.5
    y[int(0.03 * SR):] += 0.3 * y[: -int(0.03 * SR)]
    return y + 0.05 * rng.standard_normal(y.size)


truth = {}
clock = T0

# 1) A001: video con audio, el grabador arrancó antes (d = +3.2 s)
rec = speechlike(30); write_wav(OUT / "audio" / "ZOOM0001.WAV", rec, clock)
d = 3.2; vdur = 20
cam = camera_mic(rec[int(d * SR): int((d + vdur) * SR)])
write_video(OUT / "video" / "A001.mov", Fraction(25), vdur, audio=cam, start_epoch=clock + d + CAM_CLOCK, tc="10:00:00:00")
truth["A001.mov"] = ("ZOOM0001.WAV", d, "waveform")
clock += 120

# 2) A002: video 23.976 con audio, el video arrancó 1.5 s antes que el grabador (d = -1.5)
rec = speechlike(25); write_wav(OUT / "audio" / "ZOOM0002.WAV", rec, clock)
d = -1.5; vdur = 18
cam = np.concatenate([0.05 * rng.standard_normal(int(1.5 * SR)), camera_mic(rec[: int((vdur - 1.5) * SR)])])
write_video(OUT / "video" / "A002.mp4", Fraction(24000, 1001), vdur, audio=cam, start_epoch=clock + d + CAM_CLOCK)
truth["A002.mp4"] = ("ZOOM0002.WAV", d, "waveform")
clock += 120

# 3) B001: video mudo con claqueta (cierre en 2.0 s), golpe en el audio a 5.36 s -> d = 3.36
rec = speechlike(20); rec = add_clap(rec, 5.36); write_wav(OUT / "audio" / "ZOOM0003.WAV", rec, clock)
write_video(OUT / "video" / "B001.mov", Fraction(25), 14, clap_time=2.0, start_epoch=clock + 3.36 + CAM_CLOCK)
truth["B001.mov"] = ("ZOOM0003.WAV", 5.36 - 2.0, "clap")
clock += 120

# 4) B002: video mudo 24 fps, cierre en 3.5 s, golpe en el audio a 1.2 s -> d = -2.3
rec = speechlike(16); rec = add_clap(rec, 1.2); write_wav(OUT / "audio" / "ZOOM0004.WAV", rec, clock)
write_video(OUT / "video" / "B002.mov", Fraction(24), 15, clap_time=3.5, start_epoch=clock - 2.3 + CAM_CLOCK)
truth["B002.mov"] = ("ZOOM0004.WAV", 1.2 - 3.5, "clap")
clock += 120

# 5) C001: video con audio inservible (solo ruido) + claqueta -> debe caer a claqueta
rec = speechlike(22); rec = add_clap(rec, 4.0); write_wav(OUT / "audio" / "ZOOM0005.WAV", rec, clock)
write_video(OUT / "video" / "C001.mov", Fraction(25), 15, clap_time=1.6, audio=0.2 * rng.standard_normal(15 * SR),
            start_epoch=clock + 2.4 + CAM_CLOCK)
truth["C001.mov"] = ("ZOOM0005.WAV", 4.0 - 1.6, "clap")
clock += 120

# 6) D001: video mudo sin claqueta ni audio que le corresponda -> debe quedar "sin sincronizar"
write_video(OUT / "video" / "D001.mov", Fraction(25), 8, start_epoch=clock + CAM_CLOCK + 5000)
truth["D001.mov"] = (None, None, "none")

(OUT / "truth.json").write_text(json.dumps(truth, indent=1))
print("ok", OUT)
