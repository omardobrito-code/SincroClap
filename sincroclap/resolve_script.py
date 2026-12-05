"""Script para DaVinci Resolve: vincula (link) cada video con los audios sincronizados debajo y aplica la
clasificación de SincroClap (escena / plano / toma, valoración como color y «Good Take», marcadores).

Resolve no siempre importa los marcadores y metadatos de un FCPXML, así que al exportar SincroClap deja la
clasificación en un archivo de datos (Lua) en una carpeta fija del usuario, y el script la aplica con la API
de Resolve sobre la línea de tiempo abierta.

Está escrito en Lua porque Resolve lo trae incorporado: no hace falta instalar Python.
Se instala en la carpeta de scripts del usuario y aparece en Workspace → Scripts.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

SCRIPT_NAME = "SincroClap - Vincular audios.lua"

LUA = r'''-- SincroClap: vincula cada video con los audios que tiene debajo en la línea de tiempo actual,
-- para que al mover el video los audios lo sigan, y aplica la clasificación de SincroClap
-- (escena / plano / toma, valoración, marcadores). Uso: Workspace > Scripts > SincroClap - Vincular audios
-- El resultado se ve en Workspace > Console.

local resolve = Resolve()
local project = resolve and resolve:GetProjectManager():GetCurrentProject()
local tl = project and project:GetCurrentTimeline()
if not tl then
  print("SincroClap: abrí la línea de tiempo importada y volvé a ejecutar el script.")
  return
end

local TOL = 1   -- tolerancia en frames

local function items(kind)
  local out = {}
  local n = tl:GetTrackCount(kind) or 0
  for t = 1, n do
    local list = tl:GetItemListInTrack(kind, t) or {}
    for _, it in pairs(list) do
      table.insert(out, { item = it, s = it:GetStart(), e = it:GetEnd(), used = false })
    end
  end
  table.sort(out, function(a, b) return a.s < b.s end)
  return out
end

local videos = items("video")
local audios = items("audio")
local grupos, vinculados, fallas = 0, 0, 0

for _, v in ipairs(videos) do
  local group = { v.item }
  for _, a in ipairs(audios) do
    if not a.used and a.s >= v.s - TOL and a.e <= v.e + TOL then
      table.insert(group, a.item)
      a.used = true
    end
  end
  if #group > 1 then
    local ok, res = pcall(function() return tl:SetClipsLinked(group, true) end)
    if ok and res ~= false then
      grupos = grupos + 1
      vinculados = vinculados + #group - 1
    else
      fallas = fallas + 1
    end
  end
end

print(string.format("SincroClap: %d videos vinculados con %d clips de audio en '%s'.",
                    grupos, vinculados, tl:GetName()))
if fallas > 0 then
  print(string.format("SincroClap: no se pudieron vincular %d grupos. Esta función requiere DaVinci Resolve 18.5 o posterior.", fallas))
end

-- ---------------------------------------------------------------- clasificación
local DATA = [[@DATA_DIR@]]
local sep = package.config:sub(1, 1)
local function safe(n) return (n:gsub('[<>:"/\\|%?%*]', "_")) end
local function load_data(name)
  for _, f in ipairs({ DATA .. sep .. safe(name) .. ".lua", DATA .. sep .. "ultima.lua" }) do
    local chunk = loadfile(f)
    if chunk then
      local ok, d = pcall(chunk)
      if ok and type(d) == "table" then return d, f end
    end
  end
end

local d, origen = load_data(tl:GetName())
if not d then
  print("SincroClap: no hay clasificación para esta línea de tiempo (exportala de nuevo desde SincroClap).")
  return
end

local colores = { buena = "Green", revisar = "Yellow", no = "Orange" }
local tags, espacios, diag = 0, 0, true

local function try_set(mpi, key, val)
  local ok = pcall(function() mpi:SetMetadata(key, val) end)
  local got
  pcall(function() got = mpi:GetMetadata(key) end)
  return ok and got ~= nil and tostring(got) == tostring(val)
end

-- Distintas versiones de Resolve guardan el Tag con claves distintas: se prueba cada una y se verifica
local TAG_KEYS = {
  good = { { "Good Take", "1" }, { "Good Take", "Good Take" }, { "Good Take", "true" }, { "Tag", "Good Take" } },
  rejected = { { "Rejected", "1" }, { "Good Take", "Rejected" }, { "Tag", "Rejected" }, { "Rejected", "true" } },
  untagged = { { "Good Take", "" }, { "Rejected", "" }, { "Tag", "Untagged" } },
}
local function set_tag(mpi, want)
  if want == "untagged" then
    for _, kv in ipairs(TAG_KEYS.untagged) do pcall(function() mpi:SetMetadata(kv[1], kv[2]) end) end
    return true
  end
  local other = (want == "good") and "rejected" or "good"
  for _, kv in ipairs(TAG_KEYS[other]) do
    if kv[1] ~= "Tag" then pcall(function() mpi:SetMetadata(kv[1], "") end) end
  end
  for _, kv in ipairs(TAG_KEYS[want]) do
    if try_set(mpi, kv[1], kv[2]) then return true end
  end
  return false
end
local fps = tonumber(tl:GetSetting("timelineFrameRate")) or 24
local aplicados, marcas = 0, 0
for _, kind in ipairs({ "video", "audio" }) do
  for t = 1, (tl:GetTrackCount(kind) or 0) do
    for _, it in pairs(tl:GetItemListInTrack(kind, t) or {}) do
      local mpi = it:GetMediaPoolItem()
      local fname = mpi and (mpi:GetClipProperty("File Name") or mpi:GetName())
      local c = fname and d.clips[string.lower(fname)]
      if c then
        local md = {}
        if c.scene then md["Scene"] = c.scene end
        if c.shot then md["Shot"] = c.shot end
        if c.take then md["Take"] = c.take end
        if c.note then md["Comments"] = c.note end
        pcall(function() mpi:SetMetadata(md) end)
        -- Tag de Resolve: Buena = Good Take, No = Rejected, Revisar / sin valorar = Untagged
        local want = (c.rating == "buena" and "good") or (c.rating == "no" and "rejected") or "untagged"
        if set_tag(mpi, want) then tags = tags + 1 end
        -- Gamma y espacio de color: como metadatos y, si el proyecto tiene gestión de color, como Input Color Space
        if c.gamma or c.space then
          local txt = table.concat({ c.space or "", c.gamma or "" }, " / ")
          for _, k in ipairs({ "Gamma Notes", "Color Space Notes" }) do
            local v = (k == "Gamma Notes") and c.gamma or c.space
            if v then try_set(mpi, k, v) end
          end
          local okin = false
          for _, name in ipairs(c.inputs or {}) do
            pcall(function() mpi:SetClipProperty("Input Color Space", name) end)
            local got
            pcall(function() got = mpi:GetClipProperty("Input Color Space") end)
            if got == name then okin = true; break end
          end
          if okin then espacios = espacios + 1 end
        end
        if diag then
          diag = false
          local todo = {}
          pcall(function() todo = mpi:GetMetadata() or {} end)
          local partes = {}
          for k, v in pairs(todo) do
            local lk = string.lower(k)
            if lk:find("take") or lk:find("tag") or lk:find("reject") or lk:find("scene") or lk:find("shot")
               or lk:find("gamma") or lk:find("color") then
              table.insert(partes, k .. "=" .. tostring(v))
            end
          end
          print("SincroClap: metadatos de " .. fname .. ": " .. table.concat(partes, " | "))
        end
        local col = colores[c.rating or ""]
        if col then
          pcall(function() it:SetClipColor(col) end)
          pcall(function() mpi:SetClipColor(col) end)
        end
        if kind == "video" then
          local existentes = {}
          pcall(function() existentes = it:GetMarkers() or {} end)
          local function hay(nombre)
            for _, m in pairs(existentes) do if m.name == nombre then return true end end
            return false
          end
          if c.label and not hay(c.label) then
            if pcall(function() it:AddMarker(0, c.color or "Blue", c.label, c.note or "", 1) end) then marcas = marcas + 1 end
          end
          if c.clap and not hay("Claqueta") then
            local f = math.floor(c.clap * fps + 0.5)
            if pcall(function() it:AddMarker(f, "Red", "Claqueta", "", 1) end) then marcas = marcas + 1 end
          end
        end
        aplicados = aplicados + 1
      end
    end
  end
end
print(string.format("SincroClap: clasificación aplicada a %d clips (%d marcadores, %d con Tag, %d con Input Color Space). Datos: %s",
                    aplicados, marcas, tags, espacios, origen))
if espacios == 0 then
  print("SincroClap: el Input Color Space se asigna solo si el proyecto usa gestión de color de DaVinci (DaVinci YRGB Color Managed).")
end
'''


def resolve_scripts_dir() -> Path:
    """Carpeta de scripts de usuario de Resolve (categoría Utility: visible en todas las páginas)."""
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "Blackmagic Design" / "DaVinci Resolve" / "Support" / "Fusion" / "Scripts" / "Utility"
    if sys.platform == "darwin":
        return (Path.home() / "Library" / "Application Support" / "Blackmagic Design" / "DaVinci Resolve"
                / "Fusion" / "Scripts" / "Utility")
    return Path.home() / ".local" / "share" / "DaVinciResolve" / "Fusion" / "Scripts" / "Utility"


def data_dir() -> Path:
    """Carpeta fija donde SincroClap deja la clasificación de cada línea de tiempo exportada."""
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "SincroClap" / "lineas"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "SincroClap" / "lineas"
    return Path.home() / ".local" / "share" / "SincroClap" / "lineas"


def script_text() -> str:
    return LUA.replace("@DATA_DIR@", str(data_dir()))


def write_script(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / SCRIPT_NAME
    p.write_text(script_text(), encoding="utf-8")
    return p


def _safe(name: str) -> str:
    return "".join("_" if c in '<>:"/\\|?*' else c for c in name)


def _lua(v) -> str:
    if isinstance(v, (list, tuple)):
        return "{ " + ", ".join(_lua(x) for x in v) + " }"
    if isinstance(v, (int, float)):
        return repr(round(float(v), 4))
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def write_classification(results: list, timeline_names: list[str]) -> None:
    """Deja la clasificación de la exportación para que el script de Resolve la aplique."""
    from .timeline import RATING_LABEL
    colors = {"buena": "Green", "revisar": "Yellow", "no": "Red"}
    clips: dict[str, dict] = {}
    for r in results:
        sl = r.slate if (r.slate is not None and not r.slate.empty) else None
        base = {}
        if sl is not None:
            for k, f in (("scene", "scene"), ("shot", "shot"), ("take", "take")):
                if getattr(sl, f):
                    base[k] = getattr(sl, f)
        if r.rating:
            base["rating"] = r.rating
        tag = []
        if sl is not None:
            tag.append(sl.label() + (" (revisar)" if sl.review else ""))
        if r.rating:
            tag.append(RATING_LABEL[r.rating])
        notes = []
        if r.offset is None:
            notes.append("SIN SINCRONIZAR")
        elif r.status != "ok":
            notes.append(f"REVISAR sincro ({int(r.confidence * 100)} %)")
        v = dict(base)
        g, cs = getattr(r.video, "gamma", None), getattr(r.video, "colorspace", None)
        if g:
            v["gamma"] = g
        if cs:
            v["space"] = cs
        if g or cs:
            from .colorinfo import resolve_input_names
            names = resolve_input_names(cs, g)
            if names:
                v["inputs"] = names
        if tag or notes:
            v["label"] = " · ".join(tag + notes) if tag else " · ".join(notes)
            v["color"] = colors.get(r.rating or "", "Blue") if not notes else "Yellow"
        if notes:
            v["note"] = " · ".join(notes)
        if r.clap_video_time is not None:
            v["clap"] = float(r.clap_video_time)
        clips[r.video.name.lower()] = v
        if r.audio is not None and r.offset is not None:
            for m in list(r.audio.members) + [m for e in r.extras for m in e.audio.members]:
                clips.setdefault(m.name.lower(), dict(base))
    lines = ["return {", "  clips = {"]
    for k, v in clips.items():
        body = ", ".join(f"{kk} = {_lua(vv)}" for kk, vv in v.items())
        lines.append(f"    [{_lua(k)}] = {{ {body} }},")
    lines += ["  },", "}", ""]
    text = "\n".join(lines)
    d = data_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        for n in timeline_names:
            (d / f"{_safe(n)}.lua").write_text(text, encoding="utf-8")
        (d / "ultima.lua").write_text(text, encoding="utf-8")
    except OSError:
        pass


def install() -> Path:
    return write_script(resolve_scripts_dir())


def is_installed() -> bool:
    p = resolve_scripts_dir() / SCRIPT_NAME
    return p.exists() and p.read_text(encoding="utf-8", errors="ignore") == script_text()


def update_if_installed() -> bool:
    """Si hay una versión anterior del script instalada, la reemplaza por la actual."""
    p = resolve_scripts_dir() / SCRIPT_NAME
    try:
        if p.exists() and p.read_text(encoding="utf-8", errors="ignore") != script_text():
            write_script(p.parent)
            return True
    except OSError:
        pass
    return False
