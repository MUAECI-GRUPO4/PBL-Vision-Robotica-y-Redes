# 2026-12-04 · godzilin · rework de la web (ISA-101) y trazabilidad

**Hecho**
- `hub.py`: `historial.jsonl` y `eventos.jsonl` en `--log-dir`; `/api/historial` en `web.py`; los eventos se recargan al arrancar.
- Web rehecha: `index.html` y `style.css` desde cero, `nav.js`, `historial.js`, `graficos.js`, `util.js` nuevos; `app.js` adaptado (sin tema ni «Ampliar»).
- Pantallas: Resumen, Inspección, Robot, Historial (filtros resultado/tiempo, CSV), Eventos (filtro por nivel) y ficha `#pieza/<id>` con `window.print()`.
- `test_web.py`: comprueba `/api/historial` y los dos `.jsonl`.

**Decidido**
- Criterios ISA-101: gris neutro, color solo en NOK/alarma, estado con forma además de color (● conectado, ▲ sin enlace), botones de 44 px.
- Sin `/api/eventos`: los eventos persistidos entran por el snapshot del SSE.

**Queda / no probado**
- Robot 3D en la página nueva: Firefox sin pantalla no captura WebGL (la versión anterior tampoco), así que no se ha visto.
- Vista previa de impresión de la ficha y navegador real del laboratorio.
- Las NOK de «Eventos» salen del cliente (`pieza_fin`) y no se persisten; tras reiniciar solo quedan los eventos del hub.
- Sin commit ni push.

**Trampa**
- Capturas con Firefox sin pantalla: abrir un perfil aparte (`--no-remote --profile`) y retrasar el evento `load` con una imagen lenta; si no, se captura antes de que lleguen los datos.
