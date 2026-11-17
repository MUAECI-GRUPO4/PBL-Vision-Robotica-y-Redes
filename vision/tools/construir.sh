#!/bin/bash
# Genera hdevelop/pbl_final_vision.hdev uniendo el principal y los módulos de hdevelop/src.
set -e
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
python3 "$RAIZ/tools/hdev_build.py" "$RAIZ/hdevelop/pbl_final_vision.hdev" \
    "$RAIZ/hdevelop/pbl_final_vision.hdevsrc" "$RAIZ"/hdevelop/src/[0-9]*.hdevsrc
echo "generado $RAIZ/hdevelop/pbl_final_vision.hdev"
