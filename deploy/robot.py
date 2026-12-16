"""pbl-robot: pasarela del robot, en el PC que está en la red del robot."""

from lanzador import arrancar
from src.gw_robot.pasarela import PasarelaRobot


def programa(cfg):
    pasarela = PasarelaRobot(cfg)
    try:
        pasarela.ejecutar()
    finally:
        pasarela.detener()


if __name__ == "__main__":
    arrancar("pbl-robot", programa)
