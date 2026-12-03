"""Prueba del reconocimiento de voz de claqueta con audios en tests/voz.

El nombre de cada archivo dice lo esperado: e12a_p4_t3.wav = escena 12A, plano 4, toma 3.
Uso: python tests/prueba_voz.py   (requiere el modelo en modelos/vosk-es)
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sincroclap.media import load_audio  # noqa: E402
from sincroclap.slate import SlateASR  # noqa: E402

asr = SlateASR()
ok = 0
files = sorted((Path(__file__).parent / "voz").glob("*.wav"))
for f in files:
    m = re.match(r"e(\w+?)_p(\w+?)_t(\w+)", f.stem)
    want = tuple(v.upper() for v in m.groups())
    x = load_audio(f, sr=SlateASR.SR)
    text = asr.transcribe(x / max(1e-9, abs(x).max()) * 0.8)
    info = asr.read(x)
    got = (info.scene, info.shot, info.take) if info else None
    good = got == want
    ok += good
    print(f"{'OK ' if good else 'MAL'} {f.name}: oído '{text}' -> {got} (esperado {want})")
print(f"{ok}/{len(files)} correctos")
sys.exit(0 if ok == len(files) else 1)
