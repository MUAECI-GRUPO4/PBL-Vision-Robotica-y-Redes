"""Hilo que lee del KRC4 los ejes reales y la fase, para la página web.

Con las pasarelas de Redes los datos no se piden al robot: llegan por el conducto 2 (`RobotDePasarela`).

Nunca ordena nada y nunca debe estorbar al camino HALCON-robot: lee poco (8 Hz los ejes, 2 Hz las velocidades), y si el robot
no contesta espera antes de reintentar. La página mueve el modelo SOLO con estos datos: ángulos de $AXIS_ACT y velocidades
(°/s calculadas entre dos lecturas, m/s de $VEL_ACT y override de $OV_PRO del propio controlador). $AXIS_ACT es una estructura KRL, p. ej. `{E6AXIS: A1 0.0, A2 -90.0, A3 90.0, A4 0.0, A5 0.0, A6 0.0, E1 0.0, ...}`;
su formato real en el KRC4 está por verificar (5_probar_ejes.bat).
"""
import re
import threading
import time

import depuracion
from hub import FASES_G4
from kvp import KvpError

EJE = re.compile(r"\bA([1-6])\s+(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")
NUM = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
FASES_V = {0: "LIBRE", 1: "EN_POSICION", 2: "MOVIENDO", 3: "APILANDO", 9: "ERROR"}


def leer_ejes(texto):
    """[A1..A6] en grados, o None si el texto no trae los seis."""
    d = {int(n): float(v) for n, v in EJE.findall(texto)}
    return [d[i] for i in range(1, 7)] if all(i in d for i in range(1, 7)) else None


def leer_seis(texto):
    """Seis números de una variable por eje ($VEL_AXIS_ACT): por nombre A1..A6 o, si no, los seis primeros. None si faltan."""
    por_nombre = leer_ejes(texto)
    if por_nombre:
        return por_nombre
    v = [float(n) for n in NUM.findall(texto)]
    return v[:6] if len(v) >= 6 else None


class RobotDePasarela:
    """Hace de `Kvp` de solo lectura con lo que manda la pasarela del robot (ROBOT_TELEMETRY), sin conectar con el robot.

    Telemetria empieza cada vuelta leyendo ESTADO_G4: esa lectura espera a que llegue una muestra nueva, y las demás salen
    de lo ya recibido. Si no llega ninguna en `espera` segundos, el robot se da por desconectado: nunca un dato viejo."""

    def __init__(self, espera=1.0):
        self.espera = espera
        self.cambio = threading.Condition()
        self.nueva = False
        self.vars = {}

    def recibir(self, body):
        estado, variables = body["estado_g4"], body["vars"]
        with self.cambio:
            self.vars.update({k: str(v) for k, v in variables.items()}, ESTADO_G4=str(estado))
            if "$AXIS_ACT" not in variables:
                self.vars.pop("$AXIS_ACT", None)  # el robot no ha dado los ejes esta vez
            self.nueva = True
            self.cambio.notify_all()

    def leer(self, nombre):
        with self.cambio:
            if nombre == "ESTADO_G4":
                if not self.cambio.wait_for(lambda: self.nueva, self.espera):
                    self.vars.clear()
                    raise KvpError("la pasarela del robot no manda telemetría")
                self.nueva = False
            if nombre not in self.vars:
                raise KvpError(f"{nombre}: la pasarela del robot no lo manda")
            return self.vars[nombre]


class Telemetria(threading.Thread):
    def __init__(self, kvp, hub, modo, hz=8.0, espera_error=3.0, espera_ejes=10.0):
        super().__init__(daemon=True)
        self.kvp, self.hub, self.modo = kvp, hub, modo
        self.periodo, self.espera_error, self.espera_ejes = 1.0 / hz, espera_error, espera_ejes
        self.fallos_ejes = 0
        self.proximo_ejes = 0.0
        self.previa = None
        self.vueltas = 0
        self.t_resumen = time.monotonic()
        self.ciclos = 0
        self.proximo_vel = 0.0
        self.fallos_vel = 0
        self.vp = None
        self.tcp = None
        self.ov = None
        self.usar_vp = True
        self.fallos_vp = 0

    def leer_velocidades(self):
        """m/s del TCP ($VEL_ACT) y override ($OV_PRO), que el KRC4 sí da; $VEL_AXIS_ACT (% por eje) el KRC4 real lo RECHAZA, se
        prueba y se deja si falla 3 veces. Sin reintentar a cada vuelta si no se lee nada."""
        tcp = ov = None
        try:
            tcp = float(NUM.search(self.kvp.leer("$VEL_ACT")).group())
        except (KvpError, ValueError, AttributeError):
            pass
        try:
            ov = int(float(NUM.search(self.kvp.leer("$OV_PRO")).group()))
        except (KvpError, ValueError, AttributeError):
            pass
        if self.usar_vp:
            try:
                self.vp = leer_seis(self.kvp.leer("$VEL_AXIS_ACT"))
            except KvpError:
                self.vp = None
                self.fallos_vp += 1
                if self.fallos_vp >= 3:
                    self.usar_vp = False
                    depuracion.reg("telemetria", "$VEL_AXIS_ACT rechazado por el controlador: se deja de pedir")
        self.tcp, self.ov = tcp, ov
        depuracion.reg("telemetria", f"velocidades del controlador: tcp={tcp} ov={ov} vp={self.vp}")
        if tcp is None and ov is None:
            self.fallos_vel += 1
            if self.fallos_vel >= 3:
                self.proximo_vel = time.monotonic() + self.espera_ejes
                self.fallos_vel = 0
        else:
            self.fallos_vel = 0

    def grados_por_segundo(self, ejes):
        ahora = time.monotonic()
        v = None
        if self.previa is not None and ahora > self.previa[0]:
            dt = ahora - self.previa[0]
            v = [round((a - b) / dt, 1) for a, b in zip(ejes, self.previa[1])]
        self.previa = (ahora, ejes)
        return v

    def leer_fase(self):
        if self.modo == "g4pbl2":
            e = int(self.kvp.leer("ESTADO_G4"))
            return FASES_G4.get(e, "DESCONOCIDO"), e
        return FASES_V.get(int(self.kvp.leer("V_FASE")), "DESCONOCIDO"), None

    def run(self):
        while True:
            try:
                fase, estado_g4 = self.leer_fase()
                ejes = None
                if time.monotonic() >= self.proximo_ejes:
                    try:
                        ejes = leer_ejes(self.kvp.leer("$AXIS_ACT"))
                    except KvpError:
                        pass
                    if ejes is None:
                        depuracion.reg("telemetria", "$AXIS_ACT no se pudo interpretar (ver línea kvp anterior)")
                        self.fallos_ejes += 1
                        if self.fallos_ejes >= 3:
                            self.proximo_ejes = time.monotonic() + self.espera_ejes
                            self.fallos_ejes = 0
                    else:
                        self.fallos_ejes = 0
                extra = None
                if ejes is not None:
                    if self.ciclos % 4 == 0 and time.monotonic() >= self.proximo_vel:
                        self.leer_velocidades()
                    self.ciclos += 1
                    extra = {"v": self.grados_por_segundo(ejes), "vp": self.vp, "tcp": self.tcp, "ov": self.ov}
                else:
                    self.previa = None
                self.hub.robot(True, ejes if ejes is not None else self.hub.ejes, estado_g4, fase, extra)
                self.vueltas += 1
                if depuracion.activo() and time.monotonic() - self.t_resumen >= 5.0:
                    depuracion.reg("telemetria", f"{self.vueltas / (time.monotonic() - self.t_resumen):.1f} vueltas/s · fase={fase} g4={estado_g4} · ejes={ejes} · {extra}")
                    self.vueltas, self.t_resumen = 0, time.monotonic()
                time.sleep(self.periodo)
            except (KvpError, ValueError) as e:
                depuracion.reg("telemetria", f"sin enlace con el robot: {e}")
                self.hub.robot(False)
                time.sleep(self.espera_error)
            except Exception as e:
                print(f"telemetría: {e!r}", flush=True)
                depuracion.reg("telemetria", f"excepción {e!r}")
                time.sleep(self.espera_error)
