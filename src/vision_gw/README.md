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
| `imagen` | `VISION_EVENT` con el JPEG de la vista; su mejor lectura da `text`, `confidence` y `region` |
| `pieza_fin` | `VISION_EVENT` con el JPEG del disco |
| `pieza_ini`, `evento`, `cmd`, cambios de `get_estado` | `VISION_EVENT`, para la web |
| `hello`, `hb` | no se envían; se contestan en la pasarela |

- **Identificador de pieza:** HALCON ya crea `AAAAMMDD-HHMMSS-nnn`; la pasarela le pone la `P` delante.
- **Sin servidor o sin robot:** HALCON recibe `fase` = `DESCONOCIDO` y `nak enlace_robot`. Las órdenes no se guardan para enviarlas después: el robot podría moverse cuando ya nadie lo espera (P4).
- **Fotos:** la pasarela lee el JPEG de `images_dir` (del mensaje solo usa el nombre del fichero) y lo manda por el conducto 1, con TLS si está activado. Sale cuando el robot ya ha aceptado la orden, así que viaja mientras la pieza gira. Si falta el fichero o no cabe en `max_message_bytes`, el mensaje va sin foto.
- **Web sin servidor:** los `VISION_EVENT` sí se guardan (hasta 500) y se mandan al reconectar.
- **Retransmisiones:** si HALCON repite un `cmd` con el mismo `seq`, recibe la misma respuesta y la orden no se repite.

## Ficheros

| Fichero | Qué hace |
|---|---|
| `__main__.py` | arranque y `--config` |
| `pasarela.py` | `PasarelaVision`: conducto 1 (latidos y reconexión) y traducción |
| `entrada.py` | `EntradaHalcon`: servidor TCP local para HALCON |
| `enviar_imagenes.py` | solo para HALCON conectado directamente al servidor, sin pasarela: manda los JPEG al puerto 5600, **en claro** |

## Pendiente

1. **Puerto 5600.** Lo usan la pasarela y el puente del servidor. Si corren en el mismo equipo, hay que cambiar uno.
2. **`src/proto`:** hasta que exista, se usa `src/gw_robot/mensajes.py`.
