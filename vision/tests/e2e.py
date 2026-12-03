#!/usr/bin/env python3
"""Pruebas de extremo a extremo: simulador robot+módulo (Python) + programa HALCON (hrun).

Cada escenario arranca el simulador con unos fallos, ejecuta el programa HALCON con una
configuración propia (tiempos cortos; log, imágenes y cámara en tests/salida/e2e/<nombre>/) y
comprueba el resumen del simulador y el registro de HALCON.

Uso:  tests/e2e.py [--lista] [--informe FICHERO.md] [escenario ...]   (sin nombres: todos)
Salida: código 0 si todos los escenarios pasan.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "tests" / "salida" / "e2e"
PROGRAMA = RAIZ / "hdevelop" / "pbl_final_vision.hdev"
CONFIG_BASE = RAIZ / "config" / "vision.json"
PUERTO = 5620

# Tiempos del simulador: rápidos para que la batería no dure una hora.
SIM_RAPIDO = ["--t-pick", "0.3", "--t-giro-base", "0.1", "--t-giro-por-grado", "0.003", "--t-apilar", "0.3"]
# Ajustes de HALCON para pruebas: sondeo corto y sin ventana.
CFG_RAPIDA = {
    "tiempos.poll_s": 0.1, "red.t_resp_s": 0.5, "red.backoff_min_s": 0.2, "red.backoff_max_s": 1.0,
    "ejecucion.visualizar": 0, "log.nivel": "INFO",
    # eje de giro de la cámara simulada (tools/generar_vistas.py): 2 radios de hueco por debajo del centro de la vista
    "disco.eje_fila": 1424, "disco.eje_col": 640, "disco.sentido": 1, "tiempos.t_giro_max_s": 8, "tiempos.t_apilar_max_s": 8,
    # las vistas del simulador son fotos antiguas ampliadas: usan las plantillas de esas fotos, no las del laboratorio
    "vision.plantillas_00": "modelos/sello_00_real.png,modelos/sello_00_sim.png", "vision.plantillas_01": "modelos/sello_01_sim.png",
    "vision.plantillas_00_digitos": "modelos/sello_00_digitos.png", "vision.plantillas_01_digitos": "modelos/sello_01_digitos.png",
}


@dataclass
class Escenario:
    nombre: str
    descripcion: str
    piezas: int = 2
    escenario_sim: str = "sim/escenarios/demo.json"
    sim: list[str] = field(default_factory=list)
    cfg: dict = field(default_factory=dict)
    clases: Optional[list[int]] = None          # clase de APILAR esperada por pieza, en orden
    patrones: list[str] = field(default_factory=list)   # expresiones que deben aparecer en el log de HALCON
    prohibidos: list[str] = field(default_factory=list)  # y las que no
    extra: Optional[Callable[[dict, str], list[str]]] = None
    rol_halcon: str = "cliente"
    timeout: int = 150
    sin_simulador: bool = False
    espera_salida: bool = True                   # HALCON debe terminar solo


def comandos(resumen: dict, pieza: int, cmd: str) -> list[dict]:
    return [c for c in resumen["piezas"][pieza]["comandos"] if c["cmd"] == cmd]


def sin_seq_repetido(resumen: dict, log: str) -> list[str]:
    """Ninguna orden se ejecutó dos veces: los seq de cada pieza son todos distintos."""
    errores = []
    for i, p in enumerate(resumen["piezas"]):
        seqs = [c["seq"] for c in p["comandos"]]
        if len(seqs) != len(set(seqs)):
            errores.append(f"pieza {i + 1}: seq repetidos {seqs}")
    return errores


def giro_coherente(resumen: dict, log: str) -> list[str]:
    errores = []
    for i, p in enumerate(resumen["piezas"]):
        if p["clase"] is not None and p["giro_total"] > 360:
            errores.append(f"pieza {i + 1}: giro total {p['giro_total']} > 360")
    return errores


def vuelta_completa(resumen: dict, log: str) -> list[str]:
    """Cada pieza da la vuelta entera (24 vistas = 345 grados girados) aunque ya esté todo visto, y deja su disco."""
    errores = giro_coherente(resumen, log)
    hechas = [p for p in resumen["piezas"] if p["clase"] is not None]
    for i, p in enumerate(hechas):
        if abs(p["giro_total"] - 345) > 1e-6:
            errores.append(f"pieza {i + 1}: giro total {p['giro_total']}, esperado 345 (vuelta completa)")
    discos = re.findall(r"RESUMEN disco:\s+(\S+_disco\.jpg)", log)
    if len(discos) != len(hechas):
        errores.append(f"{len(discos)} discos montados para {len(hechas)} piezas")
    errores += [f"no existe {d}" for d in discos if not Path(d).exists()]
    return errores


ESCENARIOS = [
    Escenario("normal", "Dos piezas buenas, sin fallos", clases=[0, 0],
              patrones=[r"enlace establecido", r"resumen: 2 piezas, OK=2", r"24 vistas"], extra=vuelta_completa),
    Escenario("fragmentar", "Respuestas del módulo enviadas byte a byte (P1)", clases=[0, 0],
              sim=["--fallo", "fragmentar"], timeout=240),
    Escenario("pegar_basura", "Respuestas pegadas con una antigua, y líneas basura y de 9000 bytes (P1)",
              clases=[0, 0], sim=["--fallo", "pegar", "--fallo", "basura"]),
    Escenario("silencio", "El módulo deja de contestar 3 s a mitad de pieza (P4, P5, R1)", clases=[0, 0],
              sim=["--fallo", "silencio:12", "--silencio-s", "3"], patrones=[r"retransmito", r"enlace caído", r"enlace recuperado"]),
    Escenario("cierre", "El módulo cierra la conexión TCP a mitad de pieza (R1)", clases=[0, 0],
              sim=["--fallo", "cierre:14"], patrones=[r"enlace (cerrado|caído)", r"enlace recuperado"]),
    Escenario("ack_perdido", "Se pierde el ack de una orden: HALCON retransmite y no se ejecuta dos veces (P4)",
              clases=[0, 0], sim=["--fallo", "ack_perdido"], patrones=[r"retransmito"], extra=sin_seq_repetido),
    Escenario("nak", "El robot rechaza la primera orden (no_listo): HALCON reintenta con otro seq", clases=[0, 0],
              sim=["--fallo", "nak:1"], patrones=[r"rechazada \(robot no listo\)"], extra=sin_seq_repetido),
    Escenario("estado_viejo", "Los primeros estados llegan viejos (DESCONOCIDO): no se actúa con ellos", clases=[0, 0],
              sim=["--fallo", "estado_viejo:8"], patrones=[r"antigüedad|ilegible|DESCONOCIDO|esperando"]),
    Escenario("robot_no_mueve", "El robot nunca termina un giro: la pieza queda INDETERMINADA (P4)", piezas=1,
              sim=["--fallo", "no_mueve"], cfg={"tiempos.t_giro_max_s": 3},
              patrones=[r"no terminó ROTAR", r"INDETERMINADA"]),
    Escenario("robot_no_apila", "El robot nunca termina de apilar: INDETERMINADA y sin repetir la orden", piezas=1,
              sim=["--fallo", "no_apila"], cfg={"tiempos.t_apilar_max_s": 3},
              patrones=[r"no terminó APILAR", r"INDETERMINADA"]),
    Escenario("version", "El módulo rechaza la versión del protocolo (P6)", piezas=1, sin_simulador=False,
              sim=["--fallo", "version"], cfg={"red.reconexion_max_s": 3},
              patrones=[r"hello rechazado: version", r"me rindo"], prohibidos=[r"enlace establecido"]),
    Escenario("sin_modulo", "No hay módulo escuchando: reintenta con retroceso y se rinde sin romperse (R1)", piezas=1,
              cfg={"red.reconexion_max_s": 3}, sin_simulador=True,
              patrones=[r"no se pudo abrir el enlace", r"me rindo"]),
    Escenario("camara_ausente", "No hay imagen de cámara: pieza INDETERMINADA y apartada (clase 9)", piezas=1,
              clases=[9], cfg={"camara.fichero": "tests/salida/e2e/camara_ausente/no_existe.png", "camara.reintentos": 2},
              patrones=[r"captura fallida", r"INDETERMINADA"]),
    Escenario("rol_servidor", "HALCON escucha y el módulo conecta (rol servidor)", clases=[0, 0],
              cfg={"red.rol": "servidor"}, rol_halcon="servidor", patrones=[r"enlace establecido"]),
    Escenario("defectos", "Diez piezas: buenas y con falta de 00, de 01, de serie o serie mala", piezas=10,
              escenario_sim="sim/escenarios/defectos.json", clases=[0, 1, 2, 3, 4, 0, 1, 2, 3, 4], timeout=600),
]


def escribir_config(esc: Escenario, carpeta: Path) -> Path:
    cfg_plano = {**CFG_RAPIDA, "ejecucion.max_piezas": esc.piezas, "log.carpeta": str(carpeta / "logs"),
                 "imagenes.carpeta": str(carpeta / "imagenes"), "camara.fichero": str(carpeta / "camara.png"),
                 "red.puerto": PUERTO, **esc.cfg}
    cfg = json.loads(CONFIG_BASE.read_text(encoding="utf-8"))
    for clave, valor in cfg_plano.items():
        seccion, nombre = clave.split(".")
        if isinstance(valor, str) and nombre == "fichero" and not os.path.isabs(valor):
            valor = str(RAIZ / valor)
        cfg[seccion][nombre] = valor
    ruta = carpeta / "vision.json"
    ruta.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    return ruta


def lanzar_sim(esc: Escenario, carpeta: Path) -> subprocess.Popen:
    camara = carpeta / "camara.png"
    args = [sys.executable, str(RAIZ / "sim" / "robot_sim.py"), "--puerto", str(PUERTO), "--escenario", esc.escenario_sim,
            "--camara", str(camara), "--log", str(carpeta / "sim.log"), "--resumen", str(carpeta / "resumen.json"),
            "--max-tiempo", str(esc.timeout + 30), *SIM_RAPIDO, *esc.sim]
    if esc.rol_halcon == "servidor":
        args += ["--rol", "cliente"]
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=open(carpeta / "sim.err", "w"))


def detener(proceso: Optional[subprocess.Popen]) -> None:
    if proceso and proceso.poll() is None:
        proceso.send_signal(signal.SIGINT)   # el simulador escribe su resumen al recibir SIGINT
        try:
            proceso.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proceso.kill()


def ejecutar(esc: Escenario) -> dict:
    carpeta = SALIDA / esc.nombre
    shutil.rmtree(carpeta, ignore_errors=True)
    carpeta.mkdir(parents=True)
    cfg = escribir_config(esc, carpeta)
    entorno = {**os.environ, "VISION_DIR": str(RAIZ), "VISION_CONFIG": str(cfg)}
    sim = None
    t0 = time.monotonic()
    try:
        if esc.rol_halcon == "cliente" and not esc.sin_simulador:
            sim = lanzar_sim(esc, carpeta)
            time.sleep(1.5)
        halcon = subprocess.Popen(["hrun", "-P", "-b", str(PROGRAMA)], env=entorno,
                                  stdout=open(carpeta / "halcon.txt", "w"), stderr=subprocess.STDOUT)
        if esc.rol_halcon == "servidor":
            time.sleep(1.5)
            sim = lanzar_sim(esc, carpeta)
        try:
            halcon.wait(timeout=esc.timeout)
            terminó = True
        except subprocess.TimeoutExpired:
            halcon.kill()
            terminó = False
    finally:
        detener(sim)
    return {"carpeta": carpeta, "segundos": time.monotonic() - t0, "termino": terminó}


def leer_log(carpeta: Path) -> str:
    return "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in sorted((carpeta / "logs").glob("*.log"))) \
        if (carpeta / "logs").exists() else ""


def comprobar(esc: Escenario, ejec: dict) -> list[str]:
    carpeta, errores = ejec["carpeta"], []
    log = leer_log(carpeta)
    if not ejec["termino"]:
        errores.append("HALCON no terminó en el tiempo previsto")
    resumen = None
    if not esc.sin_simulador:
        try:
            resumen = json.loads((carpeta / "resumen.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            errores.append("el simulador no escribió resumen.json")
    if esc.clases is not None and resumen is not None:
        obtenidas = [p["clase"] for p in resumen["piezas"] if p["clase"] is not None][:len(esc.clases)]
        if obtenidas != esc.clases:
            errores.append(f"clases apiladas {obtenidas}, esperadas {esc.clases}")
    for patron in esc.patrones:
        if not re.search(patron, log):
            errores.append(f"falta en el log: {patron!r}")
    for patron in esc.prohibidos:
        if re.search(patron, log):
            errores.append(f"no debía aparecer en el log: {patron!r}")
    if esc.extra and resumen is not None:
        errores += esc.extra(resumen, log)
    if "excepción en el ciclo" in log:
        errores.append("excepción no controlada en el ciclo principal: " + next(l for l in log.splitlines() if "excepción en el ciclo" in l))
    return errores


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("nombres", nargs="*")
    ap.add_argument("--lista", action="store_true")
    ap.add_argument("--informe", help="escribe una tabla Markdown con los resultados")
    ap.add_argument("--debug", action="store_true", help="registro de HALCON a nivel DEBUG")
    args = ap.parse_args()
    if args.debug:
        CFG_RAPIDA["log.nivel"] = "DEBUG"
    if args.lista:
        for e in ESCENARIOS:
            print(f"{e.nombre:16s} {e.descripcion}")
        return 0
    elegidos = [e for e in ESCENARIOS if not args.nombres or e.nombre in args.nombres]
    if args.nombres and len(elegidos) != len(args.nombres):
        sys.exit("escenario desconocido; usa --lista")
    filas, fallos = [], 0
    for e in elegidos:
        print(f"== {e.nombre}: {e.descripcion}", flush=True)
        ejec = ejecutar(e)
        errores = comprobar(e, ejec)
        estado = "PASS" if not errores else "FAIL"
        fallos += bool(errores)
        print(f"   {estado} ({ejec['segundos']:.0f} s)" + "".join(f"\n   - {x}" for x in errores), flush=True)
        filas.append((e.nombre, e.descripcion, estado, f"{ejec['segundos']:.0f}", "; ".join(errores)))
    if args.informe:
        with open(args.informe, "w", encoding="utf-8") as f:
            f.write("| Escenario | Qué se prueba | Resultado | s | Observaciones |\n|---|---|---|---|---|\n")
            f.writelines(f"| {n} | {d} | {s} | {t} | {o} |\n" for n, d, s, t, o in filas)
    print(f"\n{len(elegidos) - fallos}/{len(elegidos)} escenarios correctos")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
