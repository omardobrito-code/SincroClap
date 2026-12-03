"""Script para DaVinci Resolve que vincula (link) cada video con los audios sincronizados debajo.

Está escrito en Lua porque Resolve lo trae incorporado: no hace falta instalar Python.
Se instala en la carpeta de scripts del usuario y aparece en Workspace → Scripts.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

SCRIPT_NAME = "SincroClap - Vincular audios.lua"

LUA = r'''-- SincroClap: vincula cada video con los audios que tiene debajo en la línea de tiempo actual,
-- para que al mover el video los audios lo sigan. Uso: Workspace > Scripts > SincroClap - Vincular audios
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


def write_script(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / SCRIPT_NAME
    p.write_text(LUA, encoding="utf-8")
    return p


def install() -> Path:
    return write_script(resolve_scripts_dir())


def is_installed() -> bool:
    p = resolve_scripts_dir() / SCRIPT_NAME
    return p.exists() and p.read_text(encoding="utf-8", errors="ignore") == LUA
