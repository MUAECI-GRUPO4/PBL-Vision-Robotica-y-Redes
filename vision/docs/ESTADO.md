# Estado del proyecto final de Visión (PBL) — PAUSADO el 2026-11-17

Proyecto: `~/claude/pbl_vision_final` (git local, rama `main`, sin remoto). Enunciados en
`~/claude/PBLs/vision+redes+robotica/` (`Proyecto final PBL.pdf` = Visión; `PBL1_enunciado_estudiantes.pdf` = Redes).
Base: ejercicio 7 del PBL básico (`~/claude/pbl_vision/entrega/ej7_cara_interior/`). El enunciado dice Sherlock; se hace en HALCON.

Objetivo: programa HDevelop que habla con el robot por TCP, busca «00», «01» y el número de serie (OCR), pide girar la pieza
hasta verlo todo o dar 360°, y manda apilar según 5 clases; además deja HALCON como cliente/servidor listo para la interfaz
I2 del PBL de Redes (HALCON ↔ módulo de comunicaciones). Al final: informe LaTeX con todo.

## Hecho y comprobado
- `docs/PROTOCOLO_VCP.md`: protocolo VCP/1 (JSON plano por línea, petición/respuesta con `re`, fases del robot, idempotencia
  por `seq`, clases 0–4 y 9, imágenes por fichero, variables KRL propuestas).
- `hdevelop/src/01..05_*.hdevsrc` + `hdevelop/pbl_final_vision.hdevsrc` (principal) → `tools/construir.sh` genera
  `hdevelop/pbl_final_vision.hdev`. Cargan sin errores en `hrun -P -b`.
- `tests/run.sh t_comun`: 25/25 (JSON, configuración, log).
- `sim/robot_sim.py` (escrito por DeepSeek v4-pro, revisado; corregido el orden fotograma→estado) y `sim/cliente_prueba.py`:
  8/8 sin fallos y con `--fallo fragmentar --fallo pegar --fallo basura`.
- Visión sobre vistas simuladas (`tools/generar_vistas.py`): sellos por modelo de forma (umbral 0,70, sin falsos positivos) y
  Deep OCR con `detection_orientation='auto'` (detalles y cifras en `docs/HALLAZGOS.md`).
- Primera ejecución real HALCON ↔ simulador (`tests/e2e.py normal`): conecta, hello_ok, detecta pieza, vista 0 analizada
  (serie `038105243`, 9/9, confianza 1,0, 294 ms) y manda ROTAR. Ahí se vieron los fallos de abajo.

## Fallos conocidos al pausar
1. **Arreglado, SIN PROBAR**: `pieza_ordenar` llamaba `robot_esperar_fin` con los argumentos de salida cambiados de orden → la
   orden aceptada se trataba como «enlace» y tras 3 recuperaciones la pieza salía INDETERMINADA. Ya corregido en `05_pieza`.
2. **Arreglado, SIN PROBAR**: `vcp_conectar` no cerraba la conexión previa (conexiones huérfanas); ahora cierra primero.
3. Arreglado y comprobado: `set_socket_param` con tuplas daba error 1402 (un par por llamada).
4. **PENDIENTE**: `imagen_guardar` da error 1301 (WARN, no fatal). Aislar el operador (`compose3`, `zoom_image_factor`,
   `affine_trans_contour_xld`, `paint_xld`, `write_image 'jpeg 85'`, `make_dir`) con un test pequeño en `tests/`.

## Pendiente, en orden
1. `tools/construir.sh && python3 tests/e2e.py normal` hasta PASS (log en `tests/salida/e2e/normal/logs/`); después toda la
   batería: `python3 tests/e2e.py --lista` (15 escenarios: fragmentación, silencio, cierre, ack perdido, nak, estado viejo,
   robot que no mueve/apila, versión, sin módulo, sin cámara, rol servidor, defectos). `--informe tabla.md` saca la tabla para el informe.
2. `tools/crear_defectos.py` (DeepSeek, INTERRUMPIDO al pausar: 249 líneas sin ejecutar ni revisar). Ejecutarlo, mirar
   `sim/fotos/hoja.png` (¿se ven bien los parches y el texto de `serie_mala`?), corregir. Genera `sim/escenarios/defectos.json`;
   el escenario e2e `defectos` espera clases [0,1,2,3,4,0,1,2,3,4].
3. Ajustar visión si hace falta (`config/vision.json`: `score_sello_min`, `paso_grados`, `conf_min`). Las plantillas
   `modelos/sello_00.png` y `sello_01.png` salen de la pieza B simulada: probar también con las 3 figuras del enunciado
   (`pdfimages -png "Proyecto final PBL.pdf" ...`) y, si hay lab, con fotos reales.
4. Probar la ventana de HDevelop (`ejecucion.visualizar=1`, no probada): `python3 sim/robot_sim.py` en una terminal, abrir
   `hdevelop/pbl_final_vision.hdev` en HDevelop y F5.
5. Informe LaTeX (`tectonic`): arquitectura y diagrama de flujo, variables KRL con tipos (protocolo §9), protocolo y diagramas de
   secuencia, algoritmo (modelos de forma vs. alternativas, OCR), tabla de pruebas de fallo (e2e), medidas (latencia
   petición/respuesta en el `resumen:` del log, tamaños de imagen completa/JPEG/miniatura), decisión 5 clases vs «3 errores + OK»
   del enunciado, limitaciones (todo simulado; GigE sin probar; sin fotos reales ampliadas ni de defectos), uso de IA
   (DeepSeek escribió simulador y generador de defectos; el resto Claude). Portada: nombres y DNI de la pareja (los da el usuario).
6. Acordar con Redes/Robótica el protocolo I2 y las variables KRL; etiquetar `v0.1` en git cuando pase la batería.

## Decisiones tomadas (no reabrir sin motivo)
JSON plano por línea (se puede teclear en Hercules y resincroniza); HALCON inicia siempre las peticiones; rol TCP cliente o servidor
por configuración; imágenes anotadas por fichero (el módulo decide qué sube por TLS); id de pieza `AAAAMMDD-HHMMSS-NNN`; cinco clases
más la 9; configuración 100 % en `config/vision.json` validada al arrancar (sin valores por omisión en el código); la pieza solo se
analiza con el robot `EN_POSICION` y dato fresco antes y después de capturar.

## Cómo retomar
```
cd ~/claude/pbl_vision_final && git log --oneline | head
tools/construir.sh
python3 tests/e2e.py normal            # o --lista / sin argumentos
tests/run.sh t_comun
python3 sim/robot_sim.py               # simulador a mano (puerto 5600)
```
