#!/usr/bin/env python3
"""Simula la cámara del PBL: la pieza gira sobre su eje y la cámara ve una ventana fija.

A partir de una foto completa de la cara interior (y el centro del hueco, que es el eje de giro)
genera la vista que vería la cámara con la pieza girada `angulo` grados (antihorario en imagen).
La ventana se amplía hasta que el hueco central mida RADIO_HUECO_PX, como si la cámara estuviera
a la misma distancia para todas las piezas.
"""
import numpy as np
from PIL import Image

RADIO_HUECO_PX = 456            # hueco central en la vista final; medido en la captura real de CamExpert
VISTA_PX = (1280, 1024)         # Nano-C1280: 1280x1024, 8 bits
DESPLAZAMIENTO = 2.0            # centro de la ventana sobre el eje, en radios del hueco (arriba)


def vista(foto, centro, radio_hueco, angulo, vista_px=VISTA_PX, desplaza=DESPLAZAMIENTO):
    """foto: PIL 'L'; centro=(fila, col) del eje; devuelve la vista PIL 'L' con la pieza girada."""
    escala = RADIO_HUECO_PX / radio_hueco
    ancho_src, alto_src = vista_px[0] / escala, vista_px[1] / escala
    fila_c, col_c = centro
    # Se gira la foto entera alrededor del eje; fuera de la foto queda gris medio.
    girada = foto.rotate(angulo, resample=Image.BICUBIC, center=(col_c, fila_c), fillcolor=128)
    cx = col_c
    cy = fila_c - desplaza * radio_hueco
    caja = (cx - ancho_src / 2, cy - alto_src / 2, cx + ancho_src / 2, cy + alto_src / 2)
    return girada.transform(vista_px, Image.EXTENT, caja, resample=Image.BICUBIC)


if __name__ == "__main__":
    import sys
    foto = Image.open(sys.argv[1]).convert("L")
    fila, col, radio = map(float, sys.argv[2:5])
    paso = int(sys.argv[5]) if len(sys.argv) > 5 else 45
    hoja = Image.new("L", (VISTA_PX[0] * 4 // 2, VISTA_PX[1] * 2 // 2))
    for k, ang in enumerate(range(0, 360, paso)):
        v = vista(foto, (fila, col), radio, ang).resize((VISTA_PX[0] // 2, VISTA_PX[1] // 2))
        hoja.paste(v, ((k % 4) * VISTA_PX[0] // 2, (k // 4) * VISTA_PX[1] // 2))
    hoja.save(sys.argv[6] if len(sys.argv) > 6 else "hoja.png")
