#!/usr/bin/env python3
"""Servidor intermedio mínimo: HALCON (VCP/1, JSON por línea) <-> KukaVarProxy.

Sin TLS, sin pasarelas y sin servidor central: una sola pieza para probar
HALCON + robot. Hace el papel del "módulo de comunicaciones" de docs/PROTOCOLO_VCP.md
y traduce a las variables V_* del apartado 9 (más V_LATIDO, ver docs).

Uso:  python3 puente_kvp.py --kvp-host 192.168.0.10
HALCON (rol cliente por defecto) conecta a 127.0.0.1:5600.
"""
import argparse
import base64
import json
import os
import socket
import socketserver
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import depuracion
import web
from hub import FICHERO, Hub
from kvp import Kvp, KvpError
from telemetria import Telemetria

AQUI = Path(__file__).resolve().parent
MAX_LINEA = 8192
MAX_IMG = 8 * 1024 * 1024
FASES = {0: "LIBRE", 1: "EN_POSICION", 2: "MOVIENDO", 3: "APILANDO", 9: "ERROR"}
CLASES = {0, 1, 2, 3, 4, 9}


def ts():
    return datetime.now().isoformat(timespec="milliseconds")


def log(txt):
    print(f"{ts()} {txt}", flush=True)
    depuracion.reg("puente", txt)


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


def primera_existente(*rutas):
    return next((r for r in rutas if r.exists()), rutas[0])


def leer_disco(ruta):
    """(disco {eje_fila, eje_col, sentido} o None, grados por vista) de la configuración de HALCON."""
    try:
        cfg = json.loads(Path(ruta).read_text(encoding="utf-8"))
        d = cfg["disco"]
        disco = {"eje_fila": float(d["eje_fila"]), "eje_col": float(d["eje_col"]), "sentido": int(d["sentido"])}
        return disco, float(cfg.get("vision", {}).get("paso_grados", 15.0))
    except (OSError, ValueError, KeyError, TypeError) as e:
        log(f"web: sin calibración del disco ({ruta}: {e})")
        return None, 15.0


def ips_lan():
    """Todas las IPv4 de este equipo salvo la local (un PC con dos tarjetas: la del robot y la de la red del portátil)."""
    ips = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ips.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        ips += [i for i in socket.gethostbyname_ex(socket.gethostname())[2] if not i.startswith("127.") and i not in ips]
    except OSError:
        pass
    return ips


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
            datos = base64.b64decode(msg["b64"], validate=True)
            if not FICHERO.match(nombre) or nombre.split(".")[0].upper() in web.RESERVADOS or len(datos) > MAX_IMG or not datos.startswith(b"\xff\xd8"):
                raise ValueError("imagen no valida")
            destino = self.server.imagenes / nombre
            self.server.imagenes.mkdir(parents=True, exist_ok=True)
            tmp = destino.with_name(nombre + ".part")
            tmp.write_bytes(datos)
            os.replace(tmp, destino)
            log(f"imagen recibida {nombre} ({len(datos) // 1024} KB)")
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


def main():
    sys.stdout.reconfigure(errors="replace")  # consola de Windows (cp1252): nunca romper por un carácter raro
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--host", default="127.0.0.1", help="dirección donde escucha para HALCON")
    p.add_argument("--puerto", type=int, default=5600)
    p.add_argument("--kvp-host", required=True, help="IP del KRC4 (o del kvp_falso.py)")
    p.add_argument("--kvp-puerto", type=int, default=7000)
    p.add_argument("--modo", choices=["v", "g4pbl2"], default="v",
                   help="v: variables V_* (G4_VISION.src); g4pbl2: ESTADO_G4 (G4PBL2.src)")
    p.add_argument("--grados-fijos", type=float, default=15.0, help="modo g4pbl2: giro fijo del KRL")
    p.add_argument("--var-clase", default="V_CLASE",
                   help="modo g4pbl2: variable donde se escribe la clase al apilar ('' = no escribirla)")
    p.add_argument("--web-puerto", type=int, default=8081, help="página web informativa (solo lectura); 0 = sin web")
    p.add_argument("--web-host", default="0.0.0.0", help="dirección donde escucha la web (0.0.0.0 = toda la red)")
    p.add_argument("--imagenes", default=None, help="carpeta de imágenes de HALCON (def. ../halcon/imagenes)")
    p.add_argument("--imagenes-url", default=None, help="HALCON en OTRO equipo: URL de su servidor_imagenes.py (p. ej. http://192.168.1.50:8082)")
    p.add_argument("--recibir-imagenes", action="store_true", help="HALCON en OTRO equipo: acepta sus JPEG por el mismo puerto (enviar_imagenes.py) y los guarda en --imagenes")
    p.add_argument("--halcon-ip", default="", help="solo acepta HALCON desde estas IP (comas); obligatorio de facto con --host distinto de 127.0.0.1")
    p.add_argument("--depurar", action="store_true", help="registro temporal de depuración en --log-dir (KVP crudo, latencias, HTTP, errores del navegador)")
    p.add_argument("--log-dir", default=None, help="carpeta de los registros (def. ../logs)")
    p.add_argument("--config", default=None, help="vision.json de HALCON, para leer disco.* (def. ../halcon/config/vision.json)")
    a = p.parse_args()
    if a.depurar:
        ruta_log = depuracion.activar(Path(a.log_dir) if a.log_dir else AQUI.parent / "logs", " ".join(sys.argv[1:]))
        if ruta_log:
            print(f"depuración: registro en {ruta_log}", flush=True)
    srv = Servidor((a.host, a.puerto), Manejador)
    kvp = Kvp(a.kvp_host, a.kvp_puerto)
    srv.puente = Puente(kvp) if a.modo == "v" else PuenteG4(kvp, a.grados_fijos, a.var_clase)
    srv.hub = None
    srv.permitidas = {i.strip() for i in a.halcon_ip.split(",") if i.strip()}
    if a.host != "127.0.0.1" and not srv.permitidas:
        log(f"AVISO: el puerto de HALCON ({a.host}:{a.puerto}) acepta ordenes al robot de cualquier equipo de la red; usar --halcon-ip")
    elif srv.permitidas:
        log("HALCON solo se acepta desde " + ", ".join(sorted(srv.permitidas)))
    imagenes = Path(a.imagenes) if a.imagenes else primera_existente(AQUI.parent / "halcon" / "imagenes", AQUI.parent / "imagenes")
    if a.recibir_imagenes and not srv.permitidas:
        raise SystemExit("--recibir-imagenes exige --halcon-ip (solo esa IP puede escribir imagenes)")
    srv.recibir = a.recibir_imagenes
    srv.imagenes = imagenes.resolve()
    if a.web_puerto:
        config = Path(a.config) if a.config else primera_existente(AQUI.parent / "halcon" / "config" / "vision.json", AQUI.parent / "config" / "vision.json")
        disco, paso = leer_disco(config)
        hub = Hub(disco, paso, depurar=depuracion.activo())
        servidor_web, motivo = web.arrancar(a.web_host, a.web_puerto, hub, AQUI / "web", imagenes, a.imagenes_url, esperar_imagen=a.recibir_imagenes)
        if servidor_web is None:
            log(f"web: no arranca en {a.web_host}:{a.web_puerto} ({motivo}); el puente sigue sin página")
        else:
            srv.hub = hub
            Telemetria(Kvp(a.kvp_host, a.kvp_puerto, timeout=1.0), hub, a.modo).start()
            lan = ips_lan() if a.web_host == "0.0.0.0" else []
            log(f"web: http://localhost:{a.web_puerto}  ·  imágenes en {imagenes}")
            if lan:
                log("web: desde el portátil o el móvil (misma red): " + "  o  ".join(f"http://{i}:{a.web_puerto}" for i in lan))
    log(f"modo {a.modo}; escuchando a HALCON en {a.host}:{a.puerto}; KVP en {a.kvp_host}:{a.kvp_puerto}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
