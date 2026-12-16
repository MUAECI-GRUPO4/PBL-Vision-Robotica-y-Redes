#!/usr/bin/env python3
"""Prueba los paquetes ya construidos como se van a usar: descomprimir, certificados, config.ini y arrancar los tres.

    OUT=build/pki bash src/pki/generar_todo.sh
    python deploy/probar.py build/pki/nodos

Todo en un equipo, con TLS. Son falsos el robot (src/sims/kvp_falso.py) y HDevelop: un guion que comprueba cómo lo
abre pbl-vision y hace de HALCON con src/sims/halcon_falso.py. Sale 1 si algo falla.
"""

import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DIST = RAIZ / "dist"
EXE = ".exe" if os.name == "nt" else ""
CERT = {"vision": "pasarela_v", "robot": "pasarela_r", "servidor": "servidor"}
fallos = []


def check(nombre, cond, detalle=""):
    print(("PASS " if cond else "FAIL ") + nombre + ("" if cond else "  " + str(detalle)), flush=True)
    if not cond:
        fallos.append(nombre)


def libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def cambiar(ini, **valores):
    """Cambia claves de un config.ini sin tocar el resto, como a mano."""
    lineas = ini.read_text(encoding="utf-8").splitlines()
    for clave, valor in valores.items():
        n = [i for i, linea in enumerate(lineas) if linea.split("=")[0].strip() == clave]
        assert len(n) == 1, (ini, clave)
        lineas[n[0]] = "%s = %s" % (clave, valor)
    ini.write_text("\n".join(lineas) + "\n", encoding="utf-8")


def hdevelop_falso(tmp):
    vistas = tmp / "vistas"
    vistas.mkdir()
    for n in range(24):
        (vistas / ("t_%02d.jpg" % n)).write_bytes(b"\xff\xd8\xff\xe0" + os.urandom(43000))
    guion = tmp / "guion.py"
    guion.write_text("""import json, os, subprocess, sys
from pathlib import Path
base = Path(os.environ["VISION_DIR"])
cfg = json.loads(Path(os.environ["VISION_CONFIG"]).read_text(encoding="utf-8"))
assert sys.argv[1] == "-run" and Path(sys.argv[2]).is_file() and (base / "modelos").is_dir(), sys.argv
r = subprocess.run([sys.executable, %r, "--puente", "127.0.0.1:" + sys.argv[3], "--imagenes", str(base / cfg["imagenes"]["carpeta"]),
                    "--vistas", %r, "--prefijo", "t"])
Path(%r).write_text(str(r.returncode))
""" % (str(RAIZ / "src" / "sims" / "halcon_falso.py"), str(vistas), str(tmp / "halcon.txt")), encoding="utf-8")
    puerto = libre()
    if os.name == "nt":
        falso = tmp / "hdevelop.bat"
        falso.write_text('@"%s" "%s" %%* %d\r\n' % (sys.executable, guion, puerto))
    else:
        falso = tmp / "hdevelop"
        falso.write_text('#!/bin/sh\nexec "%s" "%s" "$@" %d\n' % (sys.executable, guion, puerto))
        falso.chmod(0o755)
    return falso, puerto


def main():
    certs = Path(sys.argv[1]).resolve()
    tmp = Path(tempfile.mkdtemp(prefix="pbl prueba "))  # con un espacio: en Windows es lo normal
    for paquete in list(DIST.glob("*.zip")) + list(DIST.glob("*.tar.gz")):
        shutil.unpack_archive(paquete, tmp, **({} if paquete.suffix == ".zip" else {"filter": "data"}))
    nodo = {n: tmp / ("pbl-" + n) for n in CERT}

    def ejecutar(n, espera=60):
        r = subprocess.run([str(nodo[n] / ("pbl-" + n + EXE))], capture_output=True, stdin=subprocess.DEVNULL, timeout=espera, cwd=tmp)
        return r.returncode, r.stdout.decode(errors="replace")

    for n in CERT:
        if n != "servidor":
            cod, txt = ejecutar(n)
            check("%s: sin rellenar config.ini lo dice" % n, cod == 1 and "server_host" in txt, (cod, txt))
            cambiar(nodo[n] / "config.ini", server_host="127.0.0.1")
    kvp, pv, pr, web = libre(), libre(), libre(), libre()
    falso, p_halcon = hdevelop_falso(tmp)
    cambiar(nodo["robot"] / "config.ini", kvp_host="127.0.0.1", kvp_port=kvp, port_robot=pr)
    cambiar(nodo["vision"] / "config.ini", port_vision=pv, local_port=p_halcon, executable=falso)
    cambiar(nodo["servidor"] / "config.ini", port_vision=pv, port_robot=pr, port=web, bind="127.0.0.1", host="127.0.0.1")
    for n, cert in CERT.items():
        cod, txt = ejecutar(n)
        check("%s: sin certificados lo dice" % n, cod == 1 and "Faltan certificados" in txt, (cod, txt))
        for f in (certs / cert).iterdir():
            shutil.copy2(f, nodo[n] / "certs")

    def estado():
        c = http.client.HTTPConnection("127.0.0.1", web, timeout=5)
        c.request("GET", "/api/estado")
        return json.loads(c.getresponse().read())

    def pedir(ruta):
        c = http.client.HTTPConnection("127.0.0.1", web, timeout=5)
        c.request("GET", ruta)
        r = c.getresponse()
        return r.status, r.read()

    def esperar(cond, segundos):
        fin = time.monotonic() + segundos
        while time.monotonic() < fin:
            try:
                if cond():
                    return True
            except (OSError, ValueError, TypeError, KeyError):
                pass
            time.sleep(0.5)
        return False

    procs = [subprocess.Popen([sys.executable, str(RAIZ / "src" / "sims" / "kvp_falso.py"), "--modo", "g4pbl2", "--puerto", str(kvp),
                               "--t-pick", "0.5", "--t-giro", "0.2", "--t-apilar", "0.5"], stdout=subprocess.DEVNULL)]
    salida = {}
    try:
        for n in ("servidor", "robot", "vision"):
            salida[n] = open(tmp / (n + ".txt"), "wb")
            procs.append(subprocess.Popen([str(nodo[n] / ("pbl-" + n + EXE))], stdout=salida[n], stderr=subprocess.STDOUT,
                                          stdin=subprocess.DEVNULL, cwd=tmp))
            if n == "servidor":
                check("servidor: la web responde", esperar(lambda: pedir("/")[0] == 200, 40))
        check("los dos conductos con TLS 1.3", esperar(lambda: all(
            e["tls"]["version"] == "TLSv1.3" for e in estado()["conductos"]["enlaces"].values()), 40))
        check("los ejes del robot llegan a la web", esperar(lambda: estado()["enlace"]["robot"] and len(estado()["ejes"]) == 6, 20))
        check("pbl-vision abre HALCON y la pieza termina", esperar((tmp / "halcon.txt").is_file, 120)
              and (tmp / "halcon.txt").read_text() == "0")
        check("la web cuenta la pieza", esperar(lambda: estado()["kpi"]["piezas"] == 1, 10))
        fotos = sorted((nodo["vision"] / "halcon" / "imagenes").glob("*.jpg"))
        iguales = sum(pedir("/img/" + f.name) == (200, f.read_bytes()) for f in fotos)
        check("las 24 fotos llegan iguales", len(fotos) == 24 and iguales == 24, (len(fotos), iguales))
        check("la web sirve la página y el modelo 3D", all(pedir(r)[0] == 200 for r in ("/app.js", "/kr16/kr16_2.urdf")))
        check("calibración del disco leída", estado()["disco"] is not None)
        cod, txt = ejecutar("servidor")
        check("servidor: un segundo arranque avisa del puerto ocupado", cod == 1 and "ERROR" in txt, (cod, txt[-600:]))
        check("cada uno deja su registro", all((nodo[n] / "logs" / ("pbl-%s.log" % n)).stat().st_size for n in CERT))
    finally:
        for p in procs:
            if os.name == "nt":  # el .exe de un fichero son dos procesos
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
            else:
                p.terminate()
        for p in procs:
            p.wait(15)
        for f in salida.values():
            f.close()
    if fallos:
        for n in salida:
            print("----- %s\n%s" % (n, (tmp / (n + ".txt")).read_text(encoding="utf-8", errors="replace")[-3000:]))
    shutil.rmtree(tmp, ignore_errors=True)
    print("RESULTADO:", "FALLOS %d" % len(fallos) if fallos else "todo PASS")
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
