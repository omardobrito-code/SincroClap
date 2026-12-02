#!/bin/bash
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "No se encontró Python 3. Instalalo desde https://www.python.org/downloads/"
  read -n 1 -s -r -p "Presioná una tecla para salir"
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "Primera vez: preparando el entorno, puede tardar unos minutos..."
  python3 -m venv .venv || exit 1
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt || { echo "Falló la instalación"; read -n 1; exit 1; }
fi

.venv/bin/python SincroClap.py
