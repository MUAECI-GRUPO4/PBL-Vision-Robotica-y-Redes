#!/usr/bin/env python3
"""Construye los tres ejecutables para el sistema en el que se lanza y deja una carpeta lista por equipo.

    pip install -r deploy/requirements.txt
    python deploy/construir.py            ->  dist/pbl-vision/, dist/pbl-robot/, dist/pbl-servidor/ y sus .zip

PyInstaller no construye para otro sistema: el .exe se hace en Windows y el de Linux en Linux. Los dos salen
solos de .github/workflows/ejecutables.yml.
"""

import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

DEPLOY = Path(__file__).resolve().parent
RAIZ = DEPLOY.parent
DIST = RAIZ / "dist"
RAMA_VISION = "origin/pbl1/vision-final"  # el programa de HALCON, mientras no esté en main
EXE = ".exe" if os.name == "nt" else ""


def ejecutable(nodo):
    nombre = "pbl-" + nodo
    orden = [sys.executable, "-m", "PyInstaller", "--onefile", "--console", "--noconfirm", "--clean", "--log-level", "WARN",
             "--name", nombre, "--distpath", str(DIST / nombre), "--workpath", str(RAIZ / "build"), "--specpath", str(RAIZ / "build")]
    for ruta in (DEPLOY, RAIZ, RAIZ / "src" / "server", RAIZ / "src" / "pki"):
        orden += ["--paths", str(ruta)]
    orden += ["--hidden-import", "tls_comun", "--hidden-import", "src.pki.tls_comun"]  # se importan al activar TLS
    if nodo == "servidor":
        orden += ["--add-data", "%s%ssrc/server/web" % (RAIZ / "src" / "server" / "web", os.pathsep)]
    subprocess.run(orden + [str(DEPLOY / (nodo + ".py"))], check=True, cwd=RAIZ)
    return DIST / nombre


def copiar_halcon(destino):
    """hdevelop/*.hdev, modelos/ y config/ de vision/, de esta rama o, si no está, de RAMA_VISION."""
    origen = RAIZ
    if not (RAIZ / "vision" / "hdevelop").is_dir():
        tar = subprocess.run(["git", "archive", RAMA_VISION, "vision/hdevelop", "vision/modelos", "vision/config"],
                             cwd=RAIZ, check=True, capture_output=True).stdout
        origen = RAIZ / "build" / "vision-final"
        shutil.rmtree(origen, ignore_errors=True)
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            t.extractall(origen, filter="data")
    vision = origen / "vision"
    (destino / "hdevelop").mkdir(parents=True)
    (destino / "imagenes").mkdir()  # HALCON no crea las carpetas donde escribe
    (destino / "logs").mkdir()
    for f in (vision / "hdevelop").glob("*.hdev"):
        shutil.copy2(f, destino / "hdevelop")
    shutil.copytree(vision / "modelos", destino / "modelos")
    return json.loads((vision / "config" / "vision.json").read_text(encoding="utf-8"))


def escribir_json(ruta, cfg):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    shutil.rmtree(DIST, ignore_errors=True)
    sistema = "windows" if os.name == "nt" else platform.system().lower()
    carpetas = {nodo: ejecutable(nodo) for nodo in ("vision", "robot", "servidor")}
    halcon = copiar_halcon(carpetas["vision"] / "halcon")
    escribir_json(carpetas["servidor"] / "vision.json", halcon)  # la web lee de aquí la calibración del disco
    halcon["camara"]["modo"] = "gige"  # cámara real, igual que vision/tools/preparar_demo.py
    halcon["manual"]["imagenes"] = ""
    escribir_json(carpetas["vision"] / "halcon" / "config" / "vision.json", halcon)
    for nodo, carpeta in carpetas.items():
        shutil.copy2(DEPLOY / "config" / (nodo + ".ini"), carpeta / "config.ini")
        shutil.copy2(DEPLOY / "README.md", carpeta / "LEEME.md")
        (carpeta / "certs").mkdir()
        (carpeta / "certs" / "AQUI_LOS_CERTIFICADOS.txt").write_text(
            "Copiar aquí los tres ficheros de la carpeta de este nodo (src/pki/generar_todo.sh). No compartir el .key.\n", encoding="utf-8")
        # tar.gz en Linux: un zip perdería el permiso de ejecución
        print(shutil.make_archive(str(DIST / ("%s-%s" % (carpeta.name, sistema))), "zip" if os.name == "nt" else "gztar",
                                  DIST, carpeta.name))


if __name__ == "__main__":
    main()
