"""Pasarela del robot (tarea 1.4).

Une el conducto 2 del servidor intermedio con el robot KUKA a través de
KukaVarProxy, siguiendo docs/variables-krl.md y docs/secuencia-pieza.md:

  servidor ══ORDER══► pasarela-R ──ESTADO_G4──► KukaVarProxy ──► robot
  servidor ◄══ORDER_ACK / ROBOT_STATUS / ORDER_DONE / ERROR══ pasarela-R

ESTADO_G4: 0 reposo y 1 espera a la cámara (los escribe el robot); 2 girar,
3 pieza buena y 4 pieza mala (los escribe la pasarela, solo con ESTADO_G4 = 1).

Dos hilos:
  - hilo de red (ejecutar): conecta con el servidor, reintenta si se cae y
    lee los mensajes. Una ORDER solo se deja preparada; no habla con el robot.
    También lleva los latidos (P5): manda HEARTBEAT cada heartbeat_s y, si el
    servidor no dice nada en missed_beats latidos, lo da por caído y reconecta.
  - hilo del robot (_bucle_robot): el único que usa KukaVarProxy. Sondea
    ESTADO_G4 cada poll_ms, avisa de los cambios con ROBOT_STATUS y ejecuta
    las órdenes de una en una.

Con [tls] enabled = yes el conducto 2 va por TLS mutuo (src/pki/tls_comun.py): la pasarela
comprueba que el servidor es [tls] server_name y presenta su certificado de pasarela-r. Como el
hilo de red lee y el del robot escribe en la misma conexión, se usa CanalSeguro (un cerrojo).
Si el handshake falla se registra el motivo y se reintenta como cualquier otro fallo de conexión.

Telemetría: un tercer hilo lee los ejes, las velocidades y ESTADO_G4 para la web y los manda en
ROBOT_TELEMETRY. Solo lee, y con su propia conexión a KukaVarProxy: nunca hace esperar a una orden.
Así el servidor no habla con el robot y fuera de su zona no hay tráfico en claro (S5).

Pendiente:
  - src/proto (DL): sustituir mensajes.py por la librería común.
"""

import logging
import os
import socket
import sys
import threading
import time

from .kukavarproxy import ClienteKukaVarProxy, ErrorKVP
from .mensajes import Emisor, Lector, MensajeInvalido, codificar

log = logging.getLogger("gw_robot")

TAM_BUFFER = 4096

# Valor que se escribe en ESTADO_G4 para cada rutina de ORDER.body.routine
RUTINAS = {"ROTATE": 2, "GOOD": 3, "BAD": 4}

# Estado del robot que se comunica en ROBOT_STATUS.body.state
ESTADOS = {0: "IDLE", 1: "WAITING_CAMERA", 2: "RUNNING", 3: "RUNNING", 4: "RUNNING"}

# Solo se puede ordenar con el robot esperando a la cámara
ESPERANDO = 1

PERIODO_STATUS_S = 1.0

# Variables de sistema de ROBOT_TELEMETRY: en cada muestra, y una de cada cuatro (cambian poco)
VARS_EJES = ("$AXIS_ACT",)
VARS_VELOCIDAD = ("$VEL_ACT", "$OV_PRO")


def modulo_tls():
    """src/pki/tls_comun.py (tarea 1.2). Solo se importa con TLS activado."""
    ruta = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pki")
    if ruta not in sys.path:
        sys.path.insert(0, ruta)
    import tls_comun
    return tls_comun


class PasarelaRobot:
    def __init__(self, cfg):
        """`cfg` es un ConfigParser con config/ejemplo.ini: secciones [node], [server], [robot], [protocol] y [tls]."""
        r = cfg["robot"]
        # El conducto 2 es el puerto del robot del servidor intermedio
        self.servidor = (r.get("server_host", "127.0.0.1"), cfg.getint("server", "port_robot"))
        self.reintento_s = r.getfloat("reconnect_s", 2.0)
        self.tls = cfg.getboolean("tls", "enabled", fallback=False)
        self.cfg = cfg
        self._tls = None
        self.info_tls = None          # versión, suite y certificado del servidor de la conexión actual
        if self.tls:
            self._tls = modulo_tls()
            self._tls.comprobar_config(cfg, "cliente")    # certificados mal puestos: falla al arrancar
        self.nombre_nodo = cfg.get("node", "name", fallback="pasarela_r")

        self.kuka = ClienteKukaVarProxy(r.get("kvp_host"), r.getint("kvp_port", 7000),
                                        r.getfloat("kvp_timeout_s", 2.0))
        self.kuka_telemetria = ClienteKukaVarProxy(self.kuka.host, self.kuka.puerto, self.kuka.timeout)
        self.hz_telemetria = r.getfloat("telemetry_hz", 8.0)  # 0 = sin telemetría
        self.var_estado = r.get("var_state", "ESTADO_G4")
        self.periodo_sondeo = r.getint("poll_ms", 200) / 1000.0
        self.timeout_rutina = cfg.getfloat("protocol", "order_timeout_s", fallback=60.0)
        self.max_bytes = cfg.getint("protocol", "max_message_bytes", fallback=1048576)
        self.periodo_latido = cfg.getfloat("protocol", "heartbeat_s", fallback=1.0)
        self.timeout_latido = self.periodo_latido * cfg.getint("protocol", "missed_beats", fallback=3)

        self.emisor = Emisor()
        self._sock = None
        self._ultimo_tx = 0.0
        self._lock_envio = threading.Lock()
        self._saludado = False        # HELLO enviado en la conexión actual; con _lock_envio
        self._lock_orden = threading.Lock()
        self._orden = None            # ORDER aceptada, pendiente o en curso
        self._ultimo_estado = None    # último ESTADO_G4 comunicado
        self._kvp_caido = None        # último error mientras KukaVarProxy no responde
        self._hilo_robot = None
        self._parar = threading.Event()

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
        """Bucle principal: arranca el hilo del robot, conecta, lee mensajes y reconecta si se cae."""
        if self._hilo_robot is None:
            self._hilo_robot = threading.Thread(target=self._bucle_robot, name="robot", daemon=True)
            self._hilo_robot.start()
            if self.hz_telemetria > 0:
                threading.Thread(target=self._bucle_telemetria, name="telemetria", daemon=True).start()
        while self.conectar_servidor():
            lector = Lector(self.max_bytes)
            self._enviar(self.emisor.nuevo("HELLO", {"role": "robot", "node": self.nombre_nodo}))
            with self._lock_envio:  # desde aquí, una caída de KukaVarProxy la avisa el hilo del robot
                self._saludado, caido = True, self._kvp_caido
            if self._ultimo_estado is not None:
                self._enviar_estado(self._ultimo_estado)  # el servidor recién conectado no lo sabe
            elif caido is not None:
                self._enviar(self.emisor.nuevo("ERROR", {"code": "KVP_DOWN", "msg": caido}))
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
                with self._lock_envio:
                    sock, self._sock = self._sock, None
                    self._saludado = False
                if sock is not None:
                    sock.close()
            if not self._parar.is_set():
                log.info("Servidor desconectado; reintentando")

    def detener(self):
        """Para los dos hilos. La conexión con KukaVarProxy la cierra el hilo del robot al salir."""
        self._parar.set()
        with self._lock_envio:
            if self._sock is not None:
                self._sock.close()

    def _enviar(self, msg):
        """Envía un mensaje al servidor. Sin conexión, se descarta (el estado se reenvía al reconectar)."""
        with self._lock_envio:
            if self._sock is None or self._parar.is_set():
                log.debug("Sin servidor: no se envía %s", msg["type"])
                return
            try:
                self._sock.sendall(codificar(msg))
                self._ultimo_tx = time.monotonic()
            except OSError as e:
                log.warning("No se pudo enviar %s: %s", msg["type"], e)

    # ------------------------------------------------------------------ mensajes del servidor

    def procesar_mensaje(self, msg):
        tipo = msg.get("type")
        if tipo == "ORDER":
            self._recibir_orden(msg)
        elif tipo in ("HELLO_ACK", "ACK", "HEARTBEAT"):
            log.debug("%s recibido", tipo)
        elif tipo == "ERROR":
            log.warning("ERROR del servidor: %s", msg.get("body"))
        else:
            log.warning("Tipo de mensaje no esperado: %s", tipo)

    def _recibir_orden(self, msg):
        """Comprueba la orden y la deja para el hilo del robot. Nunca espera al robot."""
        pieza = msg.get("piece")
        rutina = (msg.get("body") or {}).get("routine")
        if rutina not in RUTINAS:
            log.warning("[%s] ORDER con rutina desconocida %r", pieza, rutina)
            self._rechazar(msg, "BAD_ORDER", "rutina desconocida: %r (válidas: %s)" % (rutina, ", ".join(RUTINAS)))
            return
        with self._lock_orden:
            if self._orden is not None:
                ocupada = self._orden.get("piece")
            else:
                ocupada = None
                self._orden = msg
        if ocupada is not None:
            log.warning("[%s] ORDER rechazada: el robot sigue con la pieza %s", pieza, ocupada)
            self._rechazar(msg, "ROBOT_BUSY", "orden en curso para la pieza %s" % ocupada)
        else:
            log.info("[%s] ORDER %s recibida", pieza, rutina)

    def _rechazar(self, orden, codigo, texto):
        """ORDER_ACK accepted=false seguido de ERROR con el motivo (docs/secuencia-pieza.md, E1)."""
        pieza, ref = orden.get("piece"), orden.get("id")
        self._enviar(self.emisor.nuevo("ORDER_ACK", {"accepted": False}, piece=pieza, ref=ref))
        self._enviar(self.emisor.nuevo("ERROR", {"code": codigo, "msg": texto}, piece=pieza, ref=ref))

    # ------------------------------------------------------------------ hilo del robot

    def _bucle_robot(self):
        try:
            self._sondear_robot()
        finally:
            self.kuka.cerrar()

    def _sondear_robot(self):
        while not self._parar.is_set():
            with self._lock_orden:
                orden = self._orden
            if orden is not None:
                try:
                    self.ejecutar_orden(orden)
                finally:
                    with self._lock_orden:
                        self._orden = None
                continue
            try:
                estado = self.leer_estado()
            except (ErrorKVP, ValueError) as e:
                self._avisar_kvp_caido(e)
                self._parar.wait(self.reintento_s)
                continue
            if estado != self._ultimo_estado:
                self._ultimo_estado = estado
                self._enviar_estado(estado)
            self._parar.wait(self.periodo_sondeo)

    def _bucle_telemetria(self):
        n = 0
        try:
            while not self._parar.wait(1.0 / self.hz_telemetria):
                if self._sock is None:
                    continue  # sin servidor no se molesta al robot
                try:
                    body = {"estado_g4": int(float(self.kuka_telemetria.leer(self.var_estado))), "vars": {}}
                except (ErrorKVP, ValueError) as e:
                    log.debug("Sin telemetría: %s", e)  # de avisar de la caída se ocupa el hilo del robot
                    self._parar.wait(self.reintento_s)
                    continue
                for variable in VARS_EJES + (VARS_VELOCIDAD if n % 4 == 0 else ()):
                    try:
                        body["vars"][variable] = self.kuka_telemetria.leer(variable)
                    except ErrorKVP as e:
                        log.debug("Variable sin leer: %s", e)
                n += 1
                self._enviar(self.emisor.nuevo("ROBOT_TELEMETRY", body))
        finally:
            self.kuka_telemetria.cerrar()

    def leer_estado(self):
        valor = int(float(self.kuka.leer(self.var_estado)))
        if self._kvp_caido is not None:
            log.info("KukaVarProxy responde de nuevo")
            self._kvp_caido = None
        return valor

    def _avisar_kvp_caido(self, error, orden=None):
        """ERROR KVP_DOWN una vez por caída, no en cada reintento (docs/secuencia-pieza.md, E4)."""
        if self._kvp_caido is not None and orden is None:
            return
        with self._lock_envio:
            self._kvp_caido, saludado = str(error), self._saludado
        self._ultimo_estado = None  # al volver se comunica otra vez, aunque no haya cambiado
        pieza = orden.get("piece") if orden else None
        ref = orden.get("id") if orden else None
        log.error("[%s] KukaVarProxy no responde: %s", pieza, error)
        if not saludado:
            return  # se avisa al conectar, detrás del HELLO
        self._enviar(self.emisor.nuevo("ERROR", {"code": "KVP_DOWN", "msg": str(error)}, piece=pieza, ref=ref))

    def _enviar_estado(self, estado, pieza=None, transcurrido_ms=None):
        body = {"state": ESTADOS.get(estado, "UNKNOWN"), "estado_g4": estado}
        if transcurrido_ms is not None:
            body["elapsed_ms"] = transcurrido_ms
        self._enviar(self.emisor.nuevo("ROBOT_STATUS", body, piece=pieza))

    def ejecutar_orden(self, orden):
        """Escribe la orden en ESTADO_G4 y espera a que el robot termine.

        Reglas de docs/variables-krl.md, apartado 4:
          1. solo se escribe con ESTADO_G4 = 1;
          2. una sola escritura (la orden no puede quedar a medias) y se relee para comprobarla;
          3. la orden termina cuando ESTADO_G4 deja el valor escrito (0 tras 3 o 4, 1 tras 2);
          4. la pasarela nunca escribe 0 ni 1.
        """
        pieza, ref = orden.get("piece"), orden.get("id")
        rutina = orden["body"]["routine"]
        valor = RUTINAS[rutina]
        try:
            estado = self.leer_estado()
            if estado != ESPERANDO:
                log.warning("[%s] ORDER %s rechazada: ESTADO_G4 = %d", pieza, rutina, estado)
                self._rechazar(orden, "ROBOT_BUSY", "ESTADO_G4 = %d, se esperaba %d" % (estado, ESPERANDO))
                return
            self.kuka.escribir(self.var_estado, valor)
            comprobado = self.leer_estado()
            if comprobado != valor:
                log.error("[%s] Escrito %d en %s pero se lee %d", pieza, valor, self.var_estado, comprobado)
                self._rechazar(orden, "WRITE_FAILED", "escrito %d, leído %d" % (valor, comprobado))
                return
            log.info("[%s] %s = %d escrito (%s)", pieza, self.var_estado, valor, rutina)
            self._enviar(self.emisor.nuevo("ORDER_ACK", {"accepted": True}, piece=pieza, ref=ref))
            self._ultimo_estado = valor
            self._enviar_estado(valor, pieza, 0)

            inicio = ultimo_status = time.monotonic()
            while True:
                if self._parar.wait(self.periodo_sondeo):
                    return
                estado = self.leer_estado()
                ahora = time.monotonic()
                transcurrido_ms = int((ahora - inicio) * 1000)
                if estado != valor:
                    break
                if ahora - inicio > self.timeout_rutina:
                    log.error("[%s] La rutina %s no termina tras %g s", pieza, rutina, self.timeout_rutina)
                    self._enviar(self.emisor.nuevo(
                        "ERROR", {"code": "TIMEOUT", "msg": "la rutina no terminó en %g s" % self.timeout_rutina},
                        piece=pieza, ref=ref))
                    return
                if ahora - ultimo_status >= PERIODO_STATUS_S:
                    self._enviar_estado(valor, pieza, transcurrido_ms)
                    ultimo_status = ahora
        except (ErrorKVP, ValueError) as e:
            self._avisar_kvp_caido(e, orden)
            return

        log.info("[%s] Rutina %s terminada en %d ms (ESTADO_G4 = %d)", pieza, rutina, transcurrido_ms, estado)
        self._enviar(self.emisor.nuevo("ORDER_DONE", {"result": "OK", "elapsed_ms": transcurrido_ms},
                                       piece=pieza, ref=ref))
        self._ultimo_estado = estado
        self._enviar_estado(estado)
