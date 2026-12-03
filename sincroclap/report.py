"""Informe HTML (autocontenido, con miniaturas de la claqueta) y CSV de resultados."""

from __future__ import annotations

import base64
import csv
import datetime as dt
import html
from pathlib import Path

from .engine import RunOutput, SyncResult

METHOD_LABEL = {
    "waveform": "Forma de onda",
    "clap": "Claqueta (imagen)",
    "clap-audio": "Claqueta (audio cámara)",
    "none": "—",
    "sin-sincro": "Sin sincronizar (audio propio)",
    "manual": "Emparejado a mano",
    "error": "Error de lectura",
}
STATUS_LABEL = {"ok": "OK", "revisar": "Revisar", "fallo": "Sin sincronizar"}


def _fmt_offset(r: SyncResult) -> str:
    if r.offset is None:
        return "—"
    sign = "+" if r.offset >= 0 else "−"
    return f"{sign}{abs(r.offset):.4f} s"


def _fmt_frames(r: SyncResult) -> str:
    f = r.offset_frames
    if f is None:
        return "—"
    return f"{f:+.2f}"


def _audio_cell(r: SyncResult) -> str:
    if not r.audio:
        return "—"
    out = html.escape(r.audio.name)
    if len(r.audio.members) > 1:
        out += "<small>" + " · ".join(html.escape(n) for n in r.audio.track_names) + "</small>"
    for e in r.extras:
        out += (f'<div class="extra">+ {html.escape(e.audio.name)}'
                f'<small>grabador adicional · {e.offset:+.4f} s</small></div>')
    return out


def _rating_pill(r: SyncResult) -> str:
    if not r.rating:
        return ""
    cls = {"buena": "ok", "revisar": "revisar", "no": "fallo"}[r.rating]
    txt = {"buena": "✓ buena", "revisar": "? revisar", "no": "✕ no"}[r.rating]
    return f' <span class="pill {cls}">{txt}</span>'


def _slate_cell(r: SyncResult) -> str:
    sl = r.slate
    if sl is None or sl.empty:
        return '<td class="slate"><span class="mute">no identificado</span></td>'
    vals = "".join(f'<div><span class="k">{k}</span> <b>{html.escape(v)}</b></div>'
                   for k, v in (("Esc", sl.scene), ("Plano", sl.shot), ("Toma", sl.take)) if v)
    det = "".join(f"<small>{html.escape(k)}: {html.escape(str(v))}</small>" for k, v in sl.detail.items())
    flag = '<span class="pill revisar">revisar</span>' if sl.review else ''
    img = (f'<img class="slthumb" src="data:image/jpeg;base64,{base64.b64encode(r.slate_thumb).decode()}" alt="claqueta">'
           if r.slate_thumb else '')
    return f'<td class="slate">{vals}<small>Fuente: {html.escape(sl.source)}</small>{det}{flag}{img}</td>'


def write_csv(out: RunOutput, path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:  # utf-8-sig: Excel lo abre bien
        w = csv.writer(fh, delimiter=";")
        w.writerow(["estado", "video", "audio", "pistas", "metodo", "desfase_s", "desfase_frames", "fps",
                    "confianza_%", "claqueta_video_s", "golpe_audio_s", "grabadores_extra",
                    "escena", "plano", "toma", "fuente_escena", "lecturas_escena", "valoracion", "notas"])
        for r in out.results:
            w.writerow([
                STATUS_LABEL[r.status], r.video.name, r.audio.name if r.audio else "",
                " | ".join(r.audio.track_names) if r.audio else "",
                METHOD_LABEL.get(r.method, r.method),
                f"{r.offset:.6f}".replace(".", ",") if r.offset is not None else "",
                f"{r.offset_frames:.3f}".replace(".", ",") if r.offset is not None else "",
                f"{float(r.video.fps):.3f}".replace(".", ",") if r.video.fps else "",
                int(round(r.confidence * 100)),
                f"{r.clap_video_time:.4f}".replace(".", ",") if r.clap_video_time is not None else "",
                f"{r.clap_audio_time:.4f}".replace(".", ",") if r.clap_audio_time is not None else "",
                " | ".join(f"{e.audio.name} ({e.offset:+.4f} s)".replace(".", ",") for e in r.extras),
                (r.slate.scene or "") if r.slate else "", (r.slate.shot or "") if r.slate else "",
                (r.slate.take or "") if r.slate else "", r.slate.source if r.slate else "",
                " | ".join(f"{k}: {v}" for k, v in r.slate.detail.items()) if r.slate else "",
                {"buena": "Buena", "revisar": "Revisar", "no": "No"}.get(r.rating or "", ""),
                " ".join(r.notes),
            ])


def write_html(out: RunOutput, path: Path, video_dir: Path, audio_dir, mode: str,
               outputs: list[str] | None) -> None:
    res = out.results
    n_ok = sum(r.status == "ok" for r in res)
    n_rev = sum(r.status == "revisar" for r in res)
    n_fail = sum(r.status == "fallo" for r in res)
    n_wf = sum(r.method == "waveform" and r.offset is not None for r in res)
    n_clap = sum(r.method.startswith("clap") and r.offset is not None for r in res)
    mode_label = {"auto": "Automático", "waveform": "Solo forma de onda", "clap": "Solo claqueta",
                  "order": "Solo ordenar por escena / plano / toma"}.get(mode, mode)
    show_slate = any(r.slate is not None for r in res) or mode == "order"
    n_slate = sum(r.slate is not None and not r.slate.empty for r in res)

    rows = []
    order = {"revisar": 0, "fallo": 1, "ok": 2}
    for r in sorted(res, key=lambda r: (order[r.status], r.video.name.lower())):
        conf = int(round(r.confidence * 100))
        thumbs = "".join(
            f'<figure><img src="data:image/jpeg;base64,{base64.b64encode(b).decode()}" alt="{html.escape(lbl)}">'
            f'<figcaption>{html.escape(lbl)}</figcaption></figure>'
            for lbl, b in r.thumbs)
        rows.append(f"""
<tr class="st-{r.status}">
  <td><span class="pill {r.status}">{STATUS_LABEL[r.status]}</span></td>
  <td class="file">{html.escape(r.video.name)}{_rating_pill(r)}<small>{float(r.video.fps or 0):.3f} fps · {float(r.video.duration):.1f} s{' · con audio' if r.video.has_audio else ' · mudo'}</small></td>
  <td class="file">{_audio_cell(r)}</td>
  <td>{METHOD_LABEL.get(r.method, r.method)}</td>
  <td class="num">{_fmt_offset(r)}<small>{_fmt_frames(r)} frames</small></td>
  <td class="num"><div class="bar"><i style="width:{conf}%"></i></div>{conf} %</td>
  {_slate_cell(r) if show_slate else ''}
  <td class="notes">{html.escape(' '.join(r.notes)) or ''}{f'<div class="thumbs">{thumbs}</div>' if thumbs else ''}</td>
</tr>""")

    unused = "".join(f"<li>{html.escape(a.name)}</li>" for a in out.unused_audio)
    clock = (f"El reloj de la cámara está desfasado {out.clock_offset:+.1f} s respecto del grabador "
             f"(calculado con los pares por forma de onda y usado para emparejar las claquetas)."
             if out.clock_offset is not None else
             "No hubo pares por forma de onda para calibrar los relojes; las claquetas se emparejaron por fecha y hora de archivo.")

    page = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Informe SincroClap</title>
<style>
:root {{ --bg:#f6f5f2; --card:#fff; --ink:#1d1d1b; --mute:#6b6a66; --line:#e3e1db;
  --ok:#1f7a4d; --okbg:#e3f3ea; --rev:#9a6200; --revbg:#fbf0d9; --bad:#b3261e; --badbg:#fbe4e2; --acc:#0b6fb8; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#141413; --card:#1e1e1c; --ink:#ecebe7; --mute:#9d9b95; --line:#33322f;
  --ok:#6fd39f; --okbg:#173326; --rev:#f0c065; --revbg:#3a2d12; --bad:#f2a49d; --badbg:#3d1c1a; --acc:#6cb5ee; }} }}
* {{ box-sizing:border-box }}
body {{ margin:0; background:var(--bg); color:var(--ink); font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }}
main {{ max-width:1200px; margin:0 auto; padding:28px 16px 60px; }}
h1 {{ font-size:24px; margin:0 0 4px }} .sub {{ color:var(--mute); margin:0 0 22px }}
.cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin-bottom:18px }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px 16px }}
.card b {{ display:block; font-size:28px; font-variant-numeric:tabular-nums }} .card span {{ color:var(--mute); font-size:13px }}
.card.ok b {{ color:var(--ok) }} .card.rev b {{ color:var(--rev) }} .card.bad b {{ color:var(--bad) }}
.info {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px 16px; margin-bottom:18px; color:var(--mute) }}
.info strong {{ color:var(--ink) }}
.tablewrap {{ overflow-x:auto; background:var(--card); border:1px solid var(--line); border-radius:10px }}
table {{ border-collapse:collapse; width:100%; min-width:900px }}
th, td {{ text-align:left; padding:10px 12px; border-bottom:1px solid var(--line); vertical-align:top }}
th {{ font-size:12px; text-transform:uppercase; letter-spacing:.04em; color:var(--mute); font-weight:600 }}
tr:last-child td {{ border-bottom:0 }}
td small {{ display:block; color:var(--mute); font-size:12px }}
.file {{ font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-size:13px; word-break:break-all; min-width:130px }}
.file small {{ font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; word-break:normal }}
.num {{ font-variant-numeric:tabular-nums; white-space:nowrap }}
.pill {{ display:inline-block; padding:2px 9px; border-radius:99px; font-size:12px; font-weight:600; white-space:nowrap }}
.pill.ok {{ color:var(--ok); background:var(--okbg) }} .pill.revisar {{ color:var(--rev); background:var(--revbg) }} .pill.fallo {{ color:var(--bad); background:var(--badbg) }}
.bar {{ width:70px; height:6px; border-radius:3px; background:var(--line); margin:6px 0 4px; overflow:hidden }}
.bar i {{ display:block; height:100%; background:var(--acc) }}
.extra {{ margin-top:6px }}
.slate {{ min-width:150px; font-size:13px }} .slate .k {{ color:var(--mute); display:inline-block; width:44px }}
.slate .mute {{ color:var(--mute) }} .slthumb {{ width:150px; border-radius:4px; margin-top:6px; display:block; border:1px solid var(--line) }}
.notes {{ color:var(--mute); font-size:13px; min-width:340px; max-width:460px }}
.thumbs {{ display:flex; gap:6px; margin-top:8px; flex-wrap:wrap }}
figure {{ margin:0 }} figure img {{ width:108px; border-radius:4px; display:block; border:1px solid var(--line) }}
figcaption {{ font-size:11px; color:var(--mute); text-align:center }}
h2 {{ font-size:16px; margin:26px 0 8px }}
ol, ul {{ margin:6px 0; padding-left:22px }} li {{ margin:3px 0 }}
code {{ font-family:ui-monospace,Menlo,Consolas,monospace; font-size:13px }}
</style></head><body><main>
<h1>Informe de sincronización</h1>
<p class="sub">{dt.datetime.now().strftime('%d/%m/%Y %H:%M')} · Modo {mode_label}</p>
<div class="cards">
  <div class="card"><b>{len(res)}</b><span>videos analizados</span></div>
  <div class="card ok"><b>{n_ok}</b><span>sincronizados OK</span></div>
  <div class="card rev"><b>{n_rev}</b><span>para revisar</span></div>
  <div class="card bad"><b>{n_fail}</b><span>sin sincronizar</span></div>
  {'' if mode == 'order' else f'<div class="card"><b>{n_wf} / {n_clap}</b><span>por forma de onda / por claqueta</span></div>'}
  {f'<div class="card"><b>{n_slate}</b><span>con escena / plano / toma identificados</span></div>' if show_slate else ''}
</div>
<div class="info">
  <div><strong>Videos:</strong> <code>{html.escape(str(video_dir))}</code></div>
  {f'<div><strong>Audios:</strong> <code>{html.escape(str(audio_dir))}</code></div>' if audio_dir and mode != 'order' else ''}
  {'' if mode == 'order' else f'<div style="margin-top:6px">{html.escape(clock)}</div>'}
  {''.join(f'<div style="margin-top:6px;color:var(--rev)">⚠ {html.escape(w)}</div>' for w in out.warnings)}
  {f'<div style="margin-top:6px"><strong>Líneas de tiempo:</strong> ' + ', '.join(f'<code>{html.escape(o)}</code>' for o in outputs) + '</div>' if outputs else ''}
</div>
<div class="tablewrap"><table>
<thead><tr><th>Estado</th><th>Video</th><th>Audio</th><th>Método</th><th>Desfase</th><th>Confianza</th>{'<th>Escena / plano / toma</th>' if show_slate else ''}<th>Notas</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<p class="sub" style="margin-top:8px">Desfase: segundo del audio externo que coincide con el primer frame del video (negativo = el video arrancó antes que el grabador).</p>
{f'<h2>Audios sin usar ({len(out.unused_audio)})</h2><ul class="file">{unused}</ul>' if unused else ''}
<h2>Cómo importar</h2>
<ol>
  <li><strong>DaVinci Resolve:</strong> Archivo → Importar → Línea de tiempo… y elegí el <code>.fcpxml</code>. Dejá tildado <em>importar automáticamente los clips al Media Pool</em>. Para que los audios queden vinculados al video, con la línea de tiempo abierta andá a <strong>Workspace → Scripts → SincroClap - Vincular audios</strong> (el script se instala desde SincroClap con el botón <em>Instalar script en Resolve</em>; también hay una copia en esta carpeta).</li>
  <li><strong>Final Cut Pro:</strong> Archivo → Importar → XML… y elegí el <code>.fcpxml</code>. Los audios llegan como clips conectados al video y lo siguen al moverlo.</li>
  <li><strong>Premiere Pro:</strong> Archivo → Importar… y elegí el archivo <code>(Premiere).xml</code>. Aparece como una secuencia nueva, con video y audios ya vinculados.</li>
</ol>
<p class="sub">Cada video queda con su audio de cámara y, debajo, cada micrófono en su propia pista (primero el grabador principal, después los grabadores adicionales). Los clips con marcador <strong>REVISAR</strong> o <strong>SIN SINCRONIZAR</strong> son los de esta tabla con ese estado.</p>
</main></body></html>"""
    Path(path).write_text(page, encoding="utf-8")
