"""Clasificación guardada junto a los archivos: valoración y escena / plano / toma de cada uno.

Se guarda un archivo `SincroClap_clasificacion.json` en cada carpeta con medios clasificados,
así la clasificación se retoma otro día o desde otra computadora (las claves son nombres de archivo).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .media import MediaInfo
from .slate import SlateInfo

CATALOG_NAME = "SincroClap_clasificacion.json"


@dataclass
class AudioRow:
    """Fila de un archivo de audio en la tabla (clasificable aunque no se sincronice)."""
    info: MediaInfo
    rating: Optional[str] = None
    slate: Optional[SlateInfo] = None
    pending_name: Optional[str] = None
    prefix: Optional[str] = None           # prefijo elegido (proyecto, fecha, capítulo…)
    clap_mark: Optional[float] = None      # golpe de claqueta marcado a mano (s del archivo)
    prefix_disk: Optional[str] = None      # prefijo con el que ya empieza el archivo en disco

    @property
    def path(self) -> Path:
        return self.info.path


def _slate_to_dict(sl: Optional[SlateInfo]) -> Optional[dict]:
    if sl is None or sl.empty:
        return None
    return {"escena": sl.scene, "plano": sl.shot, "toma": sl.take, "fuente": sl.source,
            "revisar": bool(sl.review)}


def _slate_from_dict(d: Optional[dict]) -> Optional[SlateInfo]:
    if not d:
        return None
    sl = SlateInfo(scene=d.get("escena"), shot=d.get("plano"), take=d.get("toma"),
                   source=d.get("fuente") or "manual", review=bool(d.get("revisar")))
    sl.confidence = 1.0 if sl.source == "manual" else 0.6
    sl.detail["guardado"] = sl.label()
    return None if sl.empty else sl


def load(paths: list[Path]) -> dict[Path, dict]:
    """Devuelve {ruta: {"rating": …, "slate": SlateInfo|None, "mic": …, "prefix": …}} para los archivos que figuran guardados."""
    out: dict[Path, dict] = {}
    cache: dict[Path, dict] = {}
    for p in paths:
        folder = p.parent
        if folder not in cache:
            f = folder / CATALOG_NAME
            try:
                cache[folder] = json.loads(f.read_text(encoding="utf-8")).get("archivos", {}) if f.exists() else {}
            except Exception:
                cache[folder] = {}
        e = cache[folder].get(p.name)
        if e:
            out[p] = {"rating": e.get("valoracion"), "slate": _slate_from_dict(e.get("claqueta")), "mic": e.get("mic"),
                      "prefix": e.get("prefijo"), "clap": e.get("golpe_claqueta"),
                      "color": (e.get("gamma"), e.get("espacio_color")) if (e.get("gamma") or e.get("espacio_color")) else None}
    return out


def save(rows: list) -> list[Path]:
    """Guarda valoración y escena/plano/toma de cada fila (videos y audios) en su carpeta."""
    by_folder: dict[Path, dict] = {}
    for r in rows:
        p = r.video.path if hasattr(r, "video") else r.info.path
        entry = {}
        if r.rating:
            entry["valoracion"] = r.rating
        if not hasattr(r, "video") and r.info.mic:
            entry["mic"] = r.info.mic
        if getattr(r, "prefix", None):
            entry["prefijo"] = r.prefix
        if getattr(r, "clap_mark", None) is not None:
            entry["golpe_claqueta"] = round(float(r.clap_mark), 4)
        if hasattr(r, "video") and r.video.color_src == "manual":
            if r.video.gamma:
                entry["gamma"] = r.video.gamma
            if r.video.colorspace:
                entry["espacio_color"] = r.video.colorspace
        sd = _slate_to_dict(r.slate)
        if sd:
            entry["claqueta"] = sd
        by_folder.setdefault(p.parent, {})
        if entry:
            by_folder[p.parent][p.name] = entry
    written = []
    for folder, entries in by_folder.items():
        f = folder / CATALOG_NAME
        if not entries and not f.exists():
            continue
        try:
            old = json.loads(f.read_text(encoding="utf-8")).get("archivos", {}) if f.exists() else {}
        except Exception:
            old = {}
        # se conservan entradas de archivos que no están en esta sesión
        listed = {(r.video.path if hasattr(r, "video") else r.info.path).name for r in rows
                  if (r.video.path if hasattr(r, "video") else r.info.path).parent == folder}
        merged = {k: v for k, v in old.items() if k not in listed}
        merged.update(entries)
        try:
            f.write_text(json.dumps({"version": 1, "archivos": merged}, ensure_ascii=False, indent=1), encoding="utf-8")
            written.append(f)
        except OSError:
            pass
    return written


def rename_entry(old: Path, new: Path) -> None:
    """Mueve la entrada guardada cuando un archivo cambia de nombre."""
    f = old.parent / CATALOG_NAME
    if not f.exists():
        return
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        files = data.get("archivos", {})
        if old.name in files:
            files[new.name] = files.pop(old.name)
            f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
