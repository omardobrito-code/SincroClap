"""Mostrar un archivo en el explorador del sistema, con el archivo seleccionado."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


def reveal(path) -> bool:
    """Abre la carpeta que contiene `path` en el Explorador (Windows) o el Finder (Mac), con el archivo marcado.
    En Linux usa el administrador de archivos (selecciona el archivo si lo admite). Devuelve False si falló."""
    p = Path(path)
    if not p.exists():
        p = p.parent if p.parent.exists() else p
    try:
        if sys.platform == "win32":
            # explorer necesita la ruta entre comillas si tiene espacios, pegada a /select,
            subprocess.Popen(f'explorer /select,"{os.path.normpath(str(p))}"')
            return True
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(p)])
            return True
        uri = p.resolve().as_uri()
        if shutil.which("dbus-send"):
            r = subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
                                "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
                                f"array:string:{uri}", "string:"], capture_output=True, timeout=5)
            if r.returncode == 0:
                return True
        subprocess.Popen(["xdg-open", str(p.parent if p.is_file() else p)])
        return True
    except Exception:
        return False
