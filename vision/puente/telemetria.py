"""Hilo que lee del KRC4 (por la misma conexión KVP del puente) los ejes reales y la fase, para la página web.

Nunca ordena nada y nunca debe estorbar al camino HALCON-robot: lee poco (8 Hz los ejes, 2 Hz las velocidades), y si el robot
no contesta espera antes de reintentar. La página mueve el modelo SOLO con estos datos: ángulos de $AXIS_ACT y velocidades
(°/s calculadas entre dos lecturas, % de $VEL_AXIS_ACT y m/s de $VEL_ACT del propio controlador). $AXIS_ACT es una estructura KRL, p. ej. `{E6AXIS: A1 0.0, A2 -90.0, A3 90.0, A4 0.0, A5 0.0, A6 0.0, E1 0.0, ...}`;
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

    def leer_velocidades(self):
        """% por eje ($VEL_AXIS_ACT) y m/s del TCP ($VEL_ACT) del controlador; None si no se pueden leer (sin reintentar a cada vuelta)."""
        vp = tcp = None
        try:
            vp = leer_seis(self.kvp.leer("$VEL_AXIS_ACT"))
            tcp = float(NUM.search(self.kvp.leer("$VEL_ACT")).group())
        except (KvpError, ValueError, AttributeError):
            pass
        self.vp, self.tcp = vp, tcp
        depuracion.reg("telemetria", f"velocidades del controlador: vp={vp} tcp={tcp}")
        if vp is None and tcp is None:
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
                    extra = {"v": self.grados_por_segundo(ejes), "vp": self.vp, "tcp": self.tcp}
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
