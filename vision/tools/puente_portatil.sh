#!/usr/bin/env bash
# Servidor intermedio (puente + página web) en ESTE equipo (portátil); HALCON en el PC del laboratorio.
# Uso: tools/puente_portatil.sh IP_DEL_PC [IP_DEL_KRC4]
set -euo pipefail
PC="${1:?uso: $0 IP_DEL_PC [IP_DEL_KRC4]}"
KRC="${2:-10.172.21.202}"
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$RAIZ/.." && pwd)"
CACHE="${CACHE:-$HOME/claude/pbl_vision_final_imagenes_pc}"
exec python3 "$REPO/src/server" --modo g4pbl2 --var-clase "" \
  --host 0.0.0.0 --halcon-ip "$PC" \
  --kvp-host "$KRC" \
  --imagenes "$CACHE" --recibir-imagenes \
  --config "$RAIZ/config/vision.json" \
  --web-puerto 8081 --depurar --log-dir "$RAIZ/logs"
