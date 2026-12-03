#!/bin/bash
# Genera hdevelop/pbl_final_vision.hdev (programa completo), prueba_manual.hdev y demo_disco.hdev.
set -e
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
for P in pbl_final_vision prueba_manual demo_disco; do
    python3 "$RAIZ/tools/hdev_build.py" "$RAIZ/hdevelop/$P.hdev" "$RAIZ/hdevelop/$P.hdevsrc" "$RAIZ"/hdevelop/src/[0-9]*.hdevsrc
    echo "generado $RAIZ/hdevelop/$P.hdev"
done
