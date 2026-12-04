#!/usr/bin/env python3
"""Prueba del modo g4pbl2 del puente contra kvp_falso.py --modo g4pbl2. Sale 1 si algo falla."""
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

AQUI = str(Path(__file__).resolve().parent)
RAIZ = Path(AQUI).parent.parent
SERVIDOR = str(RAIZ / "src" / "server")
SIMS = str(RAIZ / "src" / "sims")
fallos = []


def check(nombre, cond):
    print(("PASS " if cond else "FAIL ") + nombre)
    if not cond:
        fallos.append(nombre)


def sesion(extra_falso, puerto_kvp, puerto_puente, escenario):
    procs = [subprocess.Popen([sys.executable, f"{SIMS}/kvp_falso.py", "--modo", "g4pbl2", "--puerto", str(puerto_kvp),
                               "--t-pick", "1.6", "--t-giro", "0.4", "--t-apilar", "0.5", *extra_falso],
                              stdout=subprocess.DEVNULL)]
    time.sleep(0.5)
    procs.append(subprocess.Popen([sys.executable, SERVIDOR, "--modo", "g4pbl2", "--puerto",
                                   str(puerto_puente), "--kvp-host", "127.0.0.1", "--kvp-puerto", str(puerto_kvp)],
                                  stdout=subprocess.DEVNULL))
    time.sleep(0.5)
    try:
        s = socket.create_connection(("127.0.0.1", puerto_puente), timeout=5)
        f = s.makefile("rwb")
        seq = [0]

        def pet(t, **kw):
            seq[0] += 1
            f.write((json.dumps({"t": t, "seq": seq[0], "ts": "x", **kw}) + "\n").encode())
            f.flush()
            r = json.loads(f.readline())
            assert r["re"] == seq[0], r
            return r

        def espera(cond, n=60):
            for _ in range(n):
                e = pet("get_estado")
                if cond(e):
                    return e
                time.sleep(0.15)
            return e

        escenario(pet, espera)
    finally:
        for p in procs:
            p.terminate()


def normal(pet, espera):
    check("cmd antes de presentar la pieza -> nak no_listo", pet("cmd", cmd="ROTAR", grados=15.0).get("motivo") == "no_listo")
    e = espera(lambda e: e["fase"] == "EN_POSICION")
    check("EN_POSICION, ciclo 1", e["fase"] == "EN_POSICION" and e["ciclo"] == 1 and e["angulo"] == 0.0)
    check("giro distinto de 15 -> nak parametro", pet("cmd", cmd="ROTAR", grados=30.0).get("motivo") == "parametro")
    r = pet("cmd", cmd="ROTAR", grados=15.0)
    rseq = r["re"]
    check("ROTAR 15 ack", r["t"] == "ack")
    check("otra orden con giro en curso -> nak ocupado", pet("cmd", cmd="ROTAR", grados=15.0).get("motivo") == "ocupado")
    e = espera(lambda e: e["seq_hecho"] == rseq)
    check("giro terminado: EN_POSICION, seq_hecho y 15 grados",
          e["seq_hecho"] == rseq and e["fase"] == "EN_POSICION" and e["angulo"] == 15.0 and e["ciclo"] == 1)
    r = pet("cmd", cmd="ROTAR", grados=15.0)
    espera(lambda e: e["seq_hecho"] == r["re"])
    e = pet("get_estado")
    check("segundo giro: 30 grados acumulados, mismo ciclo", e["angulo"] == 30.0 and e["ciclo"] == 1)
    a = pet("cmd", cmd="APILAR", clase=2, clase_txt="X")
    aseq = a["re"]
    check("APILAR ack", a["t"] == "ack")
    e = espera(lambda e: e["seq_hecho"] == aseq)
    check("APILAR terminado (robot pone 0)", e["seq_hecho"] == aseq)
    e = espera(lambda e: e["fase"] == "EN_POSICION" and e["ciclo"] == 2)
    check("pieza nueva: ciclo 2, ángulo 0", e["ciclo"] == 2 and e["angulo"] == 0.0)


def sin_cero(pet, espera):
    espera(lambda e: e["fase"] == "EN_POSICION")
    a = pet("cmd", cmd="APILAR", clase=0, clase_txt="OK")
    aseq = a["re"]
    e = espera(lambda e: e["seq_hecho"] == aseq)
    check("KRL actual (sin 0 al acabar la fase C): se detecta al presentar la pieza siguiente",
          e["seq_hecho"] == aseq and e["ciclo"] == 2)


sys.path.insert(0, SERVIDOR)
import vcp


class Dic(dict):
    leer = dict.__getitem__
    escribir = dict.__setitem__


for clase, valor in ((0, 3), (2, 4), (9, 4)):
    k = Dic(ESTADO_G4="1")
    vcp.PuenteG4(k, var_clase="").manejar({"t": "cmd", "seq": 1, "cmd": "APILAR", "clase": clase})
    check(f"clase {clase} -> ESTADO_G4={valor}", k["ESTADO_G4"] == valor)

sesion([], 7200, 5800, normal)
sesion(["--sin-cero-fase-c"], 7201, 5801, sin_cero)
sys.exit(1 if fallos else 0)
