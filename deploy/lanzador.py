"""Parte común de los tres ejecutables: config.ini, certificados, registro y errores que se entiendan.

Todo lo que cambia de un equipo a otro está junto al ejecutable (config.ini y certs/), nunca dentro:
así no hay claves privadas en el binario y se puede cambiar una IP sin volver a construirlo.
"""

import configparser
import logging
import logging.handlers
import os
import sys
import traceback
from pathlib import Path

CONGELADO = getattr(sys, "frozen", False)  # True dentro del ejecutable de PyInstaller


class Aviso(Exception):
    """Algo que tiene que arreglar quien lo arranca: se enseña el texto, sin traza."""


def carpeta():
    """Donde está el ejecutable. Desde el código fuente, la carpeta actual."""
    return Path(sys.executable).resolve().parent if CONGELADO else Path.cwd()


def leer_config():
    cfg = configparser.ConfigParser(interpolation=None)
    if not cfg.read("config.ini", encoding="utf-8-sig"):  # -sig: el Bloc de notas puede añadir un BOM
        raise Aviso("Falta config.ini en %s" % Path.cwd())
    for seccion in cfg.sections():
        for clave, valor in cfg[seccion].items():
            if valor.startswith("PONER_"):
                raise Aviso("Falta un dato en config.ini: [%s] %s" % (seccion, clave))
    if cfg.getboolean("tls", "enabled"):
        faltan = [cfg["tls"][k] for k in ("ca", "cert", "key") if not Path(cfg["tls"][k]).is_file()]
        if faltan:
            raise Aviso("Faltan certificados en %s: %s\nSe crean con src/pki/generar_todo.sh; aquí va la carpeta de este nodo."
                        % (Path.cwd(), ", ".join(faltan)))
    return cfg


def preparar_registro(nombre, nivel):
    Path("logs").mkdir(exist_ok=True)
    fichero = logging.handlers.RotatingFileHandler(Path("logs") / (nombre + ".log"), maxBytes=5_000_000,
                                                   backupCount=3, encoding="utf-8")
    logging.basicConfig(level=nivel, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), fichero])


def arrancar(nombre, programa):
    """Ejecuta `programa(cfg)` hasta Ctrl+C. Si falla, deja el motivo a la vista antes de cerrar la ventana."""
    sys.stdout.reconfigure(errors="replace", line_buffering=True)  # consola de Windows (cp1252)
    sys.stderr.reconfigure(errors="replace")
    codigo = 1
    try:
        os.chdir(carpeta())  # las rutas de config.ini son relativas al ejecutable
        cfg = leer_config()
        preparar_registro(nombre, cfg.get("node", "log_level", fallback="INFO"))
        print("%s en marcha. Ctrl+C para parar." % nombre)
        programa(cfg)
        codigo = 0
    except KeyboardInterrupt:
        codigo = 0
    except Aviso as e:
        print("\nERROR: %s" % e)
    except (configparser.Error, KeyError, ValueError) as e:
        print("\nERROR en config.ini: %s" % e)
        logging.getLogger("deploy").debug("traza", exc_info=True)
    except OSError as e:  # puerto ocupado, certificado ilegible...
        print("\nERROR: %s" % e)
        logging.getLogger("deploy").debug("traza", exc_info=True)
    except SystemExit as e:
        codigo = e.code if isinstance(e.code, int) else 1
    except Exception:
        traceback.print_exc()
    if codigo and CONGELADO and sys.stdin is not None and sys.stdin.isatty():
        try:
            input("\nPulsa Intro para cerrar.")  # con doble clic la ventana se cerraría sin dejar leerlo
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(codigo)
