"""Pasarela de visión de PBL 1.

Recibe los mensajes VCP/1 de HALCON en el PC de visión y los traduce a
resultados de pieza para el servidor intermedio por el conducto 1.
"""

from .entrada import EntradaHalcon
from .pasarela import PasarelaVision

__all__ = ["EntradaHalcon", "PasarelaVision"]
