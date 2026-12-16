# Pasarela de visión (pasarela-V)

Une HALCON, en el PC de visión, con el servidor intermedio por el **conducto 1**. Es la pareja de [`src/gw_robot`](../gw_robot/) y tiene su misma estructura. El formato de los mensajes del conducto es el de [`docs/contratos.md`](../../docs/contratos.md).

```
HALCON ──(VCP/1, TCP local, en claro)──▶ pasarela-V ══conducto 1══▶ servidor ══conducto 2══▶ pasarela-R ──▶ robot
```

HALCON **no cambia**: habla VCP/1 (JSON por líneas, puerto 5600) igual que con el puente de `src/server/vcp.py`.

## Uso

```
python -m src.vision_gw --config config/ejemplo.ini
python tests/vision_gw/test_pasarela.py
```

Solo usa la biblioteca estándar de Python. La configuración está en la sección `[vision]` de `config/ejemplo.ini`.

Con `[tls] enabled = yes` el conducto 1 va por TLS mutuo con [`src/pki`](../pki/). En el `config/<nodo>.ini` de este PC, `cert` y `key` son los de `pasarela_v`.

## Traducción

| HALCON (VCP/1) | Conducto 1 |
|---|---|
| `cmd ROTAR` | `PIECE_RESULT` con `class` = `ROTATE` |
| `cmd APILAR`, clase 0 | `PIECE_RESULT` con `class` = `GOOD` |
| `cmd APILAR`, clase 1 a 4 o 9 | `PIECE_RESULT` con `class` = `BAD` |
| `ack` de un `cmd` | llega `ROBOT_STATUS` de esa pieza con la rutina en marcha |
| `nak` de un `cmd` | llega `ERROR`, se cae el enlace o pasan `ack_timeout_s` |
| `get_estado` | se contesta con el último `ROBOT_STATUS` |
| `imagen` | no se envía; su mejor lectura da `text`, `confidence` y `region` |
| `hello`, `hb`, `pieza_ini`, `pieza_fin`, `evento` | no se envían; se contestan en la pasarela |

- **Identificador de pieza:** HALCON ya crea `AAAAMMDD-HHMMSS-nnn`; la pasarela le pone la `P` delante.
- **Sin servidor o sin robot:** HALCON recibe `fase` = `DESCONOCIDO` y `nak enlace_robot`. Las órdenes no se guardan para enviarlas después: el robot podría moverse cuando ya nadie lo espera (P4).
- **Retransmisiones:** si HALCON repite un `cmd` con el mismo `seq`, recibe la misma respuesta y la orden no se repite.

## Ficheros

| Fichero | Qué hace |
|---|---|
| `__main__.py` | arranque y `--config` |
| `pasarela.py` | `PasarelaVision`: conducto 1 (latidos y reconexión) y traducción |
| `entrada.py` | `EntradaHalcon`: servidor TCP local para HALCON |
| `enviar_imagenes.py` | programa aparte: manda los JPEG de HALCON al puerto 5600 del servidor |

## Pendiente

1. **Web.** La página de `src/server` se alimenta de los mensajes VCP que HALCON manda al puerto 5600 del servidor. Con HALCON conectado a la pasarela no le llegan `pieza_ini`, `imagen`, `pieza_fin` ni `evento`. Falta acordar cómo viajan por el conducto 1.
2. **Puerto 5600.** Lo usan la pasarela y el puente del servidor. Si corren en el mismo equipo, hay que cambiar uno.
3. **Miniatura** (`thumb`) en `PIECE_RESULT` (contratos, pregunta 4).
4. **`src/proto`:** hasta que exista, se usa `src/gw_robot/mensajes.py`.
