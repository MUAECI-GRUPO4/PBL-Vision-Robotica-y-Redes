#!/usr/bin/env python3
"""Sirve las imágenes de HALCON (<nombre>.jpg de una carpeta) por HTTP, solo lectura, para un puente que corre en OTRO equipo.

Se ejecuta en el PC de HALCON; el puente del portátil las pide con --imagenes-url http://<IP del PC>:8082.
Uso: python servidor_imagenes.py [--carpeta ../halcon/imagenes] [--puerto 8082] [--permitir IP[,IP]]
Solo GET de ficheros .jpg con nombre simple (sin rutas, sin listado de carpeta).
"""
import argparse
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from hub import FICHERO
from web import RESERVADOS

AQUI = Path(__file__).resolve().parent


class Manejador(BaseHTTPRequestHandler):
    timeout = 15
    server_version = "imagenes"

    def log_message(self, formato, *args):
        print(f"{self.client_address[0]} {formato % args}", flush=True)

    def do_GET(self):
        permitidas = self.server.permitidas
        nombre = unquote(urlsplit(self.path).path).lstrip("/")
        base = self.server.carpeta
        ruta = base / nombre
        if (permitidas and self.client_address[0] not in permitidas) or not FICHERO.match(nombre) \
                or nombre.split(".")[0].upper() in RESERVADOS or not ruta.resolve().is_relative_to(base) or not ruta.is_file():
            return self.send_error(404)
        datos = ruta.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)


def main():
    sys.stdout.reconfigure(errors="replace")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--carpeta", default=str(AQUI.parent / "halcon" / "imagenes"))
    p.add_argument("--puerto", type=int, default=8082)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--permitir", default="", help="IP(s) que pueden pedir imágenes, separadas por comas (vacío = cualquiera de la red)")
    a = p.parse_args()
    srv = ThreadingHTTPServer((a.host, a.puerto), Manejador)
    srv.daemon_threads = True
    srv.carpeta = Path(a.carpeta).resolve()
    srv.permitidas = {i.strip() for i in a.permitir.split(",") if i.strip()}
    print(f"imágenes de {srv.carpeta} en http://{a.host}:{a.puerto}" + (f" (solo para {', '.join(sorted(srv.permitidas))})" if srv.permitidas else ""), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
