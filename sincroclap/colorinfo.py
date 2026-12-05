"""Curva de gamma y espacio de color de cada video.

Se detectan de los metadatos del archivo cuando están (XML de Sony dentro del MP4 o al lado, marcas de
HLG / PQ / Rec.2020 del códec) y, si no, se cargan a mano. Se guardan con la clasificación y se pasan a
Resolve con el script.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

GAMMAS = ["Rec.709", "S-Log3", "S-Log2", "S-Cinetone", "ARRI LogC3", "ARRI LogC4", "Canon Log 2", "Canon Log 3",
          "V-Log", "F-Log", "F-Log2", "N-Log", "D-Log", "BMD Film Gen 5", "RED Log3G10", "HLG", "PQ (ST 2084)",
          "Lineal"]
SPACES = ["Rec.709", "Rec.2020", "S-Gamut3.Cine", "S-Gamut3", "ARRI Wide Gamut 3", "ARRI Wide Gamut 4",
          "Cinema Gamut", "V-Gamut", "F-Gamut", "F-Gamut C", "N-Gamut", "D-Gamut", "BMD Wide Gamut Gen 5",
          "REDWideGamutRGB", "DCI-P3", "P3-D65"]

# Nombre de "Input Color Space" en Resolve (gestión de color) para cada combinación conocida
RESOLVE_INPUT = {
    ("S-Gamut3.Cine", "S-Log3"): ["S-Gamut3.Cine/S-Log3", "Sony S-Gamut3.Cine/S-Log3"],
    ("S-Gamut3", "S-Log3"): ["S-Gamut3/S-Log3", "Sony S-Gamut3/S-Log3"],
    ("S-Gamut3", "S-Log2"): ["S-Gamut/S-Log2", "Sony S-Gamut/S-Log2"],
    ("ARRI Wide Gamut 3", "ARRI LogC3"): ["ARRI LogC3", "ARRI Alexa LogC"],
    ("ARRI Wide Gamut 4", "ARRI LogC4"): ["ARRI LogC4"],
    ("Cinema Gamut", "Canon Log 3"): ["Canon Cinema Gamut/Canon Log 3"],
    ("Cinema Gamut", "Canon Log 2"): ["Canon Cinema Gamut/Canon Log 2"],
    ("V-Gamut", "V-Log"): ["Panasonic V-Gamut/V-Log"],
    ("F-Gamut", "F-Log"): ["FujiFilm F-Log", "Fujifilm F-Gamut/F-Log"],
    ("F-Gamut C", "F-Log2"): ["FujiFilm F-Log2 C", "Fujifilm F-Gamut C/F-Log2"],
    ("N-Gamut", "N-Log"): ["Nikon N-Log"],
    ("D-Gamut", "D-Log"): ["DJI D-Gamut/D-Log"],
    ("BMD Wide Gamut Gen 5", "BMD Film Gen 5"): ["Blackmagic Design Wide Gamut Gen 5", "Blackmagic Wide Gamut/Gen 5"],
    ("REDWideGamutRGB", "RED Log3G10"): ["RED Wide Gamut RGB/Log3G10", "REDWideGamutRGB/Log3G10"],
    ("Rec.2020", "HLG"): ["Rec.2100 HLG"],
    ("Rec.2020", "PQ (ST 2084)"): ["Rec.2100 ST2084"],
    ("Rec.709", "Rec.709"): ["Rec.709 Gamma 2.4", "Rec.709"],
}


def resolve_input_names(space: Optional[str], gamma: Optional[str]) -> list[str]:
    return RESOLVE_INPUT.get((space or "", gamma or ""), [])


_SONY_ITEM = re.compile(rb'<Item\s+name="(CaptureGammaEquation|CaptureColorPrimaries)"\s+value="([^"]+)"', re.I)


def _sony_values(blob: bytes) -> dict:
    return {m.group(1).decode().lower(): m.group(2).decode("utf-8", "ignore") for m in _SONY_ITEM.finditer(blob)}


def _map_sony(g: str, p: str) -> tuple[Optional[str], Optional[str]]:
    g, p = (g or "").lower(), (p or "").lower()
    gamma = space = None
    if "s-log3" in g or "slog3" in g:
        gamma = "S-Log3"
    elif "s-log2" in g or "slog2" in g:
        gamma = "S-Log2"
    elif "cinetone" in g:
        gamma = "S-Cinetone"
    elif "hlg" in g:
        gamma = "HLG"
    elif "709" in g:
        gamma = "Rec.709"
    if "cine" in p and "gamut3" in p:
        space = "S-Gamut3.Cine"
    elif "gamut3" in p:
        space = "S-Gamut3"
    elif "2020" in p:
        space = "Rec.2020"
    elif "709" in p:
        space = "Rec.709"
    if gamma == "S-Log3" and space is None and "cine" in g:
        space = "S-Gamut3.Cine"
    return gamma, space


def detect(path: Path, trc: Optional[int] = None, primaries: Optional[int] = None) -> tuple[Optional[str], Optional[str]]:
    """(gamma, espacio de color) según los metadatos, o (None, None) si no se sabe."""
    vals: dict = {}
    # XML de Sony al lado del video (C0001M01.XML) o dentro del archivo (al principio o al final)
    for side in (path.with_name(path.stem + "M01.XML"), path.with_name(path.stem + "M01.xml")):
        try:
            if side.exists():
                vals = _sony_values(side.read_bytes()[:400_000])
                break
        except OSError:
            pass
    if not vals:
        try:
            with open(path, "rb") as f:
                head = f.read(512 * 1024)
                vals = _sony_values(head)
                if not vals:
                    f.seek(0, 2)
                    size = f.tell()
                    f.seek(max(0, size - 2 * 1024 * 1024))
                    vals = _sony_values(f.read())
        except OSError:
            pass
    gamma = space = None
    if vals:
        gamma, space = _map_sony(vals.get("capturegammaequation", ""), vals.get("capturecolorprimaries", ""))
    # Marcas del códec: solo las que no dejan dudas (HDR y Rec.2020). Muchas cámaras marcan Rec.709 aunque
    # graben en log, así que esa marca no se usa.
    if gamma is None and trc == 18:
        gamma = "HLG"
    if gamma is None and trc == 16:
        gamma = "PQ (ST 2084)"
    if space is None and primaries == 9 and gamma in ("HLG", "PQ (ST 2084)"):
        space = "Rec.2020"
    return gamma, space
