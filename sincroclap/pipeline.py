"""Trabajo completo: analizar carpetas y escribir las líneas de tiempo (FCPXML y XML de Premiere),
el informe HTML y el CSV."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .engine import Engine, RunOutput, Settings
from .fcpxml import write_fcpxml
from .report import write_csv, write_html
from .resolve_script import write_script
from .xmeml import write_xmeml

FORMATS = ("fcpxml", "premiere")


@dataclass
class JobOutput:
    run: RunOutput
    out_dir: Path
    fcpxml: Optional[Path]
    premiere: Optional[Path]
    report: Path
    csv: Path


def default_out_dir(video_dir: Path) -> Path:
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
    return Path(video_dir).parent / f"SincroClap_{stamp}"


def run_job(video_dir: Path, audio_dir: Path, out_dir: Optional[Path] = None,
            settings: Optional[Settings] = None,
            progress: Optional[Callable[[float, str], None]] = None,
            cancel: Optional[Callable[[], bool]] = None,
            timeline_name: Optional[str] = None,
            include_unsynced: bool = True,
            formats: tuple[str, ...] = FORMATS) -> JobOutput:
    video_dir, audio_dir = Path(video_dir), Path(audio_dir)
    settings = settings or Settings()
    out_dir = Path(out_dir) if out_dir else default_out_dir(video_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    timeline_name = timeline_name or f"Sincro {video_dir.name}"

    engine = Engine(settings, progress, cancel)
    run = engine.run(video_dir, audio_dir)

    safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in timeline_name).strip() or "SincroClap"
    fcp_path: Optional[Path] = None
    ppro_path: Optional[Path] = None
    try:
        if "fcpxml" in formats:
            fcp_path = out_dir / f"{safe}.fcpxml"
            write_fcpxml(run.results, fcp_path, timeline_name, include_unsynced=include_unsynced)
        if "premiere" in formats:
            ppro_path = out_dir / f"{safe} (Premiere).xml"
            write_xmeml(run.results, ppro_path, timeline_name, include_unsynced=include_unsynced)
    except ValueError:          # no hay clips para exportar
        fcp_path = ppro_path = None
    if fcp_path:
        write_script(out_dir)          # copia del script de vínculo para Resolve, por si no está instalado
    report = out_dir / "informe_sincro.html"
    csv_path = out_dir / "informe_sincro.csv"
    outputs = [p.name for p in (fcp_path, ppro_path) if p]
    write_html(run, report, video_dir, audio_dir, settings.mode, outputs)
    write_csv(run, csv_path)
    return JobOutput(run=run, out_dir=out_dir, fcpxml=fcp_path, premiere=ppro_path, report=report, csv=csv_path)
