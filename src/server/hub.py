"""Estado compartido y reparto de eventos para la página web del puente (solo lectura).

El puente llama a `desde_vcp` con cada mensaje de HALCON y su respuesta; `Telemetria` aporta los ejes y la fase del robot.
Los navegadores se suscriben a una cola propia: si uno va lento se le descartan eventos viejos y nunca frena al puente.
Contrato de eventos: docs/PROTOCOLO_VCP.md, sección 10.
"""
import json
import queue
import re
import threading
from collections import deque
from datetime import datetime

import depuracion

MAX_SUSCRIPTORES = 20
FICHERO = re.compile(r"^[A-Za-z0-9_.-]+\.jpg$")
FASES_G4 = {0: "LIBRE", 1: "EN_POSICION", 2: "MOVIENDO", 3: "APILANDO", 4: "APILANDO"}


def ts():
    return datetime.now().isoformat(timespec="milliseconds")


def nombre_jpg(ruta):
    """Solo el nombre del fichero (HALCON manda rutas de Windows o relativas); '' si no es un .jpg corriente."""
    if not isinstance(ruta, str):
        return ""
    nombre = re.split(r"[\\/]", ruta)[-1]
    return nombre if FICHERO.match(nombre) else ""


def url_img(ruta):
    nombre = nombre_jpg(ruta)
    return f"/img/{nombre}" if nombre else ""


def leer_jsonl(ruta, maximo):
    """Últimos `maximo` registros válidos de un .jsonl (en orden de escritura); [] si no existe."""
    if not ruta or not ruta.is_file():
        return []
    try:
        with open(ruta, encoding="utf-8", errors="replace") as f:
            lineas = f.readlines()[-maximo:]
    except OSError:
        return []
    regs = []
    for l in lineas:
        try:
            reg = json.loads(l)
        except ValueError:
            continue
        if isinstance(reg, dict):
            regs.append(reg)
    return regs


class Hub:
    def __init__(self, disco=None, grados_paso=15.0, max_eventos=200, depurar=False, datos=None):
        self.lock = threading.Lock()
        self.subs = set()
        self.enlace = {"halcon": False, "robot": False}
        self.conexiones_halcon = 0
        self.halcon_en_pasarela = False
        self.fase, self.ciclo, self.angulo, self.estado_g4 = "DESCONOCIDO", 0, 0.0, None
        self.ejes = None
        self.vel = None
        self.pieza = None
        self.ultimas = deque(maxlen=20)
        self.kpi = {"piezas": 0, "buenas": 0, "malas": 0, "ultimo_ms": 0}
        self.historial = datos / "historial.jsonl" if datos else None
        self.log_eventos = datos / "eventos.jsonl" if datos else None
        self.eventos = deque(leer_jsonl(self.log_eventos, max_eventos), maxlen=max_eventos)
        self.disco = disco
        self.grados_paso = grados_paso
        self.depurar = depurar
        self.conductos = None

    def leer_historial(self, maximo=2000):
        """Últimas `maximo` piezas terminadas (más reciente primero), leídas de historial.jsonl."""
        return leer_jsonl(self.historial, maximo)[::-1]

    def _guardar_historial(self, ev):
        detalle = list(self.pieza["vistas"]) if self.pieza and self.pieza["pieza"] == ev["pieza"] else []
        self._anexar(self.historial, {**ev, "ts": ts(), "detalle": detalle})

    def _anexar(self, ruta, reg):
        if not ruta:
            return
        try:
            ruta.parent.mkdir(parents=True, exist_ok=True)
            with open(ruta, "a", encoding="utf-8") as f:
                f.write(json.dumps(reg) + "\n")
        except OSError as e:
            depuracion.reg("web", f"no se pudo escribir {ruta.name}: {e}")

    def estado_conductos(self):
        return {"conductos": self.conductos.estado()} if self.conductos else {}

    def _snapshot(self):
        return {"t": "snapshot", "enlace": dict(self.enlace), "fase": self.fase, "ciclo": self.ciclo,
                "angulo": self.angulo, "estado_g4": self.estado_g4, "ejes": self.ejes, "vel": self.vel,
                "pieza": None if self.pieza is None else {**self.pieza, "vistas": list(self.pieza["vistas"])},
                "ultimas": list(self.ultimas), "kpi": dict(self.kpi), "eventos": list(self.eventos),
                "disco": self.disco, "grados_paso": self.grados_paso, "depurar": self.depurar}

    def snapshot(self):
        with self.lock:
            return self._snapshot()

    def suscribir(self):
        """(cola, snapshot) tomados a la vez, para no perder ni repetir eventos; None si hay demasiados clientes."""
        with self.lock:
            if len(self.subs) >= MAX_SUSCRIPTORES:
                return None
            q = queue.Queue(maxsize=200)
            self.subs.add(q)
            depuracion.reg("web", f"navegador suscrito ({len(self.subs)} en total)")
            return q, self._snapshot()

    def suscriptores(self):
        with self.lock:
            return len(self.subs)

    def baja(self, q):
        with self.lock:
            self.subs.discard(q)
            depuracion.reg("web", f"navegador dado de baja ({len(self.subs)} en total)")

    def _publicar(self, ev):
        for q in self.subs:
            while True:
                try:
                    q.put_nowait(ev)
                    break
                except queue.Full:
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        pass

    def _evento(self, nivel, origen, texto, pieza=""):
        ev = {"t": "evento", "nivel": nivel, "origen": origen, "texto": texto, "pieza": pieza, "ts": ts()}
        self.eventos.append(ev)
        self._anexar(self.log_eventos, ev)
        self._publicar(ev)

    def _cambiar_enlace(self, clave, valor):
        if self.enlace[clave] != valor:
            depuracion.reg("web", f"enlace {clave} = {valor}")
            self.enlace[clave] = valor
            self._publicar({"t": "enlace", **self.enlace})
            nombre = {"halcon": "HALCON", "robot": "Robot"}[clave]
            self._evento("INFO" if valor else "WARN", "puente", f"{nombre} {'conectado' if valor else 'desconectado'}")

    def halcon(self, delta):
        with self.lock:
            self.conexiones_halcon = max(0, self.conexiones_halcon + delta)
            self._cambiar_enlace("halcon", self.conexiones_halcon > 0 or self.halcon_en_pasarela)

    def halcon_pasarela(self, conectado):
        """HALCON conectado (o no) a la pasarela de visión, en vez de al puerto 5600 de este servidor."""
        with self.lock:
            self.halcon_en_pasarela = conectado
            self._cambiar_enlace("halcon", self.conexiones_halcon > 0 or conectado)

    def robot(self, vivo, ejes=None, estado_g4=None, fase=None, vel=None):
        """Lo que lee Telemetria. `ejes` None = no hay lectura de ejes (no cambia nada si `vivo` es False).
        `vel` = {v: °/s por eje, vp: % por eje del controlador, tcp: m/s} o None."""
        with self.lock:
            self._cambiar_enlace("robot", vivo)
            if not vivo:
                return
            if ejes != self.ejes or (vel is not None and vel != self.vel):
                self.ejes = ejes
                if vel is not None:
                    self.vel = vel
                self._publicar({"t": "ejes", "a": ejes, "ts": ts(), **(self.vel or {})})
            if fase is not None and (fase != self.fase or estado_g4 != self.estado_g4):
                self.fase, self.estado_g4 = fase, estado_g4
                self._publicar({"t": "fase", "fase": fase, "ciclo": self.ciclo, "angulo": self.angulo,
                                "estado_g4": estado_g4})

    def desde_vcp(self, msg, resp):
        """Traduce un mensaje de HALCON (y la respuesta del puente) a eventos web."""
        t = msg.get("t")
        with self.lock:
            if t == "get_estado" and resp.get("t") == "estado":
                self._estado(resp)
            elif t == "pieza_ini":
                self.pieza = {"pieza": msg.get("pieza", ""), "ciclo": msg.get("ciclo", 0), "vistas": [], "fin": None}
                self._publicar({"t": "pieza_ini", "pieza": self.pieza["pieza"], "ciclo": self.pieza["ciclo"], "ts": ts()})
            elif t == "imagen":
                ev = {"t": "imagen", "pieza": msg.get("pieza", ""), "paso": msg.get("paso", 0),
                      "angulo": msg.get("angulo", 0.0), "f00": msg.get("f00", 0.0), "f01": msg.get("f01", 0.0),
                      "serie": msg.get("serie", ""), "coinc": msg.get("coinc", 0), "conf": msg.get("conf", 0.0),
                      "ms": msg.get("ms", 0), "ancho": msg.get("ancho", 1280), "alto": msg.get("alto", 1024),
                      "url": url_img(msg.get("fichero"))}
                if self.pieza is None or self.pieza["pieza"] != ev["pieza"]:
                    self.pieza = {"pieza": ev["pieza"], "ciclo": self.ciclo, "vistas": [], "fin": None}
                if any(v["paso"] == ev["paso"] for v in self.pieza["vistas"]):
                    return
                self.pieza["vistas"].append(ev)
                self._publicar(ev)
            elif t == "pieza_fin":
                self._pieza_fin(msg)
            elif t == "evento":
                self._evento(str(msg.get("nivel", "INFO")), str(msg.get("origen", "")), str(msg.get("texto", "")),
                             str(msg.get("pieza", "")))
            elif t == "cmd":
                self._cmd(msg, resp)

    def _estado(self, r):
        if r.get("fase") == "DESCONOCIDO":
            return
        cambio = (r.get("fase"), r.get("ciclo"), r.get("angulo")) != (self.fase, self.ciclo, self.angulo)
        self.fase, self.ciclo, self.angulo = r.get("fase", self.fase), r.get("ciclo", self.ciclo), r.get("angulo", self.angulo)
        if cambio:
            self._publicar({"t": "fase", "fase": self.fase, "ciclo": self.ciclo, "angulo": self.angulo,
                            "estado_g4": self.estado_g4})

    def _pieza_fin(self, msg):
        if self.pieza is not None and self.pieza["pieza"] == msg.get("pieza", "") and self.pieza["fin"] is not None:
            return
        buena = msg.get("clase") == 0
        self.kpi["piezas"] += 1
        self.kpi["buenas" if buena else "malas"] += 1
        self.kpi["ultimo_ms"] = msg.get("ms", 0)
        ev = {"t": "pieza_fin", "pieza": msg.get("pieza", ""), "ciclo": msg.get("ciclo", 0), "clase": msg.get("clase"),
              "clase_txt": msg.get("clase_txt", ""), "faltan": msg.get("faltan", ""), "serie": msg.get("serie", ""),
              "conf": msg.get("conf", 0.0), "vistas": msg.get("vistas", 0), "giro_total": msg.get("giro_total", 0),
              "ms": msg.get("ms", 0), "disco_url": url_img(msg.get("disco")), "kpi": dict(self.kpi)}
        self.ultimas.append(ev)
        if self.pieza is not None and self.pieza["pieza"] == ev["pieza"]:
            self.pieza["fin"] = ev
        self._guardar_historial(ev)
        self._publicar(ev)

    def _cmd(self, msg, resp):
        if resp.get("t") == "nak":
            self._evento("WARN", "puente", f"orden {msg.get('cmd')} rechazada: {resp.get('motivo')}", msg.get("pieza", ""))
        elif msg.get("cmd") == "APILAR":
            self._evento("INFO", "puente", f"orden APILAR clase {msg.get('clase')} ({msg.get('clase_txt', '')}) aceptada",
                         msg.get("pieza", ""))
