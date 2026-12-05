"""Trabajo completo: analizar carpetas y escribir las líneas de tiempo (FCPXML y XML de Premiere),
el informe HTML y el CSV. La exportación está separada del análisis para poder volver a exportar
después de corregir a mano escena / plano / toma."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .engine import Engine, RunOutput, Settings
from .fcpxml import write_fcpxml
from .report import write_csv, write_html
from .resolve_script import write_classification, write_script
from .xmeml import write_xmeml

FORMATS = ("fcpxml", "premiere")


@dataclass
class ExportOptions:
    timeline_name: str
    include_unsynced: bool = True
    formats: tuple[str, ...] = FORMATS
    by_scene: bool = True


@dataclass
class JobOutput:
    run: RunOutput
    out_dir: Path
    video_dir: Path
    audio_dir: Optional[Path]
    settings: Settings
    options: ExportOptions
    files: list[Path] = field(default_factory=list)
    report: Optional[Path] = None
    csv: Optional[Path] = None

    @property
    def fcpxml(self) -> Optional[Path]:
        return next((f for f in self.files if f.suffix == ".fcpxml"), None)

    @property
    def premiere(self) -> Optional[Path]:
        return next((f for f in self.files if f.suffix == ".xml"), None)


def default_out_dir(video_dir: Path) -> Path:
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
    return Path(video_dir).parent / f"SincroClap_{stamp}"


RATING_NAMES = {"buena": "buenas", "revisar": "revisar", "no": "no", "sin": "sin marcar"}
ALL_RATINGS = {"buena", "revisar", "no", "sin"}


def export(job: JobOutput, ratings: Optional[set] = None, orders: Optional[set] = None) -> JobOutput:
    """(Re)escribe las líneas de tiempo, el informe y el CSV a partir del análisis.

    ratings: valoraciones a incluir (None o todas = sin filtro). Con filtro, los archivos llevan un
    sufijo, por ejemplo "Rodaje - por escena (buenas).fcpxml", y no pisan las líneas completas.
    orders: {"captura", "escena"}; None = las que correspondan al análisis."""
    run, o = job.run, job.options
    out_dir = job.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in o.timeline_name).strip() or "SincroClap"
    order_only = job.settings.mode == "order"
    has_slates = any(r.slate is not None and not r.slate.empty for r in run.results)

    if ratings is not None and set(ratings) >= ALL_RATINGS:
        ratings = None
    suffix = ""
    if ratings is not None:
        suffix = " (" + " + ".join(RATING_NAMES[k] for k in ("buena", "revisar", "no", "sin") if k in ratings) + ")"

    variants = []
    if not order_only and (orders is None or "captura" in orders):
        variants.append(("captura", o.timeline_name, safe))
    if (order_only or (o.by_scene and has_slates) or (orders and "escena" in orders)) and \
            (orders is None or "escena" in orders):
        variants.append(("escena", f"{o.timeline_name} - por escena", f"{safe} - por escena"))

    files: list[Path] = []
    for order, tl_name, base in variants:
        try:
            if "fcpxml" in o.formats:
                p = out_dir / f"{base}{suffix}.fcpxml"
                write_fcpxml(run.results, p, tl_name + suffix, include_unsynced=o.include_unsynced, order=order,
                             ratings=ratings)
                files.append(p)
            if "premiere" in o.formats:
                p = out_dir / f"{base}{suffix} (Premiere).xml"
                write_xmeml(run.results, p, tl_name + suffix, include_unsynced=o.include_unsynced, order=order,
                            ratings=ratings)
                files.append(p)
        except ValueError:          # no hay clips para exportar (p. ej. ninguno con esa valoración)
            pass
    if any(f.suffix == ".fcpxml" for f in files):
        write_script(out_dir)       # copia del script de vínculo para Resolve
        # clasificación para el script de Resolve (escena / plano / toma, valoración, marcadores)
        write_classification(run.results, [tl + suffix for _o, tl, _b in variants])
    job.files = files
    job.report = out_dir / "informe_sincro.html"
    job.csv = out_dir / "informe_sincro.csv"
    write_html(run, job.report, job.video_dir, job.audio_dir, job.settings.mode, [f.name for f in files])
    write_csv(run, job.csv)
    return job


def run_job(video_dir: Path, audio_dir: Optional[Path], out_dir: Optional[Path] = None,
            settings: Optional[Settings] = None,
            progress: Optional[Callable[[float, str], None]] = None,
            cancel: Optional[Callable[[], bool]] = None,
            timeline_name: Optional[str] = None,
            include_unsynced: bool = True,
            formats: tuple[str, ...] = FORMATS,
            by_scene: bool = True) -> JobOutput:
    video_dir = Path(video_dir)
    audio_dir = Path(audio_dir) if audio_dir else None
    settings = settings or Settings()
    settings.read_slate = settings.read_slate and (by_scene or settings.mode == "order")
    out_dir = Path(out_dir) if out_dir else default_out_dir(video_dir)
    run = Engine(settings, progress, cancel).run(video_dir, audio_dir)
    # (el motor puede pasar a "solo ordenar" si no encontró audios externos)
    name = timeline_name or (f"Orden {video_dir.name}" if settings.mode == "order" else f"Sincro {video_dir.name}")
    job = JobOutput(run=run, out_dir=out_dir, video_dir=video_dir, audio_dir=audio_dir, settings=settings,
                    options=ExportOptions(name, include_unsynced, formats, by_scene))
    return export(job)
