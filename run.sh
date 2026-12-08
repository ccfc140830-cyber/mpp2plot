#!/usr/bin/env sh
# mpp2plot - desarrollo en Linux/macOS. Requiere Python 3.10+ y Java 11+ (JRE).
# Por defecto levanta el servidor web opcional (la ventana de escritorio necesita un entorno gráfico con pywebview/GTK o Qt).
cd "$(dirname "$0")" || exit 1
[ -d .venv ] || python3 -m venv .venv || exit 1
. .venv/bin/activate
python -m pip install -q -r requirements-web.txt || exit 1
echo "Abre http://127.0.0.1:8000"
python app.py
