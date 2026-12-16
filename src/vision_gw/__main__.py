"""Arranque de la pasarela de visión: python -m src.vision_gw --config config/ejemplo.ini"""

import argparse
import configparser
import logging

from .pasarela import PasarelaVision


def main():
    parser = argparse.ArgumentParser(description="Pasarela de visión de PBL 1")
    parser.add_argument("--config", default="config/ejemplo.ini", help="fichero de configuración")
    args = parser.parse_args()

    cfg = configparser.ConfigParser()
    if not cfg.read(args.config, encoding="utf-8"):
        parser.error("no se pudo leer %s" % args.config)

    logging.basicConfig(
        level=cfg.get("node", "log_level", fallback="INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    pasarela = PasarelaVision(cfg)
    try:
        pasarela.ejecutar()
    except KeyboardInterrupt:
        pasarela.detener()


if __name__ == "__main__":
    main()
