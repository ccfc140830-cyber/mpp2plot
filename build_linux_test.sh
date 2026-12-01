#!/usr/bin/env sh
# Solo para probar el empaquetado en Linux (usa el Java del sistema o JAVA_HOME). No genera un .exe.
# Tras compilar:  dist/mpp2plot/mpp2plot --selftest
cd "$(dirname "$0")" || exit 1
[ -d .venv-build ] || python3 -m venv .venv-build || exit 1
. .venv-build/bin/activate
python -m pip install -q -r requirements.txt pyinstaller && pyinstaller --noconfirm --clean mpp2plot.spec
