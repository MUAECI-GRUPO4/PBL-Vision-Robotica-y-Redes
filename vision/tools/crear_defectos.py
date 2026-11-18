#!/usr/bin/env python3
"""Genera fotos simuladas de poleas defectuosas a partir de las fotos de referencia.

Lee `sim/escenarios/posiciones.json`, guarda en `sim/fotos/` la foto original de cada pieza
(`*_ok.png`) y cuatro variantes (`sin00`, `sin01`, `sin_serie`, `serie_mala`), escribe
`sim/escenarios/defectos.json` y una hoja de contacto 5x2. Los defectos se pintan por
software copiando textura de la propia pieza y estampando texto simulado.

Uso:  python3 tools/crear_defectos.py [--comprobar]
"""
import json, math, sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

RAIZ = Path(__file__).resolve().parents[1]
ESCENARIOS, FOTOS = RAIZ / "sim" / "escenarios", RAIZ / "sim" / "fotos"
VARIANTES = ("sin00", "sin01", "sin_serie", "serie_mala")
CLAVE_ITEM = {"sin00": "00", "sin01": "01", "sin_serie": "serie", "serie_mala": "serie"}
ANGULOS = (37.0, 112.0, 205.0, 290.0, 15.0, 160.0, 250.0, 75.0, 330.0, 190.0)
SERIE_MALA, RUTA_FUENTE = "038105234", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"
DIMENSIONES = (1024, 1280)      # filas, columnas de la foto original
DESPLAZAMIENTO, DESENFOQUE = 2.3, 0.2
AMPLIACION = 1.0 + 3.0 * DESENFOQUE   # radio afectado por la máscara desenfocada
OSCURECIDO, RUIDO, SEMILLA = 60.0, 2.0, 20261117
ANCHO_HOJA, ALTO_HOJA, ALTO_ETIQUETA = 320, 256, 24

Circulo = tuple[tuple[float, float], float]


def _leer_posiciones() -> dict[str, Any]:
    """Carga la descripción de las piezas de referencia."""
    with (ESCENARIOS / "posiciones.json").open(encoding="utf-8") as fichero:
        return json.load(fichero)


def _abrir(ruta: str | Path) -> np.ndarray:
    """Lee una imagen en gris como matriz (filas, columnas) de uint8."""
    with Image.open(ruta) as imagen:
        return np.array(imagen.convert("L"))


def _distancia(forma: tuple[int, int], centro: tuple[float, float]) -> np.ndarray:
    """Distancia en píxeles de cada punto de la imagen al centro (fila, col)."""
    filas, cols = np.ogrid[: forma[0], : forma[1]]
    return np.hypot(filas - centro[0], cols - centro[1]).astype(np.float32)


def _mascara_suave(forma: tuple[int, int], centro: tuple[float, float], radio: float,
                   otros: list[Circulo]) -> np.ndarray:
    """Máscara del círculo desenfocada, nula en los otros elementos y fuera del radio ampliado."""
    distancia = _distancia(forma, centro)
    disco = Image.fromarray(np.where(distancia <= radio, 255, 0).astype(np.uint8))
    mascara = np.asarray(disco.filter(ImageFilter.GaussianBlur(radio * DESENFOQUE)),
                         dtype=np.float32) / 255.0
    mascara[distancia > radio * AMPLIACION] = 0.0
    for (fila, col), radio_otro in otros:
        mascara[_distancia(forma, (fila, col)) <= radio_otro] = 0.0
    return mascara


def _desplazamiento(foto: np.ndarray, item: dict[str, Any]) -> tuple[float, float]:
    """Vector hacia la textura de reemplazo: la de menor variación (superficie lisa) entre 16
    direcciones a 2.3 radios del elemento, para no copiar agujeros ni otros relieves."""
    radio, forma = float(item["radio"]), foto.shape
    mejor, mejor_std = None, math.inf
    media_item = float(foto[int(item["fila"] - radio):int(item["fila"] + radio), int(item["col"] - radio):int(item["col"] + radio)].mean())
    for k in range(16):
        angulo = 2.0 * math.pi * k / 16
        paso = (DESPLAZAMIENTO * radio * math.sin(angulo), DESPLAZAMIENTO * radio * math.cos(angulo))
        fila, col = float(item["fila"]) + paso[0], float(item["col"]) + paso[1]
        if not (radio <= fila <= forma[0] - 1 - radio and radio <= col <= forma[1] - 1 - radio):
            continue
        trozo = foto[int(fila - radio):int(fila + radio), int(col - radio):int(col + radio)]
        if abs(float(trozo.mean()) - media_item) > 15:   # el hueco central blanco es liso pero no vale
            continue
        if trozo.std() < mejor_std:
            mejor, mejor_std = paso, float(trozo.std())
    if mejor is None:
        raise ValueError("no hay textura de reemplazo dentro de la foto")
    return mejor


def _borrar(foto: np.ndarray, item: dict[str, Any], centro: tuple[float, float],
            otros: list[Circulo]) -> np.ndarray:
    """Sustituye el círculo del elemento por la textura de la propia pieza desplazada."""
    forma = foto.shape
    filas, cols = np.indices(forma)
    desplazamiento_fila, desplazamiento_col = _desplazamiento(foto, item)
    fuente = foto[np.clip(np.rint(filas + desplazamiento_fila), 0, forma[0] - 1).astype(np.intp),
                  np.clip(np.rint(cols + desplazamiento_col), 0, forma[1] - 1).astype(np.intp)]
    mascara = _mascara_suave(forma, (float(item["fila"]), float(item["col"])),
                             float(item["radio"]), otros)
    mezcla = np.rint(foto.astype(np.float32) * (1.0 - mascara)
                     + fuente.astype(np.float32) * mascara)
    return np.where(mascara > 0.0, np.clip(mezcla, 0, 255), foto).astype(np.uint8)


def _fuente(tamano: int) -> ImageFont.ImageFont:
    """DejaVu Sans Bold; si no está instalada, la fuente por defecto de PIL."""
    try:
        return ImageFont.truetype(RUTA_FUENTE, tamano)
    except OSError:
        return ImageFont.load_default(size=tamano)


def _mascara_texto(texto: str, item: dict[str, Any]) -> Image.Image:
    """Máscara alfa del texto con el tamaño, el desenfoque y el giro que tiene en la foto."""
    alto = max(8, int(round(float(item["alto_px"]))))
    ancho = max(1, int(round(float(item["ancho_px"]))))
    fuente = _fuente(max(12, alto * 4))
    caja = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), texto, font=fuente)
    lienzo = Image.new("RGBA", (max(1, caja[2] - caja[0]), max(1, caja[3] - caja[1])), (0, 0, 0, 0))
    ImageDraw.Draw(lienzo).text((-caja[0], -caja[1]), texto, font=fuente, fill=(255, 255, 255, 255))
    lienzo = lienzo.resize((ancho, alto), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.7))
    return lienzo.rotate(float(item["angulo_texto_deg"]), resample=Image.BICUBIC,
                         expand=True, fillcolor=(0, 0, 0, 0)).getchannel("A")


def _centrar(parche: np.ndarray, forma: tuple[int, int],
             centro: tuple[float, float]) -> np.ndarray:
    """Coloca un parche centrado en (fila, col) sobre un lienzo del tamaño de la foto."""
    lienzo = np.zeros(forma, dtype=np.float32)
    fila_0 = int(round(centro[0] - parche.shape[0] / 2))
    col_0 = int(round(centro[1] - parche.shape[1] / 2))
    destino = (slice(max(fila_0, 0), min(fila_0 + parche.shape[0], forma[0])),
               slice(max(col_0, 0), min(col_0 + parche.shape[1], forma[1])))
    origen = (slice(destino[0].start - fila_0, destino[0].stop - fila_0),
              slice(destino[1].start - col_0, destino[1].stop - col_0))
    lienzo[destino] = parche[origen]
    return lienzo


def _dibujar_serie(foto: np.ndarray, item: dict[str, Any], otros: list[Circulo]) -> np.ndarray:
    """Estampa el número de serie equivocado y añade ruido suave dentro de su círculo."""
    forma = foto.shape
    centro = (float(item["fila"]), float(item["col"]))
    texto = _centrar(np.asarray(_mascara_texto(SERIE_MALA, item), dtype=np.float32) / 255.0,
                     forma, centro)
    valida = _distancia(forma, centro) <= float(item["radio"])
    for (fila, col), radio_otro in otros:
        valida &= _distancia(forma, (fila, col)) > radio_otro
    ruido = np.random.default_rng(SEMILLA).normal(0.0, RUIDO, forma).astype(np.float32)
    salida = (foto.astype(np.float32) - OSCURECIDO * np.where(valida, texto, 0.0)
              + np.where(valida, ruido, 0.0))
    return np.where(valida, np.clip(np.rint(salida), 0, 255), foto).astype(np.uint8)


def _crear_variante(foto: np.ndarray, pieza: dict[str, Any], variante: str) -> np.ndarray:
    """Aplica a la foto el defecto indicado."""
    items = pieza["items"]
    centro = (float(pieza["centro"][0]), float(pieza["centro"][1]))
    clave = CLAVE_ITEM[variante]
    otros = [((float(i["fila"]), float(i["col"])), float(i["radio"]))
             for nombre, i in items.items() if nombre != clave]
    borrada = _borrar(foto, items[clave], centro, otros)
    return _dibujar_serie(borrada, items[clave], otros) if variante == "serie_mala" else borrada


def _hoja_de_contacto(nombres: list[str]) -> None:
    """Hoja 5x2 con las diez piezas reducidas y el nombre encima de cada una."""
    hoja = Image.new("L", (5 * ANCHO_HOJA, 2 * (ALTO_HOJA + ALTO_ETIQUETA)), 128)
    dibujo, fuente = ImageDraw.Draw(hoja), _fuente(16)
    for indice, nombre in enumerate(nombres):
        fila, columna = divmod(indice, 5)
        x, y = columna * ANCHO_HOJA, fila * (ALTO_HOJA + ALTO_ETIQUETA)
        dibujo.text((x + 4, y + 2), nombre, font=fuente, fill=0)
        with Image.open(FOTOS / f"{nombre}.png") as imagen:
            hoja.paste(imagen.resize((ANCHO_HOJA, ALTO_HOJA), Image.LANCZOS), (x, y + ALTO_ETIQUETA))
    hoja.save(FOTOS / "hoja.png")


def generar() -> None:
    """Crea las diez fotos, el escenario de defectos y la hoja de contacto."""
    datos = _leer_posiciones()
    FOTOS.mkdir(parents=True, exist_ok=True)
    piezas: list[dict[str, Any]] = []
    nombres: list[str] = []
    for letra in ("A", "B"):
        pieza = datos[letra]
        original = _abrir(pieza["foto"])
        if original.shape != DIMENSIONES:
            raise ValueError(f"{letra}: se esperaba 1280x1024, no {original.shape[::-1]}")
        for variante in ("ok",) + VARIANTES:
            nombre = f"{letra}_{variante}"
            foto = original if variante == "ok" else _crear_variante(original, pieza, variante)
            Image.fromarray(foto).save(FOTOS / f"{nombre}.png")
            nombres.append(nombre)
            piezas.append({"nombre": nombre, "foto": f"sim/fotos/{nombre}.png",
                           "centro": [float(valor) for valor in pieza["centro"]],
                           "radio_hueco": float(pieza["radio_hueco"]),
                           "angulo_inicial": ANGULOS[len(piezas)]})
    with (ESCENARIOS / "defectos.json").open("w", encoding="utf-8") as fichero:
        json.dump({"piezas": piezas}, fichero, ensure_ascii=False, indent=2)
        fichero.write("\n")
    _hoja_de_contacto(nombres)
    print(f"Generadas {len(nombres)} piezas en {FOTOS}")


def comprobar() -> int:
    """Comprueba las imágenes y el JSON generados; devuelve 0 si todo es correcto."""
    try:
        datos = _leer_posiciones()
        for letra in ("A", "B"):
            pieza, items = datos[letra], datos[letra]["items"]
            original = _abrir(pieza["foto"])
            assert np.array_equal(_abrir(FOTOS / f"{letra}_ok.png"), original), f"{letra}_ok no es la foto original"
            for variante in VARIANTES:
                salida = _abrir(FOTOS / f"{letra}_{variante}.png")
                assert salida.shape == original.shape, f"{letra}_{variante}: tamaño distinto"
                clave = CLAVE_ITEM[variante]
                item, radio = items[clave], float(items[clave]["radio"])
                distancia = _distancia(salida.shape, (float(item["fila"]), float(item["col"])))
                diferencia = np.abs(salida.astype(np.int16) - original.astype(np.int16))
                assert diferencia[distancia > radio * AMPLIACION].max(initial=0) == 0, \
                    f"{letra}_{variante}: cambia fuera del círculo ampliado"
                assert (diferencia[distancia <= radio] > 0).sum() > 100, f"{letra}_{variante}: no se aprecia el defecto"
                assert diferencia[distancia <= radio].mean() > 0.5, f"{letra}_{variante}: defecto demasiado tenue"
                for otra, valor in items.items():
                    if otra == clave:
                        continue
                    zona = _distancia(salida.shape, (float(valor["fila"]), float(valor["col"]))) <= float(valor["radio"])
                    assert diferencia[zona].max(initial=0) == 0, f"{letra}_{variante}: cambia el elemento {otra}"
        with (ESCENARIOS / "defectos.json").open(encoding="utf-8") as fichero:
            defectos = json.load(fichero)["piezas"]
        esperados = [f"{letra}_{variante}" for letra in ("A", "B") for variante in ("ok",) + VARIANTES]
        assert [p["nombre"] for p in defectos] == esperados, "orden o nombres incorrectos"
        assert [p["angulo_inicial"] for p in defectos] == list(ANGULOS), "ángulos incorrectos"
        for pieza in defectos:
            assert set(pieza) == {"nombre", "foto", "centro", "radio_hueco", "angulo_inicial"}, \
                f"{pieza['nombre']}: campos incorrectos"
            assert (RAIZ / pieza["foto"]).is_file(), f"falta {pieza['foto']}"
        with Image.open(FOTOS / "hoja.png") as hoja:
            assert hoja.size == (5 * ANCHO_HOJA, 2 * (ALTO_HOJA + ALTO_ETIQUETA)), "la hoja de contacto no es 5x2"
    except (AssertionError, OSError, KeyError, ValueError) as error:
        print(f"FALLO: {error}")
        return 1
    print("Autotest correcto: 10 piezas, defectos localizados y escenario válido")
    return 0


def main(argv: list[str]) -> int:
    """Genera las fotos o ejecuta el autotest según los argumentos."""
    if "--comprobar" in argv:
        return comprobar()
    generar()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
