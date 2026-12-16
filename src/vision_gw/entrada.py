"""Entrada local de la pasarela de visión: servidor TCP para HALCON (protocolo VCP/1).

VCP/1: un objeto JSON plano por línea, en UTF-8 y terminado en "\\n". HALCON siempre
pregunta y la pasarela solo responde, una respuesta por petición. Una línea que no
es válida se descarta y se registra, sin cerrar la conexión.

HALCON corre en el mismo PC, así que se escucha en 127.0.0.1 y se atiende una
conexión cada vez.
"""

import json
import logging
import os
import socket

log = logging.getLogger("vision_gw")

TAM_BUFFER = 4096
MAX_LINEA = 8192

# HALCON sondea o manda hb cada 2 s y avisa de pasos de OCR de hasta 10 s; si calla más, se cierra
SILENCIO_S = 15.0


class EntradaHalcon:
    def __init__(self, host, puerto, responder, al_conectar=lambda conectado: None):
        """`responder` recibe el mensaje (dict) y devuelve la respuesta (dict); `al_conectar`, si HALCON está o no."""
        self.host = host
        self.puerto = puerto
        self.responder = responder
        self.al_conectar = al_conectar
        self._escucha = None

    def abrir(self):
        """Abre el puerto. Falla al arrancar si está ocupado, en vez de dejar a HALCON sin nadie."""
        self._escucha = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name != "nt":  # en Windows esta opción dejaría abrir un puerto que ya usa otro programa
            self._escucha.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._escucha.bind((self.host, self.puerto))
        self._escucha.listen(1)
        self._escucha.settimeout(0.5)  # para poder comprobar `parar`
        self.puerto = self._escucha.getsockname()[1]  # con puerto 0 lo asigna el sistema (tests)
        log.info("Esperando a HALCON en %s:%d", self.host, self.puerto)

    def atender(self, parar):
        """Bucle del hilo de HALCON, hasta que se active el evento `parar`."""
        try:
            while not parar.is_set():
                try:
                    conn, peer = self._escucha.accept()
                except socket.timeout:
                    continue
                log.info("HALCON conectado desde %s:%d", *peer)
                self.al_conectar(True)
                with conn:
                    try:
                        self._conversar(conn, parar)
                    except OSError as e:
                        log.warning("Conexión con HALCON perdida: %s", e)
                log.info("HALCON desconectado")
                self.al_conectar(False)
        finally:
            self._escucha.close()

    def _conversar(self, conn, parar):
        conn.settimeout(0.5)
        buf = b""
        descartando = False  # dentro de una línea demasiado larga, hasta el siguiente "\n"
        callado = 0.0
        while not parar.is_set():
            try:
                datos = conn.recv(TAM_BUFFER)
            except socket.timeout:
                callado += 0.5
                if callado >= SILENCIO_S:
                    log.warning("HALCON no dice nada desde hace %g s; se cierra la conexión", callado)
                    return
                continue
            if not datos:
                return
            callado = 0.0
            *lineas, buf = (buf + datos).split(b"\n")
            for linea in lineas:
                if descartando or len(linea) > MAX_LINEA:
                    log.warning("Línea de HALCON demasiado larga, descartada")
                    descartando = False
                    continue
                msg = self._leer(linea)
                if msg is not None:
                    conn.sendall(json.dumps(self.responder(msg), ensure_ascii=False).encode("utf-8") + b"\n")
            if len(buf) > MAX_LINEA:
                buf, descartando = b"", True

    @staticmethod
    def _leer(linea):
        try:
            msg = json.loads(linea.decode("utf-8"))
        except ValueError:
            msg = None
        if not isinstance(msg, dict) or not isinstance(msg.get("t"), str):
            log.warning("Línea de HALCON no válida, descartada: %r", linea[:80])
            return None
        return msg
