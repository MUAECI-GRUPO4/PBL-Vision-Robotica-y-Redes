#!/usr/bin/env python3
"""Prueba automática de hdevelop/prueba_manual.hdev con entrada por guion y la captura real como cámara."""
import json, os, re, shutil, subprocess, sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
D = RAIZ / "tests" / "salida" / "manual"
shutil.rmtree(D, ignore_errors=True)
D.mkdir(parents=True)
cfg = json.loads((RAIZ / "config" / "vision.json").read_text(encoding="utf-8"))
cfg["manual"] = {"entrada": "guion", "guion": "c,c,n,c,s", "carpeta_capturas": str(D / "capturas"), "imagenes": ""}
cfg["camara"]["modo"], cfg["camara"]["fichero"] = "archivo", str(RAIZ / "img_real" / "vista_real.png")
cfg["ejecucion"]["visualizar"] = 0
cfg["log"]["carpeta"] = str(D / "logs")
(D / "vision.json").write_text(json.dumps(cfg), encoding="utf-8")
env = {**os.environ, "VISION_DIR": str(RAIZ), "VISION_CONFIG": str(D / "vision.json")}
subprocess.run(["hrun", "-P", "-b", str(RAIZ / "hdevelop" / "prueba_manual.hdev")], env=env, timeout=240,
               stdout=open(D / "halcon.txt", "w"), stderr=subprocess.STDOUT)
log = "".join(f.read_text(encoding="utf-8") for f in (D / "logs").glob("manual_*.log"))
errores = []
caps = sorted((D / "capturas").glob("*.png"))
if len(caps) != 3:
    errores.append(f"capturas guardadas {len(caps)}, esperadas 3")
if len(re.findall(r"captura \d+: 00=0\.99 01=0\.00 serie=\[038105243\]", log)) != 3:
    errores.append("faltan las 3 lecturas 00=0.99 / serie 038105243")
if "acumulado: FALTA_01" not in log or "pieza nueva" not in log or "prueba manual terminada" not in log:
    errores.append("falta acumulado FALTA_01, pieza nueva o fin")
# segunda pasada: sin cámara, leyendo las capturas guardadas en la primera
cfg["manual"] = {"entrada": "guion", "guion": "c,c,c,c,s", "carpeta_capturas": str(D / "no_usar"), "imagenes": str(D / "capturas")}
cfg["camara"]["modo"] = "gige"   # no debe intentar abrir la cámara
cfg["log"]["carpeta"] = str(D / "logs_carpeta")
(D / "vision.json").write_text(json.dumps(cfg), encoding="utf-8")
subprocess.run(["hrun", "-P", "-b", str(RAIZ / "hdevelop" / "prueba_manual.hdev")], env=env, timeout=240,
               stdout=open(D / "halcon_carpeta.txt", "w"), stderr=subprocess.STDOUT)
log = "".join(f.read_text(encoding="utf-8") for f in (D / "logs_carpeta").glob("manual_*.log"))
leidas = re.findall(r"serie=\[038105243\].*?-> (\S+\.png)", log)
if len(leidas) != 4 or len(set(leidas)) != 3 or leidas[3] != leidas[0]:
    errores.append(f"modo carpeta: se esperaban 3 imágenes y vuelta a la primera, leídas {leidas}")
if (D / "no_usar").exists() or "ERROR" in log:
    errores.append("modo carpeta: copia las imágenes o registra errores")
print("PASS" if not errores else "FAIL " + "; ".join(errores))
sys.exit(1 if errores else 0)
