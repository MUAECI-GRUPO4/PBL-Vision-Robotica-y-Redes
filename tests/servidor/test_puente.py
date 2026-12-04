#!/usr/bin/env python3
"""Prueba del puente contra kvp_falso.py: ciclo completo de una pieza. Sale 1 si algo falla."""
import json
import os
import socket
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(AQUI))
SERVIDOR = os.path.join(RAIZ, "src", "server")
SIMS = os.path.join(RAIZ, "src", "sims")
procs = [subprocess.Popen([sys.executable, os.path.join(SIMS, "kvp_falso.py"), "--puerto", "7100", "--t-pick", "1.5",
                           "--t-giro", "0.6", "--t-apilar", "0.6"], stdout=subprocess.DEVNULL),
         ]
time.sleep(0.5)
procs.append(subprocess.Popen([sys.executable, SERVIDOR, "--puerto", "5700",
                               "--kvp-host", "127.0.0.1", "--kvp-puerto", "7100"], stdout=subprocess.DEVNULL))
time.sleep(0.5)
s = socket.create_connection(("127.0.0.1", 5700), timeout=5)
f = s.makefile("rwb")
seq = 0


def pet(t, **kw):
    global seq
    seq += 1
    f.write((json.dumps({"t": t, "seq": seq, "ts": "x", **kw}) + "\n").encode())
    f.flush()
    r = json.loads(f.readline())
    assert r["re"] == seq, r
    return r


fallos = []


def check(nombre, cond):
    print(("PASS " if cond else "FAIL ") + nombre)
    if not cond:
        fallos.append(nombre)


try:
    check("hello v1", pet("hello", v=1, rol="vision")["ok"] is True)
    check("hello v2 rechazado", pet("hello", v=2)["ok"] is False)
    check("hb", pet("hb")["t"] == "hb_ok")
    check("cmd antes de EN_POSICION -> nak no_listo", pet("cmd", cmd="ROTAR", grados=30.0)["motivo"] == "no_listo")
    for _ in range(40):  # espera EN_POSICION con latido visto cambiar
        e = pet("get_estado")
        if e["fase"] == "EN_POSICION" and e["edad_ms"] < 1500:
            break
        time.sleep(0.2)
    check("EN_POSICION, ciclo 1, dato fresco", e["fase"] == "EN_POSICION" and e["ciclo"] == 1)
    check("cmd parámetro malo -> nak", pet("cmd", cmd="ROTAR", grados="x")["motivo"] == "parametro")
    r = pet("cmd", cmd="ROTAR", grados=30.0)
    rot_seq = r["re"]
    check("ROTAR ack", r["t"] == "ack")
    r2 = pet("cmd", cmd="ROTAR", grados=30.0)
    check("otro cmd nuevo mientras gira -> nak ocupado", r2.get("motivo") == "ocupado")
    for _ in range(40):
        e = pet("get_estado")
        if e["fase"] == "EN_POSICION" and e["seq_hecho"] == rot_seq:
            break
        time.sleep(0.2)
    check("ROTAR terminado: seq_hecho == seq y ángulo 30", e["seq_hecho"] == rot_seq and e["angulo"] == 30.0)
    # retransmisión: misma seq -> misma respuesta, sin repetir
    f.write((json.dumps({"t": "cmd", "seq": rot_seq, "ts": "x", "cmd": "ROTAR", "grados": 30.0}) + "\n").encode())
    f.flush()
    check("retransmisión devuelve el mismo ack", json.loads(f.readline())["t"] == "ack")
    time.sleep(0.8)
    e = pet("get_estado")
    check("retransmisión no gira otra vez (ángulo sigue 30)", e["angulo"] == 30.0)
    a = pet("cmd", cmd="APILAR", clase=0, clase_txt="OK")
    ap_seq = a["re"]
    check("APILAR ack", a["t"] == "ack")
    for _ in range(40):
        e = pet("get_estado")
        if e["seq_hecho"] == ap_seq:
            break
        time.sleep(0.2)
    check("APILAR terminado y pieza LIBRE", e["seq_hecho"] == ap_seq and e["fase"] in ("LIBRE", "EN_POSICION"))
    check("informativo pieza_fin -> ack", pet("pieza_fin", pieza="p1")["t"] == "ack")
    check("tipo desconocido -> nak", pet("xyz")["t"] == "nak")
    s.sendall(b"basura\n")
    check("línea basura no cierra la conexión", pet("hb")["t"] == "hb_ok")
    procs[0].terminate()
    time.sleep(0.3)
    e = pet("get_estado")
    check("KVP caído -> DESCONOCIDO", e["fase"] == "DESCONOCIDO")
finally:
    for p in procs:
        p.terminate()
sys.exit(1 if fallos else 0)
