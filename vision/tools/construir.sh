#!/bin/bash
# Genera hdevelop/pbl_final_vision.hdev (programa completo) y hdevelop/prueba_manual.hdev (prueba manual).
set -e
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
for P in pbl_final_vision prueba_manual; do
    python3 "$RAIZ/tools/hdev_build.py" "$RAIZ/hdevelop/$P.hdev" "$RAIZ/hdevelop/$P.hdevsrc" "$RAIZ"/hdevelop/src/[0-9]*.hdevsrc
    echo "generado $RAIZ/hdevelop/$P.hdev"
done
