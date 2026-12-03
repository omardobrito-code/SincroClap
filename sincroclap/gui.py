"""Interfaz de escritorio de SincroClap (PySide6, Windows y macOS)."""

from __future__ import annotations

import re
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QSplitter, 
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import __version__
from .engine import Settings
from . import resolve_script
from .pipeline import JobOutput, default_out_dir, export, run_job
from .slate import SlateInfo
from . import renamer
from .preview import Preview
from .report import METHOD_LABEL, STATUS_LABEL

MODES = [("auto", "Automático: forma de onda y, si falla, claqueta"),
         ("waveform", "Solo forma de onda (videos con audio)"),
         ("clap", "Solo claqueta")]

STYLE = """
QMainWindow, QWidget#root, QDialog, QMessageBox { background: #1f2023; }
QMessageBox QLabel, QDialog QLabel { color: #e9e7e2; }
QFrame#preview { background: #1d1e21; border: 1px solid #2c2d31; border-radius: 8px; }
QLabel#audioCard { background: #111214; color: #9c9a94; font-size: 15px; border-radius: 6px; }
QLabel#timecode { font-family: Menlo, Consolas, monospace; font-size: 14px; color: #f2b544; }
QSlider::groove:horizontal { height: 6px; background: #2c2d31; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #f2b544; border-radius: 3px; }
QSlider::handle:horizontal { background: #e9e7e2; width: 14px; margin: -5px 0; border-radius: 7px; }
QSplitter::handle { background: #17181a; }
QPushButton#rate_buena:checked { background: #1f4a33; color: #6fd39f; border-color: #6fd39f; }
QPushButton#rate_revisar:checked { background: #4a3a14; color: #f0c065; border-color: #f0c065; }
QPushButton#rate_no:checked { background: #4a1f1c; color: #f2a49d; border-color: #f2a49d; }
QToolTip { background: #2c2d31; color: #e9e7e2; border: 1px solid #4a4b50; padding: 4px; }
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
QPushButton#primary[running="true"], QPushButton#action[running="true"] { background: #b3261e; color: white; border: none; }
QPushButton#action { background: #2c2d31; color: #f2b544; border: 1px solid #f2b544; font-size: 15px; font-weight: 700; padding: 9px 22px; }
QPushButton#action:hover { background: #35363b; }
QPushButton#action:disabled, QPushButton#primary:disabled { background: #2a2a2c; color: #6b6a66; border: 1px solid #3a3b3f; }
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
        self.hint = hint
        self.p = QLabel(hint); self.p.setObjectName("hint"); self.p.setWordWrap(True)
        btn = QPushButton("Elegir carpeta…")
        btn.clicked.connect(self.choose)
        row = QHBoxLayout(); row.addStretch(1); row.addWidget(btn)
        lay.addWidget(self.t); lay.addWidget(self.p, 1); lay.addLayout(row)

    def set_path(self, path: str):
        self.path = path
        self.p.setText(path or self.hint)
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

    def __init__(self, video, audio, out, settings, name, include_unsynced, formats, by_scene):
        super().__init__()
        self.args = (video, audio, out, settings, name, include_unsynced, formats, by_scene)
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        video, audio, out, settings, name, inc, formats, by_scene = self.args
        try:
            job = run_job(video, audio, out, settings, lambda f, m: self.progress.emit(f, m),
                          lambda: self._cancel, timeline_name=name, include_unsynced=inc, formats=formats,
                          by_scene=by_scene)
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
        self.resize(1360, 900)
        self.settings = QSettings("SincroClap", "SincroClap")
        self.worker: Worker | None = None
        self.job: JobOutput | None = None

        root = QWidget(); root.setObjectName("root")
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)

        title = QLabel("SincroClap"); title.setObjectName("title")
        sub = QLabel("Sincronización masiva de audio y video para DaVinci Resolve, Premiere y Final Cut · forma de onda, claqueta y multitrack")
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
        grid.addWidget(QLabel("Sincronización"), 0, 0)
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

        grid.addWidget(QLabel("Exportar para"), 4, 0)
        fmt_row = QHBoxLayout(); fmt_row.setSpacing(18)
        self.f_fcp = QCheckBox("DaVinci Resolve / Final Cut (.fcpxml)")
        self.f_ppro = QCheckBox("Premiere Pro (.xml)")
        for cb in (self.f_fcp, self.f_ppro):
            cb.setChecked(True); fmt_row.addWidget(cb)
        fmt_row.addStretch(1)
        grid.addLayout(fmt_row, 4, 1, 1, 3)

        grid.addWidget(QLabel("Multitrack"), 5, 0)
        mt_row = QHBoxLayout(); mt_row.setSpacing(18)
        self.mt_group = QCheckBox("Agrupar pistas del mismo grabador")
        self.mt_group.setToolTip("Ej.: ZOOM0001_Tr1, _Tr2, _LR se sincronizan juntas y van cada una a su pista")
        self.mt_extra = QCheckBox("Buscar grabadores adicionales (corbateros, etc.)")
        self.mt_extra.setToolTip("Suma a cada toma los audios de otros grabadores que hayan registrado la misma escena")
        for cb in (self.mt_group, self.mt_extra):
            cb.setChecked(True); mt_row.addWidget(cb)
        mt_row.addStretch(1)
        grid.addLayout(mt_row, 5, 1, 1, 3)

        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        row = QHBoxLayout(); row.setSpacing(10)
        self.actions = {
            "sync": QPushButton("Sincronizar"),
            "order": QPushButton("Ordenar"),
            "both": QPushButton("Sincronizar y ordenar"),
        }
        self.actions["sync"].setToolTip("Sincroniza los audios del grabador con cada video.\n"
                                        "Línea de tiempo en el orden en que se grabó.")
        self.actions["order"].setToolTip("Ordena los videos por escena / plano / toma (claqueta, o la voz que la canta).\n"
                                         "No necesita carpeta de audio: usa el audio propio de cada video.")
        self.actions["both"].setToolTip("Sincroniza y además crea una segunda línea de tiempo\n"
                                        "ordenada por escena / plano / toma.")
        self.ACTION_LABEL = {k: b.text() for k, b in self.actions.items()}
        for key, b in self.actions.items():
            b.setObjectName("primary" if key == "both" else "action")
            b.clicked.connect(lambda _=False, k=key: self.start_or_cancel(k))
            row.addWidget(b)
        self.running_action: str | None = None
        self.prog = QProgressBar(); self.prog.setRange(0, 1000); self.prog.setValue(0)
        self.prog.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        row.addSpacing(6); row.addWidget(self.prog, 1)
        lay.addLayout(row)
        self.status = QLabel(""); self.status.setObjectName("hint")
        lay.addWidget(self.status)

        self.table = QTableWidget(0, 11)
        self.table.setHorizontalHeaderLabels(["Estado", "Video", "Audio", "Método", "Desfase", "Confianza",
                                              "Escena", "Plano", "Toma", "Fuente", "Valoración"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
                                   | QAbstractItemView.AnyKeyPressed)
        self.table.itemChanged.connect(self.on_item_changed)
        self.rows: list = []
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.moveSection(10, 2)           # la valoración, al lado del nombre del video
        self.preview = Preview()
        self.preview.slate_edited.connect(self.on_preview_slate)
        self.preview.rating_set.connect(self.set_rating)
        self.table.currentCellChanged.connect(self.on_row_selected)
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.table)
        split.addWidget(self.preview)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([760, 520])
        lay.addWidget(split, 1)

        end = QHBoxLayout()
        self.summary = QLabel(""); self.summary.setObjectName("hint")
        self.reexport = QPushButton("Exportar…"); self.reexport.setEnabled(False)
        self.reexport.setToolTip("Volver a generar las líneas de tiempo con las correcciones,\n"
                                 "filtrando por valoración (buenas, revisar, no, sin marcar)")
        self.reexport.clicked.connect(self.do_reexport)
        self.rename_btn = QPushButton("Renombrar archivos…"); self.rename_btn.setEnabled(False)
        self.rename_btn.setToolTip("Cambia el nombre de los videos (y sus audios) según escena / plano / toma.\n"
                                   "Muestra una vista previa antes y se puede deshacer.")
        self.rename_btn.clicked.connect(self.do_rename)
        self.undo_btn = QPushButton("Deshacer renombrado"); self.undo_btn.setVisible(False)
        self.undo_btn.clicked.connect(self.do_undo)
        self.last_rename_log = None
        self.last_export = None
        self.open_report = QPushButton("Abrir informe"); self.open_report.setEnabled(False)
        self.open_folder = QPushButton("Abrir carpeta de salida"); self.open_folder.setEnabled(False)
        self.resolve_btn = QPushButton("Instalar script en Resolve")
        self.resolve_btn.setToolTip("Agrega 'SincroClap - Vincular audios' en Workspace → Scripts de DaVinci Resolve,\n"
                                    "para vincular cada video con sus audios después de importar la línea de tiempo.")
        self.resolve_btn.clicked.connect(self.install_resolve_script)
        if resolve_script.is_installed():
            self.resolve_btn.setText("Script de Resolve instalado ✓")
        self.open_report.clicked.connect(lambda: self._open(self.job.report if self.job else None))
        self.open_folder.clicked.connect(lambda: self._open(self.job.out_dir if self.job else None))
        end.addWidget(self.summary, 1); end.addWidget(self.reexport); end.addWidget(self.rename_btn)
        end.addWidget(self.undo_btn); end.addWidget(self.resolve_btn)
        end.addWidget(self.open_report); end.addWidget(self.open_folder)
        lay.addLayout(end)

        # Recordar la última sesión
        self.vzone.set_path(self.settings.value("video", "", str))
        self.azone.set_path(self.settings.value("audio", "", str))
        idx = self.mode.findData(self.settings.value("mode", "auto", str))
        self.mode.setCurrentIndex(max(0, idx))
        for k, cb in self._checks():
            cb.setChecked(str(self.settings.value(k, "true")).lower() == "true")
        self.vzone.changed.connect(self._ready)
        self.azone.changed.connect(self._ready)
        self._ready()

    def _checks(self):
        return (("f_fcp", self.f_fcp), ("f_ppro", self.f_ppro), ("mt_group", self.mt_group),
                ("mt_extra", self.mt_extra))

    def _ready(self, *_):
        if not self.vzone.path:
            self.status.setText("Elegí la carpeta de video. Para sincronizar, también la de audio; "
                                "para solo ordenar, alcanza con la de video.")
        elif not self.azone.path:
            self.status.setText("Listo para ordenar. Para sincronizar, elegí también la carpeta de audio.")
        else:
            self.status.setText("Listo.")

    def install_resolve_script(self):
        try:
            p = resolve_script.install()
        except Exception as e:
            QMessageBox.warning(self, "No se pudo instalar", f"No se pudo copiar el script:\n{e}")
            return
        self.resolve_btn.setText("Script de Resolve instalado ✓")
        QMessageBox.information(
            self, "Script instalado",
            "Listo. En DaVinci Resolve:\n\n"
            "1. Importá la línea de tiempo (.fcpxml) y dejala abierta.\n"
            "2. Andá a Workspace → Scripts → SincroClap - Vincular audios.\n\n"
            "Cada video queda vinculado con sus audios. Si Resolve estaba abierto, reinicialo "
            "para que aparezca el script.\n\n"
            f"Se instaló en:\n{p}")

    def choose_out(self):
        d = QFileDialog.getExistingDirectory(self, "Carpeta de salida", self.out.text() or self.vzone.path or str(Path.home()))
        if d:
            self.out.setText(d)

    def _open(self, p):
        if p:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def _set_running(self, on: bool, action: str | None = None):
        self.running_action = action if on else None
        for key, b in self.actions.items():
            active = on and key == action
            b.setText("Cancelar" if active else self.ACTION_LABEL[key])
            b.setProperty("running", active)
            b.setEnabled(not on or active)
            b.style().unpolish(b); b.style().polish(b)
        for w in (self.vzone, self.azone, self.mode, self.name, self.out, self.secs, self.f_fcp, self.f_ppro,
                  self.inc, self.mt_group, self.mt_extra):
            w.setEnabled(not on)

    def start_or_cancel(self, action: str = "both"):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.status.setText("Cancelando…")
            return
        v, a = self.vzone.path, self.azone.path
        order_only = action == "order"
        if not v:
            QMessageBox.information(self, "Falta la carpeta de video", "Elegí la carpeta con los videos.")
            return
        if not Path(v).is_dir():
            QMessageBox.warning(self, "Carpeta inválida", "La carpeta de video no existe.")
            return
        if not order_only and (not a or not Path(a).is_dir()):
            if action == "sync":
                QMessageBox.information(
                    self, "Falta la carpeta de audio",
                    "Para sincronizar elegí la carpeta con los audios del grabador.\n\n"
                    "Si los videos ya tienen su propio audio, usá «Ordenar».")
                return
            a = None   # "Sincronizar y ordenar" sin audios externos: se ordena con el audio propio
        if order_only:
            a = None
        self.settings.setValue("video", v)
        if a:
            self.settings.setValue("audio", a)
        self.settings.setValue("mode", self.mode.currentData())
        for k, cb in self._checks():
            self.settings.setValue(k, cb.isChecked())
        formats = tuple(f for f, cb in (("fcpxml", self.f_fcp), ("premiere", self.f_ppro)) if cb.isChecked())
        if not formats:
            QMessageBox.information(self, "Sin formato", "Elegí al menos un formato de exportación.")
            return
        s = Settings(mode="order" if order_only else self.mode.currentData(), clap_search_seconds=self.secs.value(),
                     group_tracks=self.mt_group.isChecked(), extra_recorders=self.mt_extra.isChecked())
        out = self.out.text().strip() or str(default_out_dir(Path(v)))
        self.preview.stop()
        self.table.setRowCount(0)
        self.summary.setText("")
        self.open_report.setEnabled(False); self.open_folder.setEnabled(False); self.reexport.setEnabled(False)
        self.rename_btn.setEnabled(False); self.undo_btn.setVisible(False)
        self.worker = Worker(v, a, out, s, self.name.text().strip() or None, self.inc.isChecked(), formats,
                             action != "sync")
        self.worker.progress.connect(self.on_progress)
        self.worker.done.connect(self.on_done)
        self.worker.failed.connect(self.on_failed)
        self._set_running(True, action)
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
        self._fill_table(job)
        res = job.run.results
        n_ok = sum(r.status == "ok" for r in res)
        n_rev = sum(r.status == "revisar" for r in res)
        n_fail = sum(r.status == "fallo" for r in res)
        n_sl = sum(r.slate is not None and not r.slate.empty for r in res)
        if job.settings.mode == "order":
            self.summary.setText(f"{len(res)} videos · {n_sl} con escena/plano/toma identificados")
        else:
            self.summary.setText(f"{n_ok} OK · {n_rev} para revisar · {n_fail} sin sincronizar"
                                 + (f" · {n_sl} con escena identificada" if job.settings.read_slate else ""))
        self._status_done(job)
        self.open_report.setEnabled(True); self.open_folder.setEnabled(True)
        self.reexport.setEnabled(True)
        self.rename_btn.setEnabled(any(r.slate is not None and r.slate.scene and r.slate.take for r in res))
        if job.run.warnings:
            QMessageBox.warning(self, "Aviso", "\n".join(job.run.warnings))

    def _status_done(self, job: JobOutput):
        made = [p.name for p in job.files]
        self.status.setText(("Listo. Se generó: " + ", ".join(made) + ". Las instrucciones para importar están en el informe.")
                            if made else "Listo, pero no hubo clips para exportar.")

    def _fill_table(self, job: JobOutput):
        self.table.blockSignals(True)
        res = job.run.results
        order = {"revisar": 0, "fallo": 1, "ok": 2}
        if job.settings.mode == "order":
            self.rows = sorted(res, key=lambda r: (r.slate.sort_key() if r.slate else (True,), r.video.name.lower()))
        else:
            self.rows = sorted(res, key=lambda r: (order[r.status], r.video.name.lower()))
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            off = "—" if r.offset is None else f"{r.offset:+.4f} s  ({r.offset_frames:+.1f} fr)"
            aname = r.audio.name if r.audio else "—"
            if r.extras:
                aname += "  + " + ", ".join(e.audio.name for e in r.extras)
            sl = r.slate
            src = ""
            if sl is not None:
                src = sl.source + (" · revisar" if sl.review else "")
            vals = [STATUS_LABEL[r.status], r.video.name, aname, METHOD_LABEL.get(r.method, r.method), off,
                    "—" if r.method in ("sin-sincro", "none", "error") else f"{int(round(r.confidence * 100))} %",
                    (sl.scene or "") if sl else "", (sl.shot or "") if sl else "", (sl.take or "") if sl else "", src]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if j < 6 or j == 9:
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                if j == 0:
                    it.setForeground(QColor(STATUS_COLOR[r.status]))
                    f = QFont(); f.setBold(True); it.setFont(f)
                if j in (1, 2):
                    it.setToolTip(" ".join(r.notes))
                if j in (6, 7, 8):
                    it.setToolTip("Doble clic para corregir")
                    if sl is not None and sl.review:
                        it.setForeground(QColor(STATUS_COLOR["revisar"]))
                if j == 9 and sl is not None:
                    it.setToolTip("\n".join(f"{k}: {v}" for k, v in sl.detail.items()))
                self.table.setItem(i, j, it)
            self.table.setCellWidget(i, 10, self._rating_combo(r))
        self.table.blockSignals(False)

    RATINGS = [(None, "—"), ("buena", "✓ Buena"), ("revisar", "? Revisar"), ("no", "✕ No")]
    RATING_COLOR = {None: "#9c9a94", "buena": "#6fd39f", "revisar": "#f0c065", "no": "#f2a49d"}

    def _rating_combo(self, r) -> QComboBox:
        cb = QComboBox()
        for key, label in self.RATINGS:
            cb.addItem(label, key)
        cb.setCurrentIndex([k for k, _ in self.RATINGS].index(r.rating))
        cb.setStyleSheet(f"QComboBox {{ color: {self.RATING_COLOR[r.rating]}; padding: 2px 6px; }}")
        cb.setToolTip("Marcá la toma como buena, para revisar o descartada (no).\n"
                      "Al exportar podés filtrar por valoración.")
        cb.currentIndexChanged.connect(lambda _i, r=r, cb=cb: self.set_rating(r, cb.currentData()))
        return cb

    def set_rating(self, r, rating):
        r.rating = rating
        if r in self.rows:
            cb = self.table.cellWidget(self.rows.index(r), 10)
            if cb is not None and cb.currentData() != rating:
                cb.blockSignals(True)
                cb.setCurrentIndex([k for k, _ in self.RATINGS].index(rating))
                cb.blockSignals(False)
            if cb is not None:
                cb.setStyleSheet(f"QComboBox {{ color: {self.RATING_COLOR[rating]}; padding: 2px 6px; }}")
        if self.preview.result is r:
            self.preview.show_rating(rating)
        self.reexport.setText("Exportar… ●")

    def _set_slate(self, r, **vals):
        if r.slate is None:
            r.slate = SlateInfo(source="manual", confidence=1.0)
        for k, v in vals.items():
            setattr(r.slate, k, (v or "").strip().upper() or None)
        r.slate.source = "manual"
        r.slate.review = False
        r.slate.confidence = 1.0
        if self.job:
            self.reexport.setEnabled(True)
            self.rename_btn.setEnabled(any(x.slate is not None and x.slate.scene and x.slate.take
                                           for x in self.job.run.results))
        self.reexport.setText("Exportar… ●")
        if r in self.rows:
            row = self.rows.index(r)
            self.table.blockSignals(True)
            for c, k in ((6, "scene"), (7, "shot"), (8, "take")):
                cell = self.table.item(row, c)
                if cell:
                    cell.setText(getattr(r.slate, k) or "")
                    cell.setForeground(QColor("#e9e7e2"))
            src = self.table.item(row, 9)
            if src:
                src.setText("manual")
            self.table.blockSignals(False)

    def on_item_changed(self, it: QTableWidgetItem):
        col, row = it.column(), it.row()
        if col not in (6, 7, 8) or row >= len(self.rows):
            return
        r = self.rows[row]
        self._set_slate(r, **{("scene", "shot", "take")[col - 6]: it.text()})
        if self.preview.result is r:
            self.preview._fill_slate()

    def on_preview_slate(self, r, scene, shot, take):
        self._set_slate(r, scene=scene, shot=shot, take=take)

    def on_row_selected(self, row, _col, prev_row, _pc):
        if row < 0 or row >= len(self.rows) or row == prev_row:
            return
        r = self.rows[row]
        if r.video.error is None and r.video.has_video and self.preview.result is not r:
            self.preview.load(r)

    def do_rename(self):
        if not self.job:
            return
        dlg = RenameDialog(self, self.job)
        if dlg.exec() != QDialog.Accepted:
            return
        items = dlg.items
        current = self.preview.result
        self.preview.release()
        done, errors, log = renamer.apply(items, self.job.out_dir)
        try:
            export(self.job)        # las líneas de tiempo apuntan ahora a los nombres nuevos
        except Exception as e:
            errors.append((None, f"No se pudieron regenerar las líneas de tiempo: {e}"))
        self._fill_table(self.job)
        self._status_done(self.job)
        if current is not None:
            self.preview.load(current)
        if done:
            self.last_rename_log = log
            self.undo_btn.setVisible(True)
        msg = f"Se renombraron {len(done)} archivos. Las líneas de tiempo se regeneraron con los nombres nuevos."
        if errors:
            msg += "\n\nNo se pudieron renombrar:\n" + "\n".join(
                f"• {it.src.name if it else ''} {e}" for it, e in errors[:12])
            QMessageBox.warning(self, "Renombrado", msg)
        else:
            QMessageBox.information(self, "Renombrado", msg)

    def do_undo(self):
        if not (self.job and self.last_rename_log):
            return
        current = self.preview.result
        self.preview.release()
        ok, errs = renamer.undo(self.last_rename_log, self.job.run.results)
        if current is not None:
            self.preview.load(current)
        try:
            export(self.job)
        except Exception:
            pass
        self._fill_table(self.job)
        self._status_done(self.job)
        self.undo_btn.setVisible(False)
        self.last_rename_log = None
        text = f"Se restauraron {ok} nombres originales."
        if errs:
            text += "\n\n" + "\n".join(errs[:12])
        QMessageBox.information(self, "Deshacer renombrado", text)

    def do_reexport(self):
        if not self.job:
            return
        dlg = ExportDialog(self, self.job, self.last_export)
        if dlg.exec() != QDialog.Accepted:
            return
        ratings, orders = dlg.choice()
        self.last_export = (ratings, orders)
        try:
            export(self.job, ratings=ratings, orders=orders)
        except Exception as e:
            QMessageBox.warning(self, "No se pudo exportar", str(e))
            return
        self.reexport.setText("Exportar…")
        self._status_done(self.job)
        if not self.job.files:
            QMessageBox.information(self, "Exportar", "No hay clips con esa valoración: no se generó ninguna línea de tiempo.")


class ExportDialog(QDialog):
    """Elegir qué líneas de tiempo generar y qué tomas incluir según su valoración."""

    def __init__(self, parent, job: JobOutput, last=None):
        super().__init__(parent)
        self.setWindowTitle("Exportar líneas de tiempo")
        self.resize(460, 330)
        res = job.run.results
        count = {k: sum((r.rating or "sin") == k for r in res if r.video.error is None) for k in ("buena", "revisar", "no", "sin")}
        lay = QVBoxLayout(self)
        t = QLabel("Tomas a incluir"); t.setObjectName("dropTitle"); lay.addWidget(t)
        prev_r, prev_o = last if last else (None, None)
        self.cb_r = {}
        for key, label in (("buena", "✓ Buenas"), ("revisar", "? Para revisar"), ("no", "✕ Descartadas (no)"),
                           ("sin", "— Sin marcar")):
            cb = QCheckBox(f"{label}  ({count[key]})")
            cb.setChecked(key in prev_r if prev_r is not None else key != "no")
            self.cb_r[key] = cb
            lay.addWidget(cb)
        t2 = QLabel("Líneas de tiempo"); t2.setObjectName("dropTitle"); lay.addSpacing(8); lay.addWidget(t2)
        order_only = job.settings.mode == "order"
        self.cb_cap = QCheckBox("En el orden en que se grabó")
        self.cb_esc = QCheckBox("Ordenada por escena / plano / toma")
        self.cb_cap.setChecked(not order_only and (prev_o is None or "captura" in prev_o))
        self.cb_cap.setEnabled(not order_only)
        self.cb_esc.setChecked(prev_o is None or "escena" in prev_o)
        lay.addWidget(self.cb_cap); lay.addWidget(self.cb_esc)
        note = QLabel("Si filtrás, los archivos llevan el filtro en el nombre, por ejemplo "
                      "«… - por escena (buenas).fcpxml», y no reemplazan a las líneas completas.")
        note.setObjectName("hint"); note.setWordWrap(True)
        lay.addSpacing(6); lay.addWidget(note); lay.addStretch(1)
        bb = QDialogButtonBox()
        ok = bb.addButton("Exportar", QDialogButtonBox.AcceptRole); ok.setObjectName("primary")
        bb.addButton("Cancelar", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self._accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def choice(self):
        ratings = {k for k, cb in self.cb_r.items() if cb.isChecked()}
        orders = {o for o, cb in (("captura", self.cb_cap), ("escena", self.cb_esc)) if cb.isChecked()}
        return ratings, orders

    def _accept(self):
        ratings, orders = self.choice()
        if not ratings or not orders:
            QMessageBox.information(self, "Exportar", "Elegí al menos un tipo de toma y una línea de tiempo.")
            return
        self.accept()


class RenameDialog(QDialog):
    """Vista previa del renombrado: nombre actual → nombre nuevo, con casillas para elegir."""

    def __init__(self, parent, job: JobOutput):
        super().__init__(parent)
        self.job = job
        self.setWindowTitle("Renombrar archivos según la claqueta")
        self.resize(900, 560)
        lay = QVBoxLayout(self)
        intro = QLabel("Los archivos se renombran en su carpeta. Se guarda un registro para deshacer el cambio, "
                       "y las líneas de tiempo se vuelven a generar con los nombres nuevos. "
                       "Hacelo antes de importar en el editor.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        opts = QHBoxLayout()
        opts.addWidget(QLabel("Formato"))
        self.pattern = QComboBox()
        for k, label in renamer.PATTERNS.items():
            self.pattern.addItem(label, k)
        opts.addWidget(self.pattern, 1)
        self.with_audio = QCheckBox("Renombrar también los audios del grabador de cada toma")
        self.with_audio.setChecked(True)
        opts.addWidget(self.with_audio)
        lay.addLayout(opts)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["", "Nombre actual", "Nombre nuevo (doble clic para editar)", "Origen"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
                                   | QAbstractItemView.AnyKeyPressed)
        self.edited: dict = {}          # ruta original -> nombre escrito a mano
        self.table.itemChanged.connect(self._edited)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)
        self.note = QLabel(""); self.note.setObjectName("hint"); self.note.setWordWrap(True)
        lay.addWidget(self.note)
        bb = QDialogButtonBox()
        self.ok = bb.addButton("Renombrar", QDialogButtonBox.AcceptRole)
        self.ok.setObjectName("primary")
        bb.addButton("Cancelar", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.items: list = []
        self.pattern.currentIndexChanged.connect(self._refresh)
        self.with_audio.toggled.connect(self._refresh)
        self._refresh()

    def _refresh(self, *_):
        self.items = renamer.plan(self.job.run.results, self.pattern.currentData(), self.with_audio.isChecked())
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.items))
        for i, it in enumerate(self.items):
            typed = self.edited.get(it.src)
            cb = QTableWidgetItem()
            cb.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            # las tomas dudosas y las sin identificar vienen destildadas: hay que confirmarlas
            cb.setCheckState(Qt.Checked if (typed or (not it.review and not it.manual)) else Qt.Unchecked)
            self.table.setItem(i, 0, cb)
            cur = QTableWidgetItem(it.src.name); cur.setFlags(cur.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(i, 1, cur)
            new = QTableWidgetItem(typed or it.dst.name)
            if it.review or it.manual:
                new.setForeground(QColor(STATUS_COLOR["revisar"]))
                new.setToolTip("Sin escena / plano / toma: escribí el nombre a mano" if it.manual
                               else "Lectura dudosa: revisá antes de renombrar")
            self.table.setItem(i, 2, new)
            if it.manual:
                origin = "sin identificar: escribí el nombre"
            else:
                origin = ("audio · " if it.kind == "audio" else "") + (it.result.slate.source if it.result.slate else "")
            o = QTableWidgetItem(origin); o.setFlags(o.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(i, 3, o)
        self.table.blockSignals(False)
        n_rev = sum(it.review for it in self.items)
        n_man = sum(it.manual for it in self.items)
        n_vid = sum(it.kind == "video" and not it.manual for it in self.items)
        txt = f"{n_vid} videos con nombre propuesto."
        if n_rev:
            txt += f" {n_rev} con lectura dudosa (en amarillo, destildados)."
        if n_man:
            txt += f" {n_man} sin escena / plano / toma: doble clic en «Nombre nuevo» para escribirlo."
        self.note.setText(txt)
        self.ok.setEnabled(bool(self.items))

    def _edited(self, cell: QTableWidgetItem):
        if cell.column() != 2:
            return
        it = self.items[cell.row()]
        text = cell.text().strip()
        if text and text != it.src.name:
            self.edited[it.src] = text
            self.table.item(cell.row(), 0).setCheckState(Qt.Checked)

    def _accept(self):
        seen = set()
        for i, it in enumerate(self.items):
            it.enabled = self.table.item(i, 0).checkState() == Qt.Checked
            name = self.table.item(i, 2).text().strip()
            if not it.enabled:
                continue
            if not name or re.search(r'[<>:"/\\|?*]', name):
                QMessageBox.information(self, "Nombre inválido", f"Revisá el nombre de {it.src.name}.\n"
                                        "No puede estar vacío ni tener los caracteres < > : \" / \\ | ? *")
                return
            if not name.lower().endswith(it.src.suffix.lower()):
                name += it.src.suffix
            it.dst = it.src.with_name(name)
            key = str(it.dst).lower()
            if key in seen or (it.dst.exists() and it.dst != it.src):
                QMessageBox.information(self, "Nombre repetido", f"Ya hay otro archivo llamado {it.dst.name}.")
                return
            seen.add(key)
        if not any(it.enabled and it.dst != it.src for it in self.items):
            QMessageBox.information(self, "Nada para renombrar", "Tildá al menos un archivo con un nombre nuevo.")
            return
        self.accept()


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
