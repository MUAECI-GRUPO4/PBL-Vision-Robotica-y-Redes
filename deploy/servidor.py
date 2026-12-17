"""pbl-servidor: servidor intermedio con los dos conductos y la página web."""

import sys

from lanzador import arrancar
from src.server.__main__ import main


def programa(cfg):
    sys.argv = ["pbl-servidor", "--config-conductos", "config.ini", "--config", "vision.json",
                "--web-host", cfg["web"]["bind"], "--web-puerto", cfg["web"]["port"],
                "--imagenes", "imagenes", "--log-dir", "logs"]
    main()


if __name__ == "__main__":
    arrancar("pbl-servidor", programa)
