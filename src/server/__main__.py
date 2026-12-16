#!/usr/bin/env python3
"""Servidor intermedio: HALCON (VCP/1, JSON por línea) <-> KukaVarProxy, con la página web de supervisión.

Un solo proceso: traduce los mensajes de HALCON a variables del KRC4 (`vcp.py`), lee ejes y fase del robot (`telemetria.py`),
sirve la página web con las imágenes y el robot 3D (`web.py`, `hub.py`, `web/`) y, con --config-conductos, abre también los dos
conductos de las pasarelas de Redes (`conductos.py`), con TLS mutuo si la configuración lo activa.

Uso:  python3 src/server --config-conductos config/servidor.ini    con las pasarelas: ni conecta con el robot ni abre el 5600
      python3 src/server --kvp-host 192.168.0.10                   sin pasarelas: HALCON en 127.0.0.1:5600 y robot por KukaVarProxy
La web queda en http://localhost:8081.
"""
import argparse
import configparser
import json
import logging
import socket
import sys
import time
from pathlib import Path

import depuracion
import web
from conductos import ServidorIntermedio
from hub import Hub
from kvp import Kvp
from telemetria import RobotDePasarela, Telemetria
from vcp import Manejador, Puente, PuenteG4, Servidor, evento_de_pasarela, log

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent


def carpeta_datos():
    """Donde están halcon/, config/ e imagenes/ y donde se escribe logs/: vision/ en el repo, la raíz en la demo del pendrive."""
    for c in (RAIZ / "vision", RAIZ):
        if (c / "halcon").is_dir() or (c / "config" / "vision.json").is_file():
            return c
    return RAIZ


DATOS = carpeta_datos()


def primera_existente(*rutas):
    return next((r for r in rutas if r.exists()), rutas[0])


def leer_disco(ruta):
    """(disco {eje_fila, eje_col, sentido} o None, grados por vista) de la configuración de HALCON."""
    try:
        cfg = json.loads(Path(ruta).read_text(encoding="utf-8"))
        d = cfg["disco"]
        disco = {"eje_fila": float(d["eje_fila"]), "eje_col": float(d["eje_col"]), "sentido": int(d["sentido"])}
        return disco, float(cfg.get("vision", {}).get("paso_grados", 15.0))
    except (OSError, ValueError, KeyError, TypeError) as e:
        log(f"web: sin calibración del disco ({ruta}: {e})")
        return None, 15.0


def ips_lan():
    """Todas las IPv4 de este equipo salvo la local (un PC con dos tarjetas: la del robot y la de la red del portátil)."""
    ips = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ips.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        ips += [i for i in socket.gethostbyname_ex(socket.gethostname())[2] if not i.startswith("127.") and i not in ips]
    except OSError:
        pass
    return ips


def main():
    sys.stdout.reconfigure(errors="replace")  # consola de Windows (cp1252): nunca romper por un carácter raro
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--host", default="127.0.0.1", help="dirección donde escucha para HALCON")
    p.add_argument("--puerto", type=int, default=5600)
    p.add_argument("--kvp-host", default=None, help="IP del KRC4 (o del kvp_falso.py), en claro y solo sin pasarelas; con --config-conductos no hace falta")
    p.add_argument("--kvp-puerto", type=int, default=7000)
    p.add_argument("--modo", choices=["v", "g4pbl2"], default="v",
                   help="v: variables V_* (G4_VISION.src); g4pbl2: ESTADO_G4 (G4PBL2.src)")
    p.add_argument("--grados-fijos", type=float, default=15.0, help="modo g4pbl2: giro fijo del KRL")
    p.add_argument("--var-clase", default="V_CLASE",
                   help="modo g4pbl2: variable donde se escribe la clase al apilar ('' = no escribirla)")
    p.add_argument("--web-puerto", type=int, default=8081, help="página web informativa (solo lectura); 0 = sin web")
    p.add_argument("--web-host", default="0.0.0.0", help="dirección donde escucha la web (0.0.0.0 = toda la red)")
    p.add_argument("--imagenes", default=None, help="carpeta de imágenes de HALCON (def. halcon/imagenes)")
    p.add_argument("--recibir-imagenes", action="store_true", help="HALCON en OTRO equipo: acepta sus JPEG por el mismo puerto (src/vision_gw/enviar_imagenes.py) y los guarda en --imagenes")
    p.add_argument("--config-conductos", default=None, help="config/ejemplo.ini: abre además los dos conductos de Redes (visión y robot). Sin --kvp-host, todo llega por ellos")
    p.add_argument("--halcon-ip", default="", help="solo acepta HALCON desde estas IP (comas); obligatorio de facto con --host distinto de 127.0.0.1")
    p.add_argument("--depurar", action="store_true", help="registro temporal de depuración en --log-dir (KVP crudo, latencias, HTTP, errores del navegador)")
    p.add_argument("--log-dir", default=None, help="carpeta de los registros (def. logs)")
    p.add_argument("--config", default=None, help="vision.json de HALCON, para leer disco.* (def. halcon/config/vision.json)")
    a = p.parse_args()
    if not a.kvp_host:
        if not a.config_conductos:
            p.error("hace falta --config-conductos (con pasarelas) o --kvp-host (sin ellas)")
        if a.recibir_imagenes:
            p.error("--recibir-imagenes es para el puerto 5600, que sin --kvp-host no se abre: las fotos llegan por el conducto 1")
        a.modo = "g4pbl2"  # el de la pasarela del robot
    if a.depurar:
        ruta_log = depuracion.activar(Path(a.log_dir) if a.log_dir else DATOS / "logs", " ".join(sys.argv[1:]))
        if ruta_log:
            print(f"depuración: registro en {ruta_log}", flush=True)
    conductos = None
    if a.config_conductos:
        cfg = configparser.ConfigParser()
        if not cfg.read(a.config_conductos, encoding="utf-8"):
            p.error(f"no se pudo leer {a.config_conductos}")
        logging.basicConfig(level=cfg.get("node", "log_level", fallback="INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        if a.kvp_host and cfg.getboolean("tls", "enabled", fallback=False):
            p.error("con TLS activado no se admite --kvp-host: abriría el robot en claro y el puerto 5600, saltándose las pasarelas")
        conductos = ServidorIntermedio(cfg)
    srv = None  # puente directo HALCON-robot: solo sin pasarelas
    permitidas = {i.strip() for i in a.halcon_ip.split(",") if i.strip()}
    if a.kvp_host:
        srv = Servidor((a.host, a.puerto), Manejador)
        kvp = Kvp(a.kvp_host, a.kvp_puerto)
        srv.puente = Puente(kvp) if a.modo == "v" else PuenteG4(kvp, a.grados_fijos, a.var_clase)
        srv.hub = None
        srv.permitidas = permitidas
    if srv and a.host != "127.0.0.1" and not permitidas:
        log(f"AVISO: el puerto de HALCON ({a.host}:{a.puerto}) acepta ordenes al robot de cualquier equipo de la red; usar --halcon-ip")
    elif srv and permitidas:
        log("HALCON solo se acepta desde " + ", ".join(sorted(permitidas)))
    imagenes = Path(a.imagenes) if a.imagenes else primera_existente(DATOS / "halcon" / "imagenes", DATOS / "imagenes")
    if a.recibir_imagenes and not permitidas:
        raise SystemExit("--recibir-imagenes exige --halcon-ip (solo esa IP puede escribir imagenes)")
    imagenes = imagenes.resolve()
    if srv:
        srv.recibir = a.recibir_imagenes
        srv.imagenes = imagenes
    if a.web_puerto:
        config = Path(a.config) if a.config else primera_existente(DATOS / "halcon" / "config" / "vision.json", DATOS / "config" / "vision.json")
        disco, paso = leer_disco(config)
        hub = Hub(disco, paso, depurar=depuracion.activo(), datos=Path(a.log_dir) if a.log_dir else DATOS / "logs")
        servidor_web, motivo = web.arrancar(a.web_host, a.web_puerto, hub, AQUI / "web", imagenes, esperar_imagen=a.recibir_imagenes)
        if servidor_web is None:
            log(f"web: no arranca en {a.web_host}:{a.web_puerto} ({motivo}); el puente sigue sin página")
        else:
            if srv:
                srv.hub = hub
            hub.conductos = conductos
            if conductos:
                conductos.al_evento_vision = lambda body: evento_de_pasarela(hub, imagenes, body)
            if a.kvp_host:
                Telemetria(Kvp(a.kvp_host, a.kvp_puerto, timeout=1.0), hub, a.modo).start()
            else:
                robot = RobotDePasarela()
                conductos.al_telemetria = robot.recibir
                Telemetria(robot, hub, a.modo, hz=50.0, espera_error=0.2).start()  # el ritmo lo marca la pasarela
            lan = ips_lan() if a.web_host == "0.0.0.0" else []
            log(f"web: http://localhost:{a.web_puerto}  ·  imágenes en {imagenes}")
            if lan:
                log("web: desde el portátil o el móvil (misma red): " + "  o  ".join(f"http://{i}:{a.web_puerto}" for i in lan))
    if conductos:
        conductos.iniciar()  # con la web ya preparada, para no perder los primeros eventos
    if srv:
        log(f"modo {a.modo}; escuchando a HALCON en {a.host}:{a.puerto}; KVP en {a.kvp_host}:{a.kvp_puerto}")
    else:
        log("HALCON y el robot llegan por las pasarelas; este equipo no conecta con el robot ni abre el puerto de HALCON")
    try:
        if srv:
            srv.serve_forever()
        else:
            while True:
                time.sleep(1)  # en Windows, una espera sin límite no deja parar con Ctrl+C
    except KeyboardInterrupt:
        pass
    finally:
        if conductos:
            conductos.detener()


if __name__ == "__main__":
    main()
