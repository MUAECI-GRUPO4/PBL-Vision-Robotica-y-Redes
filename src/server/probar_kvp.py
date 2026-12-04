#!/usr/bin/env python3
"""Lee una variable del robot a través de KukaVarProxy, sin HALCON ni puente.
Uso: python probar_kvp.py <IP_KRC4> [variable] [puerto]      (variable por defecto: ESTADO_G4)
"""
import sys

from kvp import Kvp, KvpError

if len(sys.argv) < 2:
    sys.exit(__doc__)
host = sys.argv[1]
var = sys.argv[2] if len(sys.argv) > 2 else "ESTADO_G4"
puerto = int(sys.argv[3]) if len(sys.argv) > 3 else 7000
try:
    print(f"{var} = {Kvp(host, puerto).leer(var)}   (KVP en {host}:{puerto} responde)")
except KvpError as e:
    print(f"FALLO: {e}")
    print("Mirar: IP del KRC4, KukaVarProxy arrancado, puerto 7000, firewall, y que la variable exista en $config.dat.")
    sys.exit(1)
