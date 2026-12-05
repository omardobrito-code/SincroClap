"""Archivo de proyecto de SincroClap (.sincroclap).

Guarda todo lo necesario para retomar el trabajo otro día: carpetas de video y audio, opciones
de sincronización y exportación, y la clasificación de cada archivo (valoración, escena / plano /
toma, mic, prefijo y nombres pendientes). Es un JSON legible.
Las carpetas se guardan con su ruta completa y también relativa al proyecto, así se puede
abrir en otra computadora si se copia todo junto (por ejemplo, un disco externo con otra letra).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from . import __version__
from .catalog import _slate_from_dict, _slate_to_dict

EXT = ".sincroclap"
FORMAT = 1


def project_path(folder: str | Path, name: str) -> Path:
    name = name.strip()
    if name.lower().endswith(EXT):
        name = name[: -len(EXT)]
    return Path(folder) / (name + EXT)


def valid_name(name: str) -> bool:
    name = name.strip()
    return bool(name) and not any(c in name for c in '<>:"/\\|?*') and name not in (".", "..")


def _rel(path: Optional[str], base: Path) -> Optional[str]:
    if not path:
        return None
    try:
        return os.path.relpath(path, base)
    except ValueError:                      # otra unidad en Windows
        return None


def _resolve(entry: dict, key: str, base: Path) -> str:
    """Ruta de una carpeta: la completa si existe; si no, la relativa al proyecto."""
    full = entry.get(key) or ""
    rel = entry.get(key + "_relativa")
    if full and Path(full).is_dir():
        return full
    if rel:
        cand = (base / rel).resolve()
        if cand.is_dir():
            return str(cand)
    return full


def file_entry(r, folder: Optional[str]) -> tuple[Optional[str], dict]:
    """(ruta relativa a su carpeta, datos) de una fila de la lista."""
    info = r.video if hasattr(r, "video") else r.info
    try:
        key = str(info.path.relative_to(folder)) if folder else info.name
    except ValueError:
        key = str(info.path)
    e: dict = {}
    if getattr(r, "rating", None):
        e["valoracion"] = r.rating
    sd = _slate_to_dict(getattr(r, "slate", None))
    if sd:
        e["claqueta"] = sd
    mic = getattr(info, "mic", None)
    if mic and not hasattr(r, "video"):
        e["mic"] = mic
    if getattr(r, "prefix", None):
        e["prefijo"] = r.prefix
    if getattr(r, "pending_name", None):
        e["nombre_pendiente"] = r.pending_name
    if getattr(r, "clap_mark", None) is not None:
        e["golpe_claqueta"] = round(float(r.clap_mark), 4)
    if hasattr(r, "video") and r.video.color_src == "manual":
        e["gamma"], e["espacio_color"] = r.video.gamma, r.video.colorspace
    return key, e


def save(path: Path, *, video: str, audio: str, settings: dict, rows: list, last_output: Optional[str] = None):
    path = Path(path)
    base = path.parent
    files = {"video": {}, "audio": {}}
    for r in rows:
        is_video = hasattr(r, "video")
        key, e = file_entry(r, video if is_video else audio)
        if e and key:
            files["video" if is_video else "audio"][key] = e
    data = {
        "app": "SincroClap",
        "formato": FORMAT,
        "version": __version__,
        "nombre": path.stem,
        "carpetas": {
            "video": video or "", "video_relativa": _rel(video, base),
            "audio": audio or "", "audio_relativa": _rel(audio, base),
        },
        "opciones": settings,
        "ultima_salida": last_output,
        "archivos": files,
    }
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class ProjectError(Exception):
    pass


def load(path: Path) -> dict:
    """Devuelve {video, audio, settings, files: {"video": {rel: datos}, "audio": {...}}, last_output}."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ProjectError(f"No se pudo leer el proyecto:\n{e}")
    if not isinstance(data, dict) or data.get("app") != "SincroClap":
        raise ProjectError("El archivo no es un proyecto de SincroClap.")
    base = path.parent
    c = data.get("carpetas") or {}
    files = {"video": {}, "audio": {}}
    for kind in files:
        for k, e in ((data.get("archivos") or {}).get(kind) or {}).items():
            files[kind][k] = {
                "rating": e.get("valoracion"),
                "slate": _slate_from_dict(e.get("claqueta")),
                "mic": e.get("mic"),
                "prefix": e.get("prefijo"),
                "pending": e.get("nombre_pendiente"),
                "clap": e.get("golpe_claqueta"),
                "color": (e.get("gamma"), e.get("espacio_color")) if (e.get("gamma") or e.get("espacio_color")) else None,
            }
    return {
        "video": _resolve(c, "video", base),
        "audio": _resolve(c, "audio", base),
        "settings": data.get("opciones") or {},
        "files": files,
        "last_output": data.get("ultima_salida"),
    }
