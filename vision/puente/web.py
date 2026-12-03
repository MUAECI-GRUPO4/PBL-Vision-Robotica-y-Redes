"""Servidor HTTP de solo lectura de la página del puente: estáticos, /events (SSE), /img y /api/estado.

Solo stdlib (el Python portable de Windows no trae librerías). Ninguna ruta escribe ni ordena nada.
"""
import json
import os
import queue
import select
import socket
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import depuracion
from hub import FICHERO

TIPOS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json", ".urdf": "application/xml", ".dae": "application/xml",
         ".stl": "application/octet-stream", ".jpg": "image/jpeg", ".png": "image/png", ".svg": "image/svg+xml",
         ".txt": "text/plain; charset=utf-8"}
KEEPALIVE_S = 15
MAX_IMG = 8 * 1024 * 1024
RESERVADOS = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


class Manejador(BaseHTTPRequestHandler):
    timeout = 30          # un cliente que no lee durante 30 s se suelta (también al escribir)
    server_version = "puente-web"

    def log_message(self, formato, *args):
        if depuracion.activo():
            depuracion.reg("http", f"{self.client_address[0]} {formato % args}")

    def do_POST(self):
        """Solo con --depurar y solo /api/clientlog: el navegador manda sus errores al registro. Nada más escribe."""
        srv = self.server
        try:
            n = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            n = -1
        if not srv.depurar or urlsplit(self.path).path != "/api/clientlog" or not 0 < n <= 4096 or srv.posts >= 2000:
            return self.send_error(501)
        srv.posts += 1
        depuracion.reg("cliente", f"{self.client_address[0]} " + self.rfile.read(n).decode("utf-8", errors="replace"))
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def responder(self, codigo, tipo, datos, cache="no-cache"):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(datos)

    def error(self, codigo, texto):
        self.responder(codigo, "text/plain; charset=utf-8", texto.encode("utf-8"))

    def fichero(self, base, relativa, cache):
        """Sirve `relativa` solo si queda dentro de `base`. Cualquier otra cosa es 404, sin pistas."""
        if "\\" in relativa or "\x00" in relativa or ":" in relativa or ".." in relativa.split("/") \
                or any(p.split(".")[0].upper() in RESERVADOS for p in relativa.split("/")):
            return self.error(404, "no encontrado")
        ruta = (base / relativa).resolve()
        if not ruta.is_relative_to(base) or not ruta.is_file():
            return self.error(404, "no encontrado")
        self.responder(200, TIPOS.get(ruta.suffix.lower(), "application/octet-stream"), ruta.read_bytes(), cache)

    def do_GET(self):
        try:
            ruta = unquote(urlsplit(self.path).path)
            if ruta == "/events":
                return self.eventos()
            if ruta == "/api/estado":
                return self.responder(200, "application/json", json.dumps({**self.server.hub.snapshot(), "suscriptores": self.server.hub.suscriptores()}).encode("utf-8"))
            if ruta.startswith("/img/"):
                nombre = ruta[5:]
                if not FICHERO.match(nombre):
                    return self.error(404, "no encontrado")
                if self.server.imagenes_url and not (self.server.imagenes / nombre).is_file():
                    self.traer(nombre)
                elif self.server.esperar_imagen:
                    for _ in range(40):
                        if (self.server.imagenes / nombre).is_file():
                            break
                        time.sleep(0.1)
                return self.fichero(self.server.imagenes, nombre, "max-age=3600")
            if ruta == "/":
                ruta = "/index.html"
            self.fichero(self.server.raiz, ruta.lstrip("/"), "no-cache")
        except (OSError, ValueError):
            pass

    def traer(self, nombre):
        """Puente en otro equipo que HALCON: pide el JPEG al servidor de imágenes del PC y lo guarda en la carpeta local."""
        try:
            with urllib.request.urlopen(self.server.imagenes_url.rstrip("/") + "/" + nombre, timeout=3) as r:
                datos = r.read(MAX_IMG + 1)
            if len(datos) > MAX_IMG or not datos.startswith(b"\xff\xd8"):
                return
            self.server.imagenes.mkdir(parents=True, exist_ok=True)
            tmp = self.server.imagenes / f"{nombre}.{threading.get_ident()}.part"
            tmp.write_bytes(datos)
            os.replace(tmp, self.server.imagenes / nombre)
        except (OSError, ValueError) as e:
            depuracion.reg("web", f"imagen remota {nombre}: {e}")

    def cliente_cerrado(self):
        """True si el navegador ya cerró (el cliente no manda nada más después de la petición)."""
        try:
            listos, _, _ = select.select([self.connection], [], [], 0)
            return bool(listos) and self.connection.recv(1, socket.MSG_PEEK) == b""
        except (OSError, ValueError):
            return True

    def eventos(self):
        sub = self.server.hub.suscribir()
        if sub is None:
            return self.error(503, "demasiados clientes")
        q, snap = sub
        inicio = time.monotonic()
        depuracion.reg("web", f"SSE abierto por {self.client_address[0]}")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.write(b"data: " + json.dumps(snap).encode("utf-8") + b"\n\n")
            self.wfile.flush()
            ultimo = time.monotonic()
            while not self.cliente_cerrado():
                try:
                    ev = q.get(timeout=1.0)
                    self.wfile.write(b"data: " + json.dumps(ev).encode("utf-8") + b"\n\n")
                except queue.Empty:
                    if time.monotonic() - ultimo < KEEPALIVE_S:
                        continue
                    self.wfile.write(b": ka\n\n")
                self.wfile.flush()
                ultimo = time.monotonic()
        except OSError:
            pass
        finally:
            self.server.hub.baja(q)
            depuracion.reg("web", f"SSE cerrado ({self.client_address[0]}, {time.monotonic() - inicio:.0f} s)")


class WebServidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def __init__(self, direccion, hub, raiz, imagenes, imagenes_url=None, esperar_imagen=False):
        super().__init__(direccion, Manejador)
        self.hub = hub
        self.imagenes_url = imagenes_url
        self.esperar_imagen = esperar_imagen
        self.depurar = depuracion.activo()
        self.posts = 0
        self.raiz = Path(raiz).resolve()
        self.imagenes = Path(imagenes).resolve()


def arrancar(host, puerto, hub, raiz, imagenes, imagenes_url=None, esperar_imagen=False):
    """Arranca la web en un hilo. Devuelve el servidor, o None (y el motivo) si el puerto no está libre."""
    try:
        srv = WebServidor((host, puerto), hub, raiz, imagenes, imagenes_url, esperar_imagen)
    except OSError as e:
        return None, str(e)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ""
