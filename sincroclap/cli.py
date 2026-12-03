"""Uso por línea de comandos:

    python -m sincroclap.cli CARPETA_VIDEO CARPETA_AUDIO [-o SALIDA] [--modo auto|waveform|clap]
"""

from __future__ import annotations

import argparse
import sys

from .engine import Settings
from .pipeline import run_job


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sincroclap", description="Sincronización masiva de audio y video para DaVinci Resolve.")
    p.add_argument("video", help="carpeta con los videos")
    p.add_argument("audio", help="carpeta con los audios del grabador")
    p.add_argument("-o", "--salida", help="carpeta donde guardar el FCPXML y el informe")
    p.add_argument("--modo", choices=["auto", "waveform", "clap"], default="auto")
    p.add_argument("--nombre", help="nombre de la línea de tiempo")
    p.add_argument("--sin-no-sincronizados", action="store_true",
                   help="no incluir en la línea de tiempo los videos que no se pudieron sincronizar")
    p.add_argument("--segundos-claqueta", type=float, default=45.0)
    p.add_argument("--formatos", default="fcpxml,premiere",
                   help="líneas de tiempo a generar, separadas por coma: fcpxml, premiere")
    p.add_argument("--sin-multitrack", action="store_true", help="no agrupar pistas del mismo grabador")
    p.add_argument("--sin-extras", action="store_true", help="no buscar grabadores adicionales")
    a = p.parse_args(argv)

    def progress(frac: float, msg: str) -> None:
        sys.stdout.write(f"\r[{int(frac * 100):3d}%] {msg[:70]:<70}")
        sys.stdout.flush()

    s = Settings(mode=a.modo, clap_search_seconds=a.segundos_claqueta,
                 group_tracks=not a.sin_multitrack, extra_recorders=not a.sin_extras)
    job = run_job(a.video, a.audio, a.salida, s, progress, timeline_name=a.nombre,
                  include_unsynced=not a.sin_no_sincronizados,
                  formats=tuple(f.strip() for f in a.formatos.split(",") if f.strip()))
    print()
    for r in job.run.results:
        off = f"{r.offset:+.4f}s" if r.offset is not None else "—"
        print(f"  {r.status:8} {r.video.name:24} {r.audio.name if r.audio else '—':28} {r.method:10} {off:>11} {int(r.confidence*100):3d}%")
        for e in r.extras:
            print(f"  {'':8} {'':24} + {e.audio.name:26} {'extra':10} {e.offset:+.4f}s")
    print(f"\nResolve / Final Cut: {job.fcpxml}\nPremiere: {job.premiere}\nInforme: {job.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
