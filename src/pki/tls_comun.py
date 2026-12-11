"""TLS mutuo reutilizable para el servidor intermedio y las dos pasarelas (tarea 1.2, requisitos S2 y S3).

Solo usa el módulo ssl de la biblioteca estándar (Python 3.7 o superior).

Uso en el servidor intermedio (un contexto para los dos conductos; el nombre esperado depende del puerto):

    ctx = contexto_servidor(**rutas_desde_config(cfg))
    conn = aceptar(conn, ctx, cfg.get("tls", "peer_vision"))   # conducto 1: solo pasarela-v

Uso en una pasarela (cliente):

    ctx = contexto_cliente(**rutas_desde_config(cfg))
    sock = conectar(host, puerto, ctx, cfg.get("tls", "server_name"))

Qué se comprueba en cada extremo durante el handshake:
  1. La cadena del certificado del otro extremo llega a nuestra CA (load_verify_locations).
     Un certificado de otra CA o autofirmado se rechaza aquí (S3, S4).
  2. Que no esté caducado ni aún no válido (OpenSSL lo comprueba al verificar la cadena, S4).
  3. Que su uso (EKU) sea el que toca: serverAuth en el servidor, clientAuth en las pasarelas.
  4. El nombre:
     - el cliente comprueba que el SAN del servidor contiene el nombre al que cree conectarse
       (check_hostname, lo hace OpenSSL dentro del handshake);
     - el servidor comprueba a mano, tras el handshake, que el SAN del cliente es el esperado
       para ese puerto: el módulo ssl no hace esa comprobación en el lado servidor.
"""

import logging
import select
import socket
import ssl
import threading
import time
from datetime import datetime, timezone

log = logging.getLogger("tls")

VERSIONES = {"1.2": ssl.TLSVersion.TLSv1_2, "1.3": ssl.TLSVersion.TLSv1_3}


class IdentidadIncorrecta(ssl.SSLError):
    """El certificado del cliente es válido, pero no es el que se espera en este conducto."""


def rutas_desde_config(cfg):
    """Lee de la sección [tls] las rutas de ca, cert y key y la versión mínima (R5: nada en el código)."""
    t = cfg["tls"]
    return {"ca": t["ca"], "cert": t["cert"], "key": t["key"], "version_minima": t.get("min_version", "1.3")}


def _contexto(proposito, ca, cert, key, version_minima):
    if version_minima not in VERSIONES:
        raise ValueError("min_version debe ser 1.2 o 1.3, no %r" % version_minima)
    ctx = ssl.SSLContext(proposito)
    ctx.minimum_version = VERSIONES[version_minima]       # S2: nunca por debajo de TLS 1.2
    ctx.verify_mode = ssl.CERT_REQUIRED                    # S3: el otro extremo DEBE presentar certificado
    ctx.load_verify_locations(cafile=ca)                   # solo confiamos en la CA del grupo
    ctx.load_cert_chain(certfile=cert, keyfile=key)        # nuestro certificado y su clave privada
    return ctx


def contexto_servidor(ca, cert, key, version_minima="1.3"):
    """Contexto del servidor intermedio: exige certificado de cliente firmado por la CA del grupo."""
    return _contexto(ssl.PROTOCOL_TLS_SERVER, ca, cert, key, version_minima)


def contexto_cliente(ca, cert, key, version_minima="1.3"):
    """Contexto de una pasarela: verifica el certificado y el nombre del servidor y presenta el suyo.

    PROTOCOL_TLS_CLIENT ya activa check_hostname y CERT_REQUIRED; aquí no se desactiva nunca.
    """
    return _contexto(ssl.PROTOCOL_TLS_CLIENT, ca, cert, key, version_minima)


def nombres_san(cert):
    """Entradas DNS e IP del SAN de un certificado ya decodificado por getpeercert()."""
    return [valor for tipo, valor in cert.get("subjectAltName", ()) if tipo in ("DNS", "IP Address")]


def _handshake(tls_sock, timeout):
    """Hace el handshake con un tiempo máximo y devuelve su duración en ms (R4)."""
    anterior = tls_sock.gettimeout()
    tls_sock.settimeout(timeout)  # un extremo que conecta y no habla no bloquea para siempre
    t0 = time.perf_counter()
    tls_sock.do_handshake()
    ms = (time.perf_counter() - t0) * 1000.0
    tls_sock.settimeout(anterior)
    return ms


def aceptar(sock, ctx, nombre_esperado, timeout=5.0):
    """Servidor: envuelve una conexión aceptada, hace el handshake y comprueba quién es el cliente.

    `nombre_esperado` es el DNS que debe llevar el SAN del cliente en este conducto
    (p. ej. pasarela-v.pbl1.local en el puerto de visión). Si no coincide, cierra y lanza
    IdentidadIncorrecta. Si el certificado no es válido, el módulo ssl lanza SSLError en el handshake.
    Devuelve el socket TLS con el atributo `handshake_ms`.
    """
    tls = ctx.wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
    try:
        ms = _handshake(tls, timeout)
        nombres = nombres_san(tls.getpeercert())
        if nombre_esperado.lower() not in (n.lower() for n in nombres):
            raise IdentidadIncorrecta("cliente %s no es %s" % (nombres, nombre_esperado))
    except (ssl.SSLError, OSError) as e:
        log.warning("Conexión TLS rechazada: %s", e)
        tls.close()
        raise
    tls.handshake_ms = ms
    log.info("TLS con %s: %s", nombre_esperado, resumen(tls))
    return tls


def conectar(host, puerto, ctx, nombre_servidor=None, timeout=5.0):
    """Cliente: abre TCP con el servidor y hace el handshake TLS mutuo.

    `nombre_servidor` es el nombre que se comprueba en el SAN del servidor; si no se da, se usa
    `host` (vale una IP si está en el SAN). Devuelve el socket TLS con el atributo `handshake_ms`.
    """
    sock = socket.create_connection((host, puerto), timeout=timeout)
    tls = ctx.wrap_socket(sock, server_hostname=nombre_servidor or host, do_handshake_on_connect=False)
    try:
        ms = _handshake(tls, timeout)
    except (ssl.SSLError, OSError) as e:
        log.warning("Handshake con %s:%d fallido: %s", host, puerto, e)
        tls.close()
        raise
    tls.settimeout(None)
    tls.handshake_ms = ms
    log.info("TLS con %s:%d: %s", host, puerto, resumen(tls))
    return tls


# ---------------------------------------------------------------------- integración en un paso
# Para que el servidor y las pasarelas solo tengan que cambiar una línea en su _envolver():
#     servidor:  return tls_comun.envolver_servidor(self.cfg, sock)
#     pasarela:  return tls_comun.envolver_cliente(self.cfg, sock)

_contextos = {}


def _contexto_cacheado(rol, cfg):
    """Crea el contexto la primera vez y lo reutiliza (los certificados se leen una sola vez)."""
    rutas = rutas_desde_config(cfg)
    clave = (rol,) + tuple(sorted(rutas.items()))
    if clave not in _contextos:
        crear = contexto_servidor if rol == "servidor" else contexto_cliente
        _contextos[clave] = crear(**rutas)
    return _contextos[clave]


def envolver_servidor(cfg, sock, conducto=None):
    """Servidor: TLS mutuo sobre una conexión recién aceptada, con todo leído de la configuración.

    El cliente que se espera depende del conducto: "vision" -> [tls] peer_vision, "robot" ->
    [tls] peer_robot. Si no se indica, se deduce del puerto local de la conexión comparándolo
    con [server] port_vision y port_robot. Lanza ssl.SSLError (que hereda de OSError) si el
    cliente no es válido o no es el esperado: quien llama debe cerrar y seguir aceptando.
    """
    if conducto is None:
        puerto = sock.getsockname()[1]
        conducto = {cfg.getint("server", "port_vision"): "vision",
                    cfg.getint("server", "port_robot"): "robot"}.get(puerto)
        if conducto is None:
            sock.close()
            raise ssl.SSLError("puerto %d no es de ningún conducto" % puerto)
    esperado = cfg.get("tls", "peer_" + conducto,
                       fallback={"vision": "pasarela-v.pbl1.local", "robot": "pasarela-r.pbl1.local"}[conducto])
    return aceptar(sock, _contexto_cacheado("servidor", cfg), esperado)


def envolver_cliente(cfg, sock):
    """Pasarela: TLS mutuo sobre una conexión TCP ya abierta con el servidor.

    Comprueba en el certificado del servidor el nombre [tls] server_name (por defecto
    servidor.pbl1.local), sea cual sea la IP a la que se ha conectado.
    """
    nombre = cfg.get("tls", "server_name", fallback="servidor.pbl1.local")
    tls = _contexto_cacheado("cliente", cfg).wrap_socket(sock, server_hostname=nombre,
                                                         do_handshake_on_connect=False)
    try:
        tls.handshake_ms = _handshake(tls, 5.0)
    except (ssl.SSLError, OSError) as e:
        log.warning("Handshake con el servidor fallido: %s", e)
        tls.close()
        raise
    log.info("TLS con el servidor: %s", resumen(tls))
    return tls


def comprobar_config(cfg, rol):
    """Carga ya los certificados de `rol` ("servidor" o "cliente") para fallar al arrancar y no en la
    primera conexión: clave que no corresponde al certificado, fichero que falta o min_version inválida."""
    _contexto_cacheado(rol, cfg)


class CanalSeguro:
    """Conexión (TLS o no) que pueden usar a la vez un hilo que lee y otro que escribe.

    Un SSLSocket no admite que dos hilos lean y escriban a la vez: los dos tocan el mismo estado
    de OpenSSL (en la práctica de la pasarela TLS dio errores). Aquí cada intento de leer o de
    escribir se hace con un cerrojo y con el socket en modo no bloqueante; si no se puede seguir
    (no hay datos, o el buffer de envío está lleno) se suelta el cerrojo y se espera con select().
    Así nunca se espera con el cerrojo cogido: si los dos extremos escriben mucho a la vez, cada
    uno sigue pudiendo leer y no se quedan esperándose el uno al otro.
    Implementa lo que usan el servidor y las pasarelas: recv, sendall, settimeout, gettimeout,
    shutdown y close; el resto (version, cipher, getpeercert...) se pasa al socket.
    """

    # tiempo máximo para terminar de enviar un mensaje (el otro extremo no lee)
    MAX_ESCRITURA_S = 10.0
    # cada espera de select se corta a este tiempo para notar un cierre desde otro hilo
    TRAMO_S = 0.5

    def __init__(self, sock):
        self._sock = sock
        self._lock = threading.Lock()
        self._timeout = sock.gettimeout()
        sock.setblocking(False)

    def __getattr__(self, nombre):
        return getattr(self._sock, nombre)

    def settimeout(self, t):
        self._timeout = t                      # tiempo máximo de recv esperando datos (None: sin límite)

    def gettimeout(self):
        return self._timeout

    def _esperar(self, que, fin):
        """Espera sin cerrojo a poder leer ("r") o escribir ("w"). Lanza socket.timeout al pasar `fin`."""
        while True:
            if self._sock.fileno() < 0:
                raise OSError("conexión cerrada")
            tramo = self.TRAMO_S if fin is None else min(self.TRAMO_S, fin - time.monotonic())
            if tramo <= 0:
                raise socket.timeout("timed out")
            try:
                if que == "r":
                    listos = select.select([self._sock], [], [], tramo)[0]
                else:
                    listos = select.select([], [self._sock], [], tramo)[1]
            except (ValueError, OSError) as e:  # cerrado desde otro hilo (cortar o detener)
                raise OSError("conexión cerrada: %s" % e)
            if listos:
                return

    def recv(self, n):
        fin = None if self._timeout is None else time.monotonic() + self._timeout
        while True:
            with self._lock:
                try:
                    return self._sock.recv(n)  # también lo ya descifrado que esperaba en OpenSSL
                except ssl.SSLWantWriteError:
                    que = "w"
                except (ssl.SSLWantReadError, BlockingIOError):
                    que = "r"
            self._esperar(que, fin)

    def sendall(self, datos):
        pendiente = memoryview(datos)
        fin = time.monotonic() + self.MAX_ESCRITURA_S
        while pendiente:
            with self._lock:
                try:
                    # tras un "want", OpenSSL exige repetir con los mismos datos: por eso no se avanza
                    pendiente = pendiente[self._sock.send(pendiente):]
                    continue
                except ssl.SSLWantReadError:
                    que = "r"
                except (ssl.SSLWantWriteError, BlockingIOError):
                    que = "w"
            self._esperar(que, fin)

    def shutdown(self, como):
        self._sock.shutdown(como)              # sin cerrojo: sirve para despertar a quien espera

    def close(self):
        self._sock.close()


def info(tls):
    """Datos de la conexión para la interfaz de supervisión (apartado 6 del enunciado).

    Versión y suite negociadas, certificado del otro extremo, su caducidad y el coste del handshake.
    """
    cert = tls.getpeercert() or {}
    caduca = None
    dias = None
    if "notAfter" in cert:
        ts = ssl.cert_time_to_seconds(cert["notAfter"])
        caduca = datetime.fromtimestamp(ts, timezone.utc).isoformat()
        dias = int((ts - time.time()) // 86400)
    suite = tls.cipher()
    sujeto = dict(par for rdn in cert.get("subject", ()) for par in rdn)
    return {
        "version": tls.version(),
        "suite": suite[0] if suite else None,
        "bits": suite[2] if suite else None,
        "par_cn": sujeto.get("commonName"),
        "par_san": nombres_san(cert),
        "par_caduca": caduca,
        "par_dias_restantes": dias,
        "handshake_ms": round(getattr(tls, "handshake_ms", 0.0), 2),
    }


def resumen(tls):
    i = info(tls)
    return "%s %s, otro extremo %s (caduca en %s días), handshake %.1f ms" % (
        i["version"], i["suite"], ",".join(i["par_san"]), i["par_dias_restantes"], i["handshake_ms"])
