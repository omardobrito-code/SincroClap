"""Panel de previsualización: reproduce el video o el audio del grabador de la fila elegida,
salta a la claqueta y permite corregir escena / plano / toma mientras se mira."""

from __future__ import annotations

from typing import Callable, Optional

import time

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink

from .monitor import FullscreenMonitor, LutSelector, VideoView, WaveformView

CLAP_PREROLL = 2.0      # segundos antes del golpe a los que salta el botón «Claqueta»
from PySide6.QtWidgets import (
    QApplication,
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QSlider,
    QStackedLayout, QVBoxLayout, QWidget,
)


class _ClapFinder(QThread):
    """Busca el golpe de claqueta del video en segundo plano (para el botón «Claqueta»)."""
    found = Signal(object, object)          # fila, segundos o None

    def __init__(self, row, seconds: float = 45.0):
        super().__init__()
        self.row, self.seconds = row, seconds
        self.fut = None

    def cancel(self):
        """Si todavía no empezó (otro archivo elegido), no se busca."""
        if self.fut is not None:
            self.fut.cancel()

    def run(self):
        # La búsqueda corre en un proceso aparte con prioridad baja: así no traba la reproducción
        from . import background
        t = None
        if hasattr(self.row, "video"):          # video: imagen, claqueta de cola o audio de cámara
            v = self.row.video
            fn, args = background.clap_time, (str(v.path), float(v.duration), bool(v.has_audio), self.seconds)
        else:                                   # audio suelto: el golpe en la forma de onda
            a = self.row.info
            fn, args = background.audio_clap_time, (str(a.path), float(a.duration), self.seconds)
        self.fut = background.submit(fn, *args)
        try:
            t = self.fut.result() if self.fut is not None else fn(*args)
        except Exception as e:
            from concurrent.futures import CancelledError
            if isinstance(e, CancelledError):
                return                                   # se eligió otro archivo antes de empezar
            t = None
        self.found.emit(self.row, t)


class Preview(QFrame):
    slate_edited = Signal(object, str, str, str)     # resultado, escena, plano, toma
    rating_set = Signal(object, object)               # resultado, "buena" | "revisar" | "no" | None
    clap_changed = Signal(object)                     # fila cuya claqueta se marcó o borró a mano
    navigate = Signal(int)                            # -1 clip anterior / +1 clip siguiente de la lista

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("preview")
        self.result = None
        self._fps = 25.0
        self._seeking = False
        self._pending: Optional[int] = None      # posición a aplicar cuando termine de cargar
        self._autoplay = False

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.video = VideoView(self)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self.video.on_frame)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        self.title = QLabel("Previsualización"); self.title.setObjectName("dropTitle")
        self.info = QLabel("Elegí un video en la tabla para verlo acá."); self.info.setObjectName("hint")
        self.info.setWordWrap(False)       # una sola línea: el alto del video no depende del ancho
        for l in (self.title, self.info):
            l.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.title)
        lay.addWidget(self.info)

        lut_row = QHBoxLayout()
        lut_row.addWidget(QLabel("LUT de monitor"))
        self.lut = LutSelector()
        self.lut.lut_changed.connect(self._lut_changed)
        self.lut.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.lut.setMinimumContentsLength(10)
        lut_row.addWidget(self.lut, 1)
        lay.addLayout(lut_row)
        try:
            self.video.set_lut(self.lut.current_table())
        except Exception:
            pass

        # Video, o un cartel cuando se reproduce solo audio
        self.stack = QStackedLayout()
        self.stack.addWidget(self.video)
        self.wave = WaveformView(self)
        self.wave.seek.connect(lambda ms: self.player.setPosition(ms))
        self.stack.addWidget(self.wave)
        box = QWidget(); box.setLayout(self.stack)
        lay.addWidget(box, 1)

        # Línea de tiempo del video: forma de onda del audio de cámara + cursor (clic para ir a ese punto)
        self.vwave = WaveformView(self)
        self.vwave.setMinimumHeight(40)
        self.vwave.setMaximumHeight(56)
        self.vwave.show_title = False
        self.vwave.seek.connect(lambda ms: self.player.setPosition(ms))
        self.vwave.setToolTip("Línea de tiempo del video (audio de cámara). Clic o arrastrá para ir a ese punto.")
        lay.addWidget(self.vwave)

        src_row = QHBoxLayout()
        src_row.addWidget(QLabel("Fuente"))
        self.source = QComboBox()
        self.source.currentIndexChanged.connect(self._source_changed)
        self.source.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.source.setMinimumContentsLength(10)
        src_row.addWidget(self.source, 1)
        lay.addLayout(src_row)

        self.slider = QSlider(Qt.Horizontal); self.slider.setRange(0, 0)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.slider.sliderReleased.connect(self._slider_released)
        self.slider.sliderMoved.connect(lambda v: self.time.setText(self._fmt(v)))
        lay.addWidget(self.slider)

        # Transporte centrado bajo el video: código de tiempo a la izquierda, volumen a la derecha
        ctl = QGridLayout(); ctl.setHorizontalSpacing(8)
        ctl.setColumnStretch(0, 1); ctl.setColumnStretch(2, 1)
        left = QHBoxLayout(); mid = QHBoxLayout(); right = QHBoxLayout()
        mid.setSpacing(8); right.setSpacing(6)
        self.b_prev = QPushButton("◀︎ 1 fr"); self.b_prev.setToolTip("Retroceder un cuadro (tecla ←)")
        self.b_play = QPushButton("▶"); self.b_play.setObjectName("playBig")
        self.b_play.setToolTip("Reproducir / pausar (barra espaciadora)\nL adelante · K pausa · J hacia atrás\n"
                               "L o J otra vez: doble de velocidad (2×, 4×, 8×)")
        self.b_next = QPushButton("1 fr ▶︎"); self.b_next.setToolTip("Avanzar un cuadro (tecla →)")
        self.b_back5 = QPushButton("−5 s"); self.b_back5.setToolTip("Retroceder 5 segundos")
        self.b_fwd5 = QPushButton("+5 s"); self.b_fwd5.setToolTip("Avanzar 5 segundos")
        self.b_start = QPushButton("⏮"); self.b_start.setToolTip("Clip anterior de la lista (RePág)")
        self.b_end = QPushButton("⏭"); self.b_end.setToolTip("Clip siguiente de la lista (AvPág)")
        self.b_start.clicked.connect(lambda: self.navigate.emit(-1))
        self.b_end.clicked.connect(lambda: self.navigate.emit(1))
        self.b_back5.clicked.connect(lambda: self.jump(-5.0))
        self.b_fwd5.clicked.connect(lambda: self.jump(5.0))
        self.time = QLabel("00:00:00:00"); self.time.setObjectName("timecode")
        self.speed = QLabel(""); self.speed.setObjectName("timecode")
        self.b_prev.clicked.connect(lambda: self.step(-1))
        self.b_next.clicked.connect(lambda: self.step(1))
        self.b_play.clicked.connect(self.toggle)
        for b in (self.b_start, self.b_back5, self.b_prev, self.b_next, self.b_fwd5, self.b_end):
            b.setObjectName("transport")
        for b in (self.b_start, self.b_back5, self.b_prev, self.b_play, self.b_next, self.b_fwd5, self.b_end):
            mid.addWidget(b)
        left.addWidget(self.time); left.addWidget(self.speed); left.addStretch(1)
        # Volumen (se recuerda entre sesiones)
        from PySide6.QtCore import QSettings
        self._prefs = QSettings("SincroClap", "SincroClap")
        self.b_mute = QPushButton("🔊"); self.b_mute.setFixedWidth(40); self.b_mute.setCheckable(True)
        self.b_mute.setToolTip("Silenciar (M)")
        self.b_mute.toggled.connect(self._mute)
        self.vol = QSlider(Qt.Horizontal); self.vol.setRange(0, 100); self.vol.setFixedWidth(90)
        self.vol.setToolTip("Volumen (+ y − en pantalla completa)")
        self.vol.valueChanged.connect(self._volume)
        self.vol.setValue(int(self._prefs.value("volumen", 80)))
        self._volume(self.vol.value())
        right.addStretch(1)
        right.addWidget(self.b_mute)
        right.addWidget(self.vol)
        self.b_full = QPushButton("⛶"); self.b_full.setToolTip("Pantalla completa (F o doble clic en el video)")
        self.b_full.setFixedWidth(40)
        self.b_full.clicked.connect(self.enter_fullscreen)
        right.addWidget(self.b_full)
        # los costados ocupan exactamente lo mismo, así el transporte queda en el centro del reproductor
        wl, wr = QWidget(), QWidget()
        wl.setLayout(left); wr.setLayout(right)
        for w_ in (wl, wr):
            w_.layout().setContentsMargins(0, 0, 0, 0)
            w_.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._sides = (wl, wr)
        ctl.addWidget(wl, 0, 0); ctl.addLayout(mid, 0, 1); ctl.addWidget(wr, 0, 2)
        lay.addLayout(ctl)

        # Claqueta: ir al golpe, marcarlo a mano o borrarlo
        clr = QHBoxLayout(); clr.setSpacing(6)
        clr.addWidget(QLabel("Claqueta"))
        self.b_clap = QPushButton("⏮ Ir"); self.b_clap.setToolTip("Ir a 2 segundos antes del golpe de claqueta (C)")
        self.b_mark = QPushButton("◆ Marcar claqueta")
        self.b_mark.setToolTip("Marca el golpe de claqueta en el cuadro actual (X).\n"
                               "Para las tomas donde no se detecta o se detecta mal: al sincronizar se usa esta marca.")
        self.b_unmark = QPushButton("✕ Borrar claqueta")
        self.b_unmark.setToolTip("Quita la marca de claqueta de esta toma.\nAl sincronizar se vuelve a buscar sola.")
        self.b_clap.clicked.connect(self.go_clap)
        self.b_mark.clicked.connect(self.mark_clap)
        self.b_unmark.clicked.connect(self.clear_clap)
        for b in (self.b_clap, self.b_mark, self.b_unmark):
            clr.addWidget(b)
        self.clap_info = QLabel(""); self.clap_info.setObjectName("hint")
        self.clap_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        clr.addWidget(self.clap_info, 1)
        # Abrir: la carpeta del archivo que se está viendo, con el archivo seleccionado (encima de «Guardar»)
        self.b_open = QPushButton("Abrir")
        self.b_open.setToolTip("Abrir la carpeta que contiene el archivo que se está viendo, con el archivo seleccionado")
        self.b_open.clicked.connect(self.reveal_current)
        self.b_open.setFixedWidth(84)
        clr.addWidget(self.b_open)
        lay.addLayout(clr)


        # Corrección rápida de escena / plano / toma
        # (en una sola fila, para que el monitor entre completo en pantallas chicas)
        form = QHBoxLayout(); form.setSpacing(6)
        self.e_scene, self.e_shot, self.e_take = QLineEdit(), QLineEdit(), QLineEdit()
        for lab, e in (("Escena", self.e_scene), ("Plano", self.e_shot), ("Toma", self.e_take)):
            e.setMaxLength(6)
            e.setMinimumWidth(30)
            e.returnPressed.connect(self.apply_slate)
            form.addWidget(QLabel(lab)); form.addWidget(e, 1)
        self.b_apply = QPushButton("Guardar"); self.b_apply.setToolTip("Guardar escena / plano / toma (Enter)")
        self.b_apply.clicked.connect(self.apply_slate)
        self.b_apply.setFixedWidth(84)                 # mismo ancho que «Abrir», que está justo arriba
        form.addWidget(self.b_apply)
        lay.addLayout(form)
        self.slate_src = QLabel(""); self.slate_src.setObjectName("hint"); self.slate_src.setWordWrap(False)
        self.slate_src.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

        rate = QHBoxLayout(); rate.setSpacing(6)
        rate.addWidget(QLabel("Valoración"))
        self.r_btns = {}
        for key, label, tip in (("buena", "✓ Buena", "Marcar como buena (B)"), ("revisar", "? Revisar", "Marcar para revisar (R)"),
                                ("no", "✕ No", "Descartar (N)")):
            b = QPushButton(label); b.setCheckable(True); b.setToolTip(tip); b.setObjectName(f"rate_{key}")
            b.clicked.connect(lambda _=False, k=key: self._rate(k))
            self.r_btns[key] = b
            rate.addWidget(b)
        rate.addSpacing(8)
        rate.addWidget(self.slate_src, 1)
        lay.addLayout(rate)

        self.player.positionChanged.connect(self._pos)
        self.player.durationChanged.connect(lambda d: (self.slider.setRange(0, d), self.wave.set_duration(d),
                                                       self.vwave.set_duration(d)))
        self.player.playbackStateChanged.connect(self._state)
        self.player.mediaStatusChanged.connect(self._status)

        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self.toggle, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_F), self, activated=self.enter_fullscreen, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_M), self, activated=self.toggle_mute, context=Qt.WidgetWithChildrenShortcut)
        self.video.double_clicked.connect(self.enter_fullscreen)
        self.full: Optional[FullscreenMonitor] = None
        for key, k in (("buena", Qt.Key_B), ("revisar", Qt.Key_R), ("no", Qt.Key_N)):
            QShortcut(QKeySequence(k), self, activated=lambda kk=key: self._rate(kk), context=Qt.WidgetWithChildrenShortcut)
        for k, d in ((Qt.Key_J, -1), (Qt.Key_K, 0), (Qt.Key_L, 1)):
            QShortcut(QKeySequence(k), self, activated=lambda d=d: self.shuttle(d), context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_X), self, activated=self.mark_clap, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_C), self, activated=self.go_clap, context=Qt.WidgetWithChildrenShortcut)
        self._shuttle = 0                      # velocidad J/K/L: 0 quieto, 1/2/4/8 adelante, -1/-2/-4/-8 atrás
        self._rev = QTimer(self); self._rev.setInterval(60); self._rev.timeout.connect(self._rev_tick)
        self._rev_t0, self._rev_p0 = 0.0, 0
        QShortcut(QKeySequence(Qt.Key_Up), self, activated=self.go_start, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_Home), self, activated=self.go_start, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_PageUp), self, activated=lambda: self.navigate.emit(-1),
                  context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_PageDown), self, activated=lambda: self.navigate.emit(1),
                  context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_End), self, activated=self.go_end, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_Down), self, activated=self.go_end, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_Left), self, activated=lambda: self.step(-1), context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence(Qt.Key_Right), self, activated=lambda: self.step(1), context=Qt.WidgetWithChildrenShortcut)
        self._enable(False)

    # ------------------------------------------------------------------ carga
    def _enable(self, on: bool):
        for w in (self.source, self.slider, self.b_prev, self.b_play, self.b_next, self.b_back5, self.b_fwd5,
 self.e_scene, self.e_shot,
                  self.e_take, self.b_apply, self.b_mark, self.b_open, *self.r_btns.values()):
            w.setEnabled(on)
        self._update_clap_ui()

    def _find_clap(self, r):
        """Si la claqueta todavía no se conoce, buscarla en segundo plano y habilitar el botón al encontrarla."""
        known = r.clap_video_time if hasattr(r, "video") else \
            (getattr(r, "clap_mark", None) if getattr(r, "clap_mark", None) is not None else getattr(r, "clap_detected", None))
        if known is not None or getattr(r, "_clap_searched", False):
            self._update_clap_ui()
            return
        r._clap_searching = True
        self._update_clap_ui()
        self._finders = [f for f in getattr(self, "_finders", []) if f.isRunning()]
        for old in self._finders:
            if old.row is not r:
                old.cancel()
        if any(old.row is r for old in self._finders):
            return
        f = _ClapFinder(r)
        f.found.connect(self._clap_found)
        f.finished.connect(lambda f=f: self._finders.remove(f) if f in self._finders else None)
        self._finders.append(f)
        f.start()

    def _clap_found(self, r, t):
        r._clap_searched = True
        r._clap_searching = False
        if t is not None and getattr(r, "clap_mark", None) is None:
            if hasattr(r, "video"):
                if r.clap_video_time is None:
                    r.clap_video_time = t
            else:
                r.clap_detected = t
        if self.result is r:
            self._update_clap_ui()
            self._show_clap_marker()

    def _clap_time(self) -> Optional[float]:
        """Segundo del golpe en el tiempo del video (o del archivo, si es un audio suelto)."""
        r = self.result
        if r is None:
            return None
        if not hasattr(r, "video"):
            m = getattr(r, "clap_mark", None)
            return m if m is not None else getattr(r, "clap_detected", None)
        return r.clap_video_time

    def _update_clap_ui(self):
        r = self.result
        t = self._clap_time()
        on = r is not None and self.b_play.isEnabled()
        self.b_clap.setEnabled(on and t is not None)
        self.b_unmark.setEnabled(on and t is not None)
        if r is None:
            self.clap_info.setText("")
        elif getattr(r, "clap_mark", None) is not None:
            self.clap_info.setText(f"marcada a mano en {self._fmt(int(r.clap_mark * 1000))}")
        elif t is not None:
            self.clap_info.setText(f"detectada en {self._fmt(int(t * 1000))}")
        elif getattr(r, "_clap_searching", False):
            self.clap_info.setText("buscando…")
        else:
            self.clap_info.setText("sin marcar: buscá el golpe y tocá «Marcar claqueta»")

    def _show_clap_marker(self):
        """Marca de claqueta en la forma de onda que se está viendo."""
        if self.result is None or not hasattr(self, "_cur"):
            return
        t = self._clap_time()
        kind = self._cur[0]
        if kind == "video":
            self.vwave.set_markers([(int(t * 1000), "claqueta")] if t is not None else [])
        else:
            off = self._offset_of(self._cur)
            self.wave.set_markers([(int((t + off) * 1000), "claqueta")] if t is not None else [])

    def mark_clap(self):
        """Marca el golpe de claqueta en el cuadro actual (para tomas donde no se detecta o se detecta mal)."""
        r = self.result
        if r is None or not self.b_mark.isEnabled():
            return
        self._stop_reverse()
        self.player.pause()
        t = max(0.0, self.player.position() / 1000 - self._offset_of(self._cur))
        r.clap_mark = t
        if hasattr(r, "video"):
            r.clap_video_time = t
            r._clap_searched = True
        self._update_clap_ui()
        self._show_clap_marker()
        self.clap_changed.emit(r)

    def clear_clap(self):
        r = self.result
        if r is None:
            return
        r.clap_mark = None
        r._clap_searched = True                # no volver a poner la detección automática que estaba mal
        if hasattr(r, "video"):
            r.clap_video_time = None
        else:
            r.clap_detected = None
        self._update_clap_ui()
        self._show_clap_marker()
        self.clap_changed.emit(r)

    def load_audio(self, row):
        """Carga un archivo de audio suelto (fila de audio de la tabla)."""
        self._stop_reverse()
        self._set_shuttle(0)
        self.player.stop()
        self.result = row
        info = row.info
        self._fps = 25.0
        self.title.setText(info.name)
        ch = info.channels or 1
        self.info.setText(f"Audio · {float(info.duration):.1f} s · {info.sample_rate or 48000} Hz · "
                          f"{ch} canal{'es' if ch > 1 else ''}")
        self.source.blockSignals(True)
        self.source.clear()
        self.source.addItem(f"Audio: {info.name}", ("file", info))
        self.source.blockSignals(False)
        self._fill_slate()
        self.show_rating(row.rating)
        self._set_source(("file", info), 0)
        self._enable(True)
        self._find_clap(row)

    def load(self, r):
        self._stop_reverse()
        self._set_shuttle(0)
        self.player.stop()
        self.result = r
        self._fps = float(r.video.fps) if r.video.fps else 25.0
        self.title.setText(r.video.name)
        bits = [f"{self._fps:.3f} fps · {float(r.video.duration):.1f} s"]
        if r.audio is not None:
            bits.append(f"audio: {r.audio.name}" + (f" ({r.offset:+.3f} s)" if r.offset is not None else ""))
        self.info.setText(" · ".join(bits))
        self.source.blockSignals(True)
        self.source.clear()
        self.source.addItem("Video (con su audio de cámara)", ("video", None))
        if r.audio is not None and r.offset is not None:
            for m in r.audio.members:
                self.source.addItem(f"Audio del grabador: {m.name}", ("audio", m))
        for e in r.extras:
            for m in e.audio.members:
                self.source.addItem(f"Grabador adicional: {m.name}", ("extra", (m, e.offset)))
        self.source.blockSignals(False)
        self._fill_slate()
        self.show_rating(r.rating)
        self._set_source(("video", None), 0)
        self._enable(True)
        self._find_clap(r)

    def _fill_slate(self):
        sl = self.result.slate if self.result else None
        self.e_scene.setText((sl.scene or "") if sl else "")
        self.e_shot.setText((sl.shot or "") if sl else "")
        self.e_take.setText((sl.take or "") if sl else "")
        if sl is None:
            self.slate_src.setText("Sin escena / plano / toma identificados: completalos a mano.")
        else:
            det = " · ".join(f"{k}: {v}" for k, v in sl.detail.items())
            self.slate_src.setText(f"Fuente: {sl.source}" + (" (revisar)" if sl.review else "") + (f" — {det}" if det else ""))
        self.slate_src.setToolTip(self.slate_src.text())

    def _offset_of(self, data) -> float:
        """Segundos del archivo que corresponden a t=0 del video."""
        kind, payload = data
        if kind == "file":
            return 0.0
        if kind == "audio":
            return float(self.result.offset) - self.result.audio.member_shift(payload)
        if kind == "extra":
            return float(payload[1])
        return 0.0

    def _set_source(self, data, video_time: float):
        kind, payload = data
        if kind == "video":
            path = self.result.video.path
        elif kind in ("audio", "file"):
            path = payload.path
        else:
            path = payload[0].path
        self._cur = data
        self.stack.setCurrentIndex(0 if kind == "video" else 1)
        if kind == "video":
            self.video.clear()
            v = self.result.video
            if v.width and v.height:
                self.video.set_aspect(v.width / v.height)
            self.vwave.set_file(path, "")
        else:
            self.wave.set_file(path, path.name)
        self._show_clap_marker()
        self.vwave.setVisible(kind == "video")
        self._pending = int(max(0.0, video_time + self._offset_of(data)) * 1000)
        self.player.setSource(QUrl.fromLocalFile(str(path)))

    def _source_changed(self, idx: int):
        if self.result is None or idx < 0:
            return
        # mantener el mismo instante de la toma al cambiar de fuente
        t = self.player.position() / 1000 - self._offset_of(self._cur)
        self._autoplay = self.player.playbackState() == QMediaPlayer.PlayingState
        self._set_source(self.source.itemData(idx), t)

    def _status(self, st):
        if st in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia) and self._pending is not None:
            pos, self._pending = self._pending, None
            if self._autoplay:
                self._autoplay = False
                self.player.setPosition(pos)
                self.player.play()
            else:
                # en pausa (no detenido) el reproductor entrega el cuadro al cargar y al saltar
                self.player.pause()
                self.player.setPosition(pos)

    # ------------------------------------------------------------------ reproducción
    def toggle(self):
        if self.result is None:
            return
        if self._rev.isActive():
            self._stop_reverse()
            self._set_shuttle(0)
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            self._set_shuttle(0)
        else:
            self._set_shuttle(1)
            self._play()

    def _play(self):
        if self._pending is not None:       # todavía cargando: que arranque al terminar de cargar
            self._autoplay = True
        else:
            self.player.play()

    def _set_shuttle(self, v: int):
        self._shuttle = v
        self.player.setPlaybackRate(float(abs(v)) if v > 0 else 1.0)
        self.speed.setText("" if v in (0, 1) else (f"◀◀ {abs(v)}×" if v < 0 else f"▶▶ {v}×"))
        self._update_full_bar()

    def shuttle(self, direction: int):
        """J / K / L: J hacia atrás, K pausa, L adelante. Repetir J o L duplica la velocidad (hasta 8×)."""
        if self.result is None:
            return
        if direction == 0:
            self._stop_reverse()
            self.player.pause()
            self._set_shuttle(0)
            return
        cur = self._shuttle
        if cur != 0 and (cur > 0) == (direction > 0) and (cur > 0 and self.player.playbackState() == QMediaPlayer.PlayingState
                                                         or cur < 0 and self._rev.isActive()):
            new = max(-8, min(8, cur * 2))
        else:
            new = direction
        if new > 0:
            self._stop_reverse()
            self._set_shuttle(new)
            self._play()
        else:
            self.player.pause()
            self._set_shuttle(new)
            self._rev_t0, self._rev_p0 = time.perf_counter(), self.player.position()
            self._rev.start()

    def _rev_tick(self):
        """Reproducción hacia atrás: saltos hacia atrás al ritmo de la velocidad elegida (sin sonido)."""
        pos = self._rev_p0 - (time.perf_counter() - self._rev_t0) * 1000 * abs(self._shuttle)
        if pos <= 0:
            pos = 0
            self._stop_reverse()
            self._set_shuttle(0)
        self.player.setPosition(int(pos))

    def _stop_reverse(self):
        if self._rev.isActive():
            self._rev.stop()

    def step(self, frames: int):
        if self.result is None:
            return
        self._stop_reverse()
        self._set_shuttle(0)
        self.player.pause()
        self.player.setPosition(max(0, int(self.player.position() + frames * 1000 / self._fps)))

    # ------------------------------------------------------------------ tamaño adaptable
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not getattr(self, "_adapting", False) and e.size().width() != e.oldSize().width():
            QTimer.singleShot(0, self._adapt)

    def _adapt(self, w: int | None = None):
        """Los controles se achican con el monitor: botones más bajos y textos cortos si no hay lugar.
        Se elige el modo más grande que entra en el ancho `w` (por defecto, el ancho actual)."""
        if getattr(self, "_adapting", False):
            return
        self._adapting = True
        try:
            if not getattr(self, "_mins", None):
                self._calibrate()
            w = w or self.width()
            mode = next((m for m in ("full", "narrow", "tiny") if self._mins[m] <= w), "tiny")
            self._apply_mode(mode)
        finally:
            self._adapting = False

    def min_width(self) -> int:
        """Ancho mínimo del panel con el modo actual (medido al calibrar, sin esperar a que Qt se acomode)."""
        mins = getattr(self, "_mins", None) or {}
        return mins.get(getattr(self, "_mode", None) or "tiny", self.minimumSizeHint().width())

    def _calibrate(self):
        """Mide una sola vez cuánto ancho necesita cada modo (y el de los costados del transporte)."""
        self._mins, self._side_w = {}, {}
        for mode in ("full", "narrow", "tiny"):
            self._mode = None
            self._apply_mode(mode, measure=True)
            lay = self.layout()
            lay.invalidate(); lay.activate()
            self._mins[mode] = lay.minimumSize().width()
        self._mode = None

    def _equal_sides(self):
        """Los dos costados del transporte, del mismo ancho: así queda centrado bajo la imagen."""
        wl, wr = self._sides
        for x in (wl, wr):
            x.setMinimumWidth(0)
            x.layout().invalidate()
        side = max(wl.minimumSizeHint().width(), wr.minimumSizeHint().width())
        wl.setMinimumWidth(side); wr.setMinimumWidth(side)

    def _apply_mode(self, mode: str, measure: bool = False):
        if getattr(self, "_mode", None) == mode and getattr(self, "_mode_h", None) == self.height():
            return
        self._mode, self._mode_h = mode, self.height()
        narrow, tiny = mode != "full", mode == "tiny"
        bh = max(26, min(40, int(self.height() * 0.05)))     # alto de los botones del transporte
        fs = 13 if tiny else (14 if narrow else 15)
        pad = 4 if tiny else (6 if narrow else 8)
        mw = 30 if tiny else (40 if narrow else 58)
        for b in (self.b_start, self.b_back5, self.b_prev, self.b_next, self.b_fwd5, self.b_end):
            b.setStyleSheet(f"min-height:{bh}px; max-height:{bh}px; min-width:{mw}px; font-size:{fs}px; padding:0 {pad}px;")
        self.b_play.setStyleSheet(f"min-height:{bh}px; max-height:{bh}px; min-width:{mw + 8}px; "
                                  f"font-size:{fs + 5}px; padding:0 {pad}px;")
        self.b_prev.setText("◀︎" if tiny else "◀︎ 1 fr"); self.b_next.setText("▶︎" if tiny else "1 fr ▶︎")
        self.b_back5.setText("−5" if tiny else "−5 s"); self.b_fwd5.setText("+5" if tiny else "+5 s")
        self.b_mark.setText("◆ Marcar" if narrow else "◆ Marcar claqueta")
        self.b_unmark.setText("✕ Borrar" if narrow else "✕ Borrar claqueta")
        self.vol.setFixedWidth(60 if narrow else 90)
        self.vol.setVisible(not tiny)                 # en muy chico queda solo el botón de silencio
        for b in (self.b_mute, self.b_full):
            b.setFixedWidth(34 if narrow else 40)
            b.setStyleSheet(f"padding: 0; min-height:{bh}px; max-height:{bh}px; font-size:{fs}px;")
        wl, wr = self._sides
        if measure:                                    # solo al calibrar: que los botones recalculen su tamaño ya
            for _ in range(3):
                QApplication.sendPostedEvents()
            self._equal_sides()
            for _ in range(2):
                QApplication.sendPostedEvents()
            self._side_w[mode] = wl.minimumWidth()
        else:
            side = self._side_w.get(mode, 0)
            wl.setMinimumWidth(side); wr.setMinimumWidth(side)

    def ideal_width(self) -> int:
        """Ancho del panel para que los controles no pasen del ancho de la imagen (0 = sin imagen)."""
        if self.stack.currentWidget() is not self.video:
            return 0
        iw = self.video.ideal_width()
        if not iw:
            return 0
        m = self.layout().contentsMargins()
        return iw + m.left() + m.right()

    def reveal_current(self):
        """Abre en el explorador la carpeta del archivo que se está viendo (video o audio elegido en «Fuente»)."""
        from .reveal import reveal
        r = self.result
        if r is None:
            return
        path = None
        kind, data = getattr(self, "_cur", (None, None))
        if kind in ("audio", "file") and data is not None:
            path = data.path
        elif kind == "extra" and data is not None:
            path = data[0].path
        elif hasattr(r, "video"):
            path = r.video.path
        else:
            path = r.info.path
        reveal(path)

    def jump(self, secs: float):
        """−5 s / +5 s: salto sin cambiar si reproduce o está en pausa."""
        if self.result is None:
            return
        self._stop_reverse()
        d = self.player.duration()
        pos = int(min(max(0, self.player.position() + secs * 1000), max(0, d - 1)))
        self.player.setPosition(pos)

    def go_start(self):
        """↑: al principio del clip."""
        if self.result is None:
            return
        self._stop_reverse()
        self._set_shuttle(0)
        self.player.pause()
        self.player.setPosition(0)

    def go_end(self):
        """↓: al final del clip (último cuadro)."""
        if self.result is None:
            return
        self._stop_reverse()
        self._set_shuttle(0)
        self.player.pause()
        d = self.player.duration()
        self.player.setPosition(max(0, int(d - 1000 / self._fps)))

    def go_clap(self):
        t = self._clap_time()
        if t is None or self.result is None:
            return
        self._stop_reverse()
        self._set_shuttle(1)
        self.player.setPosition(int(max(0.0, t - CLAP_PREROLL + self._offset_of(self._cur)) * 1000))
        self.player.play()

    def _slider_released(self):
        self._seeking = False
        if self._rev.isActive():
            self._rev_t0, self._rev_p0 = time.perf_counter(), self.slider.value()
        self.player.setPosition(self.slider.value())

    def _fmt(self, ms: int) -> str:
        t = ms / 1000
        f = int(round((t - int(t)) * self._fps)) % max(1, int(round(self._fps)))
        s = int(t)
        return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}:{f:02d}"

    # ------------------------------------------------------------------ volumen
    def _volume(self, v: int):
        self.audio.setVolume(v / 100)
        self._prefs.setValue("volumen", v)
        if v > 0 and self.b_mute.isChecked():
            self.b_mute.setChecked(False)
        self._mute_icon()
        self._update_full_bar() if hasattr(self, "full") else None

    def _mute(self, on: bool):
        self.audio.setMuted(on)
        self._mute_icon()
        self._update_full_bar() if hasattr(self, "full") else None

    def _mute_icon(self):
        v = self.vol.value()
        self.b_mute.setText("🔇" if (self.b_mute.isChecked() or v == 0) else ("🔉" if v < 50 else "🔊"))

    def change_volume(self, delta: int):
        self.vol.setValue(max(0, min(100, self.vol.value() + delta)))

    def toggle_mute(self):
        self.b_mute.setChecked(not self.b_mute.isChecked())

    # ------------------------------------------------------------------ pantalla completa / LUT
    def _lut_changed(self, table, _name):
        self.video.set_lut(table)
        if self.full is not None:
            self.full.video.set_lut(table)
            self._update_full_bar()

    def enter_fullscreen(self):
        if self.result is None or not hasattr(self.result, "video") or self.stack.currentIndex() != 0:
            return
        if self.full is not None:
            self.full.activateWindow()
            return
        self.full = FullscreenMonitor(self)
        self.full.video.copy_from(self.video)
        # mientras está a pantalla completa, el monitor chico no se dibuja (doble trabajo por cuadro)
        try:
            self.sink.videoFrameChanged.disconnect(self.video.on_frame)
        except (RuntimeError, TypeError):
            pass
        self.sink.videoFrameChanged.connect(self.full.video.on_frame)
        self.full.closed.connect(self._exit_fullscreen)
        win = self.window().windowHandle()
        if win is not None and win.screen() is not None:
            self.full.setScreen(win.screen())
        self._update_full_bar()
        self.full.showFullScreen()
        self.full.activateWindow()
        self.full.setFocus()

    def _exit_fullscreen(self):
        if self.full is None:
            return
        full, self.full = self.full, None
        try:
            self.sink.videoFrameChanged.disconnect(full.video.on_frame)
        except (RuntimeError, TypeError):
            pass
        self.sink.videoFrameChanged.connect(self.video.on_frame)
        self.video.copy_from(full.video)
        full.deleteLater()

    def _update_full_bar(self):
        if self.full is not None and self.result is not None:
            vol = "silencio" if self.b_mute.isChecked() else f"{self.vol.value()} %"
            name = self.title.text() + (f"   ·   {self.speed.text()}" if self.speed.text() else "")
            self.full.update_bar(self.time.text(), name, self.lut.currentText(),
                                 self.player.playbackState() == QMediaPlayer.PlayingState, vol)

    def _pos(self, ms: int):
        self.wave.set_position(ms)
        self.vwave.set_position(ms)
        if not self._seeking:
            self.slider.setValue(ms)
        self.time.setText(self._fmt(ms))
        if self.full is not None:
            self._update_full_bar()

    def _state(self, st):
        playing = st == QMediaPlayer.PlayingState
        self.video.set_playing(playing)
        if self.full is not None:
            self.full.video.set_playing(playing)
        self._update_full_bar()
        self.b_play.setText("⏸" if st == QMediaPlayer.PlayingState else "▶")

    def stop(self):
        self.player.stop()

    def release(self):
        """Suelta el archivo abierto (Windows no deja renombrar un archivo en reproducción)."""
        if self.full is not None:
            self.full.close()
        self._stop_reverse()
        self._set_shuttle(0)
        self.player.stop()
        self.player.setSource(QUrl())
        self.video.clear()

    # ------------------------------------------------------------------ valoración
    def show_rating(self, rating):
        for k, b in self.r_btns.items():
            b.setChecked(k == rating)

    def _rate(self, key):
        if self.result is None:
            return
        new = None if self.result.rating == key else key     # tocar de nuevo la desmarca
        self.show_rating(new)
        self.rating_set.emit(self.result, new)

    # ------------------------------------------------------------------ edición
    def apply_slate(self):
        if self.result is None:
            return
        self.slate_edited.emit(self.result, self.e_scene.text().strip().upper(),
                               self.e_shot.text().strip().upper(), self.e_take.text().strip().upper())
        self._fill_slate()
