"""Orquestación: forma de onda primero, claqueta para lo que no se pudo sincronizar."""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import clapper, waveform
from .groups import AudioGroup, device_key, group_audio, mic_key
from . import slate as slate_mod
from .slate import SlateInfo
from .media import MediaInfo, encode_jpeg, grab_frame_rgb, load_audio, probe, scan_folder

ProgressFn = Callable[[float, str], None]


@dataclass
class Settings:
    mode: str = "auto"                 # "auto" | "waveform" | "clap" | "order" (solo ordenar, sin sincronizar)
    wf_accept_ratio: float = 1.6       # pico/2.º pico mínimo para aceptar forma de onda
    wf_ok_ratio: float = 2.5           # a partir de acá se marca OK (si no, "Revisar")
    wf_strong_ratio: float = 5.0       # coincidencia tan clara que no hace falta probar más audios
    clap_search_seconds: float = 45.0  # segundos al inicio (y al final) donde buscar la claqueta
    clap_accept: float = 0.15          # confianza mínima combinada para aceptar claqueta
    clap_ok: float = 0.5
    max_candidates: int = 4            # audios a probar por video en la pasada de claqueta
    try_tail_slate: bool = True        # buscar claqueta de cola si no hay al inicio
    group_tracks: bool = True          # agrupar pistas del mismo grabador (multitrack)
    extra_recorders: bool = False      # buscar otros grabadores (p. ej. corbateros) para cada toma
    extra_candidates: int = 8          # grabadores a probar por toma en esa búsqueda
    extra_accept_ratio: float = 2.5    # relación de pico mínima para sumar un grabador extra
    read_slate: bool = True            # leer escena/plano/toma (claqueta, voz, metadatos, nombre)
    skip_slate: set = field(default_factory=set)   # videos ya clasificados a mano: no se vuelven a leer
    manual_pairs: dict = field(default_factory=dict)  # video -> [audios] con la misma escena/plano/toma
    mics: dict = field(default_factory=dict)          # audio -> micrófono (Boom 1, Corbatero 2…)
    preferred_pairs: dict = field(default_factory=dict)     # video -> [audios] con la misma toma en el nombre
    manual_claps: dict = field(default_factory=dict)        # video -> segundo del golpe marcado a mano
    manual_audio_claps: dict = field(default_factory=dict)  # audio -> segundo del golpe marcado a mano


@dataclass
class ExtraTrack:
    audio: AudioGroup
    offset: float                      # s de este grabador que coinciden con t=0 del video
    ratio: float


@dataclass
class SyncResult:
    video: MediaInfo
    audio: Optional[AudioGroup] = None
    method: str = "none"               # "waveform" | "clap" | "clap-audio" | "none" | "error"
    offset: Optional[float] = None     # s del audio externo que coincide con t=0 del video
    confidence: float = 0.0
    status: str = "fallo"              # "ok" | "revisar" | "fallo"
    notes: list[str] = field(default_factory=list)
    clap_video_time: Optional[float] = None
    clap_audio_time: Optional[float] = None
    thumbs: list[tuple[str, bytes]] = field(default_factory=list)
    extras: list[ExtraTrack] = field(default_factory=list)
    slate: Optional[SlateInfo] = None
    rating: Optional[str] = None      # valoración de la toma: "buena" | "revisar" | "no" | None (sin marcar)
    pending_name: Optional[str] = None  # nombre nuevo escrito a mano, se aplica con "Guardar cambios"
    prefix: Optional[str] = None        # prefijo elegido por el usuario (proyecto, fecha, capítulo…)
    clap_mark: Optional[float] = None   # golpe de claqueta marcado a mano (s del video)
    prefix_disk: Optional[str] = None   # prefijo con el que ya empieza el archivo en disco
    analyzed: bool = False             # True cuando pasó por sincronizar / ordenar
    slate_thumb: Optional[bytes] = None

    @property
    def offset_frames(self) -> Optional[float]:
        if self.offset is None:
            return None
        return self.offset / float(self.video.frame_duration)


@dataclass
class RunOutput:
    results: list[SyncResult]
    audios: list[AudioGroup]
    clock_offset: Optional[float]
    unused_audio: list[AudioGroup]
    warnings: list[str] = field(default_factory=list)


class Engine:
    def __init__(self, settings: Settings | None = None, progress: ProgressFn | None = None,
                 cancel: Callable[[], bool] | None = None):
        self.s = settings or Settings()
        self.progress = progress or (lambda p, m: None)
        self.cancel = cancel or (lambda: False)
        self._wf_cache: dict[Path, np.ndarray] = {}
        self._clap_cache: dict[tuple[Path, bool], Optional[clapper.ClapAudio]] = {}

    # ------------------------------------------------------------------ utilidades
    def _wf(self, path: Path) -> np.ndarray:
        """Audio de un archivo (video o grabador) a 8 kHz mono."""
        if path not in self._wf_cache:
            self._wf_cache[path] = load_audio(path, sr=waveform.SR)
        return self._wf_cache[path]

    @staticmethod
    def _mix(group: AudioGroup, loader) -> np.ndarray:
        """Suma de las pistas del grupo, cada una normalizada y alineada por timecode."""
        out: np.ndarray | None = None
        for m in group.members:
            x = loader(m)
            if x.size == 0:
                continue
            rms = float(np.sqrt(np.mean(x ** 2)))
            if rms < 1e-5:
                continue
            x = x / rms
            if out is None:
                out = x.copy()
            else:
                n = min(out.size, x.size)
                out[:n] += x[:n]
        return out if out is not None else np.zeros(0, dtype=np.float32)

    def _gwf(self, g: AudioGroup) -> np.ndarray:
        if len(g.members) == 1:
            return self._wf(g.path)
        key = Path("#mix|" + "|".join(str(m.path) for m in g.members))
        if key not in self._wf_cache:
            self._wf_cache[key] = self._mix(g, lambda m: load_audio(m.path, sr=waveform.SR))
        return self._wf_cache[key]

    def _audio_clap(self, g: AudioGroup, tail: bool = False) -> Optional[clapper.ClapAudio]:
        for m in g.members:                        # golpe marcado a mano en alguna pista del grabador
            t = self.s.manual_audio_claps.get(m.path)
            if t is not None:
                return clapper.ClapAudio(time=float(t) + g.member_shift(m), confidence=1.0)
        key = (tuple(m.path for m in g.members), tail)
        if key not in self._clap_cache:
            try:
                secs = self.s.clap_search_seconds
                start = max(0.0, float(g.duration) - secs) if tail else 0.0
                x = self._mix(g, lambda m: load_audio(m.path, sr=clapper.AUDIO_SR, start=start, max_seconds=secs))
                self._clap_cache[key] = clapper.detect_clap_in_signal(x, clapper.AUDIO_SR, offset=start)
            except Exception:
                self._clap_cache[key] = None
        return self._clap_cache[key]

    def _check_cancel(self):
        if self.cancel():
            raise InterruptedError("Proceso cancelado")

    # ------------------------------------------------------------------ ejecución
    def run(self, video_dir: Path, audio_dir: Optional[Path]) -> RunOutput:
        self.progress(0.0, "Buscando archivos…")
        order_only = self.s.mode == "order"
        vfiles = scan_folder(Path(video_dir), "video")
        afiles = scan_folder(Path(audio_dir), "audio") if (audio_dir and not order_only) else []
        # Si la carpeta de audio es la misma que la de video, no tomar los videos como audio
        afiles = [a for a in afiles if a not in set(vfiles)]
        if not vfiles:
            raise ValueError("No se encontraron videos en la carpeta indicada.")
        fallback_note = None
        if not afiles and not order_only:
            if self.s.read_slate:
                # "Sincronizar y ordenar" sin audios externos: los videos ya traen su audio, se ordenan igual
                order_only = True
                self.s.mode = "order"
                fallback_note = ("No se encontraron audios externos en la carpeta de audio: los videos se ordenaron "
                                 "por escena / plano / toma con su propio audio, sin sincronizar.")
            else:
                raise ValueError("No se encontraron archivos de audio externos (WAV, etc.) en la carpeta de audio.\n\n"
                                 "Si los videos ya tienen su propio audio, usá «Ordenar».")

        total = len(vfiles) + len(afiles)
        videos: list[MediaInfo] = []
        audios: list[MediaInfo] = []
        for i, f in enumerate(vfiles + afiles):
            self._check_cancel()
            self.progress(0.10 * i / total, f"Leyendo {f.name}")
            info = probe(f)
            (videos if i < len(vfiles) else audios).append(info)
        audios_ok = [a for a in audios if a.error is None and a.has_audio]
        for a in audios_ok:
            a.mic = self.s.mics.get(a.path)
        if self.s.group_tracks:
            groups = group_audio(audios_ok)
        else:
            groups = [AudioGroup([a]) for a in audios_ok]
        audios = groups  # de acá en adelante cada "audio" es un grupo (una o varias pistas)

        results = [SyncResult(video=v, analyzed=True) for v in videos]
        for r in results:                          # claqueta marcada a mano en la vista previa
            t = self.s.manual_claps.get(r.video.path)
            if t is not None:
                r.clap_video_time = float(t)
        for r in results:
            if r.video.error:
                r.method, r.status = "error", "fallo"
                r.notes.append(r.video.error)

        clock_offsets: list[float] = []
        pending = [r for r in results if r.video.error is None]
        warnings: list[str] = [fallback_note] if fallback_note else []

        if order_only:
            for r in pending:
                r.method, r.status = "sin-sincro", "ok"
                if not r.video.has_audio:
                    r.notes.append("El video no tiene audio propio.")
            self._slate_pass(results, warnings, 0.10, 0.97)
            self.progress(1.0, "Listo")
            return RunOutput(results=results, audios=[], clock_offset=None, unused_audio=[], warnings=warnings)

        # ---------- Pasada 0: tomas emparejadas a mano (misma escena / plano / toma)
        paired_paths = {Path(a) for lst in self.s.manual_pairs.values() for a in lst}
        manual = [r for r in pending if r.video.path in self.s.manual_pairs]
        for i, r in enumerate(manual):
            self._check_cancel()
            self.progress(0.10 + 0.10 * i / max(1, len(manual)), f"Emparejado a mano: {r.video.name}")
            want = {Path(a) for a in self.s.manual_pairs[r.video.path]}
            subgroups = []
            for g in groups:                    # se respeta qué pistas vienen del mismo grabador
                ms = [m for m in g.members if m.path in want]
                if ms:
                    subgroups.append(AudioGroup(sorted(ms, key=mic_key)))
            if subgroups:
                self._sync_manual(r, subgroups)
        # Los audios emparejados a mano no compiten en la búsqueda automática
        audios = [g for g in groups if not any(m.path in paired_paths for m in g.members)]
        pending = [r for r in pending if r not in manual]

        # ---------- Pasada 1: forma de onda
        if self.s.mode in ("auto", "waveform") and audios:
            with_audio = [r for r in pending if r.video.has_audio]
            for i, r in enumerate(with_audio):
                self._check_cancel()
                self.progress(0.10 + 0.45 * i / max(1, len(with_audio)), f"Forma de onda: {r.video.name}")
                self._sync_waveform(r, audios, clock_offsets)
            for r in pending:
                if not r.video.has_audio and self.s.mode == "waveform":
                    r.notes.append("El video no tiene audio propio: requiere modo claqueta o automático.")

        clock = statistics.median(clock_offsets) if clock_offsets else None

        # ---------- Pasada 2: claqueta
        if self.s.mode in ("auto", "clap") and audios:
            todo = [r for r in pending if r.offset is None]
            used = {r.audio.path for r in results if r.audio is not None}
            for i, r in enumerate(todo):
                self._check_cancel()
                self.progress(0.55 + 0.25 * i / max(1, len(todo)), f"Claqueta: {r.video.name}")
                self._sync_clap(r, audios, clock, used)
                if r.audio is not None:
                    used.add(r.audio.path)

        # ---------- Pasada 2b: un mismo tramo de audio no puede estar en dos tomas de la misma cámara
        if audios:
            self.progress(0.80, "Revisando audios repetidos…")
            self._resolve_conflicts(results, audios, clock_offsets, clock, warnings)

        # ---------- Pasada 3: otros grabadores de la misma toma (corbateros, cámara de audio extra…)
        if self.s.extra_recorders and len(audios) > 1:
            synced = [r for r in results if r.offset is not None and r.audio is not None and r not in manual]
            for i, r in enumerate(synced):
                self._check_cancel()
                self.progress(0.80 + 0.07 * i / max(1, len(synced)), f"Otros grabadores: {r.video.name}")
                self._find_extras(r, audios)

        # ---------- Pasada 4: escena / plano / toma
        if self.s.read_slate:
            self._slate_pass(results, warnings, 0.87, 0.97)

        self.progress(0.97, "Preparando resultados…")
        used_paths = {m.path for r in results if r.audio is not None and r.offset is not None for m in r.audio.members}
        used_paths |= {m.path for r in results for e in r.extras for m in e.audio.members}
        unused = [g for g in groups if not any(m.path in used_paths for m in g.members)]
        if manual:
            warnings.append(f"{len(manual)} toma{'s' if len(manual) > 1 else ''} emparejada{'s' if len(manual) > 1 else ''} "
                            "a mano por escena / plano / toma.")
        self.progress(1.0, "Listo")
        return RunOutput(results=results, audios=groups, clock_offset=clock, unused_audio=unused, warnings=warnings)

    # ------------------------------------------------------------------ forma de onda
    def _expected_d(self, v: MediaInfo, a: AudioGroup, clock: Optional[float]) -> Optional[float]:
        """Desfase esperado (s del audio en t=0 del video) según la fecha de grabación."""
        if v.creation_time is None or a.creation_time is None:
            return None
        return (v.creation_time - (clock or 0.0)) - a.creation_time

    def _sync_waveform(self, r: SyncResult, audios: list[AudioGroup], clock_offsets: list[float]):
        v = r.video
        try:
            cam = self._wf(v.path)
        except Exception as e:
            r.notes.append(f"No se pudo leer el audio de cámara: {e}")
            return
        if cam.size == 0 or float(np.sqrt(np.mean(cam ** 2))) < 1e-4:
            r.notes.append("El audio de cámara está mudo.")
            return
        clock = statistics.median(clock_offsets) if clock_offsets else None

        def distance(a: AudioGroup) -> float:
            d = self._expected_d(v, a, clock)
            if d is None:
                return 0.0
            # distancia de d al intervalo [−dur_video, dur_audio]
            return max(0.0, -float(v.duration) - d, d - float(a.duration))

        pref = {Path(p) for p in self.s.preferred_pairs.get(v.path, [])}
        is_pref = lambda a: any(m.path in pref for m in a.members)
        best: tuple[float, AudioGroup, waveform.WaveformResult] | None = None
        best_pref = None
        for a in sorted(audios, key=lambda a: (not is_pref(a), distance(a))):
            self._check_cancel()
            try:
                res = waveform.correlate(cam, self._gwf(a))
            except Exception:
                continue
            if res is None or not waveform.overlap_ok(res.offset, float(v.duration), float(a.duration)):
                continue
            if is_pref(a) and (best_pref is None or res.ratio > best_pref[0]):
                best_pref = (res.ratio, a, res)
            if best is None or res.ratio > best[0]:
                best = (res.ratio, a, res)
            if res.ratio >= self.s.wf_strong_ratio:
                break
        # El audio con la misma escena / plano / toma gana si coincide razonablemente
        # (en tomas de la misma escena se repite el texto y otra toma puede "parecerse")
        if best_pref is not None and best_pref[0] >= self.s.wf_accept_ratio and best_pref[0] >= 0.6 * best[0]:
            best = best_pref
        if best is None or best[0] < self.s.wf_accept_ratio:
            ratio = f"{best[0]:.2f}" if best else "—"
            r.notes.append(f"Forma de onda sin coincidencia clara (relación de pico {ratio}).")
            return
        ratio, a, res = best
        r.audio, r.offset, r.method = a, float(res.offset), "waveform"
        r.confidence = float(np.clip((ratio - 1.0) / (self.s.wf_ok_ratio * 2 - 1.0), 0, 1))
        r.status = "ok" if ratio >= self.s.wf_ok_ratio else "revisar"
        r.notes.append(f"Relación de pico {ratio:.1f}.")
        if v.creation_time is not None and a.creation_time is not None:
            clock_offsets.append(v.creation_time - (a.creation_time + r.offset))

    # ------------------------------------------------------------------ audios repetidos
    @staticmethod
    def _overlap(a: SyncResult, b: SyncResult) -> bool:
        """¿Las dos tomas usan el mismo tramo del audio? (en el tiempo del archivo de audio)"""
        a0, a1 = a.offset, a.offset + float(a.video.duration)
        b0, b1 = b.offset, b.offset + float(b.video.duration)
        ov = min(a1, b1) - max(a0, b0)
        return ov > min(2.0, 0.25 * min(a1 - a0, b1 - b0))

    def _resolve_conflicts(self, results: list[SyncResult], audios: list[AudioGroup], clock_offsets: list,
                           clock: Optional[float], warnings: list):
        """Si dos videos de la misma cámara quedaron en el mismo tramo de un audio, uno está mal:
        se queda con el audio la toma con mejor coincidencia y la otra se vuelve a buscar sin ese audio.
        (Con dos cámaras distintas grabando la misma toma, compartir el audio es correcto.)"""
        banned: dict[int, set] = {}
        rank = {"manual": 3, "waveform": 2, "clap-audio": 1, "clap": 1}
        moved = 0
        for _round in range(4):
            by_audio: dict[Path, list[SyncResult]] = {}
            for r in results:
                if r.audio is not None and r.offset is not None:
                    by_audio.setdefault(r.audio.path, []).append(r)
            losers: list[tuple[SyncResult, SyncResult]] = []
            for rs in by_audio.values():
                if len(rs) < 2:
                    continue
                rs = sorted(rs, key=lambda x: (rank.get(x.method, 0) == 3, x.confidence, rank.get(x.method, 0)),
                            reverse=True)
                kept: list[SyncResult] = []
                for r in rs:
                    clash = next((k for k in kept if device_key(k.video) == device_key(r.video) and self._overlap(k, r)),
                                 None)
                    if clash is None or r.method == "manual":
                        kept.append(r)
                    else:
                        losers.append((r, clash))
            if not losers:
                break
            for r, winner in losers:
                self._check_cancel()
                banned.setdefault(id(r), set()).add(r.audio.path)
                lost = r.audio.name
                r.audio, r.offset, r.method, r.confidence, r.status = None, None, "none", 0.0, "fallo"
                r.extras = []
                r.notes.append(f"Se descartó {lost}: ese tramo coincide mejor con {winner.video.name}.")
                pool = [a for a in audios if a.path not in banned[id(r)]]
                if self.s.mode in ("auto", "waveform") and r.video.has_audio:
                    self._sync_waveform(r, pool, clock_offsets)
                if r.offset is None and self.s.mode in ("auto", "clap"):
                    used = {x.audio.path for x in results if x.audio is not None and x.offset is not None}
                    self._sync_clap(r, pool, clock, used)
                moved += 1
        # Lo que siga en conflicto después de varias vueltas queda sin sincronizar, para revisar a mano
        by_audio = {}
        for r in results:
            if r.audio is not None and r.offset is not None:
                by_audio.setdefault(r.audio.path, []).append(r)
        for rs in by_audio.values():
            rs.sort(key=lambda x: (x.method == "manual", x.confidence), reverse=True)
            for i, r in enumerate(rs):
                if r.method == "manual":
                    continue
                if any(device_key(k.video) == device_key(r.video) and self._overlap(k, r) for k in rs[:i]):
                    r.notes.append(f"{r.audio.name} también está en otra toma de la misma cámara: revisar.")
                    r.audio, r.offset, r.method, r.confidence, r.status = None, None, "none", 0.0, "fallo"
        if moved:
            warnings.append(f"{moved} toma{'s' if moved != 1 else ''} tenían el mismo tramo de audio que otra: "
                            "se volvieron a buscar.")

    # ------------------------------------------------------------------ claqueta
    def _sync_clap(self, r: SyncResult, audios: list[AudioGroup], clock: Optional[float], used: set[Path]):
        v = r.video
        vdur = float(v.duration)
        if not v.has_video:
            r.notes.append("El archivo no tiene imagen.")
            return

        # 0) Golpe marcado a mano en la vista previa: manda sobre la detección
        mt = self.s.manual_claps.get(v.path)
        tail = False
        vc = None
        cam_clap = None
        if mt is not None:
            mt = float(mt)
            tail = vdur > self.s.clap_search_seconds and mt > max(self.s.clap_search_seconds, vdur / 2)

        # 1) Cierre de la claqueta en la imagen (cabeza; si no aparece, cola)
        try:
            if mt is None:
                vc = clapper.detect_clap_video(v.path, self.s.clap_search_seconds, duration=vdur)
            if mt is None and (vc is None or vc.confidence < 0.2) and self.s.try_tail_slate \
                    and vdur > self.s.clap_search_seconds:
                vt = clapper.detect_clap_video(v.path, self.s.clap_search_seconds, tail=True, duration=vdur)
                if vt is not None and (vc is None or vt.confidence > vc.confidence):
                    vc, tail = vt, True
        except Exception as e:
            r.notes.append(f"No se pudo analizar la imagen: {e}")

        # Golpe en el audio de cámara (si existe): más preciso que la imagen
        if v.has_audio and mt is None:
            try:
                cam_clap = clapper.detect_clap_in_signal(
                    load_audio(v.path, sr=clapper.AUDIO_SR, max_seconds=self.s.clap_search_seconds), clapper.AUDIO_SR)
            except Exception:
                cam_clap = None

        if mt is None and (vc is None or vc.confidence < 0.05) and (cam_clap is None or cam_clap.confidence < 0.4):
            r.notes.append("No se detectó el cierre de la claqueta.")
            return

        # 2) Audios candidatos: cercanos en fecha/hora (corrigiendo el reloj), preferentemente no usados
        def rank(a: AudioGroup) -> float:
            d = self._expected_d(v, a, clock)
            gap = 0.0 if d is None else max(0.0, -vdur - d, d - float(a.duration))
            return gap + (30.0 if a.path in used else 0.0)

        cands = sorted(audios, key=rank)[: self.s.max_candidates]

        best = None  # (score, audio, d, a_clap, v_time, conf, method)
        for a in cands:
            self._check_cancel()
            ac = self._audio_clap(a, tail=tail)
            if ac is None:
                continue
            exp_d = self._expected_d(v, a, clock)
            a_times = [(ac.time, ac.confidence)] + [(t, ac.confidence * 0.5) for t in ac.candidates[:2]]
            v_times: list[tuple[float, float, str]] = [(mt, 1.0, "clap")] if mt is not None else []
            if vc is not None:
                top = vc.scored[0][1] if vc.scored else 1.0
                v_times += [(t, vc.confidence * (s / top), "clap") for t, s in vc.scored[:3] if s >= 0.3 * top]
            if cam_clap is not None and cam_clap.confidence >= 0.4:
                v_times.append((cam_clap.time, cam_clap.confidence, "clap-audio"))
            for at, aconf in a_times:
                for vt, vconf, meth in v_times:
                    d = at - vt
                    if not waveform.overlap_ok(d, vdur, float(a.duration)):
                        continue
                    conf = float(np.sqrt(max(aconf, 0) * max(vconf, 0)))
                    score = conf
                    if exp_d is not None and clock is not None:
                        # Con el reloj calibrado por la forma de onda, la fecha debe coincidir (±15 s)
                        score *= float(np.exp(-abs(d - exp_d) / 15.0))
                    if a.path in used:
                        score *= 0.7
                    if best is None or score > best[0]:
                        best = (score, a, d, at, vt, conf, meth)

        if best is None or best[5] < self.s.clap_accept:
            r.notes.append("No se encontró un audio con golpe de claqueta compatible.")
            if mt is not None:
                r.clap_video_time = mt
            elif vc is not None:
                r.clap_video_time = vc.time
                r.thumbs = self._thumbs(v, vc)
            return
        score, a, d, at, vt, conf, meth = best
        r.audio, r.offset, r.method, r.confidence = a, float(d), meth, conf
        r.clap_audio_time, r.clap_video_time = at, vt
        r.status = "ok" if conf >= self.s.clap_ok else "revisar"
        if mt is not None:
            r.notes.append("Claqueta marcada a mano.")
        if tail:
            r.notes.append("Claqueta de cola.")
        if meth == "clap-audio":
            r.notes.append("Golpe detectado en el audio de cámara.")
        if vc is not None:
            r.thumbs = self._thumbs(v, vc, chosen=vt)
        exp_d = self._expected_d(v, a, clock)
        if clock is not None and exp_d is not None and abs(d - exp_d) > 30:
            r.status = "revisar"
            r.notes.append("La hora de grabación no coincide con el audio elegido.")

    # ------------------------------------------------------------------ emparejado a mano
    def _sync_manual(self, r: SyncResult, subgroups: list[AudioGroup]):
        """El par ya está verificado a mano: solo se calcula el desfase de cada grabador.
        Si no se puede, el audio se coloca al inicio del video y la toma queda para revisar."""
        v = r.video
        vdur = float(v.duration)
        cam = None
        if v.has_audio:
            try:
                cam = self._wf(v.path)
                if cam.size == 0 or float(np.sqrt(np.mean(cam ** 2))) < 1e-4:
                    cam = None
            except Exception:
                cam = None
        found: list[tuple[AudioGroup, float, str, float]] = []
        pending: list[AudioGroup] = []
        for g in subgroups:
            res = None
            if cam is not None:
                try:
                    res = waveform.correlate(cam, self._gwf(g))
                except Exception:
                    res = None
            if res is not None and res.ratio >= self.s.wf_accept_ratio and \
                    waveform.overlap_ok(res.offset, vdur, float(g.duration)):
                conf = float(np.clip((res.ratio - 1.0) / (self.s.wf_ok_ratio * 2 - 1.0), 0, 1))
                found.append((g, float(res.offset), "forma de onda", conf))
            else:
                pending.append(g)
        def try_clap(g) -> bool:
            tmp = SyncResult(video=v)
            try:
                self._sync_clap(tmp, [g], None, set())
            except InterruptedError:
                raise
            except Exception:
                tmp.offset = None
            if tmp.clap_video_time is not None and r.clap_video_time is None:
                r.clap_video_time, r.thumbs = tmp.clap_video_time, tmp.thumbs
            if tmp.offset is None:
                return False
            found.append((g, tmp.offset, "claqueta", tmp.confidence))
            if r.clap_audio_time is None:
                r.clap_audio_time = tmp.clap_audio_time
            r.thumbs = r.thumbs or tmp.thumbs
            return True

        def try_against_reference(g) -> bool:
            ref = SyncResult(video=v, audio=found[0][0], offset=found[0][1])
            self._find_extras(ref, [g])
            if ref.extras:
                found.append((g, ref.extras[0].offset, "forma de onda", 0.9))
                return True
            return False

        # 1) si ningún grabador coincidió con el audio de cámara, ubicar uno por claqueta (en orden de micrófono)
        if not found:
            for g in list(pending):
                if try_clap(g):
                    pending.remove(g)
                    break
        # 2) los demás grabadores contra el ya ubicado (sirve con video mudo y con archivos largos)
        if found:
            for g in list(pending):
                if try_against_reference(g):
                    pending.remove(g)
        # 3) lo que quede, por su propia claqueta
        for g in list(pending):
            if try_clap(g):
                pending.remove(g)
        for g in pending:                        # sin desfase calculable: al inicio, para revisar
            found.append((g, 0.0, "al inicio", 0.0))

        found.sort(key=lambda f: (f[2] == "al inicio", mic_key(f[0].main)))
        g0, off0, how0, conf0 = found[0]
        r.audio, r.offset, r.method = g0, off0, "manual"
        r.extras = [ExtraTrack(audio=g, offset=off, ratio=0.0) for g, off, _h, _c in found[1:]]
        r.confidence = min(c for *_x, c in found)
        r.status = "revisar" if any(h == "al inicio" for _g, _o, h, _c in found) or r.confidence < 0.5 else "ok"
        r.notes.append("Emparejado a mano por escena / plano / toma.")
        for g, off, how, _c in found:
            label = ", ".join(m.mic or m.name for m in g.members)
            if how == "al inicio":
                r.notes.append(f"{label}: no se pudo calcular el desfase, colocado al inicio del video.")
            else:
                r.notes.append(f"{label}: desfase por {how} ({off:+.3f} s).")

    # ------------------------------------------------------------------ grabadores extra
    def _find_extras(self, r: SyncResult, audios: list[AudioGroup]):
        """Busca otros grabadores que hayan registrado la misma toma, comparándolos contra el
        audio principal ya sincronizado (sirve también para videos sin audio propio)."""
        g, d = r.audio, float(r.offset)
        vdur = float(r.video.duration)
        main = self._gwf(g)
        sr = waveform.SR
        a0 = max(0.0, d)                                # tramo del audio principal que cubre el video
        a1 = min(float(g.duration), d + vdur)
        if a1 - a0 < 1.0:
            return
        seg = main[int(a0 * sr): int(a1 * sr)]
        t0 = a0 - d                                     # instante del video donde empieza el tramo

        def gap(h: AudioGroup) -> float:
            if h.creation_time is None or g.creation_time is None:
                return 0.0
            # momento aproximado de la toma en el reloj de este grabador (relojes pueden diferir)
            e = (g.creation_time + a0) - h.creation_time
            return max(0.0, -e, e - float(h.duration))

        dk = device_key(g.main)
        # Otro archivo del mismo grabador es otra toma (las pistas simultáneas ya vienen agrupadas):
        # solo cuentan los archivos de OTRO equipo que haya grabado al mismo tiempo.
        others = [h for h in audios if h.path != g.path and device_key(h.main) != dk]
        for h in sorted(others, key=gap)[: self.s.extra_candidates]:
            self._check_cancel()
            try:
                res = waveform.correlate(seg, self._gwf(h))
            except Exception:
                continue
            if res is None or res.ratio < self.s.extra_accept_ratio:
                continue
            off = float(res.offset) - t0
            if not waveform.overlap_ok(off, vdur, float(h.duration)):
                continue
            if not self._consistent(seg, self._gwf(h), float(res.offset)):
                continue
            r.extras.append(ExtraTrack(audio=h, offset=off, ratio=float(res.ratio)))
        if r.extras:
            r.notes.append("Grabadores adicionales: " + ", ".join(e.audio.name for e in r.extras) + ".")

    @staticmethod
    def _consistent(seg: np.ndarray, other: np.ndarray, offset: float, tol: float = 0.003) -> bool:
        """Confirma una coincidencia partiendo el tramo en pedazos: cada pedazo tiene que dar el
        mismo desfase. Dos golpes de claqueta distintos pueden coincidir entre sí, pero el resto
        del contenido (diálogo, ambiente) no."""
        sr = waveform.SR
        n = seg.size
        k = 4 if n >= 16 * sr else 3 if n >= 9 * sr else 2 if n >= 6 * sr else 1
        if k == 1:
            return True
        size = n // k
        rms_all = float(np.sqrt(np.mean(seg ** 2))) + 1e-12
        counted = good = 0
        for i in range(k):
            piece = seg[i * size:(i + 1) * size]
            if float(np.sqrt(np.mean(piece ** 2))) < 0.15 * rms_all:
                continue                       # tramo casi en silencio: no aporta
            a = int(max(0.0, offset + i * size / sr - 2.0) * sr)
            b = int(min(other.size, (offset + (i + 1) * size / sr + 2.0) * sr))
            if b - a < piece.size // 2:
                continue
            counted += 1
            res = waveform.correlate(piece, other[a:b])
            if res is not None and res.ratio >= 1.8 and abs(a / sr + res.offset - (offset + i * size / sr)) <= tol:
                good += 1
        # Todos los tramos con sonido tienen que dar el mismo desfase
        return counted >= 2 and good == counted

    # ------------------------------------------------------------------ escena / plano / toma
    def _slate_pass(self, results: list[SyncResult], warnings: list[str], p0: float, p1: float):
        todo = [r for r in results if r.video.error is None and r.video.has_video and r.video.path not in self.s.skip_slate]
        if not todo:
            return
        self.progress(p0, "Cargando lectura de claqueta y voz…")
        ocr = asr = None
        try:
            ocr = slate_mod.SlateOCR()
        except Exception as e:
            warnings.append(f"Lectura de claqueta no disponible ({e}).")
        try:
            asr = slate_mod.SlateASR()
        except Exception as e:
            warnings.append(f"Reconocimiento de voz no disponible ({e}).")
        for i, r in enumerate(todo):
            self._check_cancel()
            self.progress(p0 + (p1 - p0) * i / len(todo), f"Escena/plano/toma: {r.video.name}")
            try:
                self._read_slate(r, ocr, asr)
            except InterruptedError:
                raise
            except Exception as e:
                r.notes.append(f"No se pudo leer escena/plano/toma: {e}")

    def _read_slate(self, r: SyncResult, ocr, asr):
        v = r.video
        vdur = float(v.duration)
        clap_t = r.clap_video_time
        if clap_t is None:
            try:
                vc = clapper.detect_clap_video(v.path, self.s.clap_search_seconds, duration=vdur)
                if vc is not None and vc.confidence >= 0.15:
                    clap_t = vc.time
                    r.clap_video_time = clap_t      # para saltar a la claqueta en la previsualización
            except Exception:
                pass

        # Claqueta: frames en los que la pizarra está a la vista (antes y justo después del golpe)
        ocr_info = None
        if ocr is not None:
            if clap_t is not None:
                times = [clap_t + d for d in (-1.0, -0.5, -0.15, 0.1)]
            else:
                times = [t for t in (0.5, 1.5, 3.0, 5.0, 8.0) if t < vdur]
            frames, rgb_mid = [], None
            for k, t in enumerate(t for t in times if 0 <= t < vdur):
                img = grab_frame_rgb(v.path, t, width=1280)
                if img is None:
                    continue
                frames.append(np.ascontiguousarray(img[:, :, ::-1]))   # RGB -> BGR
                if rgb_mid is None or k == 1:
                    rgb_mid = img
            if frames:
                ocr_info = ocr.read(frames)
                if ocr_info is not None and rgb_mid is not None:
                    small = rgb_mid[::4, ::4] if rgb_mid.shape[1] >= 1280 else rgb_mid
                    r.slate_thumb = encode_jpeg(np.ascontiguousarray(small))

        # Voz: se usa el audio del grabador si está sincronizado (más limpio), si no el de cámara
        voice_info = None
        if asr is not None:
            w0 = max(0.0, (clap_t - 12.0) if clap_t is not None else 0.0)
            w1 = min(vdur, (clap_t + 1.5) if clap_t is not None else 20.0)
            sr = slate_mod.SlateASR.SR
            seg = None
            if r.audio is not None and r.offset is not None:
                a0 = max(0.0, r.offset + w0)
                seg = self._mix(r.audio, lambda m: load_audio(m.path, sr=sr, start=a0, max_seconds=w1 - w0))
            elif v.has_audio:
                seg = load_audio(v.path, sr=sr, start=w0, max_seconds=w1 - w0)
            if seg is not None and seg.size:
                voice_info = asr.read(seg)

        meta = slate_mod.from_recorder_metadata(r.audio.main.path) if r.audio is not None else None
        name = slate_mod.from_filename(v.path.stem)
        if name is None and r.audio is not None:
            name = slate_mod.from_filename(r.audio.main.path.stem)
        r.slate = slate_mod.merge(ocr_info, voice_info, meta, name)
        if r.slate is not None and r.slate.review:
            r.notes.append("Claqueta y voz no coinciden en escena/plano/toma: revisar.")

    # ------------------------------------------------------------------ miniaturas
    def _thumbs(self, v: MediaInfo, vc: clapper.ClapVideo, chosen: Optional[float] = None) -> list[tuple[str, bytes]]:
        t = chosen if chosen is not None else vc.time
        fd = float(v.frame_duration)
        out = []
        for label, tt in (("anterior", t - fd), ("cierre", t), ("siguiente", t + fd)):
            try:
                img = grab_frame_rgb(v.path, max(0.0, tt), width=320)
            except Exception:
                img = None
            if img is None:
                continue
            img = np.ascontiguousarray(img)
            if label == "cierre" and abs(t - vc.time) < fd / 2:
                h, w = img.shape[:2]
                x, y, bw, bh = vc.box
                x0, y0 = max(0, int(x * w)), max(0, int(y * h))
                x1, y1 = min(w - 1, int((x + bw) * w)), min(h - 1, int((y + bh) * h))
                col = np.array([255, 200, 0], dtype=np.uint8)   # recuadro ámbar
                img[y0:y0 + 2, x0:x1] = col
                img[y1 - 1:y1 + 1, x0:x1] = col
                img[y0:y1, x0:x0 + 2] = col
                img[y0:y1, x1 - 1:x1 + 1] = col
            data = encode_jpeg(img)
            if data:
                out.append((label, data))
        return out
