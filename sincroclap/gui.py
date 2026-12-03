"""Interfaz de escritorio de SincroClap (PySide6, Windows y macOS)."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import __version__
from .engine import Settings
from .pipeline import JobOutput, default_out_dir, run_job
from .report import METHOD_LABEL, STATUS_LABEL

MODES = [("auto", "Automático: forma de onda y, si falla, claqueta"),
         ("waveform", "Solo forma de onda (videos con audio)"),
         ("clap", "Solo claqueta")]

STYLE = """
QMainWindow, QWidget#root { background: #17181a; }
QLabel { color: #e9e7e2; font-size: 13px; }
QLabel#title { font-size: 22px; font-weight: 700; }
QLabel#subtitle { color: #9c9a94; }
QLabel#hint { color: #9c9a94; font-size: 12px; }
QFrame#drop { background: #222326; border: 2px dashed #3a3b3f; border-radius: 12px; }
QFrame#drop[hover="true"] { border-color: #f2b544; background: #2a2a24; }
QFrame#drop[filled="true"] { border-style: solid; border-color: #3e6f52; }
QLabel#dropTitle { font-size: 15px; font-weight: 600; }
QLabel#dropPath { color: #b9b6ae; font-family: Menlo, Consolas, monospace; font-size: 12px; }
QPushButton { background: #2c2d31; color: #e9e7e2; border: 1px solid #3a3b3f; border-radius: 7px; padding: 6px 14px; font-size: 13px; }
QPushButton:hover { background: #35363b; }
QPushButton:disabled { color: #6b6a66; }
QPushButton#primary { background: #f2b544; color: #17181a; border: none; font-size: 15px; font-weight: 700; padding: 10px 28px; }
QPushButton#primary:hover { background: #f6c566; }
QPushButton#primary[running="true"] { background: #b3261e; color: white; }
QComboBox, QLineEdit, QDoubleSpinBox { background: #222326; color: #e9e7e2; border: 1px solid #3a3b3f; border-radius: 6px; padding: 5px 8px; font-size: 13px; }
QComboBox QAbstractItemView { background: #222326; color: #e9e7e2; selection-background-color: #3a3b3f; }
QCheckBox { color: #e9e7e2; font-size: 13px; }
QProgressBar { background: #222326; border: 1px solid #3a3b3f; border-radius: 6px; height: 10px; text-align: center; color: transparent; }
QProgressBar::chunk { background: #f2b544; border-radius: 5px; }
QTableWidget { background: #1d1e21; color: #e9e7e2; gridline-color: #2c2d31; border: 1px solid #2c2d31; border-radius: 8px; font-size: 12px; }
QHeaderView::section { background: #222326; color: #9c9a94; border: none; border-bottom: 1px solid #2c2d31; padding: 6px; font-size: 11px; font-weight: 600; }
QTableWidget::item:selected { background: #2f3035; }
"""

STATUS_COLOR = {"ok": "#6fd39f", "revisar": "#f0c065", "fallo": "#f2a49d"}


class DropZone(QFrame):
    changed = Signal(str)

    def __init__(self, title: str, hint: str, parent=None):
        super().__init__(parent)
        self.setObjectName("drop")
        self.setAcceptDrops(True)
        self.setMinimumHeight(120)
        self.path: str = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        self.t = QLabel(title); self.t.setObjectName("dropTitle")
        self.p = QLabel(hint); self.p.setObjectName("hint"); self.p.setWordWrap(True)
        btn = QPushButton("Elegir carpeta…")
        btn.clicked.connect(self.choose)
        row = QHBoxLayout(); row.addStretch(1); row.addWidget(btn)
        lay.addWidget(self.t); lay.addWidget(self.p, 1); lay.addLayout(row)

    def set_path(self, path: str):
        self.path = path
        self.p.setText(path or "")
        self.p.setObjectName("dropPath" if path else "hint")
        self.setProperty("filled", bool(path))
        for w in (self, self.p):
            w.style().unpolish(w); w.style().polish(w)
        self.changed.emit(path)

    def choose(self):
        d = QFileDialog.getExistingDirectory(self, self.t.text(), self.path or str(Path.home()))
        if d:
            self.set_path(d)

    def _hover(self, on: bool):
        self.setProperty("hover", on)
        self.style().unpolish(self); self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction(); self._hover(True)

    def dragLeaveEvent(self, e):
        self._hover(False)

    def dropEvent(self, e):
        self._hover(False)
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if not urls:
            return
        p = Path(urls[0])
        self.set_path(str(p if p.is_dir() else p.parent))


class Worker(QThread):
    progress = Signal(float, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, video, audio, out, settings, name, include_unsynced):
        super().__init__()
        self.args = (video, audio, out, settings, name, include_unsynced)
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        video, audio, out, settings, name, inc = self.args
        try:
            job = run_job(video, audio, out, settings, lambda f, m: self.progress.emit(f, m),
                          lambda: self._cancel, timeline_name=name, include_unsynced=inc)
            self.done.emit(job)
        except InterruptedError:
            self.failed.emit("Proceso cancelado.")
        except Exception as e:
            traceback.print_exc()
            self.failed.emit(str(e))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"SincroClap {__version__}")
        self.resize(1040, 760)
        self.settings = QSettings("SincroClap", "SincroClap")
        self.worker: Worker | None = None
        self.job: JobOutput | None = None

        root = QWidget(); root.setObjectName("root")
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)

        title = QLabel("SincroClap"); title.setObjectName("title")
        sub = QLabel("Sincronización masiva de audio y video para DaVinci Resolve · forma de onda y claqueta")
        sub.setObjectName("subtitle")
        head = QHBoxLayout(); head.setSpacing(14)
        logo_path = Path(__file__).with_name("logo.png")
        if logo_path.exists():
            logo = QLabel()
            logo.setPixmap(QIcon(str(logo_path)).pixmap(52, 52))
            head.addWidget(logo)
        texts = QVBoxLayout(); texts.setSpacing(2)
        texts.addWidget(title); texts.addWidget(sub)
        head.addLayout(texts, 1)
        lay.addLayout(head)

        zones = QHBoxLayout(); zones.setSpacing(14)
        self.vzone = DropZone("🎬  Carpeta de VIDEO", "Arrastrá acá la carpeta con los clips de cámara")
        self.azone = DropZone("🎙  Carpeta de AUDIO", "Arrastrá acá la carpeta con los audios del grabador")
        zones.addWidget(self.vzone); zones.addWidget(self.azone)
        lay.addLayout(zones)

        grid = QGridLayout(); grid.setHorizontalSpacing(12); grid.setVerticalSpacing(8)
        grid.addWidget(QLabel("Modo"), 0, 0)
        self.mode = QComboBox()
        for key, label in MODES:
            self.mode.addItem(label, key)
        grid.addWidget(self.mode, 0, 1, 1, 3)

        grid.addWidget(QLabel("Línea de tiempo"), 1, 0)
        self.name = QLineEdit(); self.name.setPlaceholderText("Nombre (por defecto: Sincro + carpeta de video)")
        grid.addWidget(self.name, 1, 1)
        grid.addWidget(QLabel("Buscar claqueta en"), 1, 2)
        self.secs = QDoubleSpinBox(); self.secs.setRange(5, 300); self.secs.setValue(45); self.secs.setSuffix(" s")
        self.secs.setToolTip("Segundos al inicio (y al final, para claqueta de cola) donde buscar el golpe")
        grid.addWidget(self.secs, 1, 3)

        grid.addWidget(QLabel("Guardar en"), 2, 0)
        self.out = QLineEdit(); self.out.setPlaceholderText("Por defecto: carpeta nueva junto a la de video")
        grid.addWidget(self.out, 2, 1, 1, 2)
        ob = QPushButton("Elegir…"); ob.clicked.connect(self.choose_out)
        grid.addWidget(ob, 2, 3)

        self.inc = QCheckBox("Incluir en la línea de tiempo los videos que no se pudieron sincronizar (con marcador)")
        self.inc.setChecked(True)
        grid.addWidget(self.inc, 3, 1, 1, 3)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        row = QHBoxLayout()
        self.go = QPushButton("Sincronizar"); self.go.setObjectName("primary")
        self.go.clicked.connect(self.start_or_cancel)
        self.prog = QProgressBar(); self.prog.setRange(0, 1000); self.prog.setValue(0)
        self.prog.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        row.addWidget(self.go); row.addSpacing(10); row.addWidget(self.prog, 1)
        lay.addLayout(row)
        self.status = QLabel("Elegí las dos carpetas para empezar."); self.status.setObjectName("hint")
        lay.addWidget(self.status)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Estado", "Video", "Audio", "Método", "Desfase", "Confianza"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)

        end = QHBoxLayout()
        self.summary = QLabel(""); self.summary.setObjectName("hint")
        self.open_report = QPushButton("Abrir informe"); self.open_report.setEnabled(False)
        self.open_folder = QPushButton("Abrir carpeta de salida"); self.open_folder.setEnabled(False)
        self.open_report.clicked.connect(lambda: self._open(self.job.report if self.job else None))
        self.open_folder.clicked.connect(lambda: self._open(self.job.out_dir if self.job else None))
        end.addWidget(self.summary, 1); end.addWidget(self.open_report); end.addWidget(self.open_folder)
        lay.addLayout(end)

        # Recordar la última sesión
        self.vzone.set_path(self.settings.value("video", "", str))
        self.azone.set_path(self.settings.value("audio", "", str))
        idx = self.mode.findData(self.settings.value("mode", "auto", str))
        self.mode.setCurrentIndex(max(0, idx))
        if self.vzone.path and self.azone.path:
            self.status.setText("Listo para sincronizar.")
        self.vzone.changed.connect(self._ready)
        self.azone.changed.connect(self._ready)

    def _ready(self, *_):
        if self.vzone.path and self.azone.path:
            self.status.setText("Listo para sincronizar.")

    def choose_out(self):
        d = QFileDialog.getExistingDirectory(self, "Carpeta de salida", self.out.text() or self.vzone.path or str(Path.home()))
        if d:
            self.out.setText(d)

    def _open(self, p):
        if p:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def _set_running(self, on: bool):
        self.go.setText("Cancelar" if on else "Sincronizar")
        self.go.setProperty("running", on)
        self.go.style().unpolish(self.go); self.go.style().polish(self.go)
        for w in (self.vzone, self.azone, self.mode, self.name, self.out, self.secs, self.inc):
            w.setEnabled(not on)

    def start_or_cancel(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.status.setText("Cancelando…")
            return
        v, a = self.vzone.path, self.azone.path
        if not v or not a:
            QMessageBox.information(self, "Faltan carpetas", "Elegí la carpeta de video y la de audio.")
            return
        if not Path(v).is_dir() or not Path(a).is_dir():
            QMessageBox.warning(self, "Carpeta inválida", "Alguna de las carpetas no existe.")
            return
        self.settings.setValue("video", v); self.settings.setValue("audio", a)
        self.settings.setValue("mode", self.mode.currentData())
        s = Settings(mode=self.mode.currentData(), clap_search_seconds=self.secs.value())
        out = self.out.text().strip() or str(default_out_dir(Path(v)))
        self.table.setRowCount(0)
        self.summary.setText("")
        self.open_report.setEnabled(False); self.open_folder.setEnabled(False)
        self.worker = Worker(v, a, out, s, self.name.text().strip() or None, self.inc.isChecked())
        self.worker.progress.connect(self.on_progress)
        self.worker.done.connect(self.on_done)
        self.worker.failed.connect(self.on_failed)
        self._set_running(True)
        self.worker.start()

    def on_progress(self, frac: float, msg: str):
        self.prog.setValue(int(frac * 1000))
        self.status.setText(msg)

    def on_failed(self, msg: str):
        self._set_running(False)
        self.prog.setValue(0)
        self.status.setText(msg)
        if msg != "Proceso cancelado.":
            QMessageBox.warning(self, "No se pudo completar", msg)

    def on_done(self, job: JobOutput):
        self.job = job
        self._set_running(False)
        res = job.run.results
        order = {"revisar": 0, "fallo": 1, "ok": 2}
        res_sorted = sorted(res, key=lambda r: (order[r.status], r.video.name.lower()))
        self.table.setRowCount(len(res_sorted))
        for i, r in enumerate(res_sorted):
            off = "—" if r.offset is None else f"{r.offset:+.4f} s  ({r.offset_frames:+.1f} fr)"
            vals = [STATUS_LABEL[r.status], r.video.name, r.audio.name if r.audio else "—",
                    METHOD_LABEL.get(r.method, r.method), off, f"{int(round(r.confidence * 100))} %"]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if j == 0:
                    it.setForeground(QColor(STATUS_COLOR[r.status]))
                    f = QFont(); f.setBold(True); it.setFont(f)
                if j in (1, 2):
                    it.setToolTip(" ".join(r.notes))
                self.table.setItem(i, j, it)
        n_ok = sum(r.status == "ok" for r in res)
        n_rev = sum(r.status == "revisar" for r in res)
        n_fail = sum(r.status == "fallo" for r in res)
        self.summary.setText(f"{n_ok} OK · {n_rev} para revisar · {n_fail} sin sincronizar")
        self.status.setText(f"Listo. Importá {job.fcpxml.name} en Resolve con Archivo → Importar → Línea de tiempo."
                            if job.fcpxml else "Listo, pero no hubo clips para exportar.")
        self.open_report.setEnabled(True); self.open_folder.setEnabled(True)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("SincroClap")
    icon = Path(__file__).with_name("logo.png")
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    app.setStyleSheet(STYLE)
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
