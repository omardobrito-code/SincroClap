"""Renombrado de archivos según escena / plano / toma, con vista previa y registro para deshacer."""

from __future__ import annotations

import csv
import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .engine import SyncResult
from .slate import SlateInfo

PATTERNS = {
    "corto_original": "E03_P02_T01_A001  (escena, plano, toma + nombre original)",
    "corto": "E03_P02_T01",
    "largo": "Esc 3 - Plano 2 - Toma 1",
}

# Prefijo que agrega SincroClap (para no duplicarlo si se renombra dos veces)
# Nombre que ya puso SincroClap (E02_P01_T01B_Boom1_…). Se quita completo, aunque esté repetido,
# para no volver a agregarlo al renombrar otra vez (tomas con letra: T01B, escenas 3C, 12A…)
_OUR_PREFIX = re.compile(r"^(?:(?:E\d{1,4}[A-Z]{0,3}_(?:P\d{1,4}[A-Z]{0,3}_)?T\d{1,4}[A-Z]{0,3}_"
                         r"(?:(?:Boom\d+|Corbatero\d+|MicDeCamara|Otro)_)?)|"
                         r"(?:Esc \w+ - (?:Plano \w+ - )?Toma \w+ - ))+", re.IGNORECASE)
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


# Prefijo del usuario (proyecto, fecha, locación, capítulo…): hasta 10 letras o números, punto, guion y guion bajo
PREFIX_MAX = 10
PREFIX_RE = re.compile(r"^[A-Za-z0-9._-]{1,%d}$" % PREFIX_MAX)


def join_prefix(prefix: Optional[str], stem: str) -> str:
    """'CAP01' + 'E03_T01' -> 'CAP01_E03_T01'. Si el prefijo ya termina en . - o _, no se agrega otro separador."""
    if not prefix:
        return stem
    return prefix + ("" if prefix[-1] in "._-" else "_") + stem


def strip_prefix(stem: str, *prefixes: Optional[str]) -> str:
    """Quita del comienzo del nombre el prefijo (actual o anterior) para no duplicarlo."""
    for p in prefixes:
        head = join_prefix(p, "") if p else ""
        if head and stem.startswith(head) and len(stem) > len(head):
            return stem[len(head):]
    return stem


def _pad(v: str) -> str:
    m = re.match(r"^(\d+)(.*)$", v)
    return f"{int(m.group(1)):02d}{m.group(2)}" if m else v


def base_name(slate: SlateInfo, original_stem: str, pattern: str) -> Optional[str]:
    if slate is None or not slate.scene or not slate.take:
        return None
    sc, sh, tk = slate.scene, slate.shot, slate.take
    stem = _OUR_PREFIX.sub("", original_stem)
    if pattern == "largo":
        name = f"Esc {sc}" + (f" - Plano {sh}" if sh else "") + f" - Toma {tk}"
    else:
        name = f"E{_pad(sc)}" + (f"_P{_pad(sh)}" if sh else "") + f"_T{_pad(tk)}"
        if pattern == "corto_original":
            name += f"_{stem}"
    return _BAD.sub("_", name).strip()


@dataclass
class RenameItem:
    src: Path
    dst: Path
    kind: str              # "video" | "audio"
    result: SyncResult
    review: bool
    enabled: bool = True
    manual: bool = False       # sin escena/plano/toma: el nombre se escribe a mano


def _mic_tag(mic: Optional[str]) -> str:
    """'Mic de cámara' -> 'MicDeCamara', 'Boom 1' -> 'Boom1' (sin tildes ni espacios, para nombres de archivo)."""
    import unicodedata
    plain = "".join(c for c in unicodedata.normalize("NFD", mic or "") if unicodedata.category(c) != "Mn")
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[^0-9A-Za-z]+", plain) if w)


def audio_name(slate: SlateInfo, m, pattern: str, video_stem: str, stem: Optional[str] = None) -> Optional[str]:
    """Nombre de un audio de la toma: escena/plano/toma + micrófono (+ nombre original).
    `stem`: nombre original sin el prefijo del usuario."""
    prefix = base_name(slate, "", "corto")
    if not prefix:
        return None
    tag = _mic_tag(getattr(m, "mic", None))
    orig = _OUR_PREFIX.sub("", stem if stem is not None else m.path.stem)
    while tag and orig.lower().startswith(tag.lower() + "_"):      # mic con nombre propio (ej. Lavalier)
        orig = _OUR_PREFIX.sub("", orig[len(tag) + 1:])
    if pattern == "largo":
        name = base_name(slate, "", "largo") + (f" - {m.mic}" if tag else f" - {orig}")
    elif pattern == "corto_original":
        name = f"{prefix}_{tag}_{orig}" if tag else f"{prefix}_{orig}"
    else:
        if tag:
            name = f"{prefix}_{tag}"
        else:
            # sin micrófono: se conserva el sufijo de pista (Tr1, LR…) para que no choquen
            suf = m.path.stem[len(re.sub(r'(?:[_\-\s](?:tr\s?\w{1,2}|lr|ms|mix\w?|ch\s?\d+|\d{1,2})|s\d{2})$', '',
                                         m.path.stem, flags=re.I)):]
            name = f"{video_stem}{suf}" if suf else f"{video_stem}_{orig}"
    return _BAD.sub("_", name).strip()


def plan(results: list, pattern: str, include_audio: bool, audio_rows: Optional[list] = None,
         prefixes: Optional[dict] = None) -> list[RenameItem]:
    """results: filas de video (SyncResult). audio_rows: filas de audio sueltas clasificadas a mano.
    prefixes: {ruta: (prefijo elegido, prefijo que ya tiene el archivo)}. El prefijo se conserva al renombrar;
    los audios de una toma sin prefijo propio llevan el del video."""
    prefixes = prefixes or {}

    def pref(p: Path):
        return prefixes.get(p, (None, None))

    def core(p: Path) -> str:
        want, disk = pref(p)
        return strip_prefix(p.stem, want, disk)

    items: list[RenameItem] = []
    taken: set[Path] = set()
    planned: set[Path] = set()

    # Un audio se renombra solo si pertenece a una única toma (no los archivos largos compartidos)
    uses: dict[Path, int] = {}
    for r in results:
        if r.audio is not None and r.offset is not None:
            for m in r.audio.members:
                uses[m.path] = uses.get(m.path, 0) + 1
            for e in r.extras:
                for m in e.audio.members:
                    uses[m.path] = uses.get(m.path, 0) + 1

    def unique(p: Path, own: Optional[Path] = None) -> Path:
        cand, k = p, 2
        # el mismo archivo con el mismo nombre no es un choque (renombrar dos veces no agrega _2)
        while cand in taken or (cand.exists() and cand != own and cand not in {i.src for i in items}):
            cand = p.with_name(f"{p.stem}_{k}{p.suffix}")
            k += 1
        taken.add(cand)
        return cand

    def add_audio(m, slate, vstem, r, review, vprefix=None):
        if m.path in planned:
            return
        an = audio_name(slate, m, pattern, vstem, core(m.path))
        if not an:
            return
        an = join_prefix(pref(m.path)[0] or vprefix, an)
        planned.add(m.path)
        adst = unique(m.path.with_name(an + m.path.suffix), m.path)
        if adst != m.path:
            items.append(RenameItem(m.path, adst, "audio", r, review))

    for r in results:
        if r.video.error:
            continue
        vpre = pref(r.video.path)[0]
        b = base_name(r.slate, core(r.video.path), pattern) if r.slate is not None else None
        if not b:
            # sin claqueta / voz legible: queda en la lista para escribirlo a mano (con el prefijo, si tiene)
            keep = r.video.path.with_name(join_prefix(vpre, core(r.video.path)) + r.video.path.suffix)
            items.append(RenameItem(r.video.path, keep, "video", r, False, enabled=False, manual=True))
            taken.add(keep)
            continue
        review = bool(r.slate.review) or r.slate.confidence < 0.4
        vdst = unique(r.video.path.with_name(join_prefix(vpre, b) + r.video.path.suffix), r.video.path)
        if vdst != r.video.path:
            items.append(RenameItem(r.video.path, vdst, "video", r, review))
        if include_audio and r.audio is not None and r.offset is not None:
            members = list(r.audio.members) + [m for e in r.extras for m in e.audio.members]
            vcore = strip_prefix(vdst.stem, vpre)
            for m in members:
                if uses.get(m.path) == 1:
                    add_audio(m, r.slate, vcore, r, review, vpre)
    # Audios clasificados a mano (aunque no se hayan sincronizado)
    if include_audio:
        for row in audio_rows or []:
            sl = row.slate
            if sl is None or not sl.scene or not sl.take or row.info.path in planned:
                continue
            add_audio(row.info, sl, base_name(sl, core(row.info.path), "corto"), row, bool(sl.review))
    return items


def _repoint(r, old: Path, new: Path) -> None:
    """Actualiza la ruta en la fila (video, audio suelto o pistas del grabador sincronizado)."""
    if hasattr(r, "video") and r.video.path == old:
        r.video.path = new
    if hasattr(r, "info") and r.info.path == old:
        r.info.path = new
    grp = getattr(r, "audio", None)
    if grp is not None:
        for m in grp.members:
            if m.path == old:
                m.path = new


def apply(items: list[RenameItem], log_dir: Path) -> tuple[list[RenameItem], list[tuple[RenameItem, str]], Path]:
    """Renombra los seleccionados. Devuelve (hechos, errores, registro para deshacer)."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / f"deshacer_renombrado_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    done: list[RenameItem] = []
    errors: list[tuple[RenameItem, str]] = []
    with open(log, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["nombre_nuevo", "nombre_original"])
        for it in items:
            if not it.enabled or it.dst == it.src:
                continue
            try:
                if it.dst.exists():
                    raise FileExistsError(f"ya existe {it.dst.name}")
                it.src.rename(it.dst)
                w.writerow([str(it.dst), str(it.src)])
                fh.flush()
                done.append(it)
            except Exception as e:      # archivo abierto en otro programa, permisos, etc.
                errors.append((it, str(e)))
    # Actualizar las rutas en el análisis para volver a exportar las líneas de tiempo
    for it in done:
        _repoint(it.result, it.src, it.dst)
    return done, errors, log


def undo(log: Path, results: Optional[list[SyncResult]] = None) -> tuple[int, list[str]]:
    rows = []
    with open(log, newline="", encoding="utf-8-sig") as fh:
        r = csv.reader(fh, delimiter=";")
        next(r, None)
        rows = [(Path(a), Path(b)) for a, b in r]
    ok, errs = 0, []
    back: dict[Path, Path] = {}
    for new, old in reversed(rows):
        try:
            if old.exists():
                raise FileExistsError(f"ya existe {old.name}")
            new.rename(old)
            back[new] = old
            ok += 1
        except Exception as e:
            errs.append(f"{new.name}: {e}")
    if results:
        for res in results:
            for new, old in back.items():
                _repoint(res, new, old)
    return ok, errs
