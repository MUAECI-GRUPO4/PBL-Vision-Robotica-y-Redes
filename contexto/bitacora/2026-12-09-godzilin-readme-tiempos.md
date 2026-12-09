# 2026-12-09 · godzilin · tiempos medidos y README del servidor

**Hecho**
- Simulación completa con `--depurar` (robot y HALCON falsos, 2 piezas × 24 vistas reales, imágenes por `img_push`) para sacar los tiempos de cada tramo.
- `src/server/README.md`: secciones «Tiempos medidos», «Montaje de prueba», «Cómo viajan las imágenes» y «Qué usamos y por qué».
- Tests: `test_puente.py` 17, `test_puente_g4.py` 14, `test_web.py` 57 PASS.

**Medido (localhost)**
- VCP HALCON → respuesta: < 1 ms. VCP `imagen` → evento SSE en el navegador: ~0,7 ms.
- JPEG guardado → recibido por `img_push`: mediana 210 ms (150–300), lo marca el sondeo de 0,2 s.
- Pieza completa con el robot falso: ~48 s (24 giros de 2 s).

**Queda / no probado**
- Los mismos tiempos en la red del laboratorio y con el robot real.
- El robot 3D de la web nueva sigue sin verse en un navegador con WebGL.

**Trampa**
- `pkill -f <patrón>` dentro de la misma orden de shell la mata a ella (código 144): lanzar la medida desde un script y matar por PID.
