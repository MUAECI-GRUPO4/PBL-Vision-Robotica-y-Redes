"""Cliente mínimo de KukaVarProxy: leer y escribir variables globales de KRL.

FORMATO SIN VERIFICAR contra un robot real (escrito de memoria). Si la primera
prueba con el KRC4 falla aquí, el error está en `_pedir`, y solo ahí.
Petición:  id(2) longitud(2) | modo(1: 0 leer, 1 escribir) nombre_len(2) nombre [valor_len(2) valor]
Respuesta: id(2) longitud(2) | modo(1) valor_len(2) valor | 3 bytes de estado (el último 1 = bien)
Todo número big-endian; los valores viajan como texto ASCII ("TRUE", "7", "30.0").
"""
import socket
import struct
import threading
import time

import depuracion


class KvpError(Exception):
    pass


class Kvp:
    def __init__(self, host, port=7000, timeout=2.0):
        self.host, self.port, self.timeout = host, port, timeout
        self.sock = None
        self.id = 0
        self.lock = threading.Lock()

    def cerrar(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    @staticmethod
    def _leer(s, n):
        datos = b""
        while len(datos) < n:
            trozo = s.recv(n - len(datos))
            if not trozo:
                raise OSError("KVP cerró la conexión")
            datos += trozo
        return datos

    def _pedir(self, modo, nombre, valor=None):
        nb = nombre.encode("ascii")
        cuerpo = bytes([modo]) + struct.pack(">H", len(nb)) + nb
        if valor is not None:
            vb = str(valor).encode("ascii")
            cuerpo += struct.pack(">H", len(vb)) + vb
        t0 = time.monotonic()
        with self.lock:
            try:
                if self.sock is None:
                    self.sock = socket.create_connection((self.host, self.port), self.timeout)
                    self.sock.settimeout(self.timeout)
                self.id = (self.id + 1) & 0xFFFF
                self.sock.sendall(struct.pack(">HH", self.id, len(cuerpo)) + cuerpo)
                rid, n = struct.unpack(">HH", self._leer(self.sock, 4))
                resp = self._leer(self.sock, n)
            except OSError as e:
                self.cerrar()
                depuracion.kvp_error(nombre, e)
                raise KvpError(f"{nombre}: {e}")
            if rid != self.id or len(resp) < 6:
                self.cerrar()
                depuracion.kvp_error(nombre, f"respuesta incoherente {resp!r}")
                raise KvpError(f"{nombre}: respuesta incoherente")
        ln = struct.unpack(">H", resp[1:3])[0]
        if resp[-1] != 1:
            depuracion.kvp_error(nombre, f"rechazado, bytes crudos {resp!r}")
            raise KvpError(f"{nombre}: KVP lo rechazó (¿nombre o tipo?)")
        valor_resp = resp[3:3 + ln].decode("ascii", errors="replace")
        depuracion.kvp(nombre, modo, valor, valor_resp, (time.monotonic() - t0) * 1000)
        return valor_resp

    def leer(self, nombre):
        return self._pedir(0, nombre)

    def escribir(self, nombre, valor):
        self._pedir(1, nombre, valor)
