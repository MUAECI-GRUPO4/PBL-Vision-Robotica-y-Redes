#!/usr/bin/env python3
"""KukaVarProxy falso + robot simulado que hace lo mismo que G4_VISION.src.

Sirve para probar HALCON + puente sin robot. Habla el mismo formato que kvp.py
(sin verificar contra un robot real: probar el cliente contra esto solo demuestra
que cliente y falso coinciden entre sí).
"""
import argparse
import json
import os
import socketserver
import struct
import threading
import time

VARS = {"V_FASE": "0", "V_CICLO": "0", "V_SEQ_HECHO": "0", "V_ANGULO": "0.0", "V_LATIDO": "0",
        "V_CMD": "0", "V_GRADOS": "0.0", "V_CLASE": "0", "V_CMD_SEQ": "0"}
lock = threading.Lock()
RUTA_PUNTOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "puntos_krl.json")
KRL = json.load(open(RUTA_PUNTOS, encoding="utf-8")) if os.path.isfile(RUTA_PUNTOS) else None
P = {k: v["ejes"] for k, v in KRL["puntos"].items()} if KRL else {}
HOME_G4 = KRL["home_ejes"] if KRL else None


def get(n):
    with lock:
        return VARS[n]


def put(n, v):
    with lock:
        VARS[n] = str(v)


def robot(t_pick, t_giro, t_apilar):
    def espera(seg):
        fin = time.time() + seg
        while time.time() < fin:
            time.sleep(0.2)
            put("V_LATIDO", int(get("V_LATIDO")) + 1)
    ultima = int(get("V_CMD_SEQ"))
    put("V_SEQ_HECHO", ultima)
    while True:
        put("V_FASE", 0)
        put("V_ANGULO", 0.0)
        espera(t_pick)
        put("V_CICLO", int(get("V_CICLO")) + 1)
        put("V_FASE", 1)
        apilada = False
        while not apilada:
            espera(0.2)
            if int(get("V_CMD_SEQ")) == ultima:
                continue
            ultima = int(get("V_CMD_SEQ"))
            cmd, grados = int(get("V_CMD")), float(get("V_GRADOS"))
            if cmd == 1:
                put("V_FASE", 2)
                espera(t_giro)
                put("V_ANGULO", float(get("V_ANGULO")) + grados)
                put("V_FASE", 1)
                put("V_SEQ_HECHO", ultima)
            elif cmd == 2:
                put("V_FASE", 3)
                espera(t_apilar)
                put("V_FASE", 0)
                put("V_ANGULO", 0.0)
                put("V_SEQ_HECHO", ultima)
                apilada = True
            else:
                put("V_FASE", 9)


def mover(destino, dur):
    """PTP síncrono: interpola los 6 ejes (con arranque y frenada suaves) desde donde estén hasta `destino` en `dur` s."""
    with lock:
        ini = list(EJES)
    n = max(1, int(dur / 0.02))
    for k in range(1, n + 1):
        t = k / n
        s = t * t * (3 - 2 * t)
        with lock:
            for i in range(6):
                nuevo = ini[i] + (destino[i] - ini[i]) * s
                VEL[i] = (nuevo - EJES[i]) / 0.02
                EJES[i] = nuevo
        time.sleep(0.02)
    with lock:
        for i in range(6):
            VEL[i] = 0.0


def robot_g4(t_pick, t_giro, t_apilar, fase_c_cero):
    """Imita G4PBL2_Reviewed.src con los puntos enseñados (puntos_krl.json):
    ESTADO_G4 0 -> pieza (1) -> [2: gira A6 15°, 1]* -> 3 (buena) o 4 (mala): apilar -> (0 si fase_c_cero)."""
    put("ESTADO_G4", 0)
    contador = {"good": 0, "bad": 0}
    while True:
        a = t_pick                         # fase A: HOME -> aprox -> pieza (agarra) -> aprox -> home_cam -> cam_init
        mover(P["xp_aprox_pieza"], 0.25 * a)
        mover(P["xp_pieza"], 0.15 * a)
        time.sleep(0.1 * a)
        mover(P["xp_aprox_pieza"], 0.15 * a)
        mover(P["xp_home_cam"], 0.2 * a)
        mover(P["xp_cam_init"], 0.15 * a)
        put("ESTADO_G4", 1)
        while True:                        # RotationPhase: WAIT FOR ESTADO_G4 <> 1
            while get("ESTADO_G4") == "1":
                time.sleep(0.05)
            e = get("ESTADO_G4")
            if e == "2":
                with lock:
                    d = list(EJES)
                d[5] += 15.0               # RotatePart: PTP_REL {A6 15}
                mover(d, t_giro)
                put("ESTADO_G4", 1)
            elif e in ("3", "4"):
                break
            else:
                return                     # valor inesperado: el KRL hace HALT
        clase = "good" if e == "3" else "bad"
        niv = KRL["pilas"][clase][contador[clase] % len(KRL["pilas"][clase])]
        contador[clase] += 1
        b = t_apilar                       # fase C: HOME -> aprox_place_home -> place_home -> pila (baja, suelta, sube)
        mover(HOME_G4, 0.15 * b)
        mover(P["xaprox_place_home"], 0.2 * b)
        mover(P["xplace_home"], 0.15 * b)
        mover(niv["aprox"], 0.2 * b)
        mover(niv["pon"], 0.1 * b)
        time.sleep(0.05 * b)
        mover(niv["aprox"], 0.1 * b)
        if fase_c_cero:
            put("ESTADO_G4", 0)            # el KRL pone 0 antes de LeavePlaceArea
        mover(P["xplace_home"], 0.1 * b)
        mover(P["xaprox_place_home"], 0.1 * b)
        mover(HOME_G4, 0.1 * b)


HOME = [0.0, -90.0, 90.0, 0.0, 90.0, 0.0]
EJES = list(HOME)
POSES = {"pick": [104.7, -67.9, 76.9, 0.0, 81.0], "camara": [112.5, -66.8, 66.8, 0.0, 0.0],
         "ok": [-125.9, -60.9, 92.2, 0.0, 58.6], "nok": [-138.7, -60.9, 92.3, 0.0, 58.6]}


def fase_actual():
    """(fase 0 coger, 1 delante de la cámara, 2 girando, 3 apilando, clase) con la variable que use este modo."""
    with lock:
        if "ESTADO_G4" in VARS:
            e = int(VARS["ESTADO_G4"])
            return min(e, 3), (0 if e == 3 else 1)
        return int(VARS["V_FASE"]), int(VARS["V_CLASE"])


VEL = [0.0] * 6


def simular_ejes(vel=45.0, paso=0.02):
    """Mueve EJES (A1..A6, grados) hacia la pose de la fase actual a `vel` grados/s por eje; el giro suma 15 en A6."""
    a6, previa = 0.0, 0
    while True:
        fase, clase = fase_actual()
        if fase == 0:
            a6 = 0.0
        if fase == 2 and previa != 2:
            a6 += 15.0
        previa = fase
        pose = POSES["pick"] if fase == 0 else POSES["camara"] if fase in (1, 2) else POSES["ok" if clase == 0 else "nok"]
        objetivo = pose + [a6 if fase else 0.0]
        with lock:
            for i, o in enumerate(objetivo):
                d = max(-vel * paso, min(vel * paso, o - EJES[i]))
                EJES[i] += d
                VEL[i] = d / paso
        time.sleep(paso)


def axis_act():
    with lock:
        a = ", ".join(f"A{i + 1} {v:.4f}" for i, v in enumerate(EJES))
    return "{E6AXIS: " + a + ", E1 0.0000, E2 0.0000, E3 0.0000, E4 0.0000, E5 0.0000, E6 0.0000}"


def vel_act():
    with lock:
        return f"{max(abs(v) for v in VEL) / 45.0 * 0.5:.3f}"


SISTEMA = {"$AXIS_ACT": axis_act, "$VEL_ACT": vel_act, "$OV_PRO": lambda: "100"}


class H(socketserver.BaseRequestHandler):
    def leer(self, n):
        d = b""
        while len(d) < n:
            t = self.request.recv(n - len(d))
            if not t:
                raise OSError
            d += t
        return d

    def handle(self):
        try:
            while True:
                rid, n = struct.unpack(">HH", self.leer(4))
                c = self.leer(n)
                modo = c[0]
                ln = struct.unpack(">H", c[1:3])[0]
                nombre = c[3:3 + ln].decode()
                ok = nombre in VARS or nombre in SISTEMA
                if modo == 1 and ok and nombre in VARS:
                    lv = struct.unpack(">H", c[3 + ln:5 + ln])[0]
                    put(nombre, c[5 + ln:5 + ln + lv].decode())
                val = (SISTEMA[nombre]() if nombre in SISTEMA else get(nombre)).encode() if ok else b""
                cuerpo = bytes([modo]) + struct.pack(">H", len(val)) + val + bytes([0, 1, 1 if ok else 0])
                self.request.sendall(struct.pack(">HH", rid, len(cuerpo)) + cuerpo)
        except OSError:
            pass


class S(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--puerto", type=int, default=7000)
    p.add_argument("--t-pick", type=float, default=2.0)
    p.add_argument("--t-giro", type=float, default=2.0)
    p.add_argument("--t-apilar", type=float, default=2.0)
    p.add_argument("--modo", choices=["v", "g4pbl2"], default="v")
    p.add_argument("--sin-cero-fase-c", action="store_true",
                   help="modo g4pbl2: el robot NO pone ESTADO_G4=0 al acabar la fase C (como el KRL actual)")
    a = p.parse_args()
    if a.modo == "g4pbl2":
        if not KRL:
            raise SystemExit(f"falta {RUTA_PUNTOS}: generarlo con tools/krl_a_puntos.py")
        EJES[:] = HOME_G4
        VARS.clear()
        VARS.update({"ESTADO_G4": "0", "V_CLASE": "0"})
        threading.Thread(target=robot_g4, args=(a.t_pick, a.t_giro, a.t_apilar, not a.sin_cero_fase_c),
                         daemon=True).start()
    else:
        threading.Thread(target=robot, args=(a.t_pick, a.t_giro, a.t_apilar), daemon=True).start()
    if a.modo != "g4pbl2":
        threading.Thread(target=simular_ejes, daemon=True).start()
    print(f"KVP falso en {a.host}:{a.puerto}", flush=True)
    S((a.host, a.puerto), H).serve_forever()
