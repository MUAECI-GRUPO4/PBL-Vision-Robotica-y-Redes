"""Conductos de Redes del servidor intermedio (tarea 1.3): esqueleto de los dos enlaces de las pasarelas.

Se abre con `python3 src/server --config-conductos config/ejemplo.ini` junto al resto del servidor, o solo con
`python3 src/server/conductos.py --config config/ejemplo.ini`.

Estado en C5:
  - escucha en los dos conductos (visión y robot), un cliente por conducto;
    si un cliente se reconecta, sustituye a la conexión anterior;
  - entiende los mensajes de docs/contratos.md (longitud u32 BE + JSON):
      HELLO -> HELLO_ACK (o ERROR VERSION y cierre)
      visión PIECE_RESULT -> ACK a visión y ORDER al robot
      visión VISION_EVENT -> a la web (al_evento_vision), con su foto si la lleva
      robot ROBOT_TELEMETRY -> a la web (al_telemetria)
      robot ORDER_ACK, ROBOT_STATUS (se reenvía a visión), ORDER_DONE -> ACK, ERROR
  - latidos (P5): envía HEARTBEAT cada heartbeat_s y da un enlace por caído
    tras missed_beats latidos sin recibir nada; entonces corta la conexión
    para que la pasarela reconecte;
  - tiempos de orden (P4): sin ORDER_ACK en ack_timeout_s o sin ORDER_DONE
    en order_timeout_s registra el error y avisa a visión, sin reenviar;
  - eventos y logs con el identificador de pieza.
  - H3: TLS mutuo en los dos conductos con src/pki/tls_comun.py ([tls] enabled = yes):
      el 5001 solo acepta pasarela-v y el 5002 solo pasarela-r (S3, S4). El handshake va en el hilo
      de cada conexión: un cliente lento o rechazado no deja sordo al conducto ni echa al que ya
      está conectado. La versión, la suite y la caducidad del certificado salen en estado().

Pendiente:
  - src/proto (DL): sustituir codificar/Lector de este fichero por la librería común.
"""

import collections
import itertools
import json
import logging
import os
import socket
import struct
import sys
import threading
import time
from datetime import datetime, timezone

log = logging.getLogger("server")


def modulo_tls():
    """src/pki/tls_comun.py (tarea 1.2). Solo se importa con TLS activado."""
    ruta = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pki")
    if ruta not in sys.path:
        sys.path.insert(0, ruta)
    import tls_comun
    return tls_comun

TAM_BUFFER = 4096
MAX_EVENTOS = 200

# Clase de PIECE_RESULT que el servidor convierte en ORDER.body.routine (docs/secuencia-pieza.md)
RUTINAS = ("GOOD", "BAD", "ROTATE")

# ---------------------------------------------------------------------- mensajes
# Formato de docs/contratos.md, apartado 2. Provisional hasta src/proto; misma
# implementación que src/gw_robot/mensajes.py, copiada aquí porque este fichero
# también se arranca suelto (python src/server/conductos.py en el #18).

CABECERA = struct.Struct(">I")


class MensajeInvalido(Exception):
    """Longitud excesiva o payload que no es un objeto JSON: se cierra la conexión."""


def marca_tiempo():
    ahora = datetime.now(timezone.utc)
    return ahora.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (ahora.microsecond // 1000)


def codificar(msg):
    payload = json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return CABECERA.pack(len(payload)) + payload


class Lector:
    """Acumula bytes y devuelve los mensajes completos (pueden llegar partidos o juntos)."""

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
                break
            payload, self._buf = self._buf[CABECERA.size:fin], self._buf[fin:]
            try:
                msg = json.loads(payload.decode("utf-8"))
            except ValueError as e:
                raise MensajeInvalido("payload no es JSON: %s" % e)
            if not isinstance(msg, dict) or "type" not in msg:
                raise MensajeInvalido("mensaje sin campo 'type'")
            mensajes.append(msg)
        return mensajes


class Enlace:
    """Estado de un conducto: quién está conectado y cuándo habló por última vez."""

    def __init__(self, nombre):
        self.nombre = nombre
        self.conectado = False
        self.peer = None
        self.ultimo_rx = None
        self.bytes_rx = 0
        self.nodo = None          # body de su HELLO (role, node)
        self.ultimo_estado = None  # body del último ROBOT_STATUS (solo robot)
        self.tls = None           # versión, suite, certificado del otro extremo y su caducidad (None en claro)
        self._sock = None
        self._lock = threading.Lock()

    def conectar(self, sock, peer, tls=None):
        """Asocia una conexión nueva. Devuelve la anterior (si había) para cerrarla."""
        with self._lock:
            anterior = self._sock
            self._sock = sock
            self.peer = peer
            self.conectado = True
            self.ultimo_rx = time.time()
            self.nodo = None
            self.tls = tls
            return anterior

    def desconectar(self, sock):
        """Marca el enlace como caído, solo si `sock` sigue siendo la conexión actual."""
        with self._lock:
            if self._sock is not sock:
                return False
            self._sock = None
            self.conectado = False
            return True

    def cortar(self):
        """Cierra la conexión actual desde fuera (latidos perdidos); el hilo que la atiende termina solo."""
        with self._lock:
            sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()

    def anotar_rx(self, n):
        with self._lock:
            self.ultimo_rx = time.time()
            self.bytes_rx += n

    def enviar(self, datos):
        with self._lock:
            if self._sock is None:
                raise ConnectionError("enlace %s sin conexión" % self.nombre)
            self._sock.sendall(datos)

    def estado(self):
        with self._lock:
            return {
                "nombre": self.nombre,
                "conectado": self.conectado,
                "peer": "%s:%d" % self.peer if self.peer else None,
                "ultimo_rx": self.ultimo_rx,
                "bytes_rx": self.bytes_rx,
                "nodo": self.nodo,
                "ultimo_estado": self.ultimo_estado,
                "tls": self.tls,
            }


class ServidorIntermedio:
    """Servidor con dos conductos: visión (1) y robot (2)."""

    def __init__(self, cfg):
        """`cfg` es un ConfigParser con config/ejemplo.ini: secciones [server], [protocol] y [tls]."""
        s = cfg["server"]
        self.host = s.get("host", "0.0.0.0")
        self.puertos = {
            "vision": s.getint("port_vision"),
            "robot": s.getint("port_robot"),
        }
        # Latido cada heartbeat_s; un extremo se da por caído tras missed_beats latidos sin recibir nada (P5)
        self.periodo_latido = cfg.getfloat("protocol", "heartbeat_s", fallback=1.0)
        self.timeout_latido = self.periodo_latido * cfg.getint("protocol", "missed_beats", fallback=3)
        self.timeout_ack = cfg.getfloat("protocol", "ack_timeout_s", fallback=2.0)
        self.timeout_orden = cfg.getfloat("protocol", "order_timeout_s", fallback=60.0)
        self.version = cfg.getint("protocol", "version", fallback=1)
        self.max_bytes = cfg.getint("protocol", "max_message_bytes", fallback=1048576)
        self.tls = cfg.getboolean("tls", "enabled", fallback=False)
        self.cfg = cfg
        self._tls = None
        if self.tls:
            self._tls = modulo_tls()
            self._tls.comprobar_config(cfg, "servidor")   # certificados mal puestos: falla al arrancar

        self.enlaces = {nombre: Enlace(nombre) for nombre in self.puertos}
        self.eventos = collections.deque(maxlen=MAX_EVENTOS)
        self.al_evento_vision = None  # función que recibe el body de cada VISION_EVENT (la pone __main__.py)
        self.al_telemetria = None     # ídem con cada ROBOT_TELEMETRY
        self._ids = itertools.count(1)
        self._orden = None            # ORDER en curso: {"id", "piece", "routine", "t", "ack"}
        self._lock_orden = threading.Lock()
        self._escucha = {}
        self._parar = threading.Event()

    # ------------------------------------------------------------------ ciclo de vida

    def iniciar(self):
        """Abre los sockets de escucha y lanza un hilo de aceptación por conducto y el de latidos."""
        for nombre, puerto in self.puertos.items():
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if os.name != "nt":  # en Windows esta opción dejaría abrir un puerto que ya usa otro programa
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.host, puerto))
            sock.listen(1)
            sock.settimeout(0.5)  # para poder comprobar _parar
            # Con puerto 0 el sistema asigna uno libre (útil en los tests)
            self.puertos[nombre] = sock.getsockname()[1]
            self._escucha[nombre] = sock
            threading.Thread(
                target=self._aceptar, args=(nombre, sock), name="aceptar-" + nombre, daemon=True
            ).start()
            log.info("Conducto %s escuchando en %s:%d", nombre, self.host, self.puertos[nombre])
        threading.Thread(target=self._vigilar, name="latidos", daemon=True).start()
        self.registrar_evento("arranque", "servidor iniciado (TLS %s)" % ("sí" if self.tls else "no"))

    def detener(self):
        self._parar.set()
        for sock in self._escucha.values():
            sock.close()
        for enlace in self.enlaces.values():
            with enlace._lock:
                if enlace._sock is not None:
                    enlace._sock.close()
        self.registrar_evento("parada", "servidor detenido")

    # ------------------------------------------------------------------ conexiones

    def _envolver(self, sock, nombre):
        """TLS mutuo con src/pki si [tls] enabled = yes; en claro si no.

        Con TLS devuelve (CanalSeguro, info). Lanza ssl.SSLError (un OSError) si el cliente no
        presenta un certificado válido de nuestra CA o no es la pasarela de este conducto.
        """
        if not self.tls:
            return sock, None
        tls = self._tls.envolver_servidor(self.cfg, sock, nombre)
        return self._tls.CanalSeguro(tls), self._tls.info(tls)

    def _aceptar(self, nombre, sock_escucha):
        """Solo acepta y pasa cada conexión a su hilo: el handshake no se hace aquí."""
        while not self._parar.is_set():
            try:
                conn, peer = sock_escucha.accept()
            except socket.timeout:
                continue
            except OSError:
                break  # socket de escucha cerrado
            threading.Thread(
                target=self._conexion, args=(nombre, conn, peer), name="atender-" + nombre, daemon=True
            ).start()

    def _conexion(self, nombre, conn, peer):
        """Handshake (si hay TLS) y, si el cliente es válido, lo pone como conexión del conducto.

        Un cliente rechazado se registra y se cierra sin tocar la conexión que ya hubiera.
        """
        enlace = self.enlaces[nombre]
        try:
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # sin él, un mensaje tras otro puede esperar 40 ms
            conn, info = self._envolver(conn, nombre)
        except OSError as e:          # ssl.SSLError, IdentidadIncorrecta y tiempo agotado son OSError
            conn.close()
            self.registrar_evento("tls_rechazado", "%s: %s:%d rechazado (%s)" % (nombre, peer[0], peer[1], e))
            return
        anterior = enlace.conectar(conn, peer, info)
        cifrado = " por %s %s" % (info["version"], info["suite"]) if info else " en claro"
        if anterior is not None:
            anterior.close()
            self.registrar_evento("reconexion", "%s: nueva conexión desde %s:%d%s" % ((nombre,) + peer + (cifrado,)))
        else:
            self.registrar_evento("enlace_arriba", "%s conectado desde %s:%d%s" % ((nombre,) + peer + (cifrado,)))
        self._atender(enlace, conn)

    def _atender(self, enlace, conn):
        lector = Lector(self.max_bytes)
        try:
            while not self._parar.is_set():
                datos = conn.recv(TAM_BUFFER)
                if not datos:
                    break
                enlace.anotar_rx(len(datos))  # cualquier dato cuenta como señal de vida
                for msg in lector.alimentar(datos):
                    self._al_recibir(enlace.nombre, msg)
        except MensajeInvalido as e:
            self.registrar_evento("mensaje_invalido", "%s: %s; se cierra la conexión" % (enlace.nombre, e))
        except OSError as e:
            log.debug("Error en %s: %s", enlace.nombre, e)
        finally:
            if enlace.desconectar(conn):
                self.registrar_evento("enlace_abajo", "%s desconectado" % enlace.nombre)
                if enlace.nombre == "robot":
                    enlace.ultimo_estado = None  # sin pasarela del robot no se sabe cómo está
                    if self.enlaces["vision"].conectado:
                        self._error("vision", "ROBOT_LINK_DOWN", "pasarela del robot desconectada")
                else:
                    self._para_la_web(self.al_evento_vision, {"body": {"halcon": {"t": "enlace", "conectado": False}}})
            conn.close()

    # ------------------------------------------------------------------ mensajes

    def nuevo(self, tipo, body=None, piece=None, ref=None):
        """Mensaje con el sobre común (docs/contratos.md, apartado 3)."""
        msg = {"v": self.version, "type": tipo, "id": next(self._ids)}
        if ref is not None:
            msg["ref"] = ref
        if piece is not None:
            msg["piece"] = piece
        msg["ts"] = marca_tiempo()
        msg["body"] = body if body is not None else {}
        return msg

    def enviar(self, destino, msg):
        """Envía un mensaje por un conducto. Devuelve False si no se pudo."""
        try:
            self.enlaces[destino].enviar(codificar(msg))
            return True
        except (ConnectionError, OSError) as e:
            self.registrar_evento("envio_fallido", "%s a %s: %s" % (msg["type"], destino, e), msg.get("piece"))
            return False

    def _error(self, destino, codigo, texto, piece=None, ref=None):
        self.enviar(destino, self.nuevo("ERROR", {"code": codigo, "msg": texto}, piece=piece, ref=ref))

    def _al_recibir(self, origen, msg):
        """Procesa un mensaje completo recibido por un conducto (docs/contratos.md, apartados 4 y 5)."""
        tipo = msg.get("type")
        if tipo == "HEARTBEAT":
            return  # basta con haber recibido algo (anotar_rx)
        if tipo == "HELLO":
            return self._hello(origen, msg)
        if origen == "vision":
            if tipo == "PIECE_RESULT":
                return self._resultado_pieza(msg)
            if tipo == "VISION_EVENT":
                return self._para_la_web(self.al_evento_vision, msg)
        else:
            if tipo == "ORDER_ACK":
                return self._orden_confirmada(msg)
            if tipo == "ROBOT_STATUS":
                return self._estado_robot(msg)
            if tipo == "ROBOT_TELEMETRY":
                return self._para_la_web(self.al_telemetria, msg)
            if tipo == "ORDER_DONE":
                return self._orden_terminada(msg)
            if tipo == "ERROR":
                return self._error_robot(msg)
        if tipo not in ("ACK", "ERROR"):
            log.warning("%s: tipo de mensaje no esperado %r", origen, tipo)

    def _hello(self, origen, msg):
        body = msg.get("body") or {}
        if msg.get("v") != self.version:
            self.registrar_evento("version_incompatible", "%s con versión %r" % (origen, msg.get("v")))
            self._error(origen, "VERSION", "versión %r no compatible (servidor: %d)" % (msg.get("v"), self.version),
                        ref=msg.get("id"))
            self.enlaces[origen].cortar()
            return
        self.enlaces[origen].nodo = body
        self.enviar(origen, self.nuevo("HELLO_ACK", {"heartbeat_s": self.periodo_latido}, ref=msg.get("id")))
        self.registrar_evento("hello", "%s se presenta como %s" % (origen, body.get("node", "?")))
        estado = self.enlaces["robot"].ultimo_estado
        if origen == "vision" and estado is not None:
            self.enviar("vision", self.nuevo("ROBOT_STATUS", estado))  # recién conectada, no lo sabe

    def _resultado_pieza(self, msg):
        """Visión manda el resultado del OCR: ACK a visión y, si se puede, ORDER al robot."""
        pieza, body = msg.get("piece"), msg.get("body") or {}
        clase = body.get("class")
        self.enviar("vision", self.nuevo("ACK", piece=pieza, ref=msg.get("id")))
        self.registrar_evento("resultado", "clase %s, texto %r, confianza %s" % (clase, body.get("text"), body.get("confidence")), pieza)
        if clase not in RUTINAS:
            self.registrar_evento("clase_desconocida", "clase %r (válidas: %s)" % (clase, ", ".join(RUTINAS)), pieza)
            return self._error("vision", "BAD_CLASS", "clase %r desconocida" % clase, pieza, msg.get("id"))
        orden = None
        with self._lock_orden:
            ocupado = self._orden
            if ocupado is None and self.enlaces["robot"].conectado:
                orden = self.nuevo("ORDER", {"routine": clase}, piece=pieza)
                self._orden = {"id": orden["id"], "piece": pieza, "routine": clase, "t": time.monotonic(), "ack": False}
        if ocupado is not None:
            self.registrar_evento("robot_ocupado", "llega pieza nueva con la orden de %s en curso" % ocupado["piece"], pieza)
            return self._error("vision", "ROBOT_BUSY", "orden en curso para %s" % ocupado["piece"], pieza, msg.get("id"))
        if orden is None:
            self.registrar_evento("robot_sin_enlace", "no hay pasarela del robot conectada", pieza)
            return self._error("vision", "ROBOT_LINK_DOWN", "pasarela del robot desconectada", pieza, msg.get("id"))
        if self.enviar("robot", orden):
            self.registrar_evento("orden", "ORDER %s al robot" % clase, pieza)
        else:
            self._terminar_orden(orden["id"])
            self._error("vision", "ROBOT_LINK_DOWN", "no se pudo enviar la orden", pieza, msg.get("id"))

    def _para_la_web(self, destino, msg):
        """VISION_EVENT y ROBOT_TELEMETRY. Son informativos: un fallo aquí no puede tocar el conducto."""
        if destino is None:
            return
        try:
            destino(msg.get("body"))
        except Exception as e:
            log.warning("%s no mostrado en la web: %r", msg.get("type"), e)

    def _orden_en_curso(self, ref):
        with self._lock_orden:
            return self._orden if self._orden is not None and self._orden["id"] == ref else None

    def _terminar_orden(self, ref):
        with self._lock_orden:
            if self._orden is not None and self._orden["id"] == ref:
                self._orden = None

    def _orden_confirmada(self, msg):
        orden = self._orden_en_curso(msg.get("ref"))
        if orden is None:
            return log.warning("ORDER_ACK de una orden que no está en curso: ref=%r", msg.get("ref"))
        if (msg.get("body") or {}).get("accepted"):
            orden["ack"] = True
            self.registrar_evento("orden_aceptada", "el robot acepta %s" % orden["routine"], orden["piece"])
        else:
            self._terminar_orden(orden["id"])  # el motivo llega en el ERROR que sigue
            self.registrar_evento("orden_rechazada", "el robot rechaza %s" % orden["routine"], orden["piece"])

    def _estado_robot(self, msg):
        """Se guarda para la web y se reenvía a visión: la cámara captura cuando el robot espera."""
        body = msg.get("body") or {}
        self.enlaces["robot"].ultimo_estado = body
        self.enviar("vision", self.nuevo("ROBOT_STATUS", body, piece=msg.get("piece")))

    def _orden_terminada(self, msg):
        pieza, body = msg.get("piece"), msg.get("body") or {}
        self.enviar("robot", self.nuevo("ACK", piece=pieza, ref=msg.get("id")))
        self._terminar_orden(msg.get("ref"))
        self.registrar_evento("pieza_terminada", "resultado %s en %s ms" % (body.get("result"), body.get("elapsed_ms")), pieza)

    def _error_robot(self, msg):
        pieza, body = msg.get("piece"), msg.get("body") or {}
        if body.get("code") == "KVP_DOWN":
            self.enlaces["robot"].ultimo_estado = None
        self._terminar_orden(msg.get("ref"))
        self.registrar_evento("error_robot", "%s: %s" % (body.get("code"), body.get("msg")), pieza)
        self.enviar("vision", self.nuevo("ERROR", body, piece=pieza))

    # ------------------------------------------------------------------ latidos y tiempos

    def _vigilar(self):
        """Cada heartbeat_s: latido a cada enlace, enlaces mudos fuera y tiempos de la orden en curso."""
        while not self._parar.wait(self.periodo_latido):
            ahora = time.time()
            for nombre, enlace in self.enlaces.items():
                if not enlace.conectado:
                    continue
                if enlace.ultimo_rx is not None and ahora - enlace.ultimo_rx > self.timeout_latido:
                    self.registrar_evento("latidos_perdidos", "%s sin señal durante %.1f s; se corta la conexión"
                                          % (nombre, ahora - enlace.ultimo_rx))
                    enlace.cortar()
                    continue
                self.enviar(nombre, self.nuevo("HEARTBEAT"))
            self._comprobar_orden()

    def _comprobar_orden(self):
        """Sin ORDER_ACK en ack_timeout_s o sin ORDER_DONE en order_timeout_s: error y aviso a visión (P4)."""
        with self._lock_orden:
            orden = self._orden
            if orden is None:
                return
            transcurrido = time.monotonic() - orden["t"]
            if not orden["ack"] and transcurrido > self.timeout_ack:
                motivo = "el robot no confirmó la orden en %g s" % self.timeout_ack
            elif orden["ack"] and transcurrido > self.timeout_orden:
                motivo = "la rutina no terminó en %g s" % self.timeout_orden
            else:
                return
            self._orden = None
        self.registrar_evento("timeout", motivo, orden["piece"])
        self._error("vision", "TIMEOUT", motivo, orden["piece"])

    # ------------------------------------------------------------------ estado y eventos

    def registrar_evento(self, tipo, detalle, pieza=None):
        self.eventos.append({"t": time.time(), "tipo": tipo, "detalle": detalle, "pieza": pieza})
        if pieza:
            log.info("[%s] [%s] %s", pieza, tipo, detalle)
        else:
            log.info("[%s] %s", tipo, detalle)

    def estado(self):
        """Resumen para la interfaz web (formato pendiente de acordar con Se)."""
        return {
            "enlaces": {n: e.estado() for n, e in self.enlaces.items()},
            "eventos": list(self.eventos),
        }


def main():
    import argparse
    import configparser

    parser = argparse.ArgumentParser(description="Conductos del servidor intermedio de PBL 1")
    parser.add_argument("--config", default="config/ejemplo.ini", help="fichero de configuración")
    args = parser.parse_args()
    cfg = configparser.ConfigParser()
    if not cfg.read(args.config, encoding="utf-8"):
        parser.error("no se pudo leer %s" % args.config)
    logging.basicConfig(level=cfg.get("node", "log_level", fallback="INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    servidor = ServidorIntermedio(cfg)
    servidor.iniciar()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        servidor.detener()


if __name__ == "__main__":
    main()
