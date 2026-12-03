"""Hilo que lee del KRC4 (por la misma conexión KVP del puente) los ejes reales y la fase, para la página web.

Nunca ordena nada y nunca debe estorbar al camino HALCON-robot: lee poco (4 Hz), y si el robot no contesta espera antes de
reintentar. $AXIS_ACT es una estructura KRL, p. ej. `{E6AXIS: A1 0.0, A2 -90.0, A3 90.0, A4 0.0, A5 0.0, A6 0.0, E1 0.0, ...}`;
su formato real en el KRC4 está por verificar (5_probar_ejes.bat).
"""
import re
import threading
import time

from hub import FASES_G4
from kvp import KvpError

EJE = re.compile(r"\bA([1-6])\s+(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")
FASES_V = {0: "LIBRE", 1: "EN_POSICION", 2: "MOVIENDO", 3: "APILANDO", 9: "ERROR"}


def leer_ejes(texto):
    """[A1..A6] en grados, o None si el texto no trae los seis."""
    d = {int(n): float(v) for n, v in EJE.findall(texto)}
    return [d[i] for i in range(1, 7)] if all(i in d for i in range(1, 7)) else None


class Telemetria(threading.Thread):
    def __init__(self, kvp, hub, modo, hz=4.0, espera_error=3.0, espera_ejes=10.0):
        super().__init__(daemon=True)
        self.kvp, self.hub, self.modo = kvp, hub, modo
        self.periodo, self.espera_error, self.espera_ejes = 1.0 / hz, espera_error, espera_ejes
        self.fallos_ejes = 0
        self.proximo_ejes = 0.0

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
                        self.fallos_ejes += 1
                        if self.fallos_ejes >= 3:
                            self.proximo_ejes = time.monotonic() + self.espera_ejes
                            self.fallos_ejes = 0
                    else:
                        self.fallos_ejes = 0
                self.hub.robot(True, ejes if ejes is not None else self.hub.ejes, estado_g4, fase)
                time.sleep(self.periodo)
            except (KvpError, ValueError):
                self.hub.robot(False)
                time.sleep(self.espera_error)
            except Exception as e:
                print(f"telemetría: {e!r}", flush=True)
                time.sleep(self.espera_error)
