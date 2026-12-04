#!/usr/bin/env python3
"""Lee los puntos enseñados del KRL (.dat) y calcula los ejes de cada uno con la cinemática del modelo 3D.

Uso: tools/krl_a_puntos.py [G4PBL2_Reviewed.dat]
Salida: src/sims/puntos_krl.json (robot falso: ejes de cada punto y de cada nivel de las pilas) y src/server/web/puntos_krl.js
(escena 3D: brida, eje de la herramienta y punta de la pinza en el mundo de la escena), para que todo salga de los mismos puntos.
Puntos E6POS en mm y grados en $ROBROOT, TOOL_NO 1 = brida ($TOOL nulo en el KRC4 real).
"""
import argparse
import json
import re
from pathlib import Path

import numpy as np

from cinematica_kr import e6pos_de_ejes, error_pose, fk, ik, pose_a_matriz, signos_de_t

RAIZ = Path(__file__).resolve().parent.parent
HOME_EJES = [2.18221402, -89.4956360, 90.9079742, 0.448153496, 88.1418839, -103.341240]  # XHOME leído del KRC4 el 3/12


def leer_dat(ruta):
    pts = {}
    for m in re.finditer(r"DECL E6POS (\w+)=\{([^}]*)\}", Path(ruta).read_text(encoding="utf-8", errors="replace")):
        d = {k: float(v) for k, v in re.findall(r"\b([XYZABC]|S|T) (-?[\d.]+)", m.group(2))}
        pts[m.group(1)] = d
    return pts


def semillas():
    for a1 in range(-150, 151, 30):
        for a2 in (-100, -60, -30):
            for a3 in (40, 80, 120):
                for a4 in (-120, -40, 0, 40, 120):
                    for a5 in (30, 70, 100):
                        for a6 in (-90, 90):
                            yield [a1, a2, a3, a4, a5, a6]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dat", nargs="?", default=str(Path.home() / "Downloads" / "G4PBL2_Reviewed" / "G4PBL2_Reviewed.dat"))
    ap.add_argument("-o", "--salida", default=str(RAIZ.parent / "src" / "sims" / "puntos_krl.json"))
    a = ap.parse_args()
    puntos = leer_dat(a.dat)
    sal = {"origen": Path(a.dat).name, "tcp": "brida (Tool[1] nulo)", "paso_pila_mm": 40.0, "home_ejes": HOME_EJES, "puntos": {}}
    rng = np.random.default_rng(1)
    for nombre, d in puntos.items():
        obj = pose_a_matriz(d["X"], d["Y"], d["Z"], d["A"], d["B"], d["C"])
        sg = signos_de_t(int(d["T"]))
        sem = list(semillas())
        rng.shuffle(sem)
        r = ik(obj, sem[:600], sg)
        if r is None:
            print("SIN SOLUCIÓN", nombre)
            continue
        err, q = r
        sal["puntos"][nombre.lower()] = {
            "pos_mm": [d["X"], d["Y"], d["Z"]], "abc": [d["A"], d["B"], d["C"]], "s": int(d["S"]), "t": int(d["T"]),
            "ejes": [round(float(x), 2) for x in q], "err_mm": round(float(err) * 1000, 3),
            "z_herramienta": [round(float(x), 5) for x in obj[:3, 2]],
        }
        print(f"{nombre:22s} ejes={np.round(q, 1)}  error={err * 1000:.3f} mm")
    PASO, APROX, PUNTA = 40.0, 10.0, 0.257
    pilas = {}
    for clase in ("good", "bad"):
        o = puntos[f"XPLACE_{clase.upper()}_ORIGINAL"]
        sg = signos_de_t(int(o["T"]))
        previo = sal["puntos"][f"xplace_{clase}_original"]["ejes"]
        niveles = []
        for n in range(10):
            par = []
            for dz in (APROX, 0.0):
                obj = pose_a_matriz(o["X"], o["Y"], o["Z"] + n * PASO + dz, o["A"], o["B"], o["C"])
                r = ik(obj, [previo], sg) or ik(obj, list(semillas())[::7][:300], sg)
                par.append([round(float(x), 2) for x in r[1]])
                previo = par[-1]
            niveles.append({"aprox": par[0], "pon": par[1]})
        pilas[clase] = niveles
    sal["pilas"] = pilas
    Path(a.salida).write_text(json.dumps(sal, indent=1) + "\n", encoding="utf-8")
    mundo = {}
    for nombre, p in sal["puntos"].items():
        x, y, z = p["pos_mm"]
        eje = p["z_herramienta"]
        brida = [-y / 1000, x / 1000, z / 1000]
        eje_m = [-eje[1], eje[0], eje[2]]
        mundo[nombre] = {"brida": [round(v, 4) for v in brida], "eje": [round(v, 4) for v in eje_m],
                         "punta": [round(brida[i] + PUNTA * eje_m[i], 4) for i in range(3)]}
    js = RAIZ.parent / "src" / "server" / "web" / "puntos_krl.js"
    js.write_text("// generado por tools/krl_a_puntos.py desde " + sal["origen"] + ": no editar a mano\n"
                  "// mundo de la escena = (-Y_KUKA, X_KUKA, Z) en metros; punta = brida + 0.257 m por el eje Z de la herramienta\n"
                  "export const PUNTOS = " + json.dumps(mundo, indent=1) + ";\nexport const PASO_PILA = " + str(PASO / 1000) + ";\n", encoding="utf-8")
    print("escrito", a.salida, "y", js)


if __name__ == "__main__":
    main()
