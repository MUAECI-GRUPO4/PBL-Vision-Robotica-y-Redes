"""Protocolo VCP/1 de HALCON a KukaVarProxy: `Puente` (modo v), `PuenteG4` (modo g4pbl2) y el servidor TCP del puerto 5600.

Traduce cada mensaje de HALCON (JSON por línea, docs/PROTOCOLO_VCP.md) a variables del KRC4 y devuelve la respuesta. También
recibe los JPEG que HALCON manda desde otro PC (`img_push`). El arranque y los argumentos están en `__main__.py`.
"""
import base64
import json
import os
import socketserver
import threading
import time
from datetime import datetime

import depuracion
import web
from hub import FICHERO, nombre_jpg
from kvp import KvpError

MAX_LINEA = 8192
MAX_IMG = 8 * 1024 * 1024
FASES = {0: "LIBRE", 1: "EN_POSICION", 2: "MOVIENDO", 3: "APILANDO", 9: "ERROR"}
CLASES = {0, 1, 2, 3, 4, 9}


def ts():
    return datetime.now().isoformat(timespec="milliseconds")


def log(txt):
    print(f"{ts()} {txt}", flush=True)
    depuracion.reg("puente", txt)


def guardar_imagen(carpeta, nombre, b64):
    """Guarda un JPEG recibido y devuelve su tamaño. ValueError si no es un nombre simple .jpg, <= 8 MB y con cabecera JPEG."""
    datos = base64.b64decode(b64, validate=True)
    if not FICHERO.match(nombre) or nombre.split(".")[0].upper() in web.RESERVADOS or len(datos) > MAX_IMG or not datos.startswith(b"\xff\xd8"):
        raise ValueError("imagen no valida")
    carpeta.mkdir(parents=True, exist_ok=True)
    tmp = carpeta / (nombre + ".part")
    tmp.write_bytes(datos)
    os.replace(tmp, carpeta / nombre)
    return len(datos)


def evento_de_pasarela(hub, imagenes, body):
    """VISION_EVENT de la pasarela de visión: guarda la foto, si la lleva, y pasa el mensaje de HALCON a la web."""
    msg = dict(body["halcon"])
    if msg.get("t") == "enlace":
        return hub.halcon_pasarela(bool(msg.get("conectado")))
    campo = {"imagen": "fichero", "pieza_fin": "disco"}.get(msg.get("t"))
    if campo:
        nombre = nombre_jpg(msg.get(campo))
        try:
            if body.get("jpeg"):
                guardar_imagen(imagenes, nombre, body["jpeg"])
        except (ValueError, TypeError, OSError) as e:
            log(f"foto de la pasarela rechazada: {e}")
        if not nombre or not (imagenes / nombre).is_file():
            msg[campo] = ""  # sin foto, la web no enlaza una imagen que no existe
    hub.desde_vcp(msg, body.get("respuesta") or {})


class Puente:
    def __init__(self, kvp):
        self.kvp = kvp
        self.lock = threading.Lock()  # un mensaje cada vez: simple y suficiente
        self.seq = 0                  # seq de nuestras respuestas
        self.n_ultimo = None          # último V_CMD_SEQ escrito (contador propio, creciente)
        self.n_de = {}                # seq de HALCON -> n escrito en V_CMD_SEQ
        self.seq_de = {}              # n -> seq de HALCON (para devolver seq_hecho)
        self.ack = {}                 # seq de HALCON -> respuesta ack ya dada
        self.latido = None            # (último valor de V_LATIDO, instante en que cambió)

    def resp(self, msg, tipo, **extra):
        self.seq += 1
        r = {"t": tipo, "seq": self.seq, "re": msg.get("seq"), "ts": ts()}
        r.update(extra)
        return r

    def nak(self, msg, motivo):
        return self.resp(msg, "nak", motivo=motivo)

    def manejar(self, msg):
        with self.lock:
            t = msg.get("t")
            if t == "hello":
                ok = msg.get("v") == 1
                extra = {} if ok else {"motivo": "version"}
                return self.resp(msg, "hello_ok", ok=ok, v=msg.get("v"), **extra)
            if t == "hb":
                return self.resp(msg, "hb_ok")
            if t == "get_estado":
                return self.estado(msg)
            if t == "cmd":
                return self.cmd(msg)
            if t in ("pieza_ini", "imagen", "pieza_fin", "evento"):
                return self.resp(msg, "ack")  # informativos: no tocan al robot
            return self.nak(msg, "parametro")

    def estado(self, msg):
        try:
            lat = self.kvp.leer("V_LATIDO")
            fase = int(self.kvp.leer("V_FASE"))
            ciclo = int(self.kvp.leer("V_CICLO"))
            n_hecho = int(self.kvp.leer("V_SEQ_HECHO"))
            angulo = float(self.kvp.leer("V_ANGULO"))
        except (KvpError, ValueError) as e:
            log(f"estado: {e}")
            return self.resp(msg, "estado", fase="DESCONOCIDO", ciclo=-1, seq_hecho=0,
                             angulo=0.0, edad_ms=60000)
        ahora = time.monotonic()
        if self.latido is None or self.latido[0] != lat:
            primera = self.latido is None
            self.latido = (lat, ahora)
            # Primera lectura: no sabemos si el robot sigue vivo. Dato "viejo" hasta ver un cambio.
            edad = 60000 if primera else 0
        else:
            edad = int((ahora - self.latido[1]) * 1000)
        return self.resp(msg, "estado", fase=FASES.get(fase, "DESCONOCIDO"), ciclo=ciclo,
                         seq_hecho=self.seq_de.get(n_hecho, 0), angulo=angulo, edad_ms=edad)

    def cmd(self, msg):
        seq = msg.get("seq")
        if seq in self.ack:  # retransmisión: misma respuesta, no se repite la orden
            log(f"cmd seq={seq} repetido: ack ya dado")
            return self.ack[seq]
        c = msg.get("cmd")
        if c == "ROTAR" and isinstance(msg.get("grados"), (int, float)):
            vars_orden = [("V_GRADOS", float(msg["grados"])), ("V_CMD", 1)]
        elif c == "APILAR" and msg.get("clase") in CLASES:
            vars_orden = [("V_CLASE", int(msg["clase"])), ("V_CMD", 2)]
        else:
            return self.nak(msg, "parametro")
        try:
            if self.kvp.leer("V_FASE").strip() != "1":
                return self.nak(msg, "no_listo")  # solo se ordena con la pieza EN_POSICION
            if self.n_ultimo is None:  # sin colisionar con un V_CMD_SEQ antiguo
                self.n_ultimo = int(self.kvp.leer("V_CMD_SEQ"))
            # Una orden a la vez: si la última no ha terminado, no se pisa (salvo reintento de esa misma).
            if int(self.kvp.leer("V_SEQ_HECHO")) != self.n_ultimo and self.n_de.get(seq) != self.n_ultimo:
                return self.nak(msg, "ocupado")
            if seq not in self.n_de:
                self.n_ultimo += 1
                self.n_de[seq] = self.n_ultimo
                self.seq_de[self.n_ultimo] = seq
            for nombre, valor in vars_orden:
                self.kvp.escribir(nombre, valor)
            self.kvp.escribir("V_CMD_SEQ", self.n_de[seq])  # el disparador, el último
        except (KvpError, ValueError) as e:
            log(f"cmd seq={seq}: {e}")
            return self.nak(msg, "enlace_robot")
        self.ack[seq] = self.resp(msg, "ack")
        return self.ack[seq]


class PuenteG4(Puente):
    """Modo para el KRL G4PBL2.src (protocolo de una sola variable ESTADO_G4).

    ESTADO_G4: 0 libre/inicio, 1 robot esperando a la cámara, 2 giro pedido, 3 pieza OK, 4 pieza NOK.
    Escribe el puente: 2, 3 y 4. Escribe el robot: 0 y 1. Solo se escribe 2, 3 o 4 con ESTADO_G4 = 1.
    El giro es fijo (grados_fijos): una orden con otros grados se rechaza, no se ignora en silencio.
    Fin de giro = el robot vuelve a 1. Fin de apilado = el robot pone 0 (o presenta pieza nueva: 1).
    No hay V_LATIDO: un programa KRL parado no se detecta (edad_ms siempre 0 si la lectura va bien).
    """

    def __init__(self, kvp, grados_fijos=15.0, var_clase="V_CLASE"):
        super().__init__(kvp)
        self.grados_fijos = grados_fijos
        self.var_clase = var_clase
        self.ciclo = 0
        self.prev = None      # último ESTADO_G4 leído
        self.angulo = 0.0
        self.pend = None      # orden en curso: (tipo, seq de HALCON)
        self.hecho = 0        # seq de HALCON de la última orden terminada

    def observar(self, e):
        """Actualiza ciclo, ángulo y fin de orden a partir de un ESTADO_G4 leído."""
        if e == 1 and self.prev not in (1, 2):   # 2 -> 1 es fin de giro, no pieza nueva
            self.ciclo += 1
            self.angulo = 0.0
        if self.pend:
            tipo, seq = self.pend
            if (tipo == "ROTAR" and e == 1) or (tipo == "APILAR" and e in (0, 1)):
                if tipo == "ROTAR":
                    self.angulo += self.grados_fijos
                self.hecho, self.pend = seq, None
        self.prev = e

    def estado(self, msg):
        try:
            e = int(self.kvp.leer("ESTADO_G4"))
        except (KvpError, ValueError) as err:
            log(f"estado: {err}")
            return self.resp(msg, "estado", fase="DESCONOCIDO", ciclo=-1, seq_hecho=0,
                             angulo=0.0, edad_ms=60000)
        self.observar(e)
        fase = {0: "LIBRE", 1: "EN_POSICION", 2: "MOVIENDO", 3: "APILANDO", 4: "APILANDO"}.get(e, "DESCONOCIDO")
        return self.resp(msg, "estado", fase=fase, ciclo=self.ciclo, seq_hecho=self.hecho,
                         angulo=self.angulo, edad_ms=0)

    def cmd(self, msg):
        seq = msg.get("seq")
        if seq in self.ack:
            log(f"cmd seq={seq} repetido: ack ya dado")
            return self.ack[seq]
        c = msg.get("cmd")
        if c == "ROTAR" and isinstance(msg.get("grados"), (int, float)) \
                and abs(msg["grados"] - self.grados_fijos) < 0.5:
            valor = 2
        elif c == "APILAR" and msg.get("clase") in CLASES:
            valor = 3 if msg["clase"] == 0 else 4
        else:
            return self.nak(msg, "parametro")
        try:
            e = int(self.kvp.leer("ESTADO_G4"))
            self.observar(e)            # por si ya terminó la orden anterior
            if self.pend:
                return self.nak(msg, "ocupado")
            if e != 1:
                return self.nak(msg, "no_listo")
            if valor != 2 and self.var_clase:
                self.kvp.escribir(self.var_clase, int(msg["clase"]))
            self.kvp.escribir("ESTADO_G4", valor)   # el disparador, lo último
        except (KvpError, ValueError) as err:
            log(f"cmd seq={seq}: {err}")
            return self.nak(msg, "enlace_robot")
        self.pend = (c, seq)
        self.ack[seq] = self.resp(msg, "ack")
        return self.ack[seq]


class Manejador(socketserver.StreamRequestHandler):
    def handle(self):
        if self.server.permitidas and self.client_address[0] not in self.server.permitidas:
            log(f"conexión rechazada de {self.client_address[0]} (no está en --halcon-ip)")
            return
        log(f"HALCON conectado desde {self.client_address}")
        hub = self.server.hub
        if hub:
            hub.halcon(+1)
        buf = b""
        try:
            while True:
                datos = self.request.recv(4096)
                if not datos:
                    break
                buf += datos
                while b"\n" in buf:
                    linea, buf = buf.split(b"\n", 1)
                    self.linea(linea)
        finally:
            if hub:
                hub.halcon(-1)
        log("HALCON desconectado")

    def imagen_recibida(self, linea):
        """img_push del PC de HALCON (--recibir-imagenes): guarda el JPEG en la carpeta de imagenes. Solo nombre simple .jpg, <= 8 MB, cabecera JPEG."""
        try:
            msg = json.loads(linea.decode("ascii"))
            nombre = msg["nombre"]
            tam = guardar_imagen(self.server.imagenes, nombre, msg["b64"])
            log(f"imagen recibida {nombre} ({tam // 1024} KB)")
            r = {"t": "ack", "nombre": nombre}
        except (ValueError, KeyError, TypeError, OSError) as e:
            log(f"img_push rechazado: {e}")
            r = {"t": "nak", "motivo": "imagen"}
        self.request.sendall((json.dumps(r) + "\n").encode("utf-8"))

    def linea(self, linea):
        if getattr(self.server, "recibir", False) and linea.startswith(b'{"t": "img_push"'):
            if len(linea) > MAX_IMG * 4 // 3 + 512:
                return log("img_push demasiado grande descartado")
            return self.imagen_recibida(linea)
        if len(linea) > MAX_LINEA:
            return log(f"línea de {len(linea)} bytes descartada")
        try:
            msg = json.loads(linea.decode("utf-8"))
        except ValueError:
            return log("línea no JSON descartada")
        if not isinstance(msg, dict) or "t" not in msg:
            return log("línea sin 't' descartada")
        log("<< " + json.dumps(msg, ensure_ascii=False))
        r = self.server.puente.manejar(msg)
        log(">> " + json.dumps(r, ensure_ascii=False))
        if self.server.hub:
            try:
                self.server.hub.desde_vcp(msg, r)
            except Exception as e:  # la página web nunca puede romper el camino HALCON-robot
                log(f"web: {e!r}")
        self.request.sendall((json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))


class Servidor(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
