# Plantillas de los sellos (escala de la cámara real: Nano-C1280, 1280x1024)

- `sello_00_real.png`: «00» (dígitos + cajetín) recortado de la captura de CamExpert (`img_real/vista_real.png`).
- `sello_00_sim.png`: «00» de la foto simulada de la pieza B, ampliado x2,07 al aumento real.
- `sello_01_sim.png`: «01» de la foto simulada de la pieza B, ampliado x2,07. Aún no hay captura real del «01».

Se usan varias plantillas por sello porque las marcas del cajetín varían entre piezas: ninguna sola
puntuaba bien a la vez en la foto real (0,99) y en las simuladas (0,61–0,97). Gana la de más puntuación.
En `config/vision.json`: `vision.plantillas_00` y `vision.plantillas_01` (rutas separadas por comas).
Con piezas reales hay que añadir recortes propios (también del «01») y rehacer los umbrales.
