#!/usr/bin/env python3
"""Lee $AXIS_ACT del KRC4 (KukaVarProxy) e imprime el texto crudo y los 6 ejes. Uso: probar_ejes.py IP [puerto]"""
import sys

from kvp import Kvp
from telemetria import leer_ejes

crudo = Kvp(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 7000).leer("$AXIS_ACT")
print("respuesta cruda:", crudo)
ejes = leer_ejes(crudo)
print("ejes A1..A6 (grados):", ejes if ejes else "NO SE PUDO LEER: mandar la respuesta cruda para ajustar el lector")

k = Kvp(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 7000)
for nombre in ("$VEL_AXIS_ACT", "$VEL_ACT", "$OV_PRO"):
    try:
        print(nombre, "->", k.leer(nombre))
    except Exception as e:
        print(nombre, "-> no se pudo leer:", e)
