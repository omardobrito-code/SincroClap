@echo off
chcp 65001 >nul
cd /d "%~dp0"
title SincroClap

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

%PY% --version >nul 2>nul
if errorlevel 1 (
  echo No se encontro Python.
  echo Instalalo desde https://www.python.org/downloads/ y tilda "Add python.exe to PATH".
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Primera vez: preparando el entorno, puede tardar unos minutos...
  %PY% -m venv .venv
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Fallo la instalacion de dependencias.
    pause
    exit /b 1
  )
)

if not exist "modelos\vosk-es" (
  echo Descargando el modelo de voz en espanol ^(40 MB, solo la primera vez^)...
  powershell -NoProfile -Command "New-Item -ItemType Directory -Force modelos | Out-Null; Invoke-WebRequest https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip -OutFile modelos\vosk.zip; Expand-Archive modelos\vosk.zip -DestinationPath modelos -Force; Rename-Item modelos\vosk-model-small-es-0.42 vosk-es; Remove-Item modelos\vosk.zip"
)

start "" ".venv\Scripts\pythonw.exe" SincroClap.py
