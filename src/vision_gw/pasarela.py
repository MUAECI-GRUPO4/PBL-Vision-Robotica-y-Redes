"""Pasarela de visión.

Une HALCON con el conducto 1 del servidor intermedio. Es la pareja de
src/gw_robot y sigue su misma estructura:

  HALCON ──cmd ROTAR / APILAR (VCP/1)──► pasarela-V ══PIECE_RESULT══► servidor
  HALCON ◄──estado, ack / nak────────── pasarela-V ◄══ROBOT_STATUS / ERROR══ servidor
  HALCON ──imagen, pieza_fin...───────► pasarela-V ══VISION_EVENT + JPEG═══► servidor (web)

HALCON no cambia: habla VCP/1 igual que con el puente de src/server/vcp.py.
Cada orden suya es un resultado de pieza (docs/secuencia-pieza.md):

  ROTAR -> class ROTATE    APILAR clase 0 -> GOOD    APILAR otra clase -> BAD

Tres hilos:
  - hilo de red (ejecutar): conecta con el servidor, reintenta si se cae, lee
    los mensajes y lleva los latidos (P5), igual que en la pasarela del robot.
  - hilo de HALCON (EntradaHalcon): responde a cada petición. Un cmd espera
    hasta ack_timeout_s a que el robot empiece la rutina.
  - hilo de la web (_enviar_web): manda los VISION_EVENT. Una foto sale cuando el robot ya ha
    aceptado la orden que la sigue: viaja mientras la pieza gira y no retrasa la orden.

Una orden nunca se guarda para más tarde ni se reenvía: sin servidor o sin robot
se contesta nak a HALCON (P4). Los VISION_EVENT sí se guardan: son informativos.

Con [tls] enabled = yes el conducto 1 va por TLS mutuo (src/pki/tls_comun.py), igual
que en la pasarela del robot: comprueba que el servidor es [tls] server_name y presenta
el certificado de pasarela-v.

Pendiente:
  - src/proto (DL): sustituir gw_robot/mensajes.py por la librería común.
"""

import base64
import collections
import itertools
import logging
import os
import re
import socket
import threading
import time
from datetime import datetime

from ..gw_robot.mensajes import Emisor, Lector, MensajeInvalido, codificar
from .entrada import EntradaHalcon

log = logging.getLogger("vision_gw")

TAM_BUFFER = 4096
TRAMO_ENVIO = 16384       # el tiempo límite del socket se aplica a cada tramo, no a la foto entera

# Mensajes de HALCON que se reenvían a la web, y campo con la ruta de su JPEG
PARA_LA_WEB = ("pieza_ini", "imagen", "pieza_fin", "evento", "cmd")
CAMPO_JPEG = {"imagen": "fichero", "pieza_fin": "disco"}
MAX_PENDIENTES = 500      # unas 10 piezas sin servidor; después se pierde lo más antiguo
ESPERA_ORDEN_S = 1.0      # una foto sin orden detrás sale pasado este tiempo

# Valor de ESTADO_G4 con el que el robot ejecuta cada clase (docs/variables-krl.md)
RUTINAS = {"ROTATE": 2, "GOOD": 3, "BAD": 4}

# ESTADO_G4 -> fase que entiende HALCON
FASES = {0: "LIBRE", 1: "EN_POSICION", 2: "MOVIENDO", 3: "APILANDO", 4: "APILANDO"}
ESPERANDO = 1

# Clases de HALCON: 0 correcta, 1 a 4 defectos, 9 indeterminada
CLASES = (0, 1, 2, 3, 4, 9)

# ERROR.body.code -> motivo del nak. Cualquier otro código es "enlace_robot"
MOTIVOS = {"ROBOT_BUSY": "no_listo", "BAD_CLASS": "parametro", "BAD_ORDER": "parametro"}

# Con estos errores deja de saberse en qué estado está el robot
SIN_ROBOT = ("KVP_DOWN", "ROBOT_LINK_DOWN")


class PasarelaVision:
    def __init__(self, cfg):
        """`cfg` es un ConfigParser con config/ejemplo.ini: secciones [node], [server], [vision], [protocol] y [tls]."""
        v = cfg["vision"]
        # El conducto 1 es el puerto de visión del servidor intermedio
        self.servidor = (v.get("server_host", "127.0.0.1"), cfg.getint("server", "port_vision"))
        self.reintento_s = v.getfloat("reconnect_s", 2.0)
        self.grados_giro = v.getfloat("rotate_deg", 15.0)
        self.tls = cfg.getboolean("tls", "enabled", fallback=False)
        self.cfg = cfg
        self._tls = None
        self.info_tls = None          # versión, suite y certificado del servidor de la conexión actual
        if self.tls:
            from ..pki import tls_comun  # solo se importa con TLS activado
            self._tls = tls_comun
            self._tls.comprobar_config(cfg, "cliente")  # certificados mal puestos: falla al arrancar
        self.carpeta_imagenes = v.get("images_dir", "")
        self.nombre_nodo = cfg.get("node", "name", fallback="pasarela_v")

        self.max_bytes = cfg.getint("protocol", "max_message_bytes", fallback=1048576)
        self.periodo_latido = cfg.getfloat("protocol", "heartbeat_s", fallback=1.0)
        self.timeout_latido = self.periodo_latido * cfg.getint("protocol", "missed_beats", fallback=3)
        self.timeout_ack = cfg.getfloat("protocol", "ack_timeout_s", fallback=2.0)

        self.entrada = EntradaHalcon(v.get("local_host", "127.0.0.1"), v.getint("local_port", 5600),
                                     self.responder, self._halcon_conectado)
        self.emisor = Emisor()
        self._sock = None
        self._ultimo_tx = 0.0
        self._lock_envio = threading.Lock()
        self._saludado = False        # HELLO enviado en la conexión actual
        self._hilo_halcon = None
        self._parar = threading.Event()

        # Lo que sigue lo comparten los dos hilos, siempre con _cambio cogido
        self._cambio = threading.Condition()
        self._estado = None           # ESTADO_G4 actual; None si no se sabe (nunca un dato viejo)
        self._previo = None           # último ESTADO_G4 conocido, aunque el enlace se haya caído
        self._ciclo = 0               # piezas presentadas por el robot
        self._angulo = 0.0            # giro acumulado de la pieza
        self._esperando = None        # orden enviada, a la espera de que el robot la empiece
        self._en_curso = None         # orden que el robot está ejecutando: (cmd, seq de HALCON)
        self._seq_hecho = 0           # seq de HALCON de la última orden terminada

        # Cola de la web, siempre con _hay_web cogido
        self._hay_web = threading.Condition()
        self._web = collections.deque(maxlen=MAX_PENDIENTES)
        self._web_desde = 0.0         # no se manda nada a la web antes de este instante
        self._halcon = False

        # Solo del hilo de HALCON
        self._ultima_fase = None
        self._seq = itertools.count(1)
        self._sesion = None
        self._ultimo_cmd = None       # (seq, respuesta) del último cmd, por si HALCON lo retransmite
        self._lectura = {}            # mejor lectura del OCR de la pieza actual

    # ------------------------------------------------------------------ conexión al servidor

    def conectar_servidor(self):
        """Intenta conectar hasta conseguirlo (o hasta que se pida parar)."""
        while not self._parar.is_set():
            try:
                sock = socket.create_connection(self.servidor, timeout=5)
                sock.settimeout(None)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # sin él, un mensaje tras otro puede esperar 40 ms
                self._sock = self._envolver(sock)
                log.info("Conectado al servidor %s:%d", *self.servidor)
                return True
            except OSError as e:
                log.warning("Sin conexión con %s:%d (%s); reintento en %.1f s",
                            self.servidor[0], self.servidor[1], e, self.reintento_s)
                self._parar.wait(self.reintento_s)
        return False

    def _envolver(self, sock):
        """TLS mutuo con el servidor si [tls] enabled = yes. Lanza ssl.SSLError (un OSError) si falla."""
        if not self.tls:
            return sock
        try:
            tls = self._tls.envolver_cliente(self.cfg, sock)
        except OSError:
            sock.close()
            raise
        self.info_tls = self._tls.info(tls)
        return self._tls.CanalSeguro(tls)

    def ejecutar(self):
        """Bucle principal: arranca el hilo de HALCON, conecta, lee mensajes y reconecta si se cae."""
        if self._hilo_halcon is None:
            self.entrada.abrir()
            self._hilo_halcon = threading.Thread(target=self.entrada.atender, args=(self._parar,),
                                                 name="halcon", daemon=True)
            self._hilo_halcon.start()
            threading.Thread(target=self._enviar_web, name="web", daemon=True).start()
        while self.conectar_servidor():
            lector = Lector(self.max_bytes)
            self._enviar(self.emisor.nuevo("HELLO", {"role": "vision", "node": self.nombre_nodo}))
            self._saludado = True
            self._enviar_enlace_halcon()
            # recv con tiempo límite para poder mandar latidos aunque el servidor calle
            self._sock.settimeout(min(self.periodo_latido / 2, 0.5))
            ultimo_rx = time.monotonic()
            try:
                while not self._parar.is_set():
                    try:
                        datos = self._sock.recv(TAM_BUFFER)
                    except socket.timeout:
                        datos = None
                    ahora = time.monotonic()
                    if datos == b"":
                        break  # el servidor cerró la conexión
                    if datos:
                        ultimo_rx = ahora  # cualquier dato cuenta como señal de vida
                        for msg in lector.alimentar(datos):
                            self.procesar_mensaje(msg)
                    if ahora - ultimo_rx > self.timeout_latido:
                        log.warning("El servidor no da señales desde hace %.1f s; se reconecta", ahora - ultimo_rx)
                        break
                    if ahora - self._ultimo_tx >= self.periodo_latido:
                        self._enviar(self.emisor.nuevo("HEARTBEAT"))
            except MensajeInvalido as e:
                log.error("Mensaje inválido del servidor, se cierra la conexión: %s", e)
            except OSError as e:
                if not self._parar.is_set():
                    log.warning("Conexión con el servidor perdida: %s", e)
            finally:
                self._saludado = False
                with self._lock_envio:
                    sock, self._sock = self._sock, None
                if sock is not None:
                    sock.close()
                with self._cambio:
                    self._estado = None
                    self._rechazar_espera("enlace_robot")
            if not self._parar.is_set():
                log.info("Servidor desconectado; reintentando")

    def detener(self):
        """Para los dos hilos. El puerto de HALCON lo cierra su propio hilo al salir."""
        self._parar.set()
        with self._lock_envio:
            if self._sock is not None:
                self._sock.close()

    def _enviar(self, msg):
        """Envía un mensaje al servidor. Devuelve False si no se pudo."""
        with self._lock_envio:
            if self._sock is None or self._parar.is_set():
                log.debug("Sin servidor: no se envía %s", msg["type"])
                return False
            try:
                datos = memoryview(codificar(msg))
                for i in range(0, len(datos), TRAMO_ENVIO):
                    self._sock.sendall(datos[i:i + TRAMO_ENVIO])
                self._ultimo_tx = time.monotonic()
                return True
            except OSError as e:
                log.warning("No se pudo enviar %s: %s", msg["type"], e)
                # El mensaje puede haber salido a medias: la conexión ya no vale, el hilo de red reconecta
                try:
                    self._sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return False

    # ------------------------------------------------------------------ mensajes para la web

    def _halcon_conectado(self, conectado):
        self._halcon = conectado
        if self._saludado:  # si no, va detrás del próximo HELLO
            self._enviar_enlace_halcon()

    def _enviar_enlace_halcon(self):
        self._enviar(self.emisor.nuevo("VISION_EVENT", {"halcon": {"t": "enlace", "conectado": self._halcon}}))

    def _para_la_web(self, msg, resp):
        """Deja en la cola un mensaje de HALCON y su respuesta."""
        tipo = msg["t"]
        if tipo == "get_estado":  # HALCON sondea sin parar: solo interesan los cambios
            fase = tuple(resp.get(k) for k in ("fase", "ciclo", "angulo"))
            if fase == self._ultima_fase:
                return
            self._ultima_fase = fase
        elif tipo not in PARA_LA_WEB:
            return
        with self._hay_web:
            self._web.append((msg, resp))
            if tipo == "imagen":
                self._web_desde = time.monotonic() + ESPERA_ORDEN_S
            elif tipo == "cmd":
                self._web_desde = 0.0
            self._hay_web.notify()

    def _enviar_web(self):
        """Hilo de la web: vacía la cola en orden, sin estorbar a las órdenes."""
        while not self._parar.is_set():
            with self._hay_web:
                espera = self._web_desde - time.monotonic()
                if not self._web or not self._saludado or espera > 0:
                    self._hay_web.wait(min(espera, 0.2) if espera > 0 else 0.2)
                    continue
                msg, resp = self._web.popleft()
            body = {"halcon": msg, "respuesta": resp}
            jpeg = self._leer_jpeg(msg)
            if jpeg:
                body["jpeg"] = base64.b64encode(jpeg).decode("ascii")
            pieza = "P%s" % msg["pieza"] if msg.get("pieza") else None
            if not self._enviar(self.emisor.nuevo("VISION_EVENT", body, piece=pieza)):
                with self._hay_web:
                    if len(self._web) < MAX_PENDIENTES:
                        self._web.appendleft((msg, resp))  # se repite al reconectar
                self._parar.wait(0.2)

    def _leer_jpeg(self, msg):
        """Bytes del JPEG que anuncia el mensaje, o None. HALCON lo escribe antes de avisar."""
        ruta = msg.get(CAMPO_JPEG.get(msg["t"]))
        if not self.carpeta_imagenes or not isinstance(ruta, str) or not ruta:
            return None
        # Del mensaje solo se usa el nombre: nunca se lee fuera de images_dir
        ruta = os.path.join(self.carpeta_imagenes, re.split(r"[\\/]", ruta)[-1])
        try:
            with open(ruta, "rb") as f:
                jpeg = f.read(self.max_bytes)
        except (OSError, ValueError) as e:
            log.warning("Foto no enviada: %s", e)
            return None
        if not jpeg.startswith(b"\xff\xd8") or len(jpeg) * 4 // 3 + 16384 > self.max_bytes:
            log.warning("Foto no enviada: %s no es un JPEG o no cabe en max_message_bytes", ruta)
            return None
        return jpeg

    # ------------------------------------------------------------------ mensajes del servidor

    def procesar_mensaje(self, msg):
        tipo = msg.get("type")
        if tipo == "ROBOT_STATUS":
            self._estado_robot(msg)
        elif tipo == "ERROR":
            self._error(msg)
        elif tipo in ("HELLO_ACK", "ACK", "HEARTBEAT"):
            log.debug("%s recibido", tipo)
        else:
            log.warning("Tipo de mensaje no esperado: %s", tipo)

    def _estado_robot(self, msg):
        """Sigue el ciclo del robot: pieza nueva, orden empezada y orden terminada."""
        estado = (msg.get("body") or {}).get("estado_g4")
        with self._cambio:
            self._estado = estado
            if estado not in FASES:
                return
            espera = self._esperando
            if espera is not None and (msg.get("piece"), estado) == (espera["piece"], espera["valor"]):
                # El robot ha empezado la rutina: la orden está aceptada
                self._en_curso = (espera["cmd"], espera["seq"])
                self._esperando = None
                self._cambio.notify_all()
            if estado == ESPERANDO and self._previo not in (1, 2):  # 2 -> 1 es fin de giro, no pieza nueva
                self._ciclo += 1
                self._angulo = 0.0
            if self._en_curso is not None and estado in (0, 1):
                cmd, self._seq_hecho = self._en_curso
                if cmd == "ROTAR":
                    self._angulo += self.grados_giro
                self._en_curso = None
            self._previo = estado

    def _error(self, msg):
        codigo, pieza = (msg.get("body") or {}).get("code"), msg.get("piece")
        log.warning("[%s] ERROR del servidor: %s", pieza, msg.get("body"))
        with self._cambio:
            if codigo in SIN_ROBOT:
                self._estado = None
            if self._esperando is not None and pieza in (None, self._esperando["piece"]):
                self._rechazar_espera(MOTIVOS.get(codigo, "enlace_robot"))

    def _rechazar_espera(self, motivo):
        """Despierta al cmd que espera al robot, si lo hay. Con _cambio cogido."""
        if self._esperando is not None:
            self._esperando["motivo"] = motivo
            self._esperando = None
            self._cambio.notify_all()

    # ------------------------------------------------------------------ peticiones de HALCON (VCP/1)

    def responder(self, msg):
        """Una respuesta por petición. La llama el hilo de HALCON."""
        if msg["t"] == "cmd":
            with self._hay_web:
                self._web_desde = float("inf")  # la orden va primero; las fotos, cuando se conteste
        resp = self._responder(msg)
        self._para_la_web(msg, resp)
        return resp

    def _responder(self, msg):
        tipo = msg["t"]
        try:
            if tipo == "cmd":
                return self._cmd(msg)
            if tipo == "get_estado":
                return self._get_estado(msg)
            if tipo == "hello":
                return self._hello(msg)
            if tipo == "hb":
                return self._respuesta(msg, "hb_ok")
            if tipo == "imagen":
                self._anotar_lectura(msg)
            if tipo in ("pieza_ini", "imagen", "pieza_fin", "evento"):
                return self._respuesta(msg, "ack")  # informativos: no tocan al robot
        except (TypeError, ValueError) as e:
            log.warning("Campos no válidos en %s de HALCON: %s", tipo, e)
        return self._respuesta(msg, "nak", motivo="parametro")

    def _respuesta(self, msg, tipo, **campos):
        return {"t": tipo, "seq": next(self._seq), "re": msg.get("seq"),
                "ts": datetime.now().isoformat(timespec="milliseconds"), **campos}

    def _hello(self, msg):
        if msg.get("v") != 1:
            return self._respuesta(msg, "hello_ok", ok=False, v=1, motivo="version")
        if msg.get("sesion") != self._sesion:
            # HALCON ha arrancado de nuevo y su seq vuelve a empezar: los anteriores ya no valen
            self._sesion = msg.get("sesion")
            self._ultimo_cmd = None
            with self._cambio:
                self._seq_hecho = 0
                if self._en_curso is not None:
                    self._en_curso = (self._en_curso[0], 0)
        return self._respuesta(msg, "hello_ok", ok=True, v=1)

    def _get_estado(self, msg):
        with self._cambio:
            if self._estado not in FASES:
                return self._respuesta(msg, "estado", fase="DESCONOCIDO", ciclo=-1, seq_hecho=0,
                                       angulo=0.0, edad_ms=60000)
            # El servidor avisa de cada cambio y los latidos vigilan el enlace: el dato es actual
            return self._respuesta(msg, "estado", fase=FASES[self._estado], ciclo=self._ciclo,
                                   seq_hecho=self._seq_hecho, angulo=self._angulo, edad_ms=0)

    def _anotar_lectura(self, msg):
        """Guarda la mejor lectura del número de serie entre todas las vistas de la pieza."""
        pieza, calidad = msg.get("pieza"), (msg.get("coinc", 0), msg.get("conf", 0.0))
        if self._lectura.get("pieza") == pieza and calidad <= self._lectura["calidad"]:
            return
        f1, c1, f2, c2 = (msg.get(k, -1) for k in ("roi_r1", "roi_c1", "roi_r2", "roi_c2"))
        self._lectura = {"pieza": pieza, "calidad": calidad, "body": {
            "text": msg.get("serie", ""), "confidence": msg.get("conf", 0.0),
            "region": [c1, f1, c2 - c1, f2 - f1] if min(f1, c1, f2, c2) >= 0 else None}}

    def _clase(self, msg):
        """Clase de PIECE_RESULT para un cmd de HALCON; None si no es válido."""
        if msg.get("cmd") == "ROTAR":
            # El KRL gira siempre lo mismo: otros grados se rechazan, no se ignoran en silencio
            return "ROTATE" if abs(msg.get("grados", 0) - self.grados_giro) < 0.5 else None
        if msg.get("cmd") == "APILAR" and msg.get("clase") in CLASES:
            return "GOOD" if msg["clase"] == 0 else "BAD"
        return None

    def _cmd(self, msg):
        seq = msg.get("seq")
        if self._ultimo_cmd is not None and self._ultimo_cmd[0] == seq:
            log.info("cmd seq=%s repetido: misma respuesta, la orden no se repite", seq)
            return self._ultimo_cmd[1]
        motivo = self._ordenar(msg)
        if motivo is None:
            resp = self._respuesta(msg, "ack")
        else:
            log.warning("[%s] cmd %s rechazado: %s", msg.get("pieza"), msg.get("cmd"), motivo)
            resp = self._respuesta(msg, "nak", motivo=motivo)
        self._ultimo_cmd = (seq, resp)
        return resp

    def _ordenar(self, msg):
        """Manda el PIECE_RESULT y espera a que el robot empiece. Devuelve None o el motivo del nak."""
        clase = self._clase(msg)
        if clase is None or not msg.get("pieza"):
            return "parametro"
        # HALCON ya crea AAAAMMDD-HHMMSS-nnn; el identificador del protocolo es ese mismo con una P
        pieza = "P%s" % msg["pieza"]
        body = {"text": "", "confidence": 0.0, "region": None}
        if self._lectura.get("pieza") == msg["pieza"]:
            body.update(self._lectura["body"])
        body["class"] = clase
        with self._cambio:
            if self._estado not in FASES:
                return "enlace_robot"
            if self._en_curso is not None:
                return "ocupado"
            if self._estado != ESPERANDO:
                return "no_listo"
            espera = {"piece": pieza, "valor": RUTINAS[clase], "cmd": msg["cmd"], "seq": msg.get("seq"), "motivo": None}
            self._esperando = espera
            if not self._enviar(self.emisor.nuevo("PIECE_RESULT", body, piece=pieza)):
                self._esperando = None
                return "enlace_robot"
            log.info("[%s] PIECE_RESULT %s enviado", pieza, clase)
            if not self._cambio.wait_for(lambda: self._esperando is not espera, self.timeout_ack):
                self._esperando = None
                log.error("[%s] El robot no empieza %s en %g s", pieza, clase, self.timeout_ack)
                return "enlace_robot"
            return espera["motivo"]
