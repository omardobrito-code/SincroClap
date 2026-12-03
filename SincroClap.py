"""Lanzador de la app (también es el punto de entrada para empaquetar con PyInstaller)."""

import multiprocessing
import sys


def self_test() -> int:
    """Chequeo rápido usado al compilar: verifica que FFmpeg y Qt estén empaquetados."""
    import tempfile
    from pathlib import Path

    import av
    import numpy as np
    from PySide6 import QtWidgets  # noqa: F401

    from sincroclap.media import load_audio, probe
    # Carga todos los módulos de la app (interfaz incluida) para detectar errores de empaquetado
    from sincroclap import gui, pipeline, xmeml, fcpxml, resolve_script, groups  # noqa: F401
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    w = gui.MainWindow()
    w.close()

    # Lectura de claqueta (OCR) y voz: en el ejecutable tienen que venir empaquetados
    if getattr(sys, "frozen", False):
        import cv2
        from sincroclap.slate import SlateASR, SlateOCR
        img = np.full((360, 640, 3), 30, np.uint8)
        cv2.putText(img, "TOMA 3", (60, 200), cv2.FONT_HERSHEY_SIMPLEX, 2.5, (235, 235, 235), 6)
        got = SlateOCR().read([img])
        assert got is not None and got.take == "3", f"OCR: {got}"
        asr = SlateASR()
        asr.transcribe(np.zeros(16000, dtype=np.float32))

    # Previsualización: el reproductor de Qt tiene que poder abrir un video (convive con PyAV)
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtMultimedia import QMediaPlayer
    with tempfile.TemporaryDirectory() as d:
        mov = Path(d) / "prueba.mp4"
        with av.open(str(mov), "w") as c:
            vs = c.add_stream("mpeg4", rate=25)
            vs.width, vs.height, vs.pix_fmt = 160, 96, "yuv420p"
            for i in range(25):
                fr = av.VideoFrame.from_ndarray(np.full((96, 160, 3), i * 8, np.uint8), format="rgb24")
                for p in vs.encode(fr):
                    c.mux(p)
            for p in vs.encode(None):
                c.mux(p)
        player = QMediaPlayer()
        player.setSource(QUrl.fromLocalFile(str(mov)))
        loop = QEventLoop()
        player.mediaStatusChanged.connect(lambda st: loop.quit() if st in (
            QMediaPlayer.LoadedMedia, QMediaPlayer.InvalidMedia) else None)
        QTimer.singleShot(10000, loop.quit)
        loop.exec()
        assert player.mediaStatus() == QMediaPlayer.LoadedMedia, f"reproductor: {player.mediaStatus()}"
        player.setSource(QUrl())

    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "test.wav"
        sr = 48000
        x = (0.3 * np.sin(2 * np.pi * 440 * np.arange(sr) / sr)).astype(np.float32)[None, :]
        with av.open(str(wav), "w") as c:
            s = c.add_stream("pcm_s16le", rate=sr, layout="mono")
            fr = av.AudioFrame.from_ndarray(x, format="fltp", layout="mono")
            fr.sample_rate = sr
            for p in s.encode(fr):
                c.mux(p)
            for p in s.encode(None):
                c.mux(p)
        info = probe(wav)
        a = load_audio(wav, 8000)
        assert info.has_audio and abs(float(info.duration) - 1.0) < 0.05 and a.size > 7000
        # Procesos auxiliares de la vista previa (claqueta y forma de onda) en el ejecutable
        from sincroclap import background
        fut = background.submit(background.peaks, str(wav))
        assert fut is not None, "no arrancan los procesos auxiliares"
        env = fut.result(timeout=180)
        assert env.shape[0] == 2 and env.shape[1] > 1
        background.shutdown()
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    from sincroclap.gui import main

    raise SystemExit(main())
