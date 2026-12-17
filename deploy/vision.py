"""pbl-vision: pasarela de visión y, cuando ya escucha, HALCON con el programa de la inspección.

HALCON tiene licencia y no puede ir dentro: tiene que estar instalado en este PC.
"""

import logging
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from lanzador import arrancar
from src.vision_gw.pasarela import PasarelaVision

log = logging.getLogger("halcon")

EXE = ".exe" if os.name == "nt" else ""


def buscar_hdevelop(indicado):
    """Ruta de HDevelop: la de config.ini, la de HALCONROOT, la del PATH o la carpeta normal de Windows."""
    if indicado:
        return indicado if Path(indicado).is_file() else None
    raiz, arq = os.environ.get("HALCONROOT"), os.environ.get("HALCONARCH")
    if raiz and arq and (Path(raiz) / "bin" / arq / ("hdevelop" + EXE)).is_file():
        return str(Path(raiz) / "bin" / arq / ("hdevelop" + EXE))
    if shutil.which("hdevelop"):
        return shutil.which("hdevelop")
    candidatos = []
    for base in (os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA") and os.environ["LOCALAPPDATA"] + "\\Programs"):
        if os.name == "nt" and base:
            candidatos += Path(base, "MVTec").glob("HALCON-*/bin/x64-win64/hdevelop.exe")
    return str(sorted(candidatos)[-1]) if candidatos else None  # la versión más nueva


def entorno_halcon(carpeta):
    """Entorno para HALCON: dónde está el proyecto, y sin las bibliotecas que PyInstaller pone para este programa."""
    entorno = {**os.environ, "VISION_DIR": str(carpeta), "VISION_CONFIG": str(carpeta / "config" / "vision.json")}
    if getattr(sys, "frozen", False):
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        else:
            original = entorno.pop("LD_LIBRARY_PATH_ORIG", None)
            entorno.pop("LD_LIBRARY_PATH", None)
            if original:
                entorno["LD_LIBRARY_PATH"] = original
    return entorno


def abrir_halcon(cfg):
    programa = Path(cfg["halcon"]["program"]).resolve()
    hdevelop = buscar_hdevelop(cfg.get("halcon", "executable", fallback=""))
    if hdevelop is None or not programa.is_file():
        log.error("HALCON no se abre solo: %s. La pasarela sigue en marcha; se puede abrir a mano.",
                  "falta %s" % programa if hdevelop else "no se encuentra HDevelop (poner su ruta en [halcon] executable)")
        return
    try:
        subprocess.Popen([hdevelop, "-run", str(programa)], env=entorno_halcon(programa.parent.parent),
                         cwd=programa.parent.parent)
        log.info("HALCON abierto: %s -run %s", hdevelop, programa)
    except OSError as e:
        log.error("No se pudo abrir HALCON: %s. La pasarela sigue en marcha.", e)


def programa(cfg):
    pasarela = PasarelaVision(cfg)
    if cfg.getboolean("halcon", "start"):
        espera = threading.Timer(1.0, abrir_halcon, (cfg,))  # la pasarela ya escucha cuando HALCON conecta
        espera.daemon = True
        espera.start()
    try:
        pasarela.ejecutar()
    finally:
        pasarela.detener()


if __name__ == "__main__":
    arrancar("pbl-vision", programa)
