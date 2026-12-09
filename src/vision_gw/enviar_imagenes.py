#!/usr/bin/env python3
"""Se ejecuta en el PC de HALCON: manda cada JPEG nuevo de la carpeta de imagenes al servidor del portatil por el puerto 5600.
Independiente del resto del codigo (solo biblioteca estandar); sirve tambien para la futura pasarela de vision.

Conexion saliente del PC (la misma direccion y puerto que ya usa HALCON), asi que no hace falta abrir nada en el cortafuegos del PC.
Uso: python src/vision_gw/enviar_imagenes.py --destino IP_PORTATIL[:5600] [--carpeta halcon/imagenes]
"""
import argparse
import base64
import json
import re
import socket
import sys
import time
from pathlib import Path

FICHERO = re.compile(r"^[A-Za-z0-9_.-]+\.jpg$")
RESERVADOS = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
MAX_IMG = 8 * 1024 * 1024


def main():
    sys.stdout.reconfigure(errors="replace")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--destino", required=True)
    p.add_argument("--carpeta", default=str(RAIZ / "halcon" / "imagenes"))
    p.add_argument("--solo-nuevas", action="store_true", help="ignora las imagenes que ya hay al arrancar (def.: manda las de los ultimos 10 min)")
    a = p.parse_args()
    host, _, puerto = a.destino.partition(":")
    puerto = int(puerto or 5600)
    carpeta = Path(a.carpeta)
    vistos = {}
    inicio = time.time() - (0 if a.solo_nuevas else 600)
    sock = None
    print(f"enviando {carpeta} a {host}:{puerto}", flush=True)
    while True:
        try:
            if sock is None:
                sock = socket.create_connection((host, puerto), timeout=5)
                sock.settimeout(10)
                print("conectado al puente", flush=True)
            pendientes = []
            for f in carpeta.glob("*.jpg"):
                try:
                    st = f.stat()
                except OSError:
                    continue
                clave = (st.st_mtime_ns, st.st_size)
                if FICHERO.match(f.name) and f.name.split(".")[0].upper() not in RESERVADOS and st.st_mtime >= inicio \
                        and vistos.get(f.name) != clave and time.time() - st.st_mtime > 0.15 and 0 < st.st_size <= MAX_IMG:
                    pendientes.append((st.st_mtime, f, clave))
            for _, f, clave in sorted(pendientes):
                datos = f.read_bytes()
                msg = {"t": "img_push", "nombre": f.name, "b64": base64.b64encode(datos).decode("ascii")}
                sock.sendall((json.dumps(msg) + "\n").encode("ascii"))
                resp = b""
                while not resp.endswith(b"\n"):
                    t = sock.recv(4096)
                    if not t:
                        raise OSError("el puente cerro la conexion")
                    resp += t
                vistos[f.name] = clave
                print(f"{f.name} {len(datos) // 1024} KB -> {resp.decode('utf-8', 'replace').strip()[:80]}", flush=True)
        except OSError as e:
            print(f"sin conexion con el puente ({e}); reintento en 2 s", flush=True)
            if sock:
                sock.close()
            sock = None
            time.sleep(2)
        time.sleep(0.2)


if __name__ == "__main__":
    main()
