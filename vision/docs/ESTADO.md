# Estado del proyecto final de Visión (PBL) — 2026-12-03 (3 módulos, vuelta completa y disco)

Proyecto: `~/claude/pbl_vision_final` (git local, rama `main`, sin remoto). Enunciados en
`~/claude/PBLs/vision+redes+robotica/`. Informe: `informe/informe.tex` → `informe/informe.pdf` (`tectonic informe.tex`).

## 4/12: servidor intermedio unificado
El puente HALCON–KRC4 y la web de `vision/puente/` pasan a ser el **servidor intermedio de Redes**, un solo proceso en `src/server`.
Detalle, estructura y argumentos: `src/server/README.md`. Resumen de los cambios:
- **Movido sin cambiar el código** (`git mv`): `puente_kvp.py` → `src/server/vcp.py` (protocolo) y `__main__.py` (arranque); `hub.py`, `web.py`,
  `telemetria.py`, `kvp.py`, `depuracion.py`, `probar_kvp.py`, `probar_ejes.py` y `web/` → `src/server/`; `kvp_falso.py`, `halcon_falso.py` y
  `puntos_krl.json` → `src/sims/`; `enviar_imagenes.py` → `src/vision_gw/`; tests → `tests/servidor/`; `G4_VISION.src` y
  `config_dat_variables.txt` → `vision/robot/`; `guia_prueba.*` → `vision/docs/`. `vision/puente/` ya no existe.
- **Arranque:** `python3 src/server --kvp-host <IP>` (antes `python3 puente/puente_kvp.py ...`). Mismos argumentos.
- **Unificado:** el esqueleto de Redes (los dos conductos de las pasarelas) es `src/server/conductos.py`; se abre dentro del mismo proceso con
  `--config-conductos config/ejemplo.ini` y su estado sale en `/api/estado` (`conductos`). También sigue arrancando solo:
  `python3 src/server/conductos.py --config config/ejemplo.ini`. La web es la de `src/server/web/` (la de `src/web/` era solo un diseño).
- **Simplificado:** `servidor_imagenes.py`, `--imagenes-url` y la descarga bajo demanda de `web.py` desaparecen: `img_push` por el 5600 hace lo mismo
  sin abrir el 8082. `enviar_imagenes.py` ya no importa `hub.py` ni `web.py` (solo biblioteca estándar, sirve al PC de HALCON y a la futura
  pasarela de visión). `main()` sale de `puente_kvp.py` a `__main__.py`; las rutas por defecto (`halcon/`, `config/`, `logs/`) se resuelven con
  `carpeta_datos()`: `vision/` en el repo, la raíz en la demo del pendrive.
- **No se quita ninguna función:** mismos dos modos (`v`, `g4pbl2`), misma web (SSE, `/img`, `/api/estado`), mismo `--depurar`, `--halcon-ip`,
  `--recibir-imagenes`, mismos robots y HALCON falsos.
- **Pruebas** (`python3 tests/servidor/test_puente.py`, `test_puente_g4.py`, `test_web.py`): 17, 14 y 55 PASS tras el cambio. `test_web.py`
  ya no necesita las fotos reales (genera 24 vistas falsas) y se quitó su bloque del servidor 8082; se añadió la comprobación de `--config-conductos`.
- **Demo del pendrive:** `tools/preparar_demo.py` copia `src/server`, `src/sims`, `src/vision_gw` y `tests/servidor` con la misma estructura que el repo;
  los `.bat` llaman a `src\server`. **No se ha regenerado ni probado el pendrive** con esta estructura (en este clon faltan `img_lab*` e
  `informe_vision`): probado solo el mismo diseño de carpetas en una copia temporal.
- `tools/puente_portatil.sh` y `tools/krl_a_puntos.py` usan las rutas nuevas.

## 3/12: simplificación, vuelta completa y disco
- HALCON pasa de 7 ficheros / 1941 líneas a `hdevelop/src/{1_enlace,2_vision,3_pieza}.hdevsrc` + 2 programas. Lo que se defiende
  (`2_vision`, `3_pieza`) está marcado con `[CLAVE]`; `1_enlace` es lo auxiliar. `tools/construir.sh` y `tests/run.sh` no cambian.
- La pieza da **siempre** las 24 vistas (aunque esté todo visto) y `disco_montar` reconstruye la cara entera
  (`imagenes/<pieza>_disco.jpg`, ruta en `pieza_fin.disco`). Calibración del eje: `tools/calibrar_eje.py` (laboratorio: fila 648,
  col -376, sentido -1, ya en `config/vision.json`); comprobación visual: `DISCO_VISTAS=... tests/run.sh t_disco`.
- `imagenes.max` sube a 1000 (24 JPG por pieza).

## 3/12: página web del puente (solo lectura)
- `src/server` (antes `puente_kvp.py`) sirve además `http://<IP>:8081` (`--web-puerto`, 0 = sin web; `--web-host` def. `0.0.0.0`): robot 3D en vivo,
  cada foto de HALCON, tira de 24 vistas, disco armándose en el navegador y estado del ciclo. Contrato SSE: `docs/PROTOCOLO_VCP.md` §10.
  Código: `src/server/{hub,web,telemetria}.py`, frontend `src/server/web/`. Pruebas: `tests/servidor/test_web.py` (todo PASS) y `src/sims/halcon_falso.py`
  (manda una pieza completa con las 24 vistas del 26/11). Disco del navegador = `disco_montar` (diferencia media 2/255).
- **El robot real es un KUKA KR 6/2** (placa de la célula 2); no hay URDF público: el modelo es un KR 16-2 (mismo alcance), rotulado «aproximado».
- **Sin verificar en el laboratorio:** formato real de `$AXIS_ACT` por KukaVarProxy (`5_probar_ejes.bat`; si falla la página sigue sin ejes),
  firewall de Windows (puerto 8081) y WebGL del PC. - Escena 3D de la célula modelada a mano desde las fotos (`web/escena.js`: jaula, cinta con 5 discos, torno, pirámide, estación PULIDORA/SOLDADURA, armarios, panel de luz con cámara, pilas OK/NOK en la parte baja del soporte de herramientas; `web/piezas.js`: disco, pinza triple SCHUNK, motores e INALI del robot). Medidas y posiciones **estimadas a ojo**, con la distribución deducida de las fotos 71-73 y 78-79 (robot en el origen mirando a +X: cinta delante en X, torno a la izquierda con la ventana hacia el robot, armario a la derecha, pirámide y estación detrás-izquierda, panel de luz más allá de la cinta). La pieza va en la mano según `ESTADO_G4`, las cajas se llenan con `kpi.buenas/malas`. Sin plano real, y el almacén de carga/descarga no aparece en las fotos: no está modelado. Botón «Ampliar» y `?cam=x,y,z,tx,ty,tz` para el visor.

## Hecho y comprobado (todo en simulación)
- Programa HDevelop `hdevelop/pbl_final_vision.hdev` (generado con `tools/construir.sh` desde `hdevelop/src/*.hdevsrc`).
- Protocolo VCP/1 en `docs/PROTOCOLO_VCP.md`; simulador `sim/robot_sim.py`; defectos `tools/crear_defectos.py`.
- `python3 tests/e2e.py`: **15/15** escenarios (resultados en `docs/resultados_e2e.md`); `tests/run.sh t_comun` 25/25;
  `python3 sim/cliente_prueba.py` 8/8 contra el simulador en marcha.
- Escenario de defectos: 10 piezas clasificadas [0,1,2,3,4,0,1,2,3,4] como se esperaba.
- Ventana de HDevelop (`ejecucion.visualizar=1`) probada con `hrun` sin avisos; no se ha mirado a ojo en la GUI.
- Informe LaTeX de 10 páginas con diagramas, tablas y medidas reales.

## Captura real (pendrive, `Captura de pantalla 2026-11-18 195218.png` → `img_real/`)
Cámara Teledyne DALSA Nano-C1280 GigE, 1280x1024 mono 8 bits, aumento ~2,07x el de la primera simulación. Cambios: cámara simulada a
hueco de 456 px y vistas de 1280x1024; plantillas nuevas (`modelos/`, varias por sello, mejor puntuación); `paso_grados` 15.
Sobre la captura: «00» 0,99, serie 9/9 conf 1,0 (`tests/run.sh t_real`, 6/6). Batería e2e 15/15 otra vez con la nueva escala.

## Pendiente
1. **Portada y reparto**: nombres y DNI de la pareja y reparto del trabajo (marcados en rojo en el informe).
2. Probar en el laboratorio: cámara GigE (`camara.modo=gige`, sin probar), fotos reales ampliadas, defectos reales; rehacer las
   plantillas `modelos/sello_*.png` y los umbrales (`score_sello_min`, `conf_min`, `paso_grados`) con ellas.
3. Acordar con Redes/Robótica el protocolo I2 y las variables KRL (informe, sección 3); etiquetar `v1.0` cuando se entregue.
4. Abrir `hdevelop/pbl_final_vision.hdev` en HDevelop con `python3 sim/robot_sim.py` en marcha y revisar la ventana a ojo.

## Retomar
```
cd ~/claude/pbl_vision_final && git log --oneline | head
tools/construir.sh && python3 tests/e2e.py normal
python3 tools/crear_defectos.py          # regenera sim/fotos/ y sim/escenarios/defectos.json
cd informe && tectonic informe.tex
```
Trampas de HDevelop y medidas: `docs/HALLAZGOS.md`.

- **Robot 3D = datos del robot:** la página mueve el modelo solo con `$AXIS_ACT` (8 Hz), interpolando entre lecturas reales (sin suavizado inventado), y muestra las velocidades: °/s entre lecturas, % por eje de `$VEL_AXIS_ACT` y m/s de `$VEL_ACT` (2 Hz). Los dos nombres de velocidad y su formato real están **sin verificar** en el KRC4 (`5_probar_ejes.bat` los imprime); si no se leen, se muestran los °/s calculados.
- **Escena:** el apilador (soporte de herramientas) está en la esquina diagonal derecha del robot, mirando hacia él; las pilas OK/NOK están sobre su zona plana.
- **Pinza (fotos 74/76):** modelo rehecho: platillo de cambio, bloque de acero, cuerpo prismático con PINZA 1 (lateral), PINZA 3 (diagonal, etiqueta SCHUNK) y PINZA 2 (redonda de 3 dedos, hacia abajo). Los dedos de PINZA 2 están cerrados de base y se abren dentro del agujero central de la pieza (agarre interior) cuando la pieza va en la mano. Recreación a ojo, no CAD del fabricante.
- **Cámara:** el panel de luz va en línea con la verja (lado +X, junto a los armarios), mirando al robot.
- **Registro temporal de prueba (`--depurar`):** `puente.bat` de la demo lo activa y escribe `logs\puente_<fecha>.log` (módulo `src/server/depuracion.py`): respuestas KVP crudas (`$AXIS_ACT`, `$VEL_AXIS_ACT`, `$VEL_ACT`, `ESTADO_G4`) y latencias (resumen cada 10 s), mensajes VCP con HALCON, telemetría, peticiones HTTP/SSE y, desde el navegador, errores de JavaScript, GPU/WebGL y fps (`POST /api/clientlog`, solo con `--depurar`, máx. 4 KB). `5_probar_ejes.bat` guarda `logs\probar_ejes.txt`. Quitar `--depurar` de `puente.bat` cuando ya no haga falta.
- **Home del robot:** el modelo 3D está montado girado 90° (A1 = 0 mira al torno, como el real); las poses simuladas de `src/sims/kvp_falso.py` llevan A1 sumado 90° (con ±185° de rango). Los ángulos que llegan del KRC4 se usan tal cual.
- **Manguera de la pinza con físicas:** cuerda de 22 tramos (Verlet, gravedad, rozamiento y suelo) anclada a la pinza y al antebrazo; cuelga y se balancea al mover el robot. Es solo visual, no colisiona con el resto de la escena.
- **Página en el portátil, HALCON en el PC del laboratorio:** el puente corre en el PC de HALCON y sirve la web en `0.0.0.0:8081`; el portátil solo abre `http://<IP del PC>:8081` (el puente imprime todas las IP del PC). Las imágenes y los ejes viajan por esa conexión, así que no hace falta copiar nada al portátil. Requiere misma red y permitir `python.exe` (o el puerto 8081 entrante) en el cortafuegos del PC.
- **Puente y web en el portátil, HALCON en el PC (verificado el 3/12 con el KRC4 real en solo lectura):** `tools/puente_portatil.sh <IP del PC>` arranca el puente en el portátil (escucha a HALCON en 0.0.0.0:5600 solo desde `--halcon-ip`, lee el KRC4, sirve la web en :8081 y pide las imágenes a `servidor_imagenes.py` del PC por :8082, cacheándolas). En el PC: `6_PC_HALCON_con_puente_en_portatil.bat` (arranca `servidor_imagenes.py` y HALCON con `vision_remoto.json`, `red.host` = IP del portátil). Sin probar todavía con HALCON real en otro equipo.
- **KRC4 real (10.172.21.202, 3/12):** `$AXIS_ACT` devuelve `{E6AXIS: A1 …, E6 0.0}` y el lector lo interpreta bien; `$VEL_ACT` y `$OV_PRO` se leen; **`$VEL_AXIS_ACT` lo rechaza** (se deja de pedir tras 3 fallos). Home real: A2=-90, A3=+90, A5≈+90; el modelo 3D usa ese home. Latencia KVP ~4 ms por lectura.
- **Escena alineada con el KRL real (`G4PBL2_Reviewed.src/.dat`, 3/12):** `tools/krl_a_puntos.py` lee los `E6POS` enseñados, calcula sus ejes con la cinemática del modelo (`tools/cinematica_kr.py`, calibrada con el `$POS_ACT` real del home: el hombro del URDF queda 43 mm más bajo que el real, por eso el robot 3D va sobre una zapata de 43 mm) y escribe `src/sims/puntos_krl.json` (robot falso: ejes de cada punto y de los 10 niveles de cada pila, paso de 40 mm) y `src/server/web/puntos_krl.js` (escena: brida, eje y punta de la pinza en mundo). Mundo de la escena = (−Y, X, Z) de KUKA. De ahí salen: punto de recogida (cinta en x=1,145 m, sensor en y=0,119 m), cámara (la pieza se presenta con el eje de la pinza hacia +X a (1,549; 0,359; 1,241); el panel queda a 25 cm de su cara), y las dos pilas (separadas 32 cm, a z=0,238 m, sobre la zona plana del soporte de herramientas, que se orienta con ellas). Regenerar con `python3 tools/krl_a_puntos.py` si cambia el `.dat`.
- **Robot falso con la trayectoria del KRL:** en modo `g4pbl2` recorre HOME→aprox→pieza→aprox→home_cam→cam_init, gira A6 +15° por orden, y apila (HOME→aprox_place_home→place_home→nivel de la pila→suelta→sube→ESTADO_G4=0→vuelve), con el nivel de cada pila contando como el KRL (`good_cnt`/`bad_cnt`). Los ejes de A6 y A4 son los que dan los bits T de cada punto (p. ej. A6 pasa de −21° a −286° hasta cam_init). `test_puente_g4.py` usa `--t-pick 1.6` porque la fase A ahora dura exactamente `t_pick`.
- **Piezas con físicas (`src/server/web/fisica.js`):** las piezas son objetos de la escena con gravedad, rozamiento, choque entre discos y apilado. La cinta (0,2 m/s hacia −Y) las lleva y para cuando una llega al sensor, como `diPartPresent`/`doConveyor`; al quedar libre arranca y entra una pieza nueva por el extremo. La pinza coge la pieza de la cinta cuando su punta entra en el agujero (pose, no estado) y la suelta sobre la pila cuando baja a su altura; la pieza cae y queda apilada. Si la página se abre con el robot ya con pieza (`ESTADO_G4≥1`), se crea una en la mano; al volver `ESTADO_G4=0` sin haberla soltado por pose, cae en la pila de su clase. Las pilas se siembran con el KPI al cargar y se vacían al pasar de 9 piezas. Altura de pieza 40 mm (`part_height` del KRL).
- **Manguera:** va del racor de la caja blanca INALI (antebrazo, extremo del lado de la muñeca) al soporte de la pinza; longitud = distancia del home × 1,3.
- **Imágenes con HALCON en otro equipo (3/12):** el PC del laboratorio descartaba las conexiones entrantes al puerto 8082 (el puente del portátil daba `imagen remota …: timed out` y la web mostraba 404). Ahora el PC manda cada JPEG nuevo al puente por el puerto 5600 (conexión saliente, la misma de HALCON): `src/vision_gw/enviar_imagenes.py` (mensaje `img_push`, base64) y `src/server --recibir-imagenes` (exige `--halcon-ip`; solo nombre simple `.jpg`, ≤ 8 MB, cabecera JPEG). La web espera hasta 4 s a que llegue una imagen pedida. `6_PC_HALCON_con_puente_en_portatil.bat` y `tools/puente_portatil.sh` ya lo usan; `servidor_imagenes.py` y `--imagenes-url` se eliminaron el 4/12 (ver «Servidor intermedio unificado»).
