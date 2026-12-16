# Servidor intermedio (tarea 1.3)

Un solo proceso que reúne lo que antes eran el esqueleto de Redes (`src/server`) y el puente con la web de Visión (`vision/puente`):

```
HALCON ─VCP/1, TCP 5600─►  vcp.py ──KukaVarProxy :7000──► KRC4
(PC visión)                  │  ▲
                             │  └─ telemetria.py: ejes y fase (8 Hz)
                             ▼
                          hub.py ─► web.py ─ SSE + /img ─► navegador (:8081, solo lectura)
pasarela-V ══conducto 1══╗
                          ╠═ conductos.py (TLS mutuo)
pasarela-R ══conducto 2══╝
```

Hay dos formas de arrancarlo:

- **Con pasarelas** (`--config-conductos`, la de la entrega): todo llega por los dos conductos. El servidor no conecta con el robot ni abre el puerto 5600; los ejes de la web llegan en `ROBOT_TELEMETRY`.
- **Sin pasarelas** (`--kvp-host`, la parte de arriba del dibujo): puente directo HALCON–robot, **en claro**, para pruebas de Visión. Con `[tls] enabled = yes` el servidor no deja usarlo.

Las referencias a `vision/…` (docs, herramientas, KRL) son del proyecto de Visión, que llega a `main` con la rama `pbl1/vision-final`.

Guía didáctica con dibujos y ejemplos: `docs/guia_servidor/guia_servidor.pdf` (fuente LaTeX en la misma carpeta, `tectonic guia_servidor.tex`).

## Ficheros

| Fichero | Qué hace |
|---|---|
| `__main__.py` | Arranque y argumentos. `python3 src/server ...` |
| `vcp.py` | Protocolo VCP/1: `Puente` (modo `v`, variables `V_*`) y `PuenteG4` (modo `g4pbl2`, `ESTADO_G4`); servidor TCP del puerto 5600 y recepción de `img_push` |
| `kvp.py` | Cliente de KukaVarProxy |
| `telemetria.py` | Hilo que lee ejes (`$AXIS_ACT`), velocidades y fase del KRC4 para la web; `RobotDePasarela` los toma del conducto 2 |
| `hub.py` | Estado compartido y reparto de eventos a los navegadores (cola por suscriptor). Persiste `historial.jsonl` (una línea por pieza terminada, con sus vistas) y `eventos.jsonl` en `--log-dir` (def. `logs/`); los eventos se recargan al arrancar |
| `web.py`, `web/` | Servidor HTTP de solo lectura (`/`, `/events`, `/img/<n>.jpg`, `/api/estado`, `/api/historial`) y la página: 4 pantallas (En vivo, Robot, Datos, Historial) más la ficha de pieza `#pieza/<id>` imprimible; estilo ISA-101 (grises, color solo en OK/NOK y alarmas) |
| `web/nav.js`, `vivo.js`, `historial.js`, `graficos.js`, `util.js` | Rutas por `#hash`; pieza actual (foto, veredicto y sellos); historial con búsqueda, filtros, orden y eventos, y ficha; cifras del día, pasos, velocidades, piezas por hora y defectos en SVG; utilidades y `pasaFiltro` (prueba: `node tests/servidor/test_filtro.mjs`) |
| `conductos.py` | Los dos conductos de Redes (visión y robot), con TLS mutuo (`src/pki/tls_comun.py`) |
| `depuracion.py` | Registro temporal `--depurar` |
| `probar_kvp.py`, `probar_ejes.py` | Comprobar la conexión con el KRC4 sin HALCON |

Fuera de esta carpeta: `src/sims/` (`kvp_falso.py` robot falso, `halcon_falso.py`, `puntos_krl.json`), `src/vision_gw/enviar_imagenes.py` (corre en el PC de HALCON), `tests/servidor/` (pruebas).
Los módulos se importan entre sí por nombre (sin paquete), así que funciona igual con el Python portable de Windows: `python src\server`.

## Uso

```
python3 src/server --kvp-host 10.172.21.202 --modo g4pbl2 --var-clase ""      # HALCON en el mismo equipo
python3 src/server --kvp-host IP_KRC4 --modo g4pbl2 --host 0.0.0.0 --halcon-ip IP_PC --recibir-imagenes   # HALCON en otro PC
python3 src/server --config-conductos config/servidor.ini                      # con las pasarelas (entrega)
python3 src/server/conductos.py --config config/ejemplo.ini                    # solo los conductos, como antes
```
Argumentos principales: `--puerto` (5600), `--web-puerto` (8081; 0 = sin web), `--web-host`, `--imagenes`, `--halcon-ip`, `--recibir-imagenes`, `--depurar`, `--log-dir`, `--config` (`vision.json`, para leer `disco.*`). Sin `--imagenes`, `--config` ni `--log-dir`, usa `halcon/…` y `logs/` de `vision/` (repo) o de la raíz de la demo.
En el PC de HALCON: `python src/vision_gw/enviar_imagenes.py --destino IP_SERVIDOR:5600 --carpeta halcon/imagenes`.

## Pruebas
`python3 tests/servidor/test_puente.py`, `test_puente_g4.py` y `test_web.py` (robot y HALCON falsos; no necesitan hardware ni fotos reales).

## Tiempos medidos
Medido el 9/12/2026 en simulación (todo en `127.0.0.1` de un portátil, 2 piezas × 24 vistas reales del 26/11, `--depurar`) salvo donde se indica.
Los tiempos internos salen del registro de `--depurar` (marca al recibir y al responder cada mensaje); el del navegador, de un cliente SSE que anota la hora de llegada.

| Tramo | Tiempo | Notas |
|---|---|---|
| Mensaje VCP de HALCON → respuesta del servidor (`hello`, `pieza_ini`, `imagen`, `cmd`, `get_estado`, `pieza_fin`) | < 1 ms (mediana 0 ms, máx. 1 ms) | 1126 `get_estado`, 48 `cmd ROTAR`, 48 `imagen`. Es tiempo dentro del servidor: falta sumar la red del laboratorio, sin medir |
| Lectura o escritura de una variable por KukaVarProxy | ~4 ms con el KRC4 real (3/12); 0,1 ms con el robot falso | Resumen cada 10 s en el registro (`kvp-resumen`) |
| Evento al navegador (mensaje `imagen` de HALCON → evento SSE recibido) | mediana 0,7 ms, máx. 1,1 ms | El evento lleva la URL de la imagen, no la imagen |
| JPEG guardado por HALCON → recibido en el servidor (`img_push`) | mediana 210 ms (150–300 ms) | Lo marca el sondeo de la carpeta cada 0,2 s de `enviar_imagenes.py`, no la red; JPEG de ~20 KB (+33 % en base64) |
| Navegador pide `/img/<n>.jpg` antes de que llegue | espera hasta 4 s | Solo con `--recibir-imagenes`; después, 404 |
| Telemetría para el robot 3D | ejes cada 125 ms (8 Hz); `$VEL_ACT` y `$OV_PRO` cada 500 ms (2 Hz) | 843 eventos `ejes` en ~104 s |
| Una vista (girar 15° + foto) | ~2 s con el robot falso (`--t-giro 2`) | Con HALCON real: OCR 0,25–0,6 s por vista y búsqueda de sello ~20 ms (`vision/docs/HALLAZGOS.md`) |
| Pieza completa (recoger, 24 vistas, apilar) | ~48 s con el robot falso | Con el robot real, sin medir |

Conclusión: el servidor no es el cuello de botella; el ciclo lo marcan el robot (giros) y el OCR. Para repetir la medida: arrancar como en «Montaje de prueba» con `--depurar` y leer `logs/puente_<fecha>.log`.

## Montaje de prueba
**Simulación (sin hardware)**, un portátil Linux, cada orden en su terminal:
```
python3 src/sims/kvp_falso.py --modo g4pbl2 --puerto 7000                    # robot falso con la trayectoria del KRL
python3 src/server --modo g4pbl2 --kvp-host 127.0.0.1 --halcon-ip 127.0.0.1 --recibir-imagenes --imagenes /tmp/S --depurar
python3 src/vision_gw/enviar_imagenes.py --destino 127.0.0.1:5600 --carpeta /tmp/H
python3 src/sims/halcon_falso.py --puente 127.0.0.1:5600 --imagenes /tmp/H --vistas <carpeta con 24 vistas> --prefijo <prefijo> --piezas 2
```
y la web en `http://localhost:8081`. HALCON falso escribe las vistas en una carpeta distinta de la que sirve el servidor, así que las imágenes recorren el mismo camino que con dos equipos.
Pruebas automáticas: `test_puente.py` 17 PASS, `test_puente_g4.py` 14 PASS, `test_web.py` 57 PASS (9/12).

**Laboratorio:** robot KUKA KR 6/2 de la célula 2 con KRC4 y KukaVarProxy (puerto 7000); PC con HDevelop/HALCON y la cámara Teledyne DALSA Nano-C1280 GigE (1280×1024, mono 8 bits); portátil con el servidor y la web.
Probado: ciclo completo con cámara y robot reales con el servidor en el PC (2/12) y lectura del KRC4 en solo lectura desde el portátil (3/12).
Sin probar: HALCON real en el PC con el servidor en el portátil y `enviar_imagenes.py` con HALCON real.

## Cómo viajan las imágenes
1. HALCON guarda cada vista como `halcon/imagenes/<pieza>_<paso>.jpg` y manda el mensaje VCP `imagen` con la **ruta** (`fichero`), no los bytes.
2. Si el servidor está en el mismo equipo, lee el JPEG del disco y no hace falta nada más.
3. Si está en otro equipo **con la pasarela de visión** (`--config-conductos`), el JPEG llega dentro de `VISION_EVENT` por el conducto 1, con TLS si está activado. El servidor lo guarda en `--imagenes` antes de publicar el evento, con las mismas comprobaciones que `img_push`.
4. Sin pasarela y en otro equipo, `enviar_imagenes.py` (en el PC de HALCON) mira la carpeta cada 0,2 s y manda cada JPEG nuevo en una línea `img_push` (JSON con el JPEG en base64) por una conexión **saliente** al puerto 5600, el mismo de HALCON.
   El servidor solo la acepta desde `--halcon-ip`, con nombre simple `.jpg`, ≤ 8 MB y cabecera JPEG (`FF D8`); la guarda en `--imagenes` y responde `ack`.
5. El hub publica un evento SSE `imagen` con la URL `/img/<nombre>.jpg`, el ángulo y el resultado de esa vista.
6. El navegador pide la imagen por HTTP. Si todavía no ha llegado, el servidor espera hasta 4 s.
7. Con las 24 vistas el navegador monta el disco desenrollado (coincide con `disco_montar` de HALCON, diferencia media 2/255); al acabar, `pieza_fin` trae además el disco de HALCON (`<pieza>_disco.jpg`).

Por qué así: el cortafuegos del PC del laboratorio descartaba las conexiones entrantes (la vía antigua por el 8082 daba `timed out`), así que es el PC quien abre la conexión.
Base64 porque VCP/1 es JSON por líneas; el SSE lleva solo la URL para que un navegador lento no retrase a HALCON.

## Qué usamos y por qué
- **Solo biblioteca estándar de Python:** el PC del laboratorio usa Python 3.14 embebido de Windows, sin `pip`. Por eso `ThreadingHTTPServer`, `json`, `socket` y `queue`, sin Flask ni WebSockets.
- **SSE en vez de WebSockets:** los datos solo van del servidor al navegador; es HTTP normal, `EventSource` reconecta solo y no hace falta ninguna librería. Al conectar llega un `snapshot` con el estado y luego los eventos.
- **Una cola por navegador (200 eventos):** si un navegador va lento se le descartan los eventos viejos; nunca frena al puente ni al robot.
- **Web de solo lectura:** nada en la página ordena nada al robot. HALCON solo se acepta desde su IP y `/img/` rechaza rutas raras (`..`, `%00`, `CON.jpg`…), comprobado en `test_web.py`.
- **Un dato viejo nunca pasa por actual:** si el robot no responde, la fase es `DESCONOCIDO` y `edad_ms` crece.
- **Robot 3D con datos reales:** three.js r187 y `urdf-loader` (copiados en `web/vendor/`, sin CDN: la página funciona sin Internet) con el URDF del KR 16-2 (el KR 6/2 no tiene URDF público; mismo alcance, rotulado «aproximado», sobre una zapata de 43 mm para igualar la altura del hombro).
  El modelo se mueve solo con `$AXIS_ACT` a 8 Hz, interpolando entre lecturas reales, sin animación inventada.
- **Escena alineada con el KRL:** `vision/tools/krl_a_puntos.py` convierte los `E6POS` enseñados a ejes con una cinemática propia; la cinta, la cámara y las pilas salen de esos puntos.
- **Física propia y pequeña (`web/fisica.js`):** discos con gravedad, choque y apilado, cinta a 0,2 m/s que para en el sensor, y la manguera de la pinza como cuerda Verlet de 22 tramos. ~180 líneas frente a una librería de física entera; es solo visual.
- **Estilo ISA-101:** fondo gris, color solo para NOK y alarmas, pocos elementos por pantalla y una barra roja que solo aparece si falla un enlace o se rechaza una orden, para leerse de un vistazo en el laboratorio.
- **Historial en JSONL** (`historial.jsonl`, `eventos.jsonl`): una línea por pieza o evento, solo se añade, se lee con cualquier editor y sobrevive a reinicios sin base de datos.
- **Robot y HALCON falsos:** todo el servidor y la web se prueban sin laboratorio; el robot falso recorre la trayectoria del KRL real.

## Cambios de la unificación (4/12/2026)
Detalle completo en `vision/docs/ESTADO.md` (sección «4/12: servidor intermedio unificado»). En corto: todo `vision/puente/` se movió aquí;
`main()` pasó de `puente_kvp.py` a `__main__.py`; `conductos.py` es el antiguo `servidor.py` más un `main()` propio y un enganche opcional a `/api/estado`;
se eliminó la vía de imágenes por el puerto 8082 (`servidor_imagenes.py`, `--imagenes-url`), que `img_push` por el 5600 sustituye; ninguna otra función se quitó.

## Pendiente (sin cambiar de sitio)
- Falta `src/proto`: los conductos usan una copia mínima del formato de mensajes.
- `src/gw_robot/kukavarproxy.py` es un esqueleto: `kvp.py` ya hace ese trabajo y podría reutilizarse cuando se implemente la pasarela-R.
- La web de Redes prevista en `src/web/README.md` (pestañas Estado, Piezas, Robot, Eventos, Métricas) no existe; hoy se usa la página 3D de `web/`.
