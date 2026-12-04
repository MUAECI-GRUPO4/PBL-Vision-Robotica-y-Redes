# Protocolo VCP/1 (Vision Cell Protocol) — interfaz I2 HALCON ↔ módulo de comunicaciones

Fuente única de verdad para HALCON (`hdevelop/`), el simulador (`sim/robot_sim.py`) y el módulo de
comunicaciones de Redes. Si algo cambia aquí, cambia en los tres.

## 1. Transporte y delimitación (P1)

- TCP, local (mismo PC de visión). Por defecto `127.0.0.1:5600`.
- **Rol TCP configurable**: HALCON es *cliente* (conecta) o *servidor* (escucha). El diálogo del
  protocolo es el mismo: HALCON siempre inicia las peticiones y el módulo solo responde.
- **Un mensaje = un objeto JSON plano en una línea, UTF-8, terminada en `\n` (LF)**.
  - Plano: sin objetos ni listas anidadas (HALCON los lee con expresiones regulares).
  - Longitud máxima de línea: 8192 bytes. Más larga se descarta hasta el siguiente `\n`.
  - Una línea que no es JSON válido o no trae `"t"` se descarta y se registra; no cierra la conexión.
- TCP es un flujo de bytes: el receptor **acumula en un búfer y corta por `\n`**. Debe tolerar un
  mensaje partido en varios paquetes y varios mensajes en un solo paquete.
- Por qué línea y no prefijo de longitud: se puede leer y escribir a mano (Hercules, netcat, Wireshark),
  el JSON nunca contiene un `\n` sin escapar, y tras un mensaje corrupto basta descartar hasta el
  siguiente `\n` para recuperar el sincronismo (con prefijo de longitud se pierde para siempre y hay
  que reconectar). Coste: no admite binario; las imágenes viajan por fichero (sección 6).

## 2. Sobre de todo mensaje

| Campo | Tipo | Obligatorio | Significado |
|---|---|---|---|
| `t` | texto | sí | tipo de mensaje |
| `seq` | entero | sí | contador del emisor (+1 por mensaje *nuevo*; una retransmisión repite el `seq`) |
| `re` | entero | solo respuestas | `seq` de la petición que contesta |
| `ts` | texto | sí | hora local ISO-8601 con milisegundos: `2026-11-17T18:48:02.192` |
| `pieza` | texto | si el mensaje es de una pieza (P3) | identificador único, formato `AAAAMMDD-HHMMSS-NNN` |

Cada petición de HALCON recibe **exactamente una** respuesta con `re` = `seq` de la petición (P2).
Respuestas con otro `re` (tardías) se descartan. El módulo no envía mensajes por su cuenta.

## 3. Mensajes HALCON → módulo y su respuesta (P2)

| Petición `t` | Campos propios | Respuesta | Campos de la respuesta |
|---|---|---|---|
| `hello` | `v` (1), `rol` (`vision`), `prog`, `sesion` | `hello_ok` | `ok` (bool), `v`, `motivo` si `ok=false` (P6) |
| `hb` | `ocupado_s` (opcional) | `hb_ok` | — |
| `get_estado` | — | `estado` | `fase`, `ciclo`, `seq_hecho`, `angulo`, `edad_ms` |
| `cmd` | `pieza`, `cmd` (`ROTAR`/`APILAR`), `grados`, `clase`, `clase_txt` | `ack` o `nak` | `nak`: `motivo` |
| `pieza_ini` | `pieza`, `ciclo` | `ack` | — |
| `imagen` | `pieza`, `paso`, `angulo`, `f00`, `f01`, `serie`, `coinc`, `conf`, `fichero`, `roi_r1`, `roi_c1`, `roi_r2`, `roi_c2`, `ms` | `ack` | — |
| `pieza_fin` | `pieza`, `ciclo`, `clase`, `clase_txt`, `faltan`, `serie`, `conf`, `vistas`, `giro_total`, `ms`, `ts_ini`, `ts_fin`, `disco` | `ack` | — |
| `evento` | `nivel` (`INFO`/`WARN`/`ERROR`), `origen`, `texto`, `pieza` (opcional) | `ack` | — |

- `ack` de un `cmd` significa «la orden está completa, escrita y aceptada por el robot». **No**
  significa que la haya terminado: eso se ve en `estado` (`seq_hecho`).
- `nak.motivo` ∈ `no_listo`, `pieza_distinta`, `parametro`, `ocupado`, `enlace_robot`.
- El `seq` de un `cmd` es su identificador de orden. **Idempotencia**: el módulo recuerda la respuesta
  de cada `cmd` ya visto; si llega repetido (retransmisión tras perder el `ack`) devuelve la misma
  respuesta y **no vuelve a ejecutarlo**.
- Los mensajes informativos (`pieza_ini`, `imagen`, `pieza_fin`, `evento`) no condicionan al robot:
  si el módulo cae, visión y robot no dependen de ellos (separación de funciones).

## 4. Estado del robot (`estado`)

| Campo | Valores |
|---|---|
| `fase` | `LIBRE` (sin pieza presentada) · `EN_POSICION` (pieza quieta y presentada) · `MOVIENDO` (ejecuta ROTAR) · `APILANDO` (ejecuta APILAR) · `ERROR` (fallo del robot) · `DESCONOCIDO` (el módulo no tiene dato fresco: nunca el último valor) |
| `ciclo` | entero; el robot lo incrementa cada vez que presenta una pieza nueva |
| `seq_hecho` | `seq` de la última orden **terminada** |
| `angulo` | giro acumulado de la pieza (grados) medido por el robot |
| `edad_ms` | antigüedad del dato en el módulo (un dato viejo nunca parece actual) |

Ciclo normal: `LIBRE → EN_POSICION (ciclo+1) → [ROTAR: MOVIENDO → EN_POSICION]* → APILAR: APILANDO → LIBRE`.

HALCON solo analiza una imagen si ve `fase = EN_POSICION`, `edad_ms ≤ edad_max_ms` **antes y después**
de capturarla. Orden de ROTAR terminada ⇔ `fase = EN_POSICION` y `seq_hecho = seq`. Orden de
APILAR terminada ⇔ `seq_hecho = seq`. Pieza nueva ⇔ `fase = EN_POSICION` y `ciclo` distinto del
último procesado.

## 5. Clases de resultado (`clase` en `cmd APILAR` y `pieza_fin`)

| Código | `clase_txt` | Significado |
|---|---|---|
| 0 | `OK` | «00», «01» y número de serie correcto |
| 1 | `FALTA_00` | no se encontró el sello «00» tras inspeccionar la pieza completa |
| 2 | `FALTA_01` | no se encontró el sello «01» |
| 3 | `SERIE_AUSENTE` | no hay texto parecido al número de serie |
| 4 | `SERIE_INCORRECTA` | hay número pero no coincide con el esperado, o la confianza es baja (R2) |
| 9 | `INDETERMINADA` | fallo del sistema (cámara, robot sin responder…): la pieza se aparta para revisión |

Si faltan varios elementos, `clase` es el primero en el orden 00 → 01 → serie; `faltan` lista todos.
El enunciado habla de «tres tipos de error y pieza correcta» pero enumera cuatro errores: se
codifican los cuatro y el robot puede fusionar montones.

## 6. Imágenes (decisión de diseño)

HALCON y el módulo corren en el mismo PC. HALCON **no manda píxeles por el socket**: guarda un JPEG
anotado (región del código y sellos dibujados, miniatura de ancho configurable) en la carpeta
`imagenes/` y manda su ruta en `imagen.fichero`. El módulo decide qué reenvía por el conducto TLS
(miniatura, comprimida o completa) y mide su impacto en la latencia. HALCON conserva solo las últimas
`imagenes.max` (config) para no llenar el disco.

La pieza da **siempre la vuelta completa** (360/`paso_grados` = 24 vistas), esté o no todo visto antes.
Con las 24 miniaturas y el ángulo del robot de cada una, HALCON reconstruye la cara entera de la pieza
(`disco_montar`: cada miniatura se gira de vuelta alrededor del eje de giro, `disco.*` en la config, y se
pega en un lienzo cuadrado) y la guarda como `imagenes/<pieza>_disco.jpg` (~1300×1300 px). Su ruta va en
`pieza_fin.disco` (cadena vacía si no se pudo montar). **El disco se manda por TLS una sola vez** (1 JPEG en
vez de 24 miniaturas) y el servidor no necesita ni ángulos ni calibración.

## 7. Temporización y fallos (P4, P5, R1)

| Situación | Regla de HALCON |
|---|---|
| Sin respuesta en `t_resp_s` | retransmite (mismo `seq`) hasta `reintentos` veces |
| Reintentos agotados / error de socket / cierre del par | enlace caído: cierra, espera con retroceso exponencial y reconecta (R1) |
| Silencio propio largo (OCR) | antes de un paso largo manda `hb` con `ocupado_s`; cualquier mensaje cuenta como latido |
| Orden no terminada en `t_giro_max_s` / `t_apilar_max_s` | evento `ERROR`, pieza `INDETERMINADA`, no repite la orden |
| Pieza que no termina en `t_pieza_max_s` | igual |
| Reconexión con pieza en curso | pregunta `get_estado`; si `ciclo` y orden coinciden continúa, si no cierra la pieza como `INDETERMINADA` |

El módulo cierra la conexión si no oye nada de HALCON en `t_silencio_modulo_s` (≥ `hb_periodo_s` +
`ocupado_s` máximo).

## 8. Ejemplo de una pieza

```
V→M {"t":"hello","seq":1,"ts":"...","v":1,"rol":"vision","prog":"pbl_final_vision/1.0","sesion":"20261117-184800"}
M→V {"t":"hello_ok","seq":1,"re":1,"ts":"...","ok":true,"v":1}
V→M {"t":"get_estado","seq":2,"ts":"..."}
M→V {"t":"estado","seq":2,"re":2,"ts":"...","fase":"EN_POSICION","ciclo":7,"seq_hecho":0,"angulo":0.0,"edad_ms":40}
V→M {"t":"pieza_ini","seq":3,"ts":"...","pieza":"20261117-184803-001","ciclo":7}
M→V {"t":"ack","seq":3,"re":3,"ts":"..."}
V→M {"t":"imagen","seq":4,"ts":"...","pieza":"20261117-184803-001","paso":0,"angulo":0.0,"f00":0.0,"f01":0.0,"serie":"","coinc":0,"conf":0.0,"fichero":"imagenes/20261117-184803-001_00.jpg","roi_r1":-1,"roi_c1":-1,"roi_r2":-1,"roi_c2":-1,"ms":812}
M→V {"t":"ack","seq":4,"re":4,"ts":"..."}
V→M {"t":"cmd","seq":5,"ts":"...","pieza":"20261117-184803-001","cmd":"ROTAR","grados":30.0}
M→V {"t":"ack","seq":5,"re":5,"ts":"..."}
V→M {"t":"get_estado","seq":6,"ts":"..."}        (sondeo hasta ver EN_POSICION con seq_hecho=5)
...
V→M {"t":"cmd","seq":31,"ts":"...","pieza":"20261117-184803-001","cmd":"APILAR","clase":0,"clase_txt":"OK"}
```

## 9. Variables KRL propuestas (interfaz I5, para acordar con Robótica y Redes)

La pasarela traduce los mensajes anteriores a estas variables globales (KukavarProxy). Las escrituras
no son transaccionales: se escriben primero los parámetros y **al final** `V_CMD_SEQ`, el disparador.
El robot solo ejecuta cuando `V_CMD_SEQ` cambia respecto a la copia que guardó.

| Variable | Tipo KRL | Sentido | Contenido |
|---|---|---|---|
| `V_FASE` | INT | robot → visión | 0 LIBRE, 1 EN_POSICION, 2 MOVIENDO, 3 APILANDO, 9 ERROR |
| `V_CICLO` | INT | robot → visión | piezas presentadas |
| `V_SEQ_HECHO` | INT | robot → visión | `V_CMD_SEQ` de la última orden terminada |
| `V_ANGULO` | REAL | robot → visión | giro acumulado de la pieza (grados) |
| `V_CMD` | INT | visión → robot | 1 ROTAR, 2 APILAR |
| `V_GRADOS` | REAL | visión → robot | grados a girar (ROTAR) |
| `V_CLASE` | INT | visión → robot | 0..4, 9: montón de destino (APILAR) |
| `V_CMD_SEQ` | INT | visión → robot | identificador de orden; **se escribe el último** |
| `V_LATIDO` | INT | robot → visión | contador que el robot sube cada ≤ 0,5 s mientras corre su programa; el puente lo usa para calcular `edad_ms` (si no cambia, el dato envejece y la fase pasa a `DESCONOCIDO`) |

Implementación: servidor intermedio `src/server` (`vcp.py`, sin TLS todavía) y `vision/robot/G4_VISION.src` (lado KRL).

## 10. Página web del servidor (solo lectura)

El servidor intermedio (`src/server`) publica además una página informativa del proceso (no forma parte de VCP/1: no cambia ningún mensaje de §3
ni lo que ve HALCON o el robot). Es **solo lectura**: no hay ninguna ruta que ordene nada al robot.

Argumentos: `--web-puerto` (def. 8081; 0 = sin web), `--web-host` (def. `0.0.0.0`), `--imagenes` (def. `halcon/imagenes`),
`--config` (def. `halcon/config/vision.json`, solo para leer `disco.*` y `vision.paso_grados`).

| Ruta | Respuesta |
|---|---|
| `/` y ficheros de `src/server/web/` | La página (HTML, JS, CSS, modelo 3D). Sin listado de directorios. |
| `/events` | Server-Sent Events: un `snapshot` y después eventos. Un comentario `: ka` cada 15 s. |
| `/img/<nombre>.jpg` | JPEG de la carpeta de imágenes (`^[A-Za-z0-9_.-]+\.jpg$`); nunca una ruta sacada de un mensaje. |
| `/api/estado` | El mismo `snapshot` en JSON, para depurar. |

Cada evento es una línea `data: {json}` con campo `t`:

| `t` | Campos | Cuándo |
|---|---|---|
| `snapshot` | `enlace {halcon, robot}`, `fase`, `ciclo`, `angulo`, `ejes` (6 grados o `null`), `vel` (`{v, vp, tcp}` o `null`), `pieza` (`null` o `{pieza, ciclo, vistas: [eventos imagen]}`), `ultimas` (hasta 20 `pieza_fin`), `kpi {piezas, buenas, malas, ultimo_ms}`, `eventos` (hasta 200), `disco {eje_fila, eje_col, sentido}` (`null` si no se pudo leer), `grados_paso` | primero, al conectar |
| `enlace` | `halcon`, `robot` (bool) | HALCON conecta o se cae; el robot responde o no |
| `ejes` | `a` (A1..A6, grados de `$AXIS_ACT`), `v` (°/s por eje, calculado entre dos lecturas), `vp` (% por eje de `$VEL_AXIS_ACT`, si se lee), `tcp` (m/s de `$VEL_ACT`, si se lee), `ts` | ~8 Hz mientras se lean `$AXIS_ACT`; velocidades del controlador a 2 Hz. El modelo 3D solo usa estos datos, interpolando entre lecturas reales |
| `fase` | `fase` (`LIBRE`, `EN_POSICION`, `MOVIENDO`, `APILANDO`, `DESCONOCIDO`), `ciclo`, `angulo`, `estado_g4` (0-4 o `null`) | al cambiar |
| `pieza_ini` | `pieza`, `ciclo`, `ts` | HALCON manda `pieza_ini` |
| `imagen` | `pieza`, `paso`, `angulo`, `f00`, `f01`, `serie`, `coinc`, `conf`, `ms`, `ancho`, `alto`, `url` (`/img/<fichero>`; `""` si HALCON no guardó) | HALCON manda `imagen` |
| `pieza_fin` | `pieza`, `ciclo`, `clase`, `clase_txt`, `faltan`, `serie`, `conf`, `vistas`, `giro_total`, `ms`, `disco_url` (`""` si no hay), `kpi` | HALCON manda `pieza_fin` |
| `evento` | `nivel`, `origen`, `texto`, `pieza`, `ts` | HALCON manda `evento` |

`kpi`: `piezas` = piezas terminadas, `buenas` = clase 0, `malas` = el resto, `ultimo_ms` = duración de la última.

**Disco en el navegador** (igual que `disco_montar`): `ancho` y `alto` de `imagen` son los de la captura original (1280×1024);
la imagen de `/img` es la anotada, a otro ancho, así que `f = naturalWidth / ancho`. Lienzo cuadrado de lado `2R`, con
`R = f · max(distancia del eje (eje_fila, eje_col) a las 4 esquinas de la captura original)`. Por cada `imagen`, con `ang0`
el ángulo de la primera vista de la pieza: `translate(R, R); rotate(sentido · rad(angulo − ang0)); translate(−eje_col·f, −eje_fila·f); drawImage`.
(Comprobado con las 24 vistas del 26/11: este signo da un disco igual al `disco_montar` de HALCON, diferencia media 2/255; HALCON y `canvas` giran al revés, por eso aquí es `+sentido`.) Las vistas en vivo
llevan los contornos dibujados; al llegar `pieza_fin` se enseña al lado el disco limpio de HALCON (`disco_url`).
