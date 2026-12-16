#!/usr/bin/env bash
# Crea los tres ejecutables de Linux en dist/. Uso: bash deploy/construir.sh
# Solo hace falta Python 3.12 o superior con venv; PyInstaller se instala aparte, en build/venv-linux.
set -euo pipefail
cd "$(dirname "$0")/.."
VENV=build/venv-linux
[ -x "$VENV/bin/pip" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install --quiet --disable-pip-version-check -r deploy/requirements.txt
"$VENV/bin/python" deploy/construir.py
echo
echo "Listo: dist/pbl-vision, dist/pbl-robot y dist/pbl-servidor, y un .tar.gz de cada uno para llevarlo a su equipo."
