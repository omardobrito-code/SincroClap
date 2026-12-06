"""Monitor de video con LUT y vista de forma de onda con cursor, para el panel de previsualización."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtWidgets import QComboBox, QFileDialog, QMessageBox, QSizePolicy, QWidget

from . import lut as lutmod
from .media import load_audio


# ----------------------------------------------------------------------------- monitor
class VideoView(QWidget):
    """Dibuja los cuadros del reproductor aplicando el LUT elegido."""
    aspect_changed = Signal(float)
    double_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._src: Optional[QImage] = None       # último cuadro sin LUT (para re-aplicar en pausa)
        self._shown: Optional[QImage] = None
        self._frame: Optional[QVideoFrame] = None
        self._scheduled = False
        self._aspect: Optional[float] = None
        self.playing = False
        self.applier = lutmod.LutApplier()

    def set_lut(self, table: Optional[np.ndarray]):
        self.applier = lutmod.LutApplier(table)
        self._render()

    def shown_width(self) -> int:
        """Ancho que ocupa la imagen dentro del monitor (0 si no hay imagen)."""
        if self._src is None:
            return 0
        a = self._src.width() / max(1, self._src.height())
        return int(min(self.width(), self.height() * a))

    def set_aspect(self, a: float):
        """Proporción del clip según sus metadatos (no la de cada cuadro: algunos decodificadores entregan
        cuadros con relleno, 3840×2176 en vez de 3840×2160, y eso hacía saltar el ancho del monitor)."""
        if not a or a <= 0:
            return
        if self._aspect is None or abs(a - self._aspect) / self._aspect > 0.005:
            self._aspect = a
            self.aspect_changed.emit(a)

    def ideal_width(self) -> int:
        """Ancho que necesita el monitor para mostrar la imagen a su alto actual."""
        a = self._aspect or (self._src.width() / max(1, self._src.height()) if self._src is not None else None)
        if not a:
            return 0
        return int(self.height() * a)

    def set_playing(self, on: bool):
        self.playing = on
        if not on:                                # en pausa: el cuadro quieto a calidad completa
            self._render()

    def clear(self):
        self._src = self._shown = self._frame = None
        self.update()

    def on_frame(self, frame: QVideoFrame):
        # Solo se guarda el cuadro: si la interfaz viene atrasada, los cuadros intermedios se descartan
        # en lugar de acumularse (antes se encolaban todos y la app se congelaba)
        self._frame = frame
        if not self._scheduled:
            self._scheduled = True
            QTimer.singleShot(0, self._consume)

    def _consume(self):
        self._scheduled = False
        frame, self._frame = self._frame, None
        if frame is None or not frame.isValid():
            return
        img = frame.toImage()
        if img.isNull():
            return
        self._src = img
        self._render()

    def _render(self):
        if self._src is None:
            self.update()
            return
        w, h = max(1, self.width()), max(1, self.height())
        if self.playing:
            # Reproduciendo: se procesa a un tamaño acotado y se agranda al dibujar
            cap = 1280 if self.applier.table is not None else 1920
            if w > cap:
                h, w = max(1, h * cap // w), cap
            img = self._src.scaled(w, h, Qt.KeepAspectRatio, Qt.FastTransformation)
        else:
            img = self._src.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if self.applier.table is not None:
            img = img.convertToFormat(QImage.Format_RGB888)
            bw, bh, bpl = img.width(), img.height(), img.bytesPerLine()
            arr = np.frombuffer(img.constBits(), np.uint8, count=bpl * bh).reshape(bh, bpl)[:, : bw * 3]
            out = np.ascontiguousarray(self.applier.apply(arr.reshape(bh, bw, 3)))
            img = QImage(out.data, bw, bh, bw * 3, QImage.Format_RGB888).copy()
        self._shown = img
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._render()

    def mouseDoubleClickEvent(self, _e):
        self.double_clicked.emit()

    def copy_from(self, other: "VideoView"):
        self.applier = other.applier
        self.playing = other.playing
        self._src = other._src
        self._render()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#000000"))
        if self._shown is not None:
            sw, sh = self._shown.width(), self._shown.height()
            k = min(self.width() / sw, self.height() / sh)
            if k > 1.001 and sw < self.width() - 1 and sh < self.height() - 1:   # imagen reducida: agrandar
                tw, th = sw * k, sh * k
                p.drawImage(QRectF((self.width() - tw) / 2, (self.height() - th) / 2, tw, th), self._shown)
            else:
                p.drawImage((self.width() - sw) // 2, (self.height() - sh) // 2, self._shown)
        p.end()


class FullscreenMonitor(QWidget):
    """Monitor a pantalla completa. Esc, F o doble clic para salir; espacio y flechas para reproducir."""
    closed = Signal()

    def __init__(self, preview):
        super().__init__(None, Qt.Window)
        self.preview = preview
        self.setWindowTitle("SincroClap · Monitor")
        self.setStyleSheet("background: #000;")
        from PySide6.QtWidgets import QLabel, QVBoxLayout
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.video = VideoView(self)
        self.video.double_clicked.connect(self.close)
        lay.addWidget(self.video, 1)
        self.bar = QLabel(self)
        self.bar.setStyleSheet("background: #000; color: #9c9a94; padding: 6px 14px; font-size: 13px;")
        lay.addWidget(self.bar)
        self.setCursor(Qt.ArrowCursor)

    def update_bar(self, timecode: str, name: str, lut: str, playing: bool, volume: str = ""):
        state = "⏸" if playing else "▶"
        self.bar.setText(f"{state}  {timecode}   ·   {name}   ·   LUT: {lut}   ·   Vol: {volume}      "
                         "Espacio ▶/⏸  ·  J K L  ·  ← → cuadro  ·  Inicio/Fin del clip  ·  RePág/AvPág clip anterior/siguiente  ·  + − volumen  ·  M silencio  ·  "
                         "C ir a claqueta  ·  X marcar claqueta  ·  Esc salir")

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Escape, Qt.Key_F):
            self.close()
        elif k == Qt.Key_Space:
            self.preview.toggle()
        elif k == Qt.Key_Left:
            self.preview.step(-1)
        elif k == Qt.Key_Right:
            self.preview.step(1)
        elif k == Qt.Key_C:
            self.preview.go_clap()
        elif k == Qt.Key_X:
            self.preview.mark_clap()
        elif k == Qt.Key_J:
            self.preview.shuttle(-1)
        elif k == Qt.Key_K:
            self.preview.shuttle(0)
        elif k == Qt.Key_L:
            self.preview.shuttle(1)
        elif k == Qt.Key_PageUp:
            self.preview.navigate.emit(-1)
        elif k == Qt.Key_PageDown:
            self.preview.navigate.emit(1)
        elif k in (Qt.Key_Up, Qt.Key_Home):
            self.preview.go_start()
        elif k in (Qt.Key_Down, Qt.Key_End):
            self.preview.go_end()
        elif k in (Qt.Key_Plus, Qt.Key_Equal):
            self.preview.change_volume(10)
        elif k in (Qt.Key_Minus, Qt.Key_Underscore):
            self.preview.change_volume(-10)
        elif k == Qt.Key_M:
            self.preview.toggle_mute()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)


class LutSelector(QComboBox):
    """Desplegable de LUTs: Ninguno, técnicos generados, los cargados por el usuario y «Examinar…».
    Los cargados quedan en la lista entre sesiones."""
    lut_changed = Signal(object, str)          # tabla (o None), nombre

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = QSettings("SincroClap", "SincroClap")
        self._cache: dict[str, np.ndarray] = {}
        self.setToolTip("LUT del monitor: se aplica a cualquier video que se previsualice.\n"
                        "Las conversiones técnicas se generan con las curvas publicadas por cada fabricante;\n"
                        "para el LUT oficial exacto o un LUT creativo, usá «Examinar…» y cargá el .cube.")
        self._rebuild()
        last = self.settings.value("lut_actual", "none", str)
        idx = self.findData(last)
        self.setCurrentIndex(idx if idx >= 0 else 0)
        self.currentIndexChanged.connect(self._changed)

    def _user_luts(self) -> list[str]:
        v = self.settings.value("luts_usuario", [], list) or []
        return [p for p in v if Path(p).exists()]

    def _rebuild(self):
        self.blockSignals(True)
        self.clear()
        self.addItem("Ninguno", "none")
        self.insertSeparator(self.count())
        for i, (name, _c, _g) in enumerate(lutmod.TECHNICAL):
            self.addItem(name, f"tech:{i}")
        users = self._user_luts()
        if users:
            self.insertSeparator(self.count())
            for p in users:
                self.addItem(Path(p).stem, f"file:{p}")
                self.setItemData(self.count() - 1, p, Qt.ToolTipRole)
        self.insertSeparator(self.count())
        self.addItem("Examinar…", "browse")
        self.blockSignals(False)

    def current_table(self) -> Optional[np.ndarray]:
        return self._table(self.currentData())

    def _table(self, key: str) -> Optional[np.ndarray]:
        if not key or key in ("none", "browse"):
            return None
        if key not in self._cache:
            if key.startswith("tech:"):
                self._cache[key] = lutmod.technical_table(int(key[5:]))
            elif key.startswith("file:"):
                self._cache[key] = lutmod.read_cube(Path(key[5:]))
        return self._cache[key]

    def _changed(self, _i):
        key = self.currentData()
        if key == "browse":
            prev = self.settings.value("lut_actual", "none", str)
            path, _ = QFileDialog.getOpenFileName(self, "Cargar LUT", self.settings.value("lut_dir", "", str),
                                                  "LUT (*.cube *.CUBE)")
            if not path:
                self.blockSignals(True)
                idx = self.findData(prev)
                self.setCurrentIndex(idx if idx >= 0 else 0)
                self.blockSignals(False)
                return
            self.settings.setValue("lut_dir", str(Path(path).parent))
            users = [p for p in self._user_luts() if p != path] + [path]
            self.settings.setValue("luts_usuario", users)
            self._rebuild()
            key = f"file:{path}"
            self.blockSignals(True)
            self.setCurrentIndex(self.findData(key))
            self.blockSignals(False)
        try:
            table = self._table(key)
        except Exception as e:
            QMessageBox.warning(self, "LUT", f"No se pudo leer el LUT:\n{e}")
            self.blockSignals(True); self.setCurrentIndex(0); self.blockSignals(False)
            key, table = "none", None
        self.settings.setValue("lut_actual", key)
        self.lut_changed.emit(table, self.currentText())


# ----------------------------------------------------------------------------- forma de onda
class _PeaksWorker(QThread):
    done = Signal(object, object)               # ruta, envolvente (2, n)

    def __init__(self, path: Path):
        super().__init__()
        self.path = path

    def run(self):
        from . import background
        try:
            env = background.run(background.peaks, str(self.path))
        except Exception:
            env = np.zeros((2, 1), dtype=np.float32)
        self.done.emit(self.path, env)


class WaveformView(QWidget):
    """Forma de onda del archivo con el cursor de reproducción. Clic o arrastre para ir a ese punto."""
    seek = Signal(int)                         # milisegundos

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)
        self.env: Optional[np.ndarray] = None
        self.duration_ms = 0
        self.pos_ms = 0
        self.title = ""
        self._path: Optional[Path] = None
        self._worker: Optional[_PeaksWorker] = None
        self.markers: list[tuple[int, str]] = []   # (ms, texto), por ejemplo la claqueta
        self.show_title = True

    def set_file(self, path: Path, title: str):
        self.title = title
        if self._path == path and self.env is not None:
            self.update()
            return
        self._path, self.env = path, None
        # los cálculos anteriores siguen hasta terminar: destruir un hilo en marcha cierra la app
        self._workers = [w for w in getattr(self, "_workers", []) if w.isRunning()]
        worker = _PeaksWorker(path)
        worker.done.connect(self._loaded)
        worker.finished.connect(lambda w=worker: self._workers.remove(w) if w in self._workers else None)
        self._workers.append(worker)
        worker.start()
        self.update()

    def _loaded(self, path, env):
        if path == self._path:
            self.env = env
            self.update()

    def set_markers(self, markers: list[tuple[int, str]]):
        self.markers = markers
        self.update()

    def set_duration(self, ms: int):
        self.duration_ms = max(0, ms)
        self.update()

    def set_position(self, ms: int):
        self.pos_ms = ms
        self.update()

    def _ms_at(self, x: float) -> int:
        return int(max(0.0, min(1.0, x / max(1, self.width()))) * self.duration_ms)

    def mousePressEvent(self, e):
        if self.duration_ms:
            self.seek.emit(self._ms_at(e.position().x()))

    def mouseMoveEvent(self, e):
        if self.duration_ms and e.buttons() & Qt.LeftButton:
            self.seek.emit(self._ms_at(e.position().x()))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        r = self.rect()
        p.fillRect(r, QColor("#111214"))
        w, h = r.width(), r.height()
        mid = h / 2
        p.setPen(QPen(QColor("#2c2d31"), 1))
        p.drawLine(0, int(mid), w, int(mid))
        if self.env is None:
            p.setPen(QColor("#9c9a94"))
            p.drawText(r, Qt.AlignCenter, "Calculando forma de onda…")
        else:
            n = self.env.shape[1]
            cols = np.linspace(0, n, w + 1).astype(int)
            p.setPen(QPen(QColor("#c9952f"), 1))
            amp = (h / 2) * 0.92
            for x in range(w):
                a, b = cols[x], max(cols[x] + 1, cols[x + 1])
                lo = float(self.env[0, a:b].min()) if b <= n else 0.0
                hi = float(self.env[1, a:b].max()) if b <= n else 0.0
                p.drawLine(x, int(mid - hi * amp), x, int(mid - lo * amp))
            if self.duration_ms:
                done = int(w * self.pos_ms / self.duration_ms)
                p.fillRect(QRectF(0, 0, done, h), QColor(242, 181, 68, 28))
        if self.duration_ms:
            for ms, text in self.markers:
                mx = w * ms / self.duration_ms
                p.setPen(QPen(QColor("#6cb5ee"), 1, Qt.DashLine))
                p.drawLine(QPointF(mx, 0), QPointF(mx, h))
                p.setPen(QColor("#6cb5ee"))
                p.drawText(QRectF(mx + 3, h - 16, 90, 14), Qt.AlignLeft | Qt.AlignVCenter, text)
            x = w * self.pos_ms / self.duration_ms
            p.setPen(QPen(QColor("#f2b544"), 2))
            p.drawLine(QPointF(x, 0), QPointF(x, h))
        if self.title and self.show_title:
            p.setPen(QColor("#9c9a94"))
            p.drawText(QRectF(8, 4, w - 16, 18), Qt.AlignLeft | Qt.AlignVCenter, "🎙  " + self.title)
        p.end()
