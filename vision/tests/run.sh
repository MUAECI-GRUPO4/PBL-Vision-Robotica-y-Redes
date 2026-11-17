#!/bin/bash
# Uso: tests/run.sh NOMBRE   (construye tests/NOMBRE.hdevsrc con los módulos y lo ejecuta con hrun)
# Imprime la salida y devuelve 1 si hay algún FAIL o no aparece RESULTADO.
set -u
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
NOMBRE="$1"; shift
SALIDA="$RAIZ/tests/salida"; mkdir -p "$SALIDA"
python3 "$RAIZ/tools/hdev_build.py" "$SALIDA/$NOMBRE.hdev" "$RAIZ/tests/$NOMBRE.hdevsrc" "$RAIZ/tests/aux_test.hdevsrc" "$RAIZ"/hdevelop/src/[0-9]*.hdevsrc || exit 1
VISION_DIR="$RAIZ" timeout "${TIMEOUT:-600}" hrun -P -b "$SALIDA/$NOMBRE.hdev" 2>&1 | tee "$SALIDA/$NOMBRE.txt"
grep -q 'RESULTADO: .* 0 fallos' "$SALIDA/$NOMBRE.txt"
