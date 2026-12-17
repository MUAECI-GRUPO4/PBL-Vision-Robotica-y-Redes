#!/usr/bin/env bash
# Emite los certificados de los tres nodos de PBL 1 y prepara un paquete por nodo (tarea 1.2, S1 y S6).
#
# Uso:   ./generar_todo.sh
#
# Variables opcionales:
#   OUT                 carpeta de salida (por defecto ./salida, ignorada por git)
#   DIAS                validez de los certificados de nodo en días (por defecto 365)
#   SAN_SERVIDOR_EXTRA  entradas añadidas al SAN del servidor, p. ej. "IP:10.172.21.50"
#                       (la IP real del servidor en el laboratorio, cuando esté fijada)
#
# Si no existe la CA en $OUT la crea con generar_ca.sh; si existe, la reutiliza (no la regenera nunca).
# Los certificados de nodo se vuelven a emitir en cada ejecución.
#
# Resultado:
#   <OUT>/nodos/servidor/     ca.crt  servidor.crt    servidor.key
#   <OUT>/nodos/pasarela_v/   ca.crt  pasarela_v.crt  pasarela_v.key
#   <OUT>/nodos/pasarela_r/   ca.crt  pasarela_r.crt  pasarela_r.key
# Cada carpeta es lo que se copia a certs/ de ese nodo ([tls] ca, cert y key de su config/<nodo>.ini).
# La clave de la CA (<OUT>/private/ca.key) no va en ningún paquete.
set -euo pipefail
export MSYS_NO_PATHCONV=1

DIR=$(cd "$(dirname "$0")" && pwd)
export OUT=${OUT:-./salida}
# Git Bash: openssl.exe no entiende "/d/..." (ver generar_ca.sh); cygpath -m lo deja como "D:/...".
if command -v cygpath >/dev/null 2>&1; then OUT=$(cygpath -m "$OUT"); fi
export CA_DIR=$OUT
export DIAS=${DIAS:-365}

# Nodo, rol TLS y SAN (identidad que comprueba el otro extremo, S3).
#  - El servidor lleva también IP:127.0.0.1 para las pruebas en un solo equipo.
#  - Las pasarelas son clientes: el servidor comprueba su nombre DNS según el puerto
#    (5001 solo pasarela-v, 5002 solo pasarela-r), así que no necesitan IP.
SAN_SERVIDOR="DNS:servidor.pbl1.local,IP:127.0.0.1${SAN_SERVIDOR_EXTRA:+,$SAN_SERVIDOR_EXTRA}"
NODOS=(
  "servidor|server|$SAN_SERVIDOR"
  "pasarela_v|client|DNS:pasarela-v.pbl1.local"
  "pasarela_r|client|DNS:pasarela-r.pbl1.local"
)

# 1) CA del grupo: se crea solo si no existe
if [ -f "$OUT/private/ca.key" ]; then
  echo "CA existente en $OUT: se reutiliza"
else
  bash "$DIR/generar_ca.sh" "$OUT"
fi

# 2) Certificado de cada nodo y su paquete
mkdir -p "$OUT/nodos"
chmod 700 "$OUT/nodos"
for entrada in "${NODOS[@]}"; do
  IFS='|' read -r NOMBRE ROL SAN <<< "$entrada"
  bash "$DIR/generar_nodo.sh" "$NOMBRE" "$ROL" "$SAN"

  PAQ=$OUT/nodos/$NOMBRE
  rm -rf "$PAQ"
  mkdir -p "$PAQ"
  chmod 700 "$PAQ"
  cp "$OUT/ca.crt" "$OUT/$NOMBRE.crt" "$PAQ/"
  cp "$OUT/private/$NOMBRE.key" "$PAQ/$NOMBRE.key"
  chmod 644 "$PAQ/ca.crt" "$PAQ/$NOMBRE.crt"
  chmod 600 "$PAQ/$NOMBRE.key"
done

# 3) Comprobaciones: cadena hasta la CA, uso (EKU) y SAN de cada nodo
echo
echo "Comprobación con la CA:"
for entrada in "${NODOS[@]}"; do
  IFS='|' read -r NOMBRE ROL _ <<< "$entrada"
  PROPOSITO=sslserver
  [ "$ROL" = client ] && PROPOSITO=sslclient
  # -purpose comprueba además que el EKU permite ese papel en TLS
  openssl verify -purpose "$PROPOSITO" -CAfile "$OUT/ca.crt" "$OUT/$NOMBRE.crt"
  openssl x509 -in "$OUT/$NOMBRE.crt" -noout -ext subjectAltName,extendedKeyUsage -enddate \
    | sed -e '/^X509v3/d' -e 's/^ */    /'
done

echo
echo "Paquetes listos en $OUT/nodos/. Copiar cada carpeta a certs/ de su nodo (por un medio seguro)."
echo "La clave de la CA ($OUT/private/ca.key) se queda en este equipo."
