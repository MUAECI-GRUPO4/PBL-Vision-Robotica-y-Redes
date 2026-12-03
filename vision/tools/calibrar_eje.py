#!/usr/bin/env python3
"""Estima el eje de giro de la pieza (disco.eje_fila, disco.eje_col, disco.sentido de config/vision.json).

Uso: tools/calibrar_eje.py CARPETA PREFIJO [paso_grados] [ancho_original]
  CARPETA/PREFIJO_00.jpg, PREFIJO_01.jpg... son las vistas consecutivas de una pieza (imagenes/ del programa).
Para cada candidato (fila, col, sentido) gira la vista k+1 hacia atrás y la compara con la k sobre la zona
común; el mejor es el que más se parece. Búsqueda de grueso a fino. Escribe en pantalla los valores
en píxeles de la imagen completa (ancho_original, por defecto 1280).
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def cargar(carpeta, prefijo, reduccion):
    imgs = []
    for f in sorted(Path(carpeta).glob(f"{prefijo}_[0-9][0-9].*")):
        im = Image.open(f).convert("L")
        imgs.append(im.resize((im.width // reduccion, im.height // reduccion), Image.BILINEAR))
    return imgs


def puntuacion(imgs, fila, col, sentido, paso):
    """Correlación media entre vistas consecutivas con la k+1 girada de vuelta; -1 si casi no se solapan."""
    mascara = Image.new("L", imgs[0].size, 255)
    total, n = 0.0, 0
    for a, b in zip(imgs, imgs[1:]):
        giro = -sentido * paso
        rb = np.asarray(b.rotate(giro, Image.BILINEAR, center=(col, fila)), float)
        rm = np.asarray(mascara.rotate(giro, Image.NEAREST, center=(col, fila))) > 0
        ok = rm & (np.asarray(mascara) > 0)
        if ok.mean() < 0.15:
            return -1.0
        x, y = rb[ok], np.asarray(a, float)[ok]
        x, y = x - x.mean(), y - y.mean()
        d = np.sqrt((x * x).sum() * (y * y).sum())
        total += (x * y).sum() / d if d > 0 else 0.0
        n += 1
    return total / n


def buscar(imgs, paso, filas, cols):
    mejor = (-2.0, 0, 0, 0)
    for s in (1, -1):
        for f in filas:
            for c in cols:
                p = puntuacion(imgs, f, c, s, paso)
                if p > mejor[0]:
                    mejor = (p, f, c, s)
    return mejor


if __name__ == "__main__":
    carpeta, prefijo = sys.argv[1], sys.argv[2]
    paso = float(sys.argv[3]) if len(sys.argv) > 3 else 15.0
    ancho_orig = float(sys.argv[4]) if len(sys.argv) > 4 else 1280.0
    R = 4
    imgs = cargar(carpeta, prefijo, R)
    assert len(imgs) > 2, "faltan vistas"
    w, h = imgs[0].size
    p, f, c, s = buscar(imgs, paso, range(-3 * h, 4 * h, max(1, h // 8)), range(-3 * w, 4 * w, max(1, w // 8)))
    print(f"grueso: puntuación {p:.3f} fila {f * R} col {c * R} sentido {s} (a 1/{R})")
    for R2, radio, paso_px in ((2, 12, 3), (1, 4, 1)):
        imgs = cargar(carpeta, prefijo, R2)
        f, c = f * R // R2, c * R // R2
        R = R2
        p, f, c, s = buscar(imgs, paso, range(f - radio * paso_px, f + radio * paso_px + 1, paso_px),
                            range(c - radio * paso_px, c + radio * paso_px + 1, paso_px))
        print(f"fino 1/{R2}: puntuación {p:.3f} fila {f} col {c} sentido {s}")
    k = ancho_orig / (imgs[0].width * R)
    print(f"\n\"disco\": {{\"eje_fila\": {round(f * R * k)}, \"eje_col\": {round(c * R * k)}, \"sentido\": {s}}}")
