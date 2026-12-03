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

if [ ! -d "modelos/vosk-es" ]; then
  echo "Descargando el modelo de voz en español (40 MB, solo la primera vez)..."
  mkdir -p modelos
  curl -L -o modelos/vosk.zip https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip \
    && unzip -q modelos/vosk.zip -d modelos && mv modelos/vosk-model-small-es-0.42 modelos/vosk-es && rm modelos/vosk.zip
fi

.venv/bin/python SincroClap.py
