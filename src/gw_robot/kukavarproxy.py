"""Cliente de KukaVarProxy: leer y escribir variables globales de KRL.

KukaVarProxy escucha por TCP (puerto 7000 por defecto) en la controladora.
Mismo formato que src/server/kvp.py del puente, probado contra el KRC4 real
(lectura en unos 4 ms). Todos los números en big-endian y los valores como
texto ASCII ("1", "TRUE", "30.0"):

  Petición:
    id_mensaje      uint16
    longitud        uint16   bytes que siguen a este campo
    modo            uint8    0 = leer, 1 = escribir
    long_nombre     uint16
    nombre          ASCII
    [long_valor     uint16   solo al escribir
     valor          ASCII]

  Respuesta:
    id_mensaje      uint16   el mismo de la petición
    longitud        uint16
    modo            uint8
    long_valor      uint16
    valor           ASCII
    estado          3 bytes  (el último vale 1 si fue bien)
"""

import socket
import struct
import threading


class ErrorKVP(Exception):
    """KukaVarProxy no responde, cierra la conexión o rechaza la variable."""


class ClienteKukaVarProxy:
    def __init__(self, host, puerto=7000, timeout=2.0):
        self.host = host
        self.puerto = puerto
        self.timeout = timeout
        self._sock = None
        self._id = 0
        self._lock = threading.Lock()

    def conectar(self):
        self._sock = socket.create_connection((self.host, self.puerto), timeout=self.timeout)
        self._sock.settimeout(self.timeout)

    def cerrar(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def leer(self, variable):
        """Devuelve el valor de `variable` como texto."""
        return self._pedir(0, variable)

    def escribir(self, variable, valor):
        """Escribe `valor` en `variable`. Lanza ErrorKVP si KukaVarProxy lo rechaza."""
        self._pedir(1, variable, valor)

    # ------------------------------------------------------------------ trama

    def _siguiente_id(self):
        self._id = (self._id + 1) % 0x10000
        return self._id

    def _recibir_exacto(self, n):
        """TCP puede entregar la respuesta en trozos: se lee hasta tener n bytes."""
        datos = b""
        while len(datos) < n:
            trozo = self._sock.recv(n - len(datos))
            if not trozo:
                raise OSError("KukaVarProxy cerró la conexión")
            datos += trozo
        return datos

    def _pedir(self, modo, variable, valor=None):
        nombre = variable.encode("ascii")
        cuerpo = struct.pack(">BH", modo, len(nombre)) + nombre
        if valor is not None:
            texto = str(valor).encode("ascii")
            cuerpo += struct.pack(">H", len(texto)) + texto

        with self._lock:  # una petición cada vez por conexión
            try:
                if self._sock is None:
                    self.conectar()
                id_msg = self._siguiente_id()
                self._sock.sendall(struct.pack(">HH", id_msg, len(cuerpo)) + cuerpo)
                id_resp, longitud = struct.unpack(">HH", self._recibir_exacto(4))
                resp = self._recibir_exacto(longitud)
            except OSError as e:
                self.cerrar()
                raise ErrorKVP("%s: %s" % (variable, e))

        if id_resp != id_msg or len(resp) < 6:
            self.cerrar()
            raise ErrorKVP("%s: respuesta incoherente %r" % (variable, resp))
        if resp[-1] != 1:
            raise ErrorKVP("%s: KukaVarProxy lo rechazó (¿nombre o tipo?)" % variable)
        (long_valor,) = struct.unpack(">H", resp[1:3])
        return resp[3:3 + long_valor].decode("ascii", errors="replace")
