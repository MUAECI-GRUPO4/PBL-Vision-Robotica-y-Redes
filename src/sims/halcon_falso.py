#!/usr/bin/env python3
"""HALCON falso: manda al puente (VCP/1) piezas completas con vistas reales ya grabadas.

Sirve para probar y enseñar la página web sin HALCON ni cámara. Hace de HALCON: guarda cada vista como
`<pieza>_<paso>.jpg` en la carpeta de imágenes (la misma que el puente sirve en /img), espera al robot (o a kvp_falso.py)
y manda hello, pieza_ini, imagen, cmd ROTAR, cmd APILAR y pieza_fin.

Uso: python3 src/sims/halcon_falso.py --imagenes DIR [--piezas 2] [--vistas DIR --prefijo 20261126-164154-001] [--disco FICHERO.jpg]
Con el puente en modo g4pbl2 contra kvp_falso.py --modo g4pbl2.
"""
import argparse
import json
import shutil
import socket
import time
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
VISTAS = 24


class Enlace:
    def __init__(self, host, puerto):
        self.f = socket.create_connection((host, puerto), timeout=10).makefile("rwb")
        self.seq = 0

    def pet(self, t, **campos):
        self.seq += 1
        msg = {"t": t, "seq": self.seq, "ts": datetime.now().isoformat(timespec="milliseconds"), **campos}
        self.f.write((json.dumps(msg) + "\n").encode("utf-8"))
        self.f.flush()
        r = json.loads(self.f.readline())
        assert r["re"] == self.seq, r
        return r

    def esperar(self, cond, timeout=30.0):
        fin = time.time() + timeout
        while time.time() < fin:
            e = self.pet("get_estado")
            if cond(e):
                return e
            time.sleep(0.1)
        raise TimeoutError("el robot no llegó al estado esperado")


def pieza(enl, n, clase, a):
    id_ = datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{n:03d}"
    inicio = datetime.now().isoformat(timespec="milliseconds")
    e = enl.esperar(lambda e: e["fase"] == "EN_POSICION")
    enl.pet("pieza_ini", pieza=id_, ciclo=e["ciclo"])
    imagenes = Path(a.imagenes)
    imagenes.mkdir(parents=True, exist_ok=True)
    for paso in range(VISTAS):
        e = enl.esperar(lambda e: e["fase"] == "EN_POSICION")
        fichero = imagenes / f"{id_}_{paso:02d}.jpg"
        shutil.copyfile(Path(a.vistas) / f"{a.prefijo}_{paso:02d}.jpg", fichero)
        con00, con01 = paso in range(2, 5), paso in range(9, 12)
        enl.pet("imagen", pieza=id_, paso=paso, angulo=e["angulo"], f00=0.9 if con00 else 0.0, f01=0.88 if con01 else 0.0,
                serie="038105243" if paso == 15 else "", coinc=9 if paso == 15 else 0, conf=0.99 if paso == 15 else 0.0,
                fichero=str(fichero), roi_r1=-1, roi_c1=-1, roi_r2=-1, roi_c2=-1, ancho=1280, alto=1024, ms=400)
        if paso < VISTAS - 1:
            c = enl.pet("cmd", pieza=id_, cmd="ROTAR", grados=15.0)
            assert c["t"] == "ack", c
            enl.esperar(lambda e, s=enl.seq: e["seq_hecho"] >= s)
            time.sleep(a.pausa)
    textos = {0: "OK", 2: "FALTA_01"}
    c = enl.pet("cmd", pieza=id_, cmd="APILAR", clase=clase, clase_txt=textos.get(clase, "NOK"))
    assert c["t"] == "ack", c
    disco = ""
    if a.disco:
        disco = str(imagenes / f"{id_}_disco.jpg")
        shutil.copyfile(a.disco, disco)
    enl.pet("pieza_fin", pieza=id_, ciclo=e["ciclo"], clase=clase, clase_txt=textos.get(clase, "NOK"),
            faltan="" if clase == 0 else "01", serie="038105243", conf=0.99, vistas=VISTAS, giro_total=345, ms=31000,
            ts_ini=inicio, ts_fin=datetime.now().isoformat(timespec="milliseconds"), disco=disco)
    enl.esperar(lambda e: e["fase"] in ("LIBRE", "EN_POSICION"))
    return id_


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--puente", default="127.0.0.1:5600")
    p.add_argument("--imagenes", required=True, help="carpeta que el puente sirve en /img (la misma que su --imagenes)")
    p.add_argument("--vistas", default=None, help="carpeta de las 24 vistas (def.: img_lab_2611/imagenes del repo o halcon/demo_vistas de la demo)")
    p.add_argument("--prefijo", default=None, help="las vistas son <prefijo>_00.jpg ... <prefijo>_23.jpg")
    p.add_argument("--disco", default=None, help="JPEG que se manda como disco final de HALCON (opcional)")
    p.add_argument("--piezas", type=int, default=1)
    p.add_argument("--clases", default="0,2", help="clase de cada pieza, en rotación")
    p.add_argument("--pausa", type=float, default=0.0, help="segundos extra entre vistas")
    a = p.parse_args()
    if a.vistas is None:
        repo = RAIZ / "vision" / "img_lab_2611" / "imagenes"
        a.vistas, a.prefijo = (str(repo), a.prefijo or "20261126-164154-001") if repo.exists() else (str(RAIZ / "halcon" / "demo_vistas"), a.prefijo or "vista")
    a.prefijo = a.prefijo or "20261126-164154-001"
    host, puerto = a.puente.rsplit(":", 1)
    enl = Enlace(host, int(puerto))
    assert enl.pet("hello", v=1, rol="vision", prog="halcon_falso/1.0", sesion=datetime.now().strftime("%Y%m%d-%H%M%S"))["ok"]
    clases = [int(c) for c in a.clases.split(",")]
    for n in range(1, a.piezas + 1):
        print("pieza", pieza(enl, n, clases[(n - 1) % len(clases)], a), flush=True)


if __name__ == "__main__":
    main()
