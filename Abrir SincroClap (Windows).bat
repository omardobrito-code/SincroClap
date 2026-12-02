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

start "" ".venv\Scripts\pythonw.exe" SincroClap.py
