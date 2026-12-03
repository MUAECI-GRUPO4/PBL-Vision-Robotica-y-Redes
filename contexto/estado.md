# Estado (actualizar con cada PR)

Última revisión: 2026-12-03. Entrega: 21/12/2026.

## Redes (PBL 1)
- Hecho en `main`: estructura (1.1), contratos borrador C0 y diagramas, PKI propia y TLS, servidor y pasarela del robot, base de la web. Ver ramas `pbl1/1.x-*` y PR cerrados.
- Pendiente: contrato final acordado con Visión y Robótica; medidas de latencia; variables KRL (1.6) cerradas.

## Visión (`vision/`)
- Hecho y probado en simulación: programa HALCON en 3 módulos, 24 vistas por pieza, disco reconstruido, puente `g4pbl2`, web 3D, robot falso con la trayectoria del KRL, imágenes remotas. Tests: `test_puente_g4.py` (14 PASS), `test_web.py`, `e2e.py` 15/15.
- Probado en el laboratorio: ciclo con cámara y robot reales (2/12); lectura del KRC4 en solo lectura.
- **Sin probar:** HALCON real en el PC con el puente en el portátil; `enviar_imagenes.py` con HALCON real; WebGL del PC del laboratorio; cámara GigE con `camara.modo=gige`.
- Pendiente: portada y reparto del informe, protocolo I2 y variables KRL con Redes/Robótica, etiquetar `v1.0`.
- Más detalle: `vision/docs/ESTADO.md`.
