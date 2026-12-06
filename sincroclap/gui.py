"""Interfaz de escritorio de SincroClap (PySide6, Windows y macOS)."""

from __future__ import annotations

import re
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QEvent, QRegularExpression, QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QRegularExpressionValidator
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QSplitter, 
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QScrollArea, QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import __version__
from .engine import Settings
from . import resolve_script
from .pipeline import JobOutput, default_out_dir, export, run_job
from .slate import SlateInfo
from . import renamer
from .preview import Preview
from . import catalog
from .catalog import AudioRow
from .engine import SyncResult
from .media import probe, scan_folder
from .groups import MIC_PRESETS, mic_key
from .colorinfo import GAMMAS, SPACES
from . import project as projmod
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
QPushButton#apply { background: #f2b544; color: #17181a; border: none; font-weight: 700; padding: 6px 16px; }
QPushButton#apply:hover { background: #f6c566; }
QPushButton#apply:disabled { background: #3a3b3f; color: #8a8984; }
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
QPushButton#openSmall { padding: 0; min-width: 26px; max-width: 26px; min-height: 22px; max-height: 22px;
                       font-size: 13px; border-radius: 4px; }
QPushButton#playBig { min-width: 64px; min-height: 34px; max-height: 40px; font-size: 20px; padding: 0 8px; }
QPushButton#transport { min-width: 58px; min-height: 34px; max-height: 40px; font-size: 14px; padding: 0 8px; }
QSplitter::handle { background: #2a2b2f; }
QSplitter::handle:hover { background: #f5b335; }
QSplitter::handle:vertical { height: 5px; }
QSplitter::handle:horizontal { width: 5px; }
QMenuBar { background: #17181a; color: #e9e7e2; font-size: 13px; padding: 2px 8px; }
QMenuBar::item { padding: 4px 10px; border-radius: 4px; }
QMenuBar::item:selected { background: #2c2d31; }
QMenu { background: #222326; color: #e9e7e2; border: 1px solid #3a3b3f; padding: 4px; }
QMenu::item { padding: 6px 24px 6px 18px; border-radius: 4px; }
QMenu::item:selected { background: #3a3b3f; }
QMenu::item:disabled { color: #6b6a66; }
QMenu::separator { height: 1px; background: #3a3b3f; margin: 4px 8px; }
"""

STATUS_COLOR = {"ok": "#6fd39f", "revisar": "#f0c065", "fallo": "#f2a49d"}

COLS = ["☐", "Tipo", "Archivo", "Abrir", "Prefijo", "Valoración", "Escena", "Plano", "Toma", "Gamma",
        "Espacio de color", "Mic / pista", "Fuente", "Estado",
        "Audio sincronizado", "Método", "Desfase", "Confianza", "Duración"]
(C_CHK, C_TYPE, C_NAME, C_OPEN, C_PRE, C_RATE, C_SC, C_SH, C_TK, C_GAM, C_CS, C_MIC, C_SRC, C_STATE, C_AUDIO, C_METHOD, C_OFF, C_CONF,
 C_DUR) = range(len(COLS))
SLATE_COLS = {C_SC: "scene", C_SH: "shot", C_TK: "take"}


def is_video(row) -> bool:
    return hasattr(row, "video")


def row_path(row) -> Path:
    return row.video.path if is_video(row) else row.info.path


def row_info(row):
    return row.video if is_video(row) else row.info


def set_clap_mark(r, t):
    """Golpe de claqueta marcado a mano (o None para quitarlo)."""
    r.clap_mark = None if t is None else float(t)
    if is_video(r) and t is not None:
        r.clap_video_time = float(t)
        r._clap_searched = True


def disk_prefix(r) -> str | None:
    """Prefijo (elegido o anterior) con el que ya empieza el nombre del archivo en disco."""
    stem = row_path(r).stem
    for p in (getattr(r, "prefix", None), getattr(r, "prefix_disk", None)):
        if p and stem.startswith(renamer.join_prefix(p, "")) and len(stem) > len(renamer.join_prefix(p, "")):
            return p
    return None


from .slate import pair_key as slate_mod_pair_key, from_filename as slate_from_filename


def slate_key(sl):
    """Clave de emparejado: escena + plano + toma (hace falta al menos escena y toma)."""
    return slate_mod_pair_key(sl)


class DropZone(QFrame):
    changed = Signal(str)

    def __init__(self, title: str, hint: str, parent=None):
        super().__init__(parent)
        self.setObjectName("drop")
        self.setAcceptDrops(True)
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.path: str = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10); lay.setSpacing(6)
        self.t = QLabel(title); self.t.setObjectName("dropTitle")
        self.hint = hint
        self.p = QLabel(hint); self.p.setObjectName("hint"); self.p.setWordWrap(True)
        self.p.setMinimumWidth(60)
        self.p.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        btn = QPushButton("Elegir…")
        btn.clicked.connect(self.choose)
        row = QHBoxLayout(); row.addWidget(self.t, 1); row.addWidget(btn)
        lay.addLayout(row); lay.addWidget(self.p, 1)

    def set_path(self, path: str):
        self.path = path
        self.p.setText(path or self.hint)
        self.p.setToolTip(path)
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


class LoadWorker(QThread):
    """Lee la lista de videos y audios de las carpetas (metadatos), sin analizar."""
    done = Signal(object, object)
    failed = Signal(str)

    def __init__(self, video_dir, audio_dir):
        super().__init__()
        self.video_dir, self.audio_dir = video_dir, audio_dir

    def run(self):
        try:
            vids = scan_folder(Path(self.video_dir), "video") if self.video_dir else []
            auds = scan_folder(Path(self.audio_dir), "audio") if self.audio_dir else []
            # si la carpeta de video también tiene audios sueltos, se muestran
            if self.video_dir and (not self.audio_dir or Path(self.audio_dir) != Path(self.video_dir)):
                auds += [a for a in scan_folder(Path(self.video_dir), "audio") if a not in auds]
            vset = set(vids)
            auds = [a for a in auds if a not in vset]
            self.done.emit([probe(v) for v in vids], [probe(a) for a in auds])
        except Exception as e:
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
        outer = QVBoxLayout(root)
        outer.setContentsMargins(20, 6, 20, 10)
        outer.setSpacing(8)
        # Parte de arriba (carpetas, opciones y botones): con barra de desplazamiento propia, para que
        # la lista y el monitor de abajo siempre se vean completos. Se separa con un divisor arrastrable.
        topw = QWidget(); topw.setObjectName("root")
        lay = QVBoxLayout(topw)
        lay.setContentsMargins(0, 4, 8, 4)
        lay.setSpacing(10)

        title = QLabel("SincroClap"); title.setObjectName("title")
        sub = QLabel("Sincronización masiva de audio y video para DaVinci Resolve, Premiere y Final Cut · forma de onda, claqueta y multitrack")
        sub.setObjectName("subtitle")
        self.subtitle = sub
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

        # Carpetas (Archivo → Importar…) y ajustes del proyecto (menú Ajustes del proyecto): se editan en
        # ventanas aparte. Acá quedan los valores y un resumen de una línea.
        self.vzone = DropZone("🎬  Carpeta de VIDEO", "Arrastrá acá la carpeta con los clips de cámara")
        self.azone = DropZone("🎙  Carpeta de AUDIO", "Arrastrá acá la carpeta con los audios del grabador")
        self.mode = QComboBox()
        for key, label in MODES:
            self.mode.addItem(label, key)
        self.name = QLineEdit(); self.name.setPlaceholderText("Nombre (por defecto: Sincro + carpeta de video)")
        self.secs = QDoubleSpinBox(); self.secs.setRange(5, 300); self.secs.setValue(45); self.secs.setSuffix(" s")
        self.secs.setToolTip("Segundos al inicio (y al final, para claqueta de cola) donde buscar el golpe")
        self.out = QLineEdit(); self.out.setPlaceholderText("Por defecto: carpeta nueva junto a la de video")

        info = QGridLayout(); info.setHorizontalSpacing(10); info.setVerticalSpacing(4)
        self.info_video, self.info_audio, self.info_cfg = QLabel(), QLabel(), QLabel()
        for k, (lab, w_) in enumerate((("🎬  Video", self.info_video), ("🎙  Audio", self.info_audio),
                                         ("⚙  Proyecto", self.info_cfg))):
            l = QLabel(lab); l.setObjectName("hint")
            w_.setTextInteractionFlags(Qt.TextSelectableByMouse)
            w_.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            info.addWidget(l, k, 0); info.addWidget(w_, k, 1)
        info.setColumnStretch(1, 1)
        # (el resumen no se muestra: debajo del logo van directamente los botones; las carpetas y los
        #  ajustes se ven en Archivo → Importar… y en Ajustes del proyecto)
        for sig in (self.vzone.changed, self.azone.changed, self.mode.currentIndexChanged, self.name.textChanged,
                    self.secs.valueChanged, self.out.textChanged):
            sig.connect(self._update_info)

        # Opciones de exportación y multitrack: se editan en el menú Configuración (ventana aparte)
        self.inc = QCheckBox("Incluir en la línea de tiempo los videos que no se pudieron sincronizar (con marcador)")
        self.inc.setChecked(True)
        self.f_fcp = QCheckBox("DaVinci Resolve / Final Cut (.fcpxml)")
        self.f_ppro = QCheckBox("Premiere Pro (.xml)")
        for cb in (self.f_fcp, self.f_ppro):
            cb.setChecked(True)
        self.mt_group = QCheckBox("Agrupar pistas del mismo grabador")
        self.mt_group.setToolTip("Ej.: ZOOM0001_Tr1, _Tr2, _LR se sincronizan juntas y van cada una a su pista")
        self.mt_extra = QCheckBox("Buscar grabadores adicionales (corbateros, etc.)")
        self.mt_extra.setToolTip("Suma a cada toma los audios de OTRO equipo grabador que haya registrado la misma toma\n"
                                 "al mismo tiempo (por ejemplo, corbateros grabados aparte). Activalo solo si hubo más\n"
                                 "de un grabador: los archivos del mismo grabador nunca se suman como adicionales.")
        for cb in (self.mt_group, self.mt_extra):
            cb.setChecked(True)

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
        lay.addStretch(1)

        botw = QWidget(); botw.setObjectName("root")
        lay = QVBoxLayout(botw)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(8)
        # Barra de acciones masivas: lo que se elija acá se aplica a los archivos tildados (o a las filas
        # seleccionadas) al tocar «Aplicar cambios», que además renombra y guarda la clasificación.
        bar = QHBoxLayout(); bar.setSpacing(6)
        self.show_kind = QComboBox()
        for key, label in (("all", "Videos y audios"), ("video", "Solo videos"), ("audio", "Solo audios")):
            self.show_kind.addItem(label, key)
        self.show_kind.currentIndexChanged.connect(self._apply_filter)
        bar.addWidget(self.show_kind)
        bar.addSpacing(8)
        self.list_info = QLabel(""); self.list_info.setObjectName("hint")     # (se muestra abajo, junto al resumen)
        self.b_rate = QComboBox()
        for key, label in (("keep", "Valoración…"), ("buena", "✓ Buena"), ("revisar", "? Revisar"),
                           ("no", "✕ No"), ("none", "— Sin valorar")):
            self.b_rate.addItem(label, key)
        self.b_rate.setToolTip("Valoración para los archivos tildados")
        bar.addWidget(self.b_rate)
        self.b_sc, self.b_sh, self.b_tk = QLineEdit(), QLineEdit(), QLineEdit()
        for e, ph in ((self.b_sc, "Escena"), (self.b_sh, "Plano"), (self.b_tk, "Toma")):
            e.setPlaceholderText(ph); e.setMaxLength(6); e.setFixedWidth(76)
            e.setToolTip(f"{ph} para los archivos tildados (vacío = no se cambia)")
            e.returnPressed.connect(self.do_apply)
            bar.addWidget(e)
        bar.addSpacing(6)
        self.prefix_edit = QLineEdit()
        self.prefix_edit.setMaxLength(renamer.PREFIX_MAX)
        self.prefix_edit.setValidator(QRegularExpressionValidator(QRegularExpression(r"[A-Za-z0-9._\-]{0,10}")))
        self.prefix_edit.setPlaceholderText("Prefijo")
        self.prefix_edit.setFixedWidth(96)
        self.prefix_edit.setToolTip("Prefijo para los archivos tildados: hasta 10 caracteres (letras, números, punto,\n"
                                    "guion medio y guion bajo). Sirve para agrupar por proyecto, fecha, locación, capítulo…\n"
                                    "Se mantiene aunque después se renombre la toma a mano o por la claqueta.")
        self.prefix_edit.returnPressed.connect(self.do_apply)
        bar.addWidget(self.prefix_edit)
        self.unprefix_btn = QPushButton("✕"); self.unprefix_btn.setFixedWidth(32)
        self.unprefix_btn.setStyleSheet("padding: 0; font-size: 14px;")
        self.unprefix_btn.setToolTip("Quitar el prefijo de los archivos tildados (se aplica con «Aplicar cambios»)")
        self.unprefix_btn.clicked.connect(lambda: self.apply_prefix(""))
        bar.addWidget(self.unprefix_btn)
        bar.addSpacing(6)
        self.b_gam = QComboBox(); self.b_gam.addItem("Gamma…", "keep"); self.b_gam.addItem("Según metadatos", "auto")
        for g in GAMMAS:
            self.b_gam.addItem(g, g)
        self.b_gam.setToolTip("Curva de gamma para los videos tildados.\n«Según metadatos» vuelve a lo que dice el archivo.")
        self.b_cs = QComboBox(); self.b_cs.addItem("Espacio de color…", "keep"); self.b_cs.addItem("Según metadatos", "auto")
        for c in SPACES:
            self.b_cs.addItem(c, c)
        self.b_cs.setToolTip("Espacio de color para los videos tildados.\n«Según metadatos» vuelve a lo que dice el archivo.")
        for cb in (self.b_gam, self.b_cs):
            cb.setMaxVisibleItems(20)
            bar.addWidget(cb)
        bar.addStretch(1)
        self.save_btn = QPushButton("Aplicar cambios"); self.save_btn.setEnabled(False)
        self.save_btn.setObjectName("apply")
        self.save_btn.setToolTip("Aplica a los archivos tildados (o a las filas seleccionadas) lo elegido en esta barra,\n"
                                 "aplica los nombres nuevos y guarda la clasificación en cada carpeta.")
        self.save_btn.clicked.connect(self.do_apply)
        bar.addWidget(self.save_btn)
        lay.addLayout(bar)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        # Doble clic o F2 editan conservando el texto; Enter edita con la celda vacía (ver eventFilter).
        # Escribir letras sueltas ya no abre la edición, así la barra espaciadora no borra el nombre.
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.itemChanged.connect(self.on_item_changed)
        self.rows: list = []
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        for c, wdt in ((C_NAME, 230), (C_AUDIO, 170)):
            hh.setSectionResizeMode(c, QHeaderView.Interactive)
            hh.resizeSection(c, wdt)
        hh.setStretchLastSection(True)
        hh.sectionClicked.connect(self._header_clicked)       # ☐ en el encabezado: tildar / destildar todos
        self.table.horizontalHeaderItem(C_CHK).setToolTip("Tildar o destildar todos los archivos visibles")
        self.table.horizontalHeaderItem(C_PRE).setToolTip("Prefijo del archivo. Doble clic para escribirlo; "
                                                          "con varias filas seleccionadas, va a todas.")
        self.preview = Preview()
        self.preview.slate_edited.connect(self.on_preview_slate)
        self.preview.rating_set.connect(self.set_rating)
        self.preview.clap_changed.connect(lambda r: self._dirty())
        self.preview.navigate.connect(self.goto_clip)
        self.table.currentCellChanged.connect(self.on_row_selected)
        self.table.installEventFilter(self)      # barra espaciadora = reproducir / pausa
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.table)
        split.addWidget(self.preview)              # el monitor nunca se recorta: tiene su tamaño mínimo
        split.setChildrenCollapsible(False)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)          # al agrandar o achicar la ventana, el monitor no cambia de ancho
        split.setSizes([800, 500])
        self.hsplit = split
        lay.addWidget(split, 1)

        tscroll = QScrollArea(); tscroll.setWidget(topw); tscroll.setWidgetResizable(True)
        tscroll.setFrameShape(QFrame.NoFrame); tscroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tscroll.setStyleSheet("QScrollArea { background: transparent; }")
        tscroll.setMinimumHeight(70)
        self.vsplit = QSplitter(Qt.Vertical)
        self.vsplit.addWidget(tscroll); self.vsplit.addWidget(botw)
        self.vsplit.setChildrenCollapsible(False)
        self.vsplit.setStretchFactor(0, 0); self.vsplit.setStretchFactor(1, 1)
        self.vsplit.setSizes([topw.sizeHint().height(), 600])
        for sp, key in ((self.vsplit, "divisor_vertical"), (self.hsplit, "divisor_horizontal")):
            st = self.settings.value(key)
            if st is not None:
                try:
                    sp.restoreState(st)
                except Exception:
                    pass
            sp.splitterMoved.connect(lambda *_, sp=sp, key=key: self.settings.setValue(key, sp.saveState()))
        outer.addWidget(self.vsplit, 1)
        # El monitor se ajusta al ancho real de la imagen: si el video ya no puede crecer (lo limita el alto),
        # el espacio sobrante a los costados pasa a la lista.
        self._fit_timer = QTimer(self); self._fit_timer.setSingleShot(True); self._fit_timer.setInterval(250)
        self._fit_timer.timeout.connect(self._fit_preview)
        self.vsplit.splitterMoved.connect(lambda *_: self._fit_timer.start())
        self.preview.video.aspect_changed.connect(lambda *_: self._fit_timer.start())
        lay = outer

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
        resolve_script.update_if_installed()          # una versión anterior instalada se actualiza sola
        if resolve_script.is_installed():
            self.resolve_btn.setText("Script de Resolve instalado ✓")
        self.open_report.clicked.connect(lambda: self._open(self.job.report if self.job else None))
        self.open_folder.clicked.connect(lambda: self._open(self.job.out_dir if self.job else None))
        info_box = QHBoxLayout(); info_box.setSpacing(6)
        info_box.addWidget(self.summary); info_box.addWidget(self.list_info, 1)
        end.addLayout(info_box, 1); end.addWidget(self.reexport); end.addWidget(self.rename_btn)
        end.addWidget(self.undo_btn); end.addWidget(self.resolve_btn)
        end.addWidget(self.open_report); end.addWidget(self.open_folder)
        lay.addLayout(end)

        # Recordar la última sesión
        self.vzone.set_path(self.settings.value("video", "", str))
        self.azone.set_path(self.settings.value("audio", "", str))
        idx = self.mode.findData(self.settings.value("mode", "auto", str))
        self.mode.setCurrentIndex(max(0, idx))
        for k, cb in self._checks():
            cb.setChecked(str(self.settings.value(k, "false" if k == "mt_extra2" else "true")).lower() == "true")
        self.inc.setChecked(str(self.settings.value("incluir_sin_sincro", "true")).lower() == "true")
        self.vzone.changed.connect(self._ready)
        self.azone.changed.connect(self._ready)
        self.loader: LoadWorker | None = None
        self.vzone.changed.connect(lambda *_: self.load_list())
        self.azone.changed.connect(lambda *_: self.load_list())
        self.project_path: Path | None = None
        self._proj_files = None          # clasificación del proyecto a aplicar cuando termine de leer la lista
        self._proj_dirty = False
        self._build_menu()
        for sig in (self.mode.currentIndexChanged, self.name.textChanged, self.out.textChanged,
                    self.secs.valueChanged, self.vzone.changed, self.azone.changed):
            sig.connect(self._mark_project)
        for cb in (self.inc, self.f_fcp, self.f_ppro, self.mt_group, self.mt_extra):
            cb.toggled.connect(self._mark_project)
        self._ready()
        self._update_info()
        last = self.settings.value("proyecto", "", str)
        if last and Path(last).is_file():
            QTimer.singleShot(0, lambda: self.open_project(last, ask=False))
        elif self.vzone.path or self.azone.path:
            self.load_list()
        self._update_title()

    def eventFilter(self, obj, ev):
        # Con una fila seleccionada, la barra espaciadora reproduce / pausa (salvo al editar una celda)
        keys = {Qt.Key_Space: None, Qt.Key_J: -1, Qt.Key_K: 0, Qt.Key_L: 1, Qt.Key_Home: "start", Qt.Key_End: "end",
                Qt.Key_PageUp: "prev", Qt.Key_PageDown: "next"}
        if obj is self.table and ev.type() == QEvent.KeyPress and ev.key() in keys \
                and not ev.modifiers() and self.table.state() != QAbstractItemView.EditingState:
            row = self.table.currentRow()
            if 0 <= row < len(self.rows):
                if self.preview.result is not self.rows[row]:
                    self.on_row_selected(row, 0, -1, -1)
                d = keys[ev.key()]
                if d in ("prev", "next"):
                    self.goto_clip(-1 if d == "prev" else 1)
                    return True
                if d is None:
                    self.preview.toggle()
                elif d == "start":
                    self.preview.go_start()
                elif d == "end":
                    self.preview.go_end()
                else:
                    self.preview.shuttle(d)
                return True
        # Enter sobre una celda editable: abre la edición con el texto borrado para escribir el nuevo
        # (Esc cancela y deja el valor anterior)
        if obj is self.table and ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Return, Qt.Key_Enter) \
                and not ev.modifiers() and self.table.state() != QAbstractItemView.EditingState:
            item = self.table.currentItem()
            if item is not None and item.flags() & Qt.ItemIsEditable:
                self.table.editItem(item)
                ed = QApplication.focusWidget()
                if isinstance(ed, QLineEdit) and ed is not self.table:
                    ed.clear()
                return True
        return super().eventFilter(obj, ev)

    # ------------------------------------------------------------------ proyecto
    def _build_menu(self):
        mb = self.menuBar()
        m = mb.addMenu("&Archivo")

        def act(text, slot, key=None, tip=""):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.setStatusTip(tip)
            a.triggered.connect(lambda _=False: slot())
            m.addAction(a)
            return a
        act("Nuevo proyecto…", self.new_project, QKeySequence.New, "Crear un proyecto con nombre y ubicación")
        act("Abrir proyecto…", self.choose_project, QKeySequence.Open)
        self.recent_menu = m.addMenu("Abrir reciente")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        act("Importar…", self.open_import, "Ctrl+I", "Elegir la carpeta de video y la de audio")
        m.addSeparator()
        act("Guardar proyecto", self.save_project, QKeySequence.Save)
        act("Guardar proyecto como…", self.save_project_as, QKeySequence.SaveAs)
        m.addSeparator()
        act("Salir", self.close, QKeySequence.Quit)

        # Configuración y Ajustes del proyecto: abren directamente su ventana (en Mac, como menú con un ítem)
        def top_action(text, slot, key):
            if sys.platform == "darwin":
                mm = mb.addMenu(text)
                a = QAction(text + "…", self); a.setMenuRole(QAction.NoRole)
                a.setShortcut(QKeySequence(key)); a.triggered.connect(lambda _=False: slot())
                mm.addAction(a)
            else:
                a = QAction(text, self); a.setShortcut(QKeySequence(key))
                a.triggered.connect(lambda _=False: slot())
                mb.addAction(a); self.addAction(a)
        top_action("Configuración", self.open_settings, "Ctrl+,")
        top_action("Ajustes del proyecto", self.open_project_settings, "Ctrl+P")

    def open_settings(self):
        dlg = SettingsDialog(self, [("Línea de tiempo", [self.inc]),
                                    ("Exportar para", [self.f_fcp, self.f_ppro]),
                                    ("Multitrack", [self.mt_group, self.mt_extra])])
        if dlg.exec() == QDialog.Accepted:
            dlg.apply()
            for k, cb in self._checks():
                self.settings.setValue(k, cb.isChecked())
            self.settings.setValue("incluir_sin_sincro", self.inc.isChecked())
            self.status.setText("Configuración guardada.")

    def _fill_recent(self):
        self.recent_menu.clear()
        rec = [p for p in self._recent() if Path(p).is_file()]
        if not rec:
            a = self.recent_menu.addAction("(sin proyectos recientes)"); a.setEnabled(False)
        for p in rec:
            a = self.recent_menu.addAction(f"{Path(p).stem}   —   {Path(p).parent}")
            a.triggered.connect(lambda _=False, p=p: self.open_project(p))

    def _recent(self) -> list:
        v = self.settings.value("recientes", [])
        if isinstance(v, str):
            v = [v] if v else []
        return [str(x) for x in (v or [])]

    def _remember_project(self, path: Path):
        rec = [str(path)] + [p for p in self._recent() if p != str(path)]
        self.settings.setValue("recientes", rec[:10])
        self.settings.setValue("proyecto", str(path))

    def _mark_project(self, *_):
        if getattr(self, "_loading_project", False) or not hasattr(self, "project_path"):
            return
        self._proj_dirty = True
        self._update_title()

    def _update_title(self):
        t = f"SincroClap {__version__}"
        if getattr(self, "project_path", None):
            t += f"  —  {self.project_path.stem}" + ("  ●" if self._proj_dirty else "")
        self.setWindowTitle(t)

    def _project_settings(self) -> dict:
        d = {"modo": self.mode.currentData(), "linea_de_tiempo": self.name.text().strip(),
             "guardar_en": self.out.text().strip(), "buscar_claqueta_s": self.secs.value(),
             "incluir_sin_sincro": self.inc.isChecked(), "mostrar": self.show_kind.currentData()}
        for k, cb in self._checks():
            d[k] = cb.isChecked()
        return d

    def _apply_project_settings(self, d: dict):
        idx = self.mode.findData(d.get("modo", "auto"))
        self.mode.setCurrentIndex(max(0, idx))
        self.name.setText(d.get("linea_de_tiempo", ""))
        self.out.setText(d.get("guardar_en", ""))
        self.secs.setValue(float(d.get("buscar_claqueta_s", 45)))
        self.inc.setChecked(bool(d.get("incluir_sin_sincro", True)))
        for k, cb in self._checks():
            cb.setChecked(bool(d.get(k, k != "mt_extra2")))
        i = self.show_kind.findData(d.get("mostrar", "all"))
        self.show_kind.setCurrentIndex(max(0, i))

    def _confirm_discard(self, action: str) -> bool:
        """Antes de cerrar, abrir o crear otro proyecto: ofrece guardar lo que no se guardó."""
        pend = any(getattr(r, "pending_name", None) for r in self.rows)
        if self.project_path is not None:
            changed = self._proj_dirty           # los nombres pendientes también se guardan en el proyecto
        else:                            # sin proyecto: solo si hay clasificación o nombres sin guardar
            changed = pend or (bool(self.rows) and getattr(self, "_unsaved", False))
        if not changed:
            return True
        name = self.project_path.stem if self.project_path else "sin guardar"
        r = QMessageBox.question(self, "Cambios sin guardar",
                                 f"El proyecto «{name}» tiene cambios sin guardar.\n¿Guardarlo antes de {action}?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            return self.save_project()
        return True

    def new_project(self):
        if not self._confirm_discard("crear uno nuevo"):
            return
        dlg = ProjectDialog(self, "Nuevo proyecto", "Crear", "", self._default_project_dir())
        if dlg.exec() != QDialog.Accepted:
            return
        self._loading_project = True
        try:
            self.preview.release()
            for z in (self.vzone, self.azone):
                z.blockSignals(True); z.set_path(""); z.blockSignals(False)
            self._apply_project_settings({})
            self.job = None
            self._fill_rows([])
            self.summary.setText("")
            self._unsaved = False
            self._update_save()
        finally:
            self._loading_project = False
        self.project_path = dlg.path
        self.settings.setValue("video", ""); self.settings.setValue("audio", "")
        self._ready()
        self._update_info()
        if self._write_project(dlg.path):
            self.status.setText(f"Proyecto «{dlg.path.stem}» creado.")
            QTimer.singleShot(0, self.open_import)          # seguir directo con las carpetas

    def choose_project(self):
        start = str(self.project_path.parent) if self.project_path else self._default_project_dir()
        f, _ = QFileDialog.getOpenFileName(self, "Abrir proyecto", start,
                                           f"Proyectos de SincroClap (*{projmod.EXT});;Todos los archivos (*)")
        if f:
            self.open_project(f)

    def open_project(self, path, ask: bool = True):
        if ask and not self._confirm_discard("abrir otro"):
            return
        path = Path(path)
        try:
            data = projmod.load(path)
        except projmod.ProjectError as e:
            QMessageBox.warning(self, "Abrir proyecto", str(e))
            return
        self._loading_project = True
        try:
            self.preview.release()
            self._apply_project_settings(data["settings"])
            for z, p in ((self.vzone, data["video"]), (self.azone, data["audio"])):
                z.blockSignals(True); z.set_path(p); z.blockSignals(False)
            self.job = None
            self._unsaved = False
            self._fill_rows([])
            self._proj_files = data["files"]
        finally:
            self._loading_project = False
        self.project_path = path
        self._proj_dirty = False
        self._remember_project(path)
        self._update_title()
        self._update_info()
        self._ready()
        missing = [k for k, p in (("video", data["video"]), ("audio", data["audio"])) if p and not Path(p).is_dir()]
        if self.vzone.path or self.azone.path:
            self.load_list()
        else:
            self._proj_files = None
        self.status.setText(f"Proyecto «{path.stem}» abierto."
                            + (f" No se encuentra la carpeta de {' ni la de '.join(missing)}: elegila de nuevo."
                               if missing else ""))

    def save_project(self) -> bool:
        if self.project_path is None:
            return self.save_project_as()
        return self._write_project(self.project_path)

    def save_project_as(self) -> bool:
        cur = self.project_path
        name = cur.stem if cur else (self.name.text().strip() or (Path(self.vzone.path).name if self.vzone.path else ""))
        folder = str(cur.parent) if cur else self._default_project_dir()
        dlg = ProjectDialog(self, "Guardar proyecto como", "Guardar", name, folder)
        if dlg.exec() != QDialog.Accepted:
            return False
        return self._write_project(dlg.path)

    def _default_project_dir(self) -> str:
        if self.vzone.path and Path(self.vzone.path).is_dir():
            return str(Path(self.vzone.path).parent)
        d = self.settings.value("carpeta_proyectos", "", str)
        return d if d and Path(d).is_dir() else str(Path.home())

    def _write_project(self, path: Path) -> bool:
        try:
            projmod.save(path, video=self.vzone.path, audio=self.azone.path, settings=self._project_settings(),
                         rows=self.rows, last_output=str(self.job.out_dir) if self.job else None)
        except OSError as e:
            QMessageBox.warning(self, "Guardar proyecto", f"No se pudo guardar el proyecto:\n{e}")
            return False
        self.project_path = Path(path)
        self._proj_dirty = False
        self.settings.setValue("carpeta_proyectos", str(Path(path).parent))
        self._remember_project(Path(path))
        self._update_title()
        self.status.setText(f"Proyecto guardado: {path}")
        return True

    def _apply_project_files(self, rows: list):
        """Clasificación guardada en el proyecto (valoración, claqueta, mic, prefijo, nombres pendientes)."""
        files, self._proj_files = self._proj_files, None
        if not files:
            return
        for r in rows:
            vid = is_video(r)
            folder = self.vzone.path if vid else self.azone.path
            info = row_info(r)
            try:
                key = str(info.path.relative_to(folder)) if folder else info.name
            except ValueError:
                key = str(info.path)
            e = files["video" if vid else "audio"].get(key)
            if not e:
                continue
            if e["rating"]:
                r.rating = e["rating"]
            if e["slate"] is not None:
                r.slate = e["slate"]
            if e["mic"] and not vid:
                r.info.mic = e["mic"]
            if e["prefix"]:
                r.prefix = e["prefix"]
            if e["pending"] and e["pending"] != info.name:
                r.pending_name = e["pending"]
            if e.get("clap") is not None:
                set_clap_mark(r, e["clap"])
            if vid and e.get("color"):
                r.video.gamma, r.video.colorspace, r.video.color_src = e["color"][0], e["color"][1], "manual"

    def closeEvent(self, e):
        if not self._confirm_discard("salir"):
            e.ignore()
            return
        self.preview.release()
        super().closeEvent(e)

    # ------------------------------------------------------------------ lista de archivos
    def load_list(self):
        if self.worker and self.worker.isRunning():
            return
        if self.loader and self.loader.isRunning():
            self._reload_pending = True       # se vuelve a leer al terminar la lectura en curso
            return
        self._reload_pending = False
        v = self.vzone.path if self.vzone.path and Path(self.vzone.path).is_dir() else None
        a = self.azone.path if self.azone.path and Path(self.azone.path).is_dir() else None
        if not v and not a:
            return
        if any(getattr(r, "pending_name", None) for r in self.rows):
            if QMessageBox.question(self, "Cambios sin guardar",
                                    "Hay nombres nuevos sin guardar. ¿Descartarlos y cargar la carpeta?") != QMessageBox.Yes:
                return
        self.list_info.setText("Leyendo archivos…")
        self.loader = LoadWorker(v, a)
        self.loader.done.connect(self.on_loaded)
        self.loader.failed.connect(lambda m: self.list_info.setText(f"No se pudo leer la carpeta: {m}"))
        self.loader.start()

    def on_loaded(self, videos, audios):
        if getattr(self, "_reload_pending", False):
            self._reload_pending = False
            QTimer.singleShot(0, self.load_list)
            return
        self.preview.release()
        self.preview.result = None
        self.job = None
        old = {row_path(r): r for r in self.rows}
        rows = [SyncResult(video=v) for v in videos] + [AudioRow(info=a) for a in audios]
        saved = catalog.load([row_path(r) for r in rows])
        for r in rows:
            p = row_path(r)
            src = old.get(p) or None
            if p in saved:
                r.rating = saved[p]["rating"]
                r.slate = saved[p]["slate"]
                r.prefix = saved[p].get("prefix")
                if saved[p].get("clap") is not None:
                    set_clap_mark(r, saved[p]["clap"])
                if is_video(r) and saved[p].get("color"):
                    g, cs = saved[p]["color"]
                    r.video.gamma, r.video.colorspace, r.video.color_src = g, cs, "manual"
                if not is_video(r) and saved[p].get("mic"):
                    r.info.mic = saved[p]["mic"]
            if src is not None:            # lo editado en esta sesión manda
                r.rating = src.rating or r.rating
                r.slate = src.slate or r.slate
                if src.prefix and disk_prefix(src) == src.prefix:
                    r.prefix = src.prefix
                if hasattr(src, "clap_mark"):
                    set_clap_mark(r, src.clap_mark)
                if is_video(r) and src.video.color_src == "manual":
                    r.video.gamma, r.video.colorspace, r.video.color_src = (src.video.gamma, src.video.colorspace,
                                                                            "manual")
                if not is_video(r) and src.info.mic:
                    r.info.mic = src.info.mic
            r.prefix_disk = disk_prefix(r)
        if self._proj_files is not None:
            self._apply_project_files(rows)
        for b in (self.open_report, self.open_folder, self.reexport):
            b.setEnabled(False)
        self._fill_rows(rows)
        self.rename_btn.setEnabled(any(r.slate is not None and r.slate.scene and r.slate.take for r in rows))
        n_saved = sum(1 for r in rows if row_path(r) in saved)
        self.summary.setText(f"{len(videos)} videos · {len(audios)} audios" +
                             (f" · {n_saved} con clasificación guardada" if n_saved else ""))
        self._update_save()

    def _links(self, rows) -> dict:
        """{id(fila de video): [filas de audio vinculadas]}: los audios sincronizados con el video (y sus pistas
        y grabadores extra) o, si todavía no se sincronizó, los que tienen su misma escena / plano / toma."""
        by_path = {row_info(r).path: r for r in rows if not is_video(r)}
        vids = [r for r in rows if is_video(r)]
        links: dict = {}
        taken: set = set()
        for v in vids:
            if v.analyzed and v.audio is not None and v.offset is not None:
                for m in list(v.audio.members) + [m for e in v.extras for m in e.audio.members]:
                    a = by_path.get(m.path)
                    if a is not None and id(a) not in taken:
                        links.setdefault(id(v), []).append(a)
                        taken.add(id(a))
        by_key: dict = {}
        for a in by_path.values():
            k = slate_key(a.slate)
            if k:
                by_key.setdefault(k, []).append(a)
        for v in vids:
            if id(v) in links:
                continue
            for a in sorted(by_key.get(slate_key(v.slate), []), key=lambda a: mic_key(a.info)):
                if id(a) not in taken:
                    links.setdefault(id(v), []).append(a)
                    taken.add(id(a))
        return links

    def _manual_pairs(self) -> dict:
        """Videos y audios con la misma escena / plano / toma: verificados a mano como la misma toma."""
        audios: dict = {}
        for r in self.rows:
            k = slate_key(r.slate) if not is_video(r) else None
            if k:
                audios.setdefault(k, []).append(r.info.path)
        return {r.video.path: audios[slate_key(r.slate)] for r in self.rows
                if is_video(r) and slate_key(r.slate) in audios}

    def _preferred_pairs(self) -> dict:
        """Video y audio con la misma escena / plano / toma en el nombre del archivo (o en la clasificación).
        No se fuerza: en la búsqueda por forma de onda ese audio se prueba primero y se prefiere si coincide."""
        audios: dict = {}
        for r in self.rows:
            if not is_video(r):
                k = slate_key(r.slate) or slate_key(slate_from_filename(r.info.path.stem))
                if k:
                    audios.setdefault(k, []).append(r.info.path)
        out = {}
        for r in self.rows:
            if is_video(r):
                k = slate_key(r.slate) or slate_key(slate_from_filename(r.video.path.stem))
                if k in audios:
                    out[r.video.path] = audios[k]
        return out

    def _selected_rows(self, r) -> list:
        """Si la fila editada está dentro de una selección de varias filas, el cambio va a todas."""
        sel = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        rows = [self.rows[i] for i in sel if i < len(self.rows)]
        return rows if (len(rows) > 1 and r in rows) else [r]

    def _apply_filter(self, *_):
        k = self.show_kind.currentData()
        for i, r in enumerate(self.rows):
            self.table.setRowHidden(i, (k == "video" and not is_video(r)) or (k == "audio" and is_video(r)))

    def _checks(self):
        return (("f_fcp", self.f_fcp), ("f_ppro", self.f_ppro), ("mt_group", self.mt_group),
                ("mt_extra2", self.mt_extra))      # clave nueva: ahora viene desactivado por defecto

    def _ready(self, *_):
        if not self.vzone.path:
            self.status.setText("Elegí las carpetas en Archivo → Importar… Para sincronizar hacen falta video y audio; "
                                "para solo ordenar, alcanza con la de video.")
        elif not self.azone.path:
            self.status.setText("Listo para ordenar. Para sincronizar, agregá la carpeta de audio en Archivo → Importar…")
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

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "subtitle"):
            self.subtitle.setVisible(self.height() >= 860)     # en pantallas bajas, más lugar para el monitor
        if hasattr(self, "_fit_timer"):
            self._fit_timer.start()

    def _fit_preview(self):
        if QApplication.mouseButtons() != Qt.NoButton:   # todavía arrastrando el borde o un divisor
            self._fit_timer.start()
            return
        ideal = self.preview.ideal_width()
        if not ideal:
            return
        sizes = self.hsplit.sizes()
        total = sum(sizes)
        self.preview._adapt(ideal)                  # controles al tamaño de la imagen
        # El panel mide lo mismo que la imagen (crece o se achica), sin dejar la lista más angosta que 360 px.
        # El alto del video no depende del ancho del panel, así que el resultado es siempre el mismo.
        pmin = self.preview.min_width()
        want = max(ideal, pmin)
        want = min(want, total - max(360, self.table.minimumSizeHint().width()))
        want = max(want, pmin)
        if abs(sizes[1] - want) > 10:                 # diferencias chicas no se corrigen (evita oscilar)
            self.hsplit.setSizes([total - want, want])
            self._fit_rounds = getattr(self, "_fit_rounds", 0) + 1
            if self._fit_rounds < 4:                 # revisar una vez más cuando el monitor termine de acomodarse
                self._fit_timer.start()
        else:
            self._fit_rounds = 0

    def goto_clip(self, step: int):
        """Clip anterior / siguiente de la lista (solo las filas visibles con el filtro actual)."""
        vis = [i for i in range(len(self.rows)) if not self.table.isRowHidden(i)]
        if not vis:
            return
        cur = self.table.currentRow()
        if cur < 0:
            i = vis[0] if step > 0 else vis[-1]
        else:
            nxt = [i for i in vis if (i > cur if step > 0 else i < cur)]
            if not nxt:
                return
            i = nxt[0] if step > 0 else nxt[-1]
        self.table.setCurrentCell(i, C_NAME)
        self.table.scrollToItem(self.table.item(i, C_NAME))

    def reveal_row(self, r):
        from .reveal import reveal
        if not reveal(row_path(r)):
            QMessageBox.information(self, "Abrir", f"No se pudo abrir la carpeta de:\n{row_path(r)}")

    def _update_info(self, *_):
        none = "<span style='color:#6b6a66'>sin elegir — Archivo → Importar…</span>"
        self.info_video.setText(self.vzone.path or none)
        self.info_audio.setText(self.azone.path or (none if self.mode.currentData() != "order"
                                                    else "<span style='color:#6b6a66'>no hace falta para ordenar</span>"))
        parts = [self.mode.currentText(),
                 "línea de tiempo: " + (self.name.text().strip() or "Sincro + carpeta de video"),
                 f"claqueta en {self.secs.value():g} s",
                 "guardar en: " + (self.out.text().strip() or "carpeta nueva junto a la de video")]
        self.info_cfg.setText("  ·  ".join(parts))
        self.info_video.setToolTip(self.vzone.path); self.info_audio.setToolTip(self.azone.path)

    def open_import(self):
        dlg = ImportDialog(self, self.vzone.path, self.azone.path)
        if dlg.exec() != QDialog.Accepted:
            return
        v, a = dlg.vzone.path, dlg.azone.path
        if v == self.vzone.path and a == self.azone.path:
            return
        for z, p in ((self.vzone, v), (self.azone, a)):
            z.blockSignals(True); z.set_path(p); z.blockSignals(False)
        self.settings.setValue("video", v); self.settings.setValue("audio", a)
        self._update_info(); self._mark_project(); self._ready()
        if v or a:
            self.load_list()
        else:
            self._fill_rows([])

    def open_project_settings(self):
        dlg = ProjectSettingsDialog(self)
        if dlg.exec() == QDialog.Accepted:
            dlg.apply()
            self.status.setText("Ajustes del proyecto guardados.")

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
        if any(getattr(r, "pending_name", None) for r in self.rows):
            QMessageBox.information(self, "Cambios sin guardar",
                                    "Hay nombres nuevos sin aplicar. Tocá «Guardar cambios» antes de continuar.")
            return
        s.skip_slate = {r.video.path for r in self.rows if is_video(r) and r.slate is not None
                        and r.slate.source == "manual" and r.slate.scene and r.slate.take}
        s.manual_pairs = {} if order_only else self._manual_pairs()
        s.preferred_pairs = {} if order_only else self._preferred_pairs()
        s.mics = {r.info.path: r.info.mic for r in self.rows if not is_video(r) and r.info.mic}
        s.manual_claps = {r.video.path: r.clap_mark for r in self.rows
                          if is_video(r) and getattr(r, "clap_mark", None) is not None}
        s.manual_audio_claps = {r.info.path: r.clap_mark for r in self.rows
                                if not is_video(r) and getattr(r, "clap_mark", None) is not None}
        self.preview.release()
        self.summary.setText("")
        self.open_report.setEnabled(False); self.open_folder.setEnabled(False); self.reexport.setEnabled(False)
        self.rename_btn.setEnabled(False); self.undo_btn.setVisible(False)
        self.worker = Worker(v, a, out, s, self.name.text().strip() or None, self.inc.isChecked(), formats,
                             action != "sync")
        self.worker.progress.connect(self.on_progress)
        self.worker.done.connect(self.on_done)
        self.worker.failed.connect(self.on_failed)
        self._set_running(True, action)
        self.save_btn.setEnabled(False)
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
        old = {row_path(r): r for r in self.rows}
        res = job.run.results
        for r in res:                         # conservar lo clasificado antes de analizar
            o = old.get(r.video.path)
            if o is not None:
                r.rating = o.rating
                r.prefix, r.prefix_disk = o.prefix, o.prefix_disk
                if getattr(o, "clap_mark", None) is not None:
                    set_clap_mark(r, o.clap_mark)
                if o.video.color_src == "manual":
                    r.video.gamma, r.video.colorspace, r.video.color_src = o.video.gamma, o.video.colorspace, "manual"
                if o.slate is not None and (o.slate.source == "manual" or r.slate is None):
                    r.slate = o.slate
        audio_rows = []
        seen = set()
        for g in job.run.audios:              # mismas pistas que usa la línea de tiempo
            for m in g.members:
                o = old.get(m.path)
                audio_rows.append(AudioRow(info=m, rating=o.rating if o else None, slate=o.slate if o else None,
                                           prefix=o.prefix if o else None, prefix_disk=o.prefix_disk if o else None,
                                           clap_mark=getattr(o, "clap_mark", None) if o else None))
                seen.add(m.path)
        audio_rows += [r for r in self.rows if not is_video(r) and r.info.path not in seen]
        try:
            export(job)                       # con valoraciones y escenas manuales incluidas
        except Exception:
            pass
        catalog.save(res + audio_rows)
        self._fill_rows(res + audio_rows)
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
        self._notify_done(job, n_ok, n_rev, n_fail, n_sl)

    def _notify_done(self, job: JobOutput, n_ok: int, n_rev: int, n_fail: int, n_sl: int):
        """Aviso de proceso completado (con los avisos del análisis, si los hubo)."""
        what = {"order": "Ordenar"}.get(job.settings.mode, "Sincronizar y ordenar" if job.options.by_scene
                                        else "Sincronizar")
        if job.settings.mode == "order":
            lines = [f"{len(job.run.results)} videos ordenados · {n_sl} con escena / plano / toma identificados."]
        else:
            lines = [f"✓ {n_ok} sincronizados OK", f"? {n_rev} para revisar", f"✕ {n_fail} sin sincronizar"]
        if job.files:
            lines += ["", "Se generó: " + ", ".join(p.name for p in job.files)]
        if job.run.warnings:
            lines += ["", "Avisos:"] + [f"• {w}" for w in job.run.warnings]
        QApplication.beep()
        self.activateWindow()
        box = QMessageBox(QMessageBox.Warning if job.run.warnings else QMessageBox.Information,
                          "Completado", f"{what}: completado.", parent=self)
        box.setInformativeText("\n".join(lines))
        box.addButton("Aceptar", QMessageBox.AcceptRole)
        box.exec()

    def _status_done(self, job: JobOutput):
        made = [p.name for p in job.files]
        self.status.setText(("Listo. Se generó: " + ", ".join(made) + ". Las instrucciones para importar están en el informe.")
                            if made else "Listo, pero no hubo clips para exportar.")

    # ------------------------------------------------------------------ tabla
    def _fill_rows(self, rows):
        order = {"revisar": 0, "fallo": 1, "ok": 2}

        def key(r):
            if is_video(r):
                st = order.get(r.status, 3) if (r.analyzed and self.job and self.job.settings.mode != "order") else 3
                sk = r.slate.sort_key() if (r.slate is not None and not r.slate.empty) else (True,)
                return (0, st, sk, r.video.name.lower())
            return (1, 0, (True,), r.info.name.lower())

        # Los audios vinculados a un video van siempre debajo de él, también al ordenar por columnas:
        # se ordenan los videos (y los audios sueltos) y cada video arrastra a sus audios.
        links = self._links(rows)
        self._linked_ids = {id(a) for lst in links.values() for a in lst}
        units = [r for r in rows if is_video(r) or id(r) not in self._linked_ids]
        if getattr(self, "_sort", None):
            col, asc = self._sort
            filled = [r for r in units if self._sort_value(r, col) is not None]
            empty = [r for r in units if self._sort_value(r, col) is None]
            filled.sort(key=lambda r: self._sort_value(r, col), reverse=not asc)
            units = filled + sorted(empty, key=key)     # los vacíos siempre al final
        else:
            units = sorted(units, key=key)
        self.rows = []
        for u in units:
            self.rows.append(u)
            self.rows.extend(links.get(id(u), []))
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            self._fill_row(i, r)
        self.table.blockSignals(False)
        self._apply_filter()
        self._update_check_header()
        analyzed = any(is_video(r) and r.analyzed for r in self.rows)
        sync_cols = analyzed and not (self.job and self.job.settings.mode == "order")
        for c in (C_STATE, C_AUDIO, C_METHOD, C_OFF, C_CONF):
            self.table.setColumnHidden(c, not sync_cols)
        nv = sum(is_video(r) for r in self.rows)
        npairs = len(self._manual_pairs())
        self.list_info.setText((f" · {npairs} tomas emparejadas a mano" if npairs else "")
                               + "  —  doble clic para editar · Ctrl/Shift + clic para varias filas · "
                               "clic en un título de columna para ordenar")
        self._update_save()

    def _cell(self, text, editable=False, color=None, tip=None, bold=False):
        it = QTableWidgetItem(text)
        if not editable:
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        if color:
            it.setForeground(QColor(color))
        if tip:
            it.setToolTip(tip)
        if bold:
            f = QFont(); f.setBold(True); it.setFont(f)
        return it

    def _fill_row(self, i, r):
        t = self.table
        info = row_info(r)
        vid = is_video(r)
        chk = QTableWidgetItem()
        chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        chk.setCheckState(Qt.Checked if getattr(r, "_checked", False) else Qt.Unchecked)
        t.setItem(i, C_CHK, chk)
        linked = id(r) in getattr(self, "_linked_ids", set())
        t.setItem(i, C_TYPE, self._cell("🎬 Video" if vid else ("   ↳ 🎙 Audio" if linked else "🎙 Audio"),
                                        color="#9c9a94",
                                        tip="Audio vinculado al video de arriba" if linked else None))
        pend = getattr(r, "pending_name", None)
        t.setItem(i, C_NAME, self._cell(pend or info.name, editable=True,
                                         color=STATUS_COLOR["revisar"] if pend else None,
                                         tip=("Nombre nuevo pendiente: se aplica con «Guardar cambios».\nActual: " + info.name)
                                         if pend else "Doble clic para cambiar el nombre", bold=bool(pend)))
        ob = QPushButton("📂"); ob.setObjectName("openSmall")
        ob.setToolTip("Abrir la carpeta que contiene el archivo, con el archivo seleccionado")
        ob.setCursor(Qt.PointingHandCursor)
        ob.clicked.connect(lambda _=False, r=r: self.reveal_row(r))
        cellw = QWidget(); cl = QHBoxLayout(cellw); cl.setContentsMargins(0, 0, 0, 0); cl.addStretch(1); cl.addWidget(ob)
        cl.addStretch(1)
        t.setCellWidget(i, C_OPEN, cellw)
        pre = getattr(r, "prefix", None)
        t.setItem(i, C_PRE, self._cell(pre or "", editable=True,
                                       color=STATUS_COLOR["revisar"] if (pre or None) != getattr(r, "prefix_disk", None)
                                       else "#c9b8f0", tip="Doble clic para escribir el prefijo (hasta 10 caracteres)"))
        t.setCellWidget(i, C_RATE, self._rating_combo(r))
        sl = r.slate
        for c, k in SLATE_COLS.items():
            t.setItem(i, c, self._cell((getattr(sl, k) or "") if sl else "", editable=True,
                                       color=STATUS_COLOR["revisar"] if (sl is not None and sl.review) else None,
                                       tip="Doble clic para corregir"))
        if vid:
            how = {"metadatos": "según los metadatos del archivo", "manual": "puesto a mano"}.get(info.color_src or "", "")
            for c, v in ((C_GAM, info.gamma), (C_CS, info.colorspace)):
                t.setItem(i, c, self._cell(v or "", color="#c9b8f0" if info.color_src == "manual" else None,
                                           tip=(f"{v}: {how}" if v else "Sin dato: elegilo en la barra de arriba")))
        else:
            for c in (C_GAM, C_CS):
                t.setItem(i, c, self._cell(""))
        if vid:
            t.setItem(i, C_MIC, self._cell(""))
            t.removeCellWidget(i, C_MIC)
        else:
            t.setItem(i, C_MIC, self._cell(""))
            t.setCellWidget(i, C_MIC, self._mic_combo(r))
        src = (sl.source + (" · revisar" if sl.review else "")) if sl else ""
        t.setItem(i, C_SRC, self._cell(src, tip="\n".join(f"{k}: {v}" for k, v in sl.detail.items()) if sl else None))
        dur = float(info.duration or 0)
        t.setItem(i, C_DUR, self._cell(f"{int(dur // 60)}:{dur % 60:05.2f}"))
        if vid and r.analyzed:
            sync = r.method != "sin-sincro"
            t.setItem(i, C_STATE, self._cell(STATUS_LABEL[r.status] if sync else "—",
                                             color=STATUS_COLOR[r.status] if sync else None, bold=sync,
                                             tip=" ".join(r.notes) or None))
            aname = r.audio.name if r.audio else "—"
            if r.extras:
                aname += "  + " + ", ".join(e.audio.name for e in r.extras)
            t.setItem(i, C_AUDIO, self._cell(aname))
            t.setItem(i, C_METHOD, self._cell(METHOD_LABEL.get(r.method, r.method)))
            t.setItem(i, C_OFF, self._cell("—" if r.offset is None else f"{r.offset:+.4f} s ({r.offset_frames:+.1f} fr)"))
            t.setItem(i, C_CONF, self._cell("—" if r.method in ("sin-sincro", "none", "error")
                                            else f"{int(round(r.confidence * 100))} %"))
        else:
            for c in (C_STATE, C_AUDIO, C_METHOD, C_OFF, C_CONF):
                t.setItem(i, c, self._cell(""))

    RATINGS = [(None, "—"), ("buena", "✓ Buena"), ("revisar", "? Revisar"), ("no", "✕ No")]
    RATING_COLOR = {None: "#9c9a94", "buena": "#6fd39f", "revisar": "#f0c065", "no": "#f2a49d"}

    def _rating_combo(self, r) -> QComboBox:
        cb = QComboBox()
        for key, label in self.RATINGS:
            cb.addItem(label, key)
        cb.setCurrentIndex([k for k, _ in self.RATINGS].index(r.rating))
        cb.setStyleSheet(f"QComboBox {{ color: {self.RATING_COLOR[r.rating]}; padding: 2px 6px; }}")
        cb.setToolTip("Marcá el archivo como bueno, para revisar o descartado (no).\n"
                      "Al exportar podés filtrar las tomas por valoración.")
        cb.currentIndexChanged.connect(lambda _i, r=r, cb=cb: self.set_rating(r, cb.currentData()))
        return cb

    def _mic_combo(self, r) -> QComboBox:
        cb = QComboBox()
        cb.setEditable(True)
        cb.addItem("")
        cb.addItems(MIC_PRESETS)
        if r.info.mic and r.info.mic not in MIC_PRESETS:
            cb.addItem(r.info.mic)
        cb.setCurrentText(r.info.mic or "")
        cb.lineEdit().setPlaceholderText("—")
        cb.setToolTip("Micrófono o pista: ordena las pistas en la línea de tiempo y se usa al renombrar.\n"
                      "Se puede escribir uno propio. Con varias filas seleccionadas, se aplica a todas.")
        cb.currentTextChanged.connect(lambda txt, r=r: self.set_mic(r, txt))
        return cb

    def set_mic(self, r, mic):
        mic = (mic or "").strip() or None
        for x in self._selected_rows(r):
            if is_video(x) or x.info.mic == mic:
                continue
            x.info.mic = mic
            if x is not r and x in self.rows:
                cb = self.table.cellWidget(self.rows.index(x), C_MIC)
                if cb is not None:
                    cb.blockSignals(True); cb.setCurrentText(mic or ""); cb.blockSignals(False)
        r.info.mic = mic
        self._dirty()

    def _dirty(self):
        self._mark_project()
        if self.job:
            self.reexport.setText("Exportar… ●")
        self._update_save(force=True)

    def _update_save(self, force=False):
        pend = sum(1 for r in self.rows if getattr(r, "pending_name", None))
        if force:
            self._unsaved = True
        unsaved = getattr(self, "_unsaved", False) or pend
        n = sum(1 for r in self.rows if getattr(r, "_checked", False))
        self.save_btn.setEnabled(bool(self.rows))
        txt = "Aplicar cambios"
        if n:
            txt += f" ({n} tildado{'s' if n != 1 else ''})"
        if pend:
            txt += f" · {pend} nombre{'s' if pend != 1 else ''}"
        elif unsaved:
            txt += " ●"
        self.save_btn.setText(txt)

    def set_rating(self, r, rating, _multi=True):
        if _multi:
            for x in self._selected_rows(r):
                if x is not r:
                    self.set_rating(x, rating, _multi=False)
        r.rating = rating
        if r in self.rows:
            cb = self.table.cellWidget(self.rows.index(r), C_RATE)
            if cb is not None and cb.currentData() != rating:
                cb.blockSignals(True)
                cb.setCurrentIndex([k for k, _ in self.RATINGS].index(rating))
                cb.blockSignals(False)
            if cb is not None:
                cb.setStyleSheet(f"QComboBox {{ color: {self.RATING_COLOR[rating]}; padding: 2px 6px; }}")
        if self.preview.result is r:
            self.preview.show_rating(rating)
        self._dirty()

    def _set_slate(self, r, **vals):
        if r.slate is None:
            r.slate = SlateInfo(source="manual", confidence=1.0)
        for k, v in vals.items():
            setattr(r.slate, k, (v or "").strip().upper() or None)
        r.slate.source = "manual"
        r.slate.review = False
        r.slate.confidence = 1.0
        self.rename_btn.setEnabled(any(x.slate is not None and x.slate.scene and x.slate.take
                                       for x in self.rows))
        if r in self.rows:
            self.table.blockSignals(True)
            self._fill_row(self.rows.index(r), r)
            self.table.blockSignals(False)
        self._dirty()

    def on_item_changed(self, it: QTableWidgetItem):
        col, row = it.column(), it.row()
        if row >= len(self.rows):
            return
        r = self.rows[row]
        if col == C_CHK:
            on = it.checkState() == Qt.Checked
            targets = self._selected_rows(r)
            self.table.blockSignals(True)
            for x in targets:
                x._checked = on
                if x is not r and x in self.rows:
                    c = self.table.item(self.rows.index(x), C_CHK)
                    if c is not None:
                        c.setCheckState(Qt.Checked if on else Qt.Unchecked)
            self.table.blockSignals(False)
            self._update_check_header()
            return
        if col == C_PRE:
            text = it.text().strip()
            if text and not renamer.PREFIX_RE.match(text):
                QMessageBox.information(self, "Prefijo inválido",
                                        "El prefijo puede tener hasta 10 caracteres: letras, números, "
                                        "punto, guion medio y guion bajo.")
                self.table.blockSignals(True); self._fill_row(row, r); self.table.blockSignals(False)
                return
            self.set_prefix(self._selected_rows(r), text or None)
            return
        if col in SLATE_COLS:
            text = it.text()            # la celda se recrea al actualizar la fila: leer antes
            for x in self._selected_rows(r):
                self._set_slate(x, **{SLATE_COLS[col]: text})
                if self.preview.result is x:
                    self.preview._fill_slate()
        elif col == C_NAME:
            info = row_info(r)
            text = it.text().strip()
            if text and not text.lower().endswith(info.path.suffix.lower()):
                text += info.path.suffix
            if text and r.prefix:          # el prefijo se mantiene aunque se escriba otro nombre
                stem, ext = text[: -len(info.path.suffix)] if info.path.suffix else text, info.path.suffix
                if not stem.startswith(renamer.join_prefix(r.prefix, "")):
                    text = renamer.join_prefix(r.prefix, renamer.strip_prefix(stem, r.prefix_disk)) + ext
            r.pending_name = text if (text and text != info.name) else None
            self.table.blockSignals(True)
            self._fill_row(row, r)
            self.table.blockSignals(False)
            self._update_save()

    # ------------------------------------------------------------------ prefijo
    @staticmethod
    def _nat(v):
        return tuple((0, int(t), "") if t.isdigit() else (1, 0, t.lower()) for t in re.split(r"(\d+)", str(v)) if t)

    def _sort_value(self, r, col):
        """Valor para ordenar por la columna (None = vacío: va al final)."""
        info = row_info(r)
        vid = is_video(r)
        sl = r.slate
        if col == C_TYPE:
            return 0 if vid else 1
        if col == C_NAME:
            return self._nat(getattr(r, "pending_name", None) or info.name)
        if col == C_OPEN:
            return self._nat(str(info.path.parent))
        if col == C_PRE:
            return getattr(r, "prefix", None) and self._nat(r.prefix)
        if col == C_RATE:
            return {"buena": 0, "revisar": 1, "no": 2}.get(r.rating)
        if col in SLATE_COLS:
            v = getattr(sl, SLATE_COLS[col]) if sl else None
            return self._nat(v) if v else None
        if col == C_GAM:
            return info.gamma or None
        if col == C_CS:
            return info.colorspace or None
        if col == C_MIC:
            return None if vid else (info.mic or None)
        if col == C_SRC:
            return sl.source if sl else None
        if col == C_DUR:
            return float(info.duration or 0)
        if not (vid and r.analyzed):
            return None
        if col == C_STATE:
            return {"ok": 0, "revisar": 1, "fallo": 2}.get(r.status, 3)
        if col == C_AUDIO:
            return self._nat(r.audio.name) if r.audio else None
        if col == C_METHOD:
            return METHOD_LABEL.get(r.method, r.method)
        if col == C_OFF:
            return r.offset
        if col == C_CONF:
            return r.confidence
        return None

    def _header_clicked(self, col):
        if col not in (C_CHK, C_OPEN) or col == C_OPEN:
            # Ordenar por la columna, como el Explorador: un clic ascendente, otro descendente
            cur = getattr(self, "_sort", None)
            asc = not (cur and cur[0] == col and cur[1])
            self._sort = (col, asc)
            hh = self.table.horizontalHeader()
            hh.setSortIndicatorShown(True)
            hh.setSortIndicator(col, Qt.AscendingOrder if asc else Qt.DescendingOrder)
            cur_row = self.preview.result
            self._fill_rows(self.rows)
            if cur_row in self.rows:
                self.table.blockSignals(True)
                self.table.setCurrentCell(self.rows.index(cur_row), C_NAME)
                self.table.blockSignals(False)
            return
        vis = [r for i, r in enumerate(self.rows) if not self.table.isRowHidden(i)]
        on = not (vis and all(getattr(r, "_checked", False) for r in vis))
        self.table.blockSignals(True)
        for i, r in enumerate(self.rows):
            if not self.table.isRowHidden(i):
                r._checked = on
                self.table.item(i, C_CHK).setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.table.blockSignals(False)
        self._update_check_header()

    def _update_check_header(self):
        n = sum(1 for r in self.rows if getattr(r, "_checked", False))
        self.table.horizontalHeaderItem(C_CHK).setText("☑" if n and n == len(self.rows) else ("◩" if n else "☐"))
        self._update_save()

    def _prefix_targets(self) -> list:
        """Los tildados (visibles); si no hay, las filas seleccionadas."""
        checked = [r for i, r in enumerate(self.rows) if getattr(r, "_checked", False) and not self.table.isRowHidden(i)]
        if checked:
            return checked
        sel = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        if not sel and self.table.currentRow() >= 0:
            sel = [self.table.currentRow()]
        return [self.rows[i] for i in sel if i < len(self.rows)]

    def apply_prefix(self, text: str):
        text = (text or "").strip()
        if text and not renamer.PREFIX_RE.match(text):
            QMessageBox.information(self, "Prefijo inválido", "El prefijo puede tener hasta 10 caracteres: letras, "
                                    "números, punto, guion medio y guion bajo.")
            return
        rows = self._prefix_targets()
        if not rows:
            QMessageBox.information(self, "Prefijo", "Tildá los archivos en la primera columna "
                                    "(o seleccioná filas) para ponerles el prefijo.")
            return
        if not text and not any(getattr(r, "prefix", None) for r in rows):
            return
        self.set_prefix(rows, text or None)
        n = len(rows)
        self.status.setText((f"Prefijo «{text}» puesto a {n} archivo{'s' if n != 1 else ''}" if text
                             else f"Prefijo quitado de {n} archivo{'s' if n != 1 else ''}")
                            + ". Tocá «Guardar cambios» para aplicarlo a los archivos.")

    def set_prefix(self, rows: list, prefix):
        """Cambia el prefijo de las filas: el nombre nuevo queda pendiente hasta «Guardar cambios»."""
        for r in rows:
            info = row_info(r)
            ext = info.path.suffix
            cur = getattr(r, "pending_name", None) or info.name
            stem = cur[: -len(ext)] if ext and cur.lower().endswith(ext.lower()) else cur
            core = renamer.strip_prefix(stem, r.prefix, r.prefix_disk)
            r.prefix = prefix
            new = renamer.join_prefix(prefix, core) + ext
            r.pending_name = new if new != info.name else None
        self.table.blockSignals(True)
        for r in rows:
            if r in self.rows:
                self._fill_row(self.rows.index(r), r)
        self.table.blockSignals(False)
        self._dirty()

    def _prefix_map(self) -> dict:
        return {row_path(r): (r.prefix, r.prefix_disk) for r in self.rows if r.prefix or r.prefix_disk}

    def _after_rename(self):
        """Tras renombrar o deshacer: qué prefijo tiene cada archivo en disco y qué nombres quedan pendientes."""
        for r in self.rows:
            r.prefix_disk = disk_prefix(r)
            pend = getattr(r, "pending_name", None)
            if pend and pend == row_path(r).name:
                r.pending_name = None

    def on_preview_slate(self, r, scene, shot, take):
        self._set_slate(r, scene=scene, shot=shot, take=take)

    def on_row_selected(self, row, _col, prev_row, _pc):
        if row < 0 or row >= len(self.rows) or row == prev_row:
            return
        r = self.rows[row]
        if self.preview.result is r:
            return
        if is_video(r):
            if r.video.error is None and r.video.has_video:
                self.preview.load(r)
        elif r.info.error is None:
            self.preview.load_audio(r)

    # ------------------------------------------------------------------ guardar / renombrar
    def _apply_renames(self, items):
        """Renombra en disco, actualiza clasificación guardada y líneas de tiempo."""
        current = self.preview.result
        self.preview.release()
        log_dir = self.job.out_dir if self.job else Path(self.vzone.path or self.azone.path) / "SincroClap_registros"
        done, errors, log = renamer.apply(items, log_dir)
        for it in done:
            catalog.rename_entry(it.src, it.dst)
        renamed = {it.dst for it in done}
        for r in self.rows:                  # un nombre recién aplicado reemplaza al pendiente
            if row_path(r) in renamed:
                r.pending_name = None
        self._after_rename()
        if self.job:
            try:
                export(self.job)        # las líneas de tiempo apuntan ahora a los nombres nuevos
            except Exception as e:
                errors.append((None, f"No se pudieron regenerar las líneas de tiempo: {e}"))
        if done:
            self.last_rename_log = log
            self.undo_btn.setVisible(True)
        return done, errors, current

    def do_apply(self):
        """«Aplicar cambios»: lo elegido en la barra va a los tildados (o a las filas seleccionadas); después se
        aplican los nombres nuevos y se guarda la clasificación."""
        rate = self.b_rate.currentData()
        sc, sh, tk = (e.text().strip() for e in (self.b_sc, self.b_sh, self.b_tk))
        pre = self.prefix_edit.text().strip()
        gam, cs = self.b_gam.currentData(), self.b_cs.currentData()
        bulk = rate != "keep" or sc or sh or tk or pre or gam != "keep" or cs != "keep"
        if bulk:
            rows = self._prefix_targets()
            if not rows:
                QMessageBox.information(self, "Aplicar cambios", "Tildá los archivos en la primera columna "
                                        "(o seleccioná filas) para aplicarles lo elegido en la barra.")
                return
            if pre and not renamer.PREFIX_RE.match(pre):
                QMessageBox.information(self, "Prefijo inválido", "El prefijo puede tener hasta 10 caracteres: "
                                        "letras, números, punto, guion medio y guion bajo.")
                return
            for r in rows:
                if rate != "keep":
                    r.rating = None if rate == "none" else rate
                vals = {k: v for k, v in (("scene", sc), ("shot", sh), ("take", tk)) if v}
                if vals:
                    self._set_slate(r, **vals)
                if is_video(r) and (gam != "keep" or cs != "keep"):
                    info = r.video
                    if gam == "auto":
                        info.gamma = getattr(info, "_gamma_meta", None)
                    elif gam != "keep":
                        info.gamma = gam
                    if cs == "auto":
                        info.colorspace = getattr(info, "_cs_meta", None)
                    elif cs != "keep":
                        info.colorspace = cs
                    meta = (info.gamma, info.colorspace) == (getattr(info, "_gamma_meta", None),
                                                             getattr(info, "_cs_meta", None))
                    info.color_src = ("metadatos" if (info.gamma or info.colorspace) else None) if meta else "manual"
            if pre:
                self.set_prefix(rows, pre)
            self.b_rate.setCurrentIndex(0); self.b_gam.setCurrentIndex(0); self.b_cs.setCurrentIndex(0)
            for e in (self.b_sc, self.b_sh, self.b_tk, self.prefix_edit):
                e.clear()
            self._fill_rows(self.rows)
        self.do_save()

    def do_save(self):
        items = []
        for r in self.rows:
            pend = getattr(r, "pending_name", None)
            if not pend:
                continue
            src = row_path(r)
            if re.search(r'[<>:"/\\|?*]', pend):
                QMessageBox.information(self, "Nombre inválido", f"El nombre «{pend}» tiene caracteres no permitidos "
                                        "(< > : \" / \\ | ? *).")
                return
            dst = src.with_name(pend)
            if dst.exists() or any(x.dst == dst for x in items):
                QMessageBox.information(self, "Nombre repetido", f"Ya existe un archivo llamado «{pend}».")
                return
            items.append(renamer.RenameItem(src, dst, "video" if is_video(r) else "audio", r, False))
        done, errors = [], []
        current = None
        if items:
            done, errors, current = self._apply_renames(items)
            for it in done:
                it.result.pending_name = None
        written = catalog.save(self.rows)
        self._unsaved = False
        self._fill_rows(self.rows)
        if current is not None:
            (self.preview.load if is_video(current) else self.preview.load_audio)(current)
        msg = []
        if items:
            msg.append(f"Se renombraron {len(done)} de {len(items)} archivos.")
        msg.append(f"Clasificación guardada en {len(written)} carpeta{'s' if len(written) != 1 else ''} "
                   f"({catalog.CATALOG_NAME}).")
        if self.job and done:
            msg.append("Las líneas de tiempo se regeneraron con los nombres nuevos.")
        if errors:
            msg.append("\nNo se pudieron renombrar:\n" + "\n".join(
                f"• {it.src.name if it else ''} {e}" for it, e in errors[:12]))
            QMessageBox.warning(self, "Guardar cambios", "\n".join(msg))
        else:
            self.status.setText(" ".join(msg))

    def do_rename(self):
        dlg = RenameDialog(self, [r for r in self.rows if is_video(r)], [r for r in self.rows if not is_video(r)],
                           self._prefix_map())
        if dlg.exec() != QDialog.Accepted:
            return
        done, errors, current = self._apply_renames(dlg.items)
        catalog.save(self.rows)
        self._fill_rows(self.rows)
        if self.job:
            self._status_done(self.job)
        if current is not None:
            (self.preview.load if is_video(current) else self.preview.load_audio)(current)
        msg = f"Se renombraron {len(done)} archivos."
        if self.job:
            msg += " Las líneas de tiempo se regeneraron con los nombres nuevos."
        if errors:
            msg += "\n\nNo se pudieron renombrar:\n" + "\n".join(
                f"• {it.src.name if it else ''} {e}" for it, e in errors[:12])
            QMessageBox.warning(self, "Renombrado", msg)
        else:
            QMessageBox.information(self, "Renombrado", msg)

    def do_undo(self):
        if not self.last_rename_log:
            return
        current = self.preview.result
        self.preview.release()
        ok, errs = renamer.undo(self.last_rename_log, self.rows)
        self._after_rename()
        if self.job:
            try:
                export(self.job)
            except Exception:
                pass
            self._status_done(self.job)
        catalog.save(self.rows)
        self._fill_rows(self.rows)
        if current is not None:
            (self.preview.load if is_video(current) else self.preview.load_audio)(current)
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
        catalog.save(self.rows)
        try:
            export(self.job, ratings=ratings, orders=orders)
        except Exception as e:
            QMessageBox.warning(self, "No se pudo exportar", str(e))
            return
        self.reexport.setText("Exportar…")
        self._status_done(self.job)
        if not self.job.files:
            QMessageBox.information(self, "Exportar", "No hay clips con esa valoración: no se generó ninguna línea de tiempo.")


class ImportDialog(QDialog):
    """Archivo → Importar…: carpeta de video y carpeta de audio (también se pueden arrastrar)."""

    def __init__(self, parent, video: str, audio: str):
        super().__init__(parent)
        self.setWindowTitle("Importar")
        self.setMinimumWidth(760)
        lay = QVBoxLayout(self); lay.setSpacing(12)
        row = QHBoxLayout(); row.setSpacing(12)
        self.vzone = DropZone("🎬  Carpeta de VIDEO", "Elegí o arrastrá acá la carpeta con los clips de cámara")
        self.azone = DropZone("🎙  Carpeta de AUDIO", "Elegí o arrastrá acá la carpeta con los audios del grabador")
        self.vzone.set_path(video); self.azone.set_path(audio)
        for z in (self.vzone, self.azone):
            z.setMinimumHeight(130)
            row.addWidget(z, 1)
        lay.addLayout(row)
        clr = QHBoxLayout()
        b = QPushButton("Quitar audio"); b.setToolTip("Para solo ordenar, alcanza con la carpeta de video")
        b.clicked.connect(lambda: self.azone.set_path(""))
        clr.addStretch(1); clr.addWidget(b)
        lay.addLayout(clr)
        note = QLabel("Para sincronizar hacen falta las dos carpetas; para solo ordenar, alcanza con la de video.")
        note.setObjectName("hint"); note.setWordWrap(True)
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Importar")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class ProjectSettingsDialog(QDialog):
    """Ajustes del proyecto: modo de sincronización, nombre de la línea de tiempo, claqueta y carpeta de salida."""

    def __init__(self, win: "MainWindow"):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Ajustes del proyecto")
        self.setMinimumWidth(720)
        lay = QVBoxLayout(self)
        g = QGridLayout(); g.setHorizontalSpacing(10); g.setVerticalSpacing(10)
        g.addWidget(QLabel("Sincronización"), 0, 0)
        self.mode = QComboBox()
        for i in range(win.mode.count()):
            self.mode.addItem(win.mode.itemText(i), win.mode.itemData(i))
        self.mode.setCurrentIndex(win.mode.currentIndex())
        g.addWidget(self.mode, 0, 1, 1, 3)
        g.addWidget(QLabel("Línea de tiempo"), 1, 0)
        self.name = QLineEdit(win.name.text()); self.name.setPlaceholderText(win.name.placeholderText())
        g.addWidget(self.name, 1, 1)
        g.addWidget(QLabel("Buscar claqueta en"), 1, 2)
        self.secs = QDoubleSpinBox(); self.secs.setRange(5, 300); self.secs.setSuffix(" s")
        self.secs.setValue(win.secs.value()); self.secs.setToolTip(win.secs.toolTip())
        g.addWidget(self.secs, 1, 3)
        g.addWidget(QLabel("Guardar en"), 2, 0)
        self.out = QLineEdit(win.out.text()); self.out.setPlaceholderText(win.out.placeholderText())
        g.addWidget(self.out, 2, 1, 1, 2)
        ob = QPushButton("Elegir…"); ob.clicked.connect(self._choose)
        g.addWidget(ob, 2, 3)
        g.setColumnStretch(1, 1)
        lay.addLayout(g)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Aceptar")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _choose(self):
        d = QFileDialog.getExistingDirectory(self, "Carpeta de salida",
                                             self.out.text() or self.win.vzone.path or str(Path.home()))
        if d:
            self.out.setText(d)

    def apply(self):
        self.win.mode.setCurrentIndex(self.mode.currentIndex())
        self.win.name.setText(self.name.text())
        self.win.secs.setValue(self.secs.value())
        self.win.out.setText(self.out.text())


class SettingsDialog(QDialog):
    """Ventana de Configuración: casillas de exportación y multitrack (copias de las de la ventana)."""

    def __init__(self, parent, groups: list):
        super().__init__(parent)
        self.setWindowTitle("Configuración")
        self.setMinimumWidth(680)
        lay = QVBoxLayout(self); lay.setSpacing(10)
        self.pairs = []
        for title, boxes in groups:
            t = QLabel(title); t.setObjectName("dropTitle")
            lay.addWidget(t)
            for src in boxes:
                cb = QCheckBox(src.text()); cb.setChecked(src.isChecked()); cb.setToolTip(src.toolTip())
                lay.addWidget(cb)
                self.pairs.append((src, cb))
            lay.addSpacing(4)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Aceptar")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self._accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _accept(self):
        if not any(cb.isChecked() for src, cb in self.pairs if src.text().startswith(("DaVinci", "Premiere"))):
            QMessageBox.information(self, "Exportar", "Elegí al menos un formato: Resolve / Final Cut o Premiere.")
            return
        self.accept()

    def apply(self):
        for src, cb in self.pairs:
            src.setChecked(cb.isChecked())


class ProjectDialog(QDialog):
    """Nombre y ubicación del archivo de proyecto (crear / guardar como)."""

    def __init__(self, parent, title: str, ok_text: str, name: str, folder: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(560)
        self.path: Path | None = None
        lay = QVBoxLayout(self)
        g = QGridLayout(); g.setHorizontalSpacing(10); g.setVerticalSpacing(10)
        g.addWidget(QLabel("Nombre"), 0, 0)
        self.e_name = QLineEdit(name); self.e_name.setPlaceholderText("ej. Ocarina – Jornada 1")
        g.addWidget(self.e_name, 0, 1, 1, 2)
        g.addWidget(QLabel("Ubicación"), 1, 0)
        self.e_dir = QLineEdit(folder)
        g.addWidget(self.e_dir, 1, 1)
        b = QPushButton("Elegir…"); b.clicked.connect(self._choose)
        g.addWidget(b, 1, 2)
        g.setColumnStretch(1, 1)
        lay.addLayout(g)
        self.info = QLabel(""); self.info.setObjectName("hint"); self.info.setWordWrap(True)
        lay.addWidget(self.info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(ok_text)
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self._accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.e_name.textChanged.connect(self._preview); self.e_dir.textChanged.connect(self._preview)
        self._preview()
        self.e_name.setFocus(); self.e_name.selectAll()

    def _choose(self):
        d = QFileDialog.getExistingDirectory(self, "Ubicación del proyecto", self.e_dir.text() or str(Path.home()))
        if d:
            self.e_dir.setText(d)

    def _preview(self):
        n, d = self.e_name.text().strip(), self.e_dir.text().strip()
        self.info.setText(f"Se guarda como: {projmod.project_path(d, n)}" if n and d else
                          "Escribí un nombre y elegí la carpeta donde guardar el proyecto.")

    def _accept(self):
        n, d = self.e_name.text().strip(), self.e_dir.text().strip()
        if not projmod.valid_name(n):
            QMessageBox.information(self, "Nombre", "Escribí un nombre válido (sin los caracteres < > : \" / \\ | ? *).")
            return
        if not d or not Path(d).is_dir():
            QMessageBox.information(self, "Ubicación", "Elegí una carpeta que exista.")
            return
        p = projmod.project_path(d, n)
        if p.exists() and QMessageBox.question(self, "Reemplazar", f"Ya existe «{p.name}» en esa carpeta. ¿Reemplazarlo?") \
                != QMessageBox.Yes:
            return
        self.path = p
        self.accept()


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

    def __init__(self, parent, video_rows: list, audio_rows: list | None = None, prefixes: dict | None = None):
        super().__init__(parent)
        self.prefixes = prefixes or {}
        self.video_rows = video_rows
        self.audio_rows = audio_rows or []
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
        self.with_audio = QCheckBox("Renombrar también los audios de cada toma (con su micrófono)")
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
        self.items = renamer.plan(self.video_rows, self.pattern.currentData(), self.with_audio.isChecked(),
                                  self.audio_rows, self.prefixes)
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
            want, disk = self.prefixes.get(it.src, (None, None))
            if want is None and it.kind == "audio" and hasattr(it.result, "video"):
                want = self.prefixes.get(it.result.video.path, (None, None))[0]     # el de su toma
            stem = name[: -len(it.src.suffix)] if it.src.suffix else name
            if want and not stem.startswith(renamer.join_prefix(want, "")):   # el prefijo se mantiene
                name = renamer.join_prefix(want, renamer.strip_prefix(stem, disk)) + it.src.suffix
            it.dst = it.src.with_name(name)
            key = str(it.dst).lower()
            if key in seen or (it.dst.exists() and it.dst != it.src):
                QMessageBox.information(self, "Nombre repetido", f"Ya hay otro archivo llamado {it.dst.name}.")
                return
            seen.add(key)
        if not any(it.enabled and it.dst != it.src for it in self.items):
            QMessageBox.information(self, "Nada para renombrar",
                                    "Tildá al menos un archivo con un nombre nuevo." if any(it.dst != it.src for it in self.items)
                                    else "Todos los archivos ya tienen el nombre que corresponde.")
            return
        self.accept()


def main() -> int:
    app = QApplication(sys.argv)
    from . import background
    app.aboutToQuit.connect(background.shutdown)    # cerrar los procesos auxiliares al salir
    app.setApplicationName("SincroClap")
    icon = Path(__file__).with_name("logo.png")
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    app.setStyleSheet(STYLE)
    w = MainWindow()
    w.show()
    arg = next((a for a in sys.argv[1:] if a.lower().endswith(projmod.EXT) and Path(a).is_file()), None)
    if arg:
        QTimer.singleShot(50, lambda: w.open_project(arg, ask=False))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
