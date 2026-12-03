# Plantillas de los sellos (escala de la cámara real: Nano-C1280, 1280x1024)

- `sello_00_real.png`: «00» (dígitos + cajetín) recortado de la captura de CamExpert (`img_real/vista_real.png`).
- `sello_00_sim.png`: «00» de la foto simulada de la pieza B, ampliado x2,07 al aumento real.
- `sello_01_sim.png`: «01» de la foto simulada de la pieza B, ampliado x2,07. Aún no hay captura real del «01».

Se usan varias plantillas por sello porque las marcas del cajetín varían entre piezas: ninguna sola
puntuaba bien a la vez en la foto real (0,99) y en las simuladas (0,61–0,97). Gana la de más puntuación.
En `config/vision.json`: `vision.plantillas_00` y `vision.plantillas_01` (rutas separadas por comas).
Con piezas reales hay que añadir recortes propios (también del «01») y rehacer los umbrales.

## Plantillas del laboratorio (24/11, cámara real en modo gige)
- `sello_01_real.png`, `sello_01_digitos_real.png`, `sello_00_digitos_real.png`: recortes de `img_lab/` (capturas reales).
- `sello_*_digitos*.png` solo llevan los dígitos y se usan con peso `vision.peso_digitos` (0,9): detectan el sello con el cajetín cortado.
- Las plantillas `*_sim` y `sello_*_digitos.png` (de fotos antiguas, borrosas) subían el ruido sin sello a 0,4–0,5: solo se usan en `tests/e2e.py`.
- Comprobación: `tests/run.sh t_lab` (48 capturas de `img_lab/`, que no está en git).

## Arreglo del 26/11 (01 no leído con la luz del laboratorio)
- Con `'auto'` sobre la plantilla entera, el modelo de `sello_01_real.png` tenía ~3900 contornos, casi todos del
  grano del fondo. Con el fondo saturado del 26/11 ese grano no está y el 01 puntuaba 0,3 aunque se veía.
- Ahora `modelo_sello` (en `2_vision.hdevsrc`) crea el modelo solo con las ranuras (mediana + black top-hat + umbral
  automático + trozos de más de 300 px) y contraste `[8, 20, 20]`: ~400 contornos. 01 presente 0,83-0,96.
- `vision.dist_sellos_min_px` = 150: la plantilla de dígitos del 01 cae a veces sobre el 00 a ~70 px.
- Hecho en el laboratorio sobre `Prueba_robot_26nov` (pendrive) y traído al repo el 3/12.
