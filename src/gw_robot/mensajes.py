"""Mensajes del protocolo de aplicación (docs/contratos.md, apartados 2 y 3).

Provisional: la librería común es src/proto (tarea 1.1, DL). Hasta que esté, la
pasarela del robot usa esta versión mínima del mismo formato. Cuando llegue
src/proto, este módulo se sustituye por ella sin tocar pasarela.py.

Delimitación (P1):
    +---------------------+----------------------------------+
    | longitud: u32 (BE)  | payload: JSON en UTF-8           |
    +---------------------+----------------------------------+
"""

import itertools
import json
import struct
from datetime import datetime, timezone

CABECERA = struct.Struct(">I")
VERSION = 1


class MensajeInvalido(Exception):
    """Longitud excesiva o payload que no es un objeto JSON: se cierra la conexión."""


def marca_tiempo():
    """ISO 8601 en UTC con milisegundos, como pide el sobre común (campo `ts`)."""
    ahora = datetime.now(timezone.utc)
    return ahora.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (ahora.microsecond // 1000)


def codificar(msg):
    """Diccionario -> bytes listos para sendall: cabecera de longitud + JSON."""
    payload = json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return CABECERA.pack(len(payload)) + payload


class Emisor:
    """Construye mensajes con el sobre común: v, type, id creciente, ref, piece, ts y body."""

    def __init__(self):
        self._ids = itertools.count(1)

    def nuevo(self, tipo, body=None, piece=None, ref=None):
        msg = {"v": VERSION, "type": tipo, "id": next(self._ids)}
        if ref is not None:
            msg["ref"] = ref
        if piece is not None:
            msg["piece"] = piece
        msg["ts"] = marca_tiempo()
        msg["body"] = body if body is not None else {}
        return msg


class Lector:
    """Acumula bytes del socket y devuelve los mensajes completos.

    Un mensaje puede llegar partido en varios recv o varios mensajes en uno solo.
    """

    def __init__(self, max_bytes=1048576):
        self.max_bytes = max_bytes
        self._buf = b""

    def alimentar(self, datos):
        self._buf += datos
        mensajes = []
        while len(self._buf) >= CABECERA.size:
            (longitud,) = CABECERA.unpack_from(self._buf)
            if longitud > self.max_bytes:
                raise MensajeInvalido("mensaje de %d bytes (máximo %d)" % (longitud, self.max_bytes))
            fin = CABECERA.size + longitud
            if len(self._buf) < fin:
                break  # falta el resto del payload
            payload, self._buf = self._buf[CABECERA.size:fin], self._buf[fin:]
            try:
                msg = json.loads(payload.decode("utf-8"))
            except ValueError as e:
                raise MensajeInvalido("payload no es JSON: %s" % e)
            if not isinstance(msg, dict) or "type" not in msg:
                raise MensajeInvalido("mensaje sin campo 'type'")
            mensajes.append(msg)
        return mensajes
