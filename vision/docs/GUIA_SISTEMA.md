# Guía del sistema: HALCON, servidor y robot (3/12/2026)

Cómo funciona cada parte del PBL de Visión y cómo encajan. Para entenderlo y poder defenderlo. El detalle de cada parte está en `guia_interna/guia_codigo.pdf` (código de HALCON), `docs/PROTOCOLO_VCP.md` (mensajes) y `krl/` del paquete `entrega_prueba_robot` (robot).

## 1. Visión general

```
cámara GigE ──► HALCON ──TCP :5600, VCP/1──► servidor / puente ──KukaVarProxy :7000──► KRC4 (programa KRL)
 (Nano-C1280)   (PC de visión)  JSON por línea                      variables globales      (gira y apila)
```

Reparto de funciones, que es lo que se defiende:

| Parte | Decide | No hace |
|---|---|---|
| **HALCON** | qué hay en cada vista, cuándo girar, la clase de la pieza, el disco reconstruido | no mueve el robot ni ve variables KRL |
| **Servidor / puente** | traducir los mensajes de HALCON a variables del robot y al revés, y aplicar las reglas de seguridad de la orden | no mira imágenes |
| **Robot** | mover la pieza y avisar de su estado | no decide la clase ni cuándo girar |

HALCON siempre pregunta y el servidor solo responde. El robot nunca habla con HALCON: todo pasa por variables globales de KRL que lee y escribe KukaVarProxy.

**Qué existe hoy.** En el laboratorio (26/11) todo el tramo del medio lo hizo un único programa, `puente/puente_kvp.py`, sin TLS: hace de pasarela de visión, servidor y pasarela del robot a la vez. La arquitectura final de Redes (pasarela-V, servidor intermedio con TLS mutuo, pasarela-R) está en el repositorio `PBL-Vision-Robotica-y-Redes` y por ahora son esqueletos (apartado 3).

## 2. HALCON

### Qué hace con cada pieza

1. **Espera pieza.** Sondea `get_estado` hasta ver fase `EN_POSICION` con un `ciclo` que no ha procesado.
2. **Una vista**, 24 veces:
   - comprueba que el robot está quieto, captura y vuelve a comprobar que no se movió (nunca analiza una pieza en movimiento);
   - busca el sello «00» y el «01» con modelos de forma escalados (cualquier posición, giro 0–360° y escala 0,8–1,25). Cada sello tiene varias plantillas; las de solo dígitos pesan 0,9. Umbral de puntuación 0,70. Si «00» y «01» caen a menos de 60 px, gana el mayor;
   - lee el número de serie con Deep OCR, corrige confusiones típicas (O→0, B→8…) y lo compara deslizándolo sobre `038105243`;
   - se queda con la mejor lectura de cada elemento entre todas las vistas;
   - guarda la miniatura (480 px) y un JPEG anotado, y manda un mensaje `imagen`.
3. **Gira.** Tras cada vista, salvo la última, pide `ROTAR 15°` y espera a que el robot termine. Son 23 giros, 345° en total. **Siempre da la vuelta completa**, aunque ya lo tenga todo.
4. **Clasifica** con lo acumulado, por este orden: falta «00» (clase 1), falta «01» (2), serie con menos de 5 cifras (3, ausente), serie no correcta (4), todo bien (0). La clase 9 es un fallo del sistema.
5. **Reconstruye el disco.** Gira cada miniatura de vuelta, según el ángulo del robot, alrededor del eje de giro y la pega en un lienzo. Sale `imagenes/<pieza>_disco.jpg`, de unos 1300 px.
6. **Pide `APILAR`** con la clase, espera a que termine y manda `pieza_fin` (con la clase, la serie, el número de vistas y la ruta del disco).

### Dónde está

Tres módulos en `hdevelop/src`. `2_vision` (cámara, sellos, OCR, disco) y `3_pieza` (ciclo y clasificación) son lo que se defiende y llevan `[CLAVE]`. `1_enlace` es lo auxiliar: arranque, configuración, log, enlace con el servidor y estado del robot. Todo parámetro está en `config/vision.json`.

### Cuando algo falla

| Fallo | Qué hace |
|---|---|
| el robot se movió durante la captura | descarta la vista y repite, hasta 3 veces |
| se pierde el enlace | reconecta con retroceso exponencial y sigue solo si el `ciclo` es el mismo |
| sin respuesta | retransmite con el **mismo** `seq`, y la orden no se ejecuta dos veces |
| el robot no termina un giro (20 s) o el apilado (40 s), cámara sin imagen o pieza de más de 300 s | pieza INDETERMINADA (clase 9) y no repite la orden |

## 3. Servidor

### Lo que hay probado: `puente_kvp.py`

Recibe los mensajes de HALCON (`docs/PROTOCOLO_VCP.md`) y los traduce. Reglas que aplica:

- **Idempotencia.** Recuerda la respuesta de cada orden por su `seq`; una retransmisión recibe el mismo `ack` y no se ejecuta otra vez.
- **Solo ordena con la pieza quieta.** Rechaza con `nak` (`no_listo`, `ocupado`, `parametro`, `enlace_robot`) si el robot no está en posición, si hay otra orden en curso o si los parámetros no valen.
- **El disparador va el último.** Escribe primero los datos de la orden y al final la variable que la dispara.
- **Estado con edad.** En el modo `v` calcula `edad_ms` a partir del latido del robot: si el latido no cambia, el dato envejece y la fase pasa a `DESCONOCIDO`, así HALCON nunca actúa con un dato viejo.
- **Los mensajes informativos** (`pieza_ini`, `imagen`, `pieza_fin`, `evento`) solo se confirman con `ack`. El puente de laboratorio no reenvía nada: las imágenes y el disco se quedan en el disco del PC de visión.

Tiene dos modos:

| Modo | Programa del robot | Cómo se entiende con él |
|---|---|---|
| `v` | `G4_VISION.src` (de prueba, no mueve) | variables `V_FASE`, `V_CICLO`, `V_SEQ_HECHO`, `V_ANGULO`, `V_LATIDO` (las escribe el robot) y `V_CMD`, `V_GRADOS`, `V_CLASE`, `V_CMD_SEQ` (las escribe el puente) |
| `g4pbl2` | `G4PBL2.src` (el real, el del 26/11) | una sola variable, `ESTADO_G4`. Giro fijo de 15°; con `--var-clase ""` no se envía la clase |

En el modo `g4pbl2` el puente interpreta `ESTADO_G4` así: 0 libre, 1 esperando a la cámara, 2 giro pedido, 3 pieza OK, 4 pieza NOK. Solo escribe 2, 3 o 4, y solo si vale 1. Fin de giro es que vuelva a 1. El ciclo se cuenta cada vez que aparece un 1 que no viene de un giro. El ángulo no se mide: se acumula el giro fijo. Sin `V_LATIDO`, un programa parado no se detecta.

### Lo que falta: la arquitectura de Redes

El repositorio `PBL-Vision-Robotica-y-Redes` define pasarela-V, servidor intermedio (dos conductos, TLS mutuo) y pasarela-R, con un protocolo propio. Estado de las ramas hoy: `main` solo tiene estructura y `docs/contratos.md`; `1.3-servidor` tiene un esqueleto que reenvía bytes en bruto, sin TLS; `1.4-pasarela-robot` tiene un esqueleto y el cliente de KukaVarProxy sin implementar; `1.2-pki` no tiene código.

Dos cosas hay que cerrar antes de integrar:

1. **Los dos protocolos no coinciden.** VCP/1 (HALCON–servidor) usa una línea de JSON plano y seis clases. `contratos.md` usa longitud de 4 bytes delante, JSON con `body`, tres clases (`A`, `B`, `REJECT`) y órdenes por rutina, sin `ROTAR`. Hace falta que pasarela-V traduzca, o que se unifiquen.
2. **El disco tiene que llegar al servidor.** HALCON deja la ruta en `pieza_fin.disco`. La pasarela-V debe leer ese JPEG y mandarlo por el conducto 1, en un mensaje nuevo. Hoy `contratos.md` solo prevé una miniatura en base64 dentro de `PIECE_RESULT`.

## 4. Robot

### El programa que se usó: `G4PBL2.src`

Lo hizo Robótica. Se le añadieron 4 cambios y 8 líneas (`G4PBL2_diff.txt`), sin tocar ningún movimiento:

- **Fase B, giro de la pieza.** El robot espera a haber llegado de verdad (`WAIT SEC 0`) y escribe `ESTADO_G4 = 1`. Luego `RotationPhase` espera órdenes de la cámara. Con un 2 llama a `RotatePart`, espera a que el giro termine (`WAIT SEC 0`) y vuelve a escribir 1. Con un 3 sale.
- **Fase C, apilar.** Todavía en espera: el robot se detiene con `HALT`, se retira la pieza a mano y se pulsa Start; entonces escribe `ESTADO_G4 = 0`. HALCON espera hasta 40 s y, si pasan, da la pieza por indeterminada.
- **Reglas de oro.** El robot escribe solo 0 y 1, y no escribe 1 hasta que la pieza está quieta. La cámara escribe solo 2 y 3 (4), y solo cuando vale 1.

El `WAIT SEC 0` es lo que impide que HALCON fotografíe en movimiento: sin él, KRL escribe la variable mientras el robot aún gira, porque las asignaciones no paran el procesamiento adelantado.

### Lo que falta en el robot

- **Apilar por clase.** `G4PBL2_cambios.txt` ya lo describe: leer `V_CLASE` antes de `ESTADO_G4 = 3`, un `SWITCH` con un montón por clase y quitar el `HALT`. Hay que declarar `V_CLASE` en `$config.dat`.
- **Límite del eje A6.** La pieza da siempre 23 giros de 15°, es decir **345°**. El 26/11 el robot ya lo hizo con 4 piezas (24 vistas cada una) sin problema, porque el «01» no se detectaba y no se paraba antes. Solo hay que volver a mirarlo si se sube `vision.paso_grados` o cambia la posición de partida, porque el límite del KR 4 suele ser ±350° (sin verificar).
- **Latido.** `G4PBL2` no tiene `V_LATIDO`; `SPS_latido.txt` propone moverlo al intérprete Submit (sin verificar en el controlador).

### Lo que no se ha probado con el programa de prueba

`G4_VISION.src` no mueve el robot: donde pone «aquí iría» va el movimiento real. Sirve para probar el protocolo completo (ciclo, giro, apilar, latido) sin riesgo.

## 5. Una pieza de principio a fin

| Quién | Paso |
|---|---|
| Robot | presenta la pieza y pone `ESTADO_G4 = 1` |
| HALCON → puente | `get_estado` ve `EN_POSICION` y un ciclo nuevo; manda `pieza_ini` |
| HALCON | captura, analiza, guarda las miniaturas y manda `imagen` |
| HALCON → puente → robot | `cmd ROTAR 15` → el puente escribe `ESTADO_G4 = 2` |
| Robot | gira, espera a quedar quieto y vuelve a 1 |
| HALCON | ve `EN_POSICION` con `seq_hecho` igual a su orden y repite (24 vistas en total) |
| HALCON | clasifica y monta el disco |
| HALCON → puente → robot | `cmd APILAR clase` → el puente escribe 3 (OK) o 4 (NOK) |
| Robot | apila y escribe 0 |
| HALCON → puente | `pieza_fin` con la clase y la ruta del disco |

## 6. Cómo probarlo

| Quiero probar | Cómo |
|---|---|
| HALCON con imágenes, sin robot | `prueba_manual.hdev` con `manual.imagenes` = `img_lab` |
| el ciclo completo sin robot | `python3 sim/robot_sim.py` y `pbl_final_vision.hdev` con `camara.modo` = `archivo` |
| el puente sin robot | `puente/kvp_falso.py` simula KukaVarProxy; `puente/test_puente.py` y `test_puente_g4.py` |
| todo con el robot | paquete `entrega_prueba_robot`: seguir `LEEME.txt` (puente con la IP del KRC4 y HALCON con `modo: gige`) |
| que no se ha roto nada | `tests/run.sh t_comun`, `python3 tests/e2e.py` (15 escenarios, unos 20 minutos) |
