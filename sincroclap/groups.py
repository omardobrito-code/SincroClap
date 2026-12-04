"""Agrupación multitrack: archivos de un mismo grabador que pertenecen a la misma toma.

Los grabadores de campo (Zoom, Tascam, Sound Devices, etc.) pueden grabar un archivo por
micrófono (ZOOM0001_Tr1.WAV, ZOOM0001_Tr2.WAV, ZOOM0001_LR.WAV…). Todos arrancan en la
misma muestra, así que se sincronizan juntos: se analiza la mezcla del grupo y el mismo
desfase vale para cada pista. Los archivos polifónicos (un WAV con varios canales) ya son
un grupo en sí mismos.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Optional

from .media import MediaInfo

# Sufijos de pista habituales al final del nombre (sin distinguir mayúsculas):
#   _Tr1 _Tr12 _TrL _TrR _TrLR _TrMS _LR _MS _Mix _MixL _Ch3 _Track4 _3 -2  S12/S34 (Tascam)
_SUFFIX = re.compile(
    r"(?:[_\-\s](?:tr\s?\d{1,2}|tr\s?(?:l|r|lr|ms)|lr|ms|mix(?:[lr])?|ch\s?\d{1,2}|track\s?\d{1,2}|\d{1,2})"
    r"|s\d{2})$",
    re.IGNORECASE,
)
_MIX_HINT = re.compile(r"(?:^|[_\-\s])(?:tr)?(?:lr|ms|mix[lr]?)$", re.IGNORECASE)


MIC_PRESETS = [f"Boom {i}" for i in range(1, 5)] + [f"Corbatero {i}" for i in range(1, 5)] + ["Mic de cámara", "Otro"]


def mic_key(m: MediaInfo):
    """Orden de pistas: Boom 1-4, Corbatero 1-4, otros micrófonos escritos a mano, sin asignar."""
    mic = (m.mic or "").strip()
    if mic in MIC_PRESETS:
        return (0, MIC_PRESETS.index(mic), "", _natural_key(m.path.stem))
    if mic:
        return (1, 0, mic.lower(), _natural_key(m.path.stem))
    return (2, 0, "", _natural_key(m.path.stem))


_TAG_TOKEN = re.compile(r"^(?:E\d{1,4}[A-Z]{0,3}|P\d{1,4}[A-Z]{0,3}|T\d{1,4}[A-Z]{0,3}|Boom\d+|Corbatero\d+|"
                        r"MicDeCamara|Otro)$", re.IGNORECASE)
_LONG_TAG = re.compile(r"Esc \w+ - (?:Plano \w+ - )?Toma \w+ - (?:[^-]+ - )?", re.IGNORECASE)


def clean_stem(stem: str) -> str:
    """Nombre original del archivo, sin lo que agregó SincroClap (escena/plano/toma y mic)."""
    stem = _LONG_TAG.sub("", stem)
    toks = [t for t in stem.split("_") if t and not _TAG_TOKEN.match(t)]
    return "_".join(toks) or stem


def device_key(m: MediaInfo) -> tuple:
    """Identifica el equipo que grabó el archivo: misma carpeta, misma serie de nombres
    (ZOOM0001, ZOOM0002… o 080101-019, 080102-003…); en video, también la misma resolución.
    Dos archivos con la misma clave son tomas distintas del mismo equipo: no pudieron grabar a la vez."""
    pat = re.sub(r"\d+", "#", base_name(clean_stem(m.path.stem))).lower()
    return (str(m.path.parent).lower(), pat, (m.width or 0, m.height or 0) if m.has_video else "audio")


def base_name(stem: str) -> str:
    """Nombre de la toma sin el sufijo de pista."""
    return _SUFFIX.sub("", stem)


def _natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def _member_key(m: MediaInfo):
    # Las pistas de micrófono primero (Tr1, Tr2…), la mezcla estéreo (LR/Mix) al final
    is_mix = bool(_MIX_HINT.search(m.path.stem))
    return (is_mix, _natural_key(m.path.stem))


@dataclass
class AudioGroup:
    members: list[MediaInfo]

    @property
    def main(self) -> MediaInfo:
        return self.members[0]

    @property
    def path(self) -> Path:            # clave única del grupo
        return self.main.path

    @property
    def name(self) -> str:
        if len(self.members) == 1:
            return self.main.name
        return f"{base_name(self.main.path.stem)} ({len(self.members)} pistas)"

    @property
    def track_names(self) -> list[str]:
        return [m.name for m in self.members]

    @property
    def duration(self) -> Fraction:
        return max(m.duration for m in self.members)

    @property
    def creation_time(self) -> Optional[float]:
        ts = [m.creation_time for m in self.members if m.creation_time is not None]
        return min(ts) if ts else None

    @property
    def tc_start(self) -> Fraction:
        return self.main.tc_start

    @property
    def channels(self) -> int:
        return sum(max(1, m.channels or 1) for m in self.members)

    def member_shift(self, m: MediaInfo) -> float:
        """Cuánto más tarde arrancó la pista `m` respecto de la principal (por timecode BWF)."""
        if m.tc_start and self.main.tc_start:
            return float(m.tc_start - self.main.tc_start)
        return 0.0


def _compatible(a: MediaInfo, b: MediaInfo) -> bool:
    if a.path.parent != b.path.parent:
        return False
    if abs(float(a.duration) - float(b.duration)) > 0.25:
        return False
    if a.tc_start and b.tc_start and abs(float(a.tc_start - b.tc_start)) > 0.05:
        return False
    if a.creation_time is not None and b.creation_time is not None and abs(a.creation_time - b.creation_time) > 10:
        return False
    sa, sb = clean_stem(a.path.stem), clean_stem(b.path.stem)
    same_base = base_name(sa).lower() == base_name(sb).lower() and \
        (sa.lower() != base_name(sa).lower() or sb.lower() != base_name(sb).lower())
    same_tc = bool(a.tc_start) and bool(b.tc_start) and abs(float(a.tc_start - b.tc_start)) < 0.002 \
        and abs(float(a.duration) - float(b.duration)) < 0.05
    return same_base or same_tc


def group_audio(audios: list[MediaInfo]) -> list[AudioGroup]:
    parent = list(range(len(audios)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # Solo se comparan archivos de la misma carpeta y con nombre o timecode compatible
    by_dir: dict[Path, list[int]] = {}
    for i, a in enumerate(audios):
        by_dir.setdefault(a.path.parent, []).append(i)
    for idxs in by_dir.values():
        for x in range(len(idxs)):
            for y in range(x + 1, len(idxs)):
                i, j = idxs[x], idxs[y]
                if _compatible(audios[i], audios[j]):
                    parent[find(i)] = find(j)

    clusters: dict[int, list[MediaInfo]] = {}
    for i, a in enumerate(audios):
        clusters.setdefault(find(i), []).append(a)
    groups = [AudioGroup(sorted(ms, key=_member_key)) for ms in clusters.values()]
    groups.sort(key=lambda g: _natural_key(str(g.path)))
    return groups
