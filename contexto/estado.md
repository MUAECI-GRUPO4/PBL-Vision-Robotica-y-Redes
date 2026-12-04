# Estado (actualizar con cada PR)

Última revisión: 2026-12-03. Entrega: 21/12/2026.

## Redes (PBL 1)
- Hecho en `main`: estructura (1.1), contratos borrador C0 y diagramas, PKI propia y TLS, servidor y pasarela del robot, base de la web. Ver ramas `pbl1/1.x-*` y PR cerrados.
- Pendiente de Redes: conductos con `src/proto` y TLS mutuo; pasarela-V sin escribir; `src/gw_robot/kukavarproxy.py` podría reutilizar `src/server/kvp.py`; contrato final acordado con Visión y Robótica; medidas de latencia; variables KRL (1.6) cerradas.

## Visión (`vision/`)
- Hecho y probado en simulación: programa HALCON en 3 módulos, 24 vistas por pieza, disco reconstruido, servidor intermedio unificado en `src/server` (puente `g4pbl2`, web 3D y conductos de Redes), robot falso con la trayectoria del KRL, imágenes remotas. Tests (`tests/servidor/`): `test_puente.py` 17 PASS, `test_puente_g4.py` 14, `test_web.py` 55; `e2e.py` 15/15.
- Probado en el laboratorio: ciclo con cámara y robot reales (2/12); lectura del KRC4 en solo lectura.
- **Sin probar:** HALCON real en el PC con el puente en el portátil; `enviar_imagenes.py` con HALCON real; el pendrive regenerado con la estructura `src\server` (`preparar_demo.py` no se ha ejecutado completo tras la unificación); WebGL del PC del laboratorio; cámara GigE con `camara.modo=gige`.
- Pendiente: portada y reparto del informe, protocolo I2 y variables KRL con Redes/Robótica, etiquetar `v1.0`.
- Más detalle: `vision/docs/ESTADO.md`.
