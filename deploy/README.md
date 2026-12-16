# Ejecutables para los tres equipos

Un programa por equipo, para Windows o Linux (64 bits). No hace falta instalar Python.

| Programa | Equipo | Qué arranca |
|---|---|---|
| `pbl-servidor` | PC principal | servidor intermedio y página web (`http://<IP>:8081`) |
| `pbl-robot` | PC de la red del robot | pasarela del robot |
| `pbl-vision` | PC de visión | pasarela de visión y HALCON con el programa de la inspección |

## Preparar cada equipo (una vez)

1. Descomprimir el paquete: `.zip` en Windows, `tar xzf` en Linux. El ejecutable necesita los ficheros que tiene al lado.
2. **Certificados.** Quien gestiona la CA ejecuta una sola vez `src/pki/generar_todo.sh` y reparte por un medio seguro (USB, nunca el repositorio). En cada equipo, los tres ficheros de su carpeta van a `certs/`:

   | Equipo | Carpeta que genera el guion |
   |---|---|
   | `pbl-servidor` | `salida/nodos/servidor/` |
   | `pbl-robot` | `salida/nodos/pasarela_r/` |
   | `pbl-vision` | `salida/nodos/pasarela_v/` |

   Los tres tienen que salir de la misma CA. En Linux, además: `chmod 600 certs/*.key`.
3. **`config.ini`.** Cambiar los `PONER_...`:
   - `pbl-robot`: `server_host` (IP del PC principal) y `kvp_host` (IP del robot).
   - `pbl-vision`: `server_host` (IP del PC principal).
   - `pbl-servidor`: nada.
4. **Cortafuegos.** Solo en el PC principal: permitir las entradas TCP 5001, 5002 y 8081. Los otros dos no abren ningún puerto.
5. **HALCON** (PC de visión): instalado y con licencia; no puede ir dentro del paquete. Si no se encuentra solo, poner la ruta de `hdevelop` en `[halcon] executable`.

## Arrancar

Doble clic, o desde una terminal (en Linux, `./pbl-servidor`). Mejor empezar por `pbl-servidor`, pero el orden no importa: las pasarelas reintentan hasta conectar. `Ctrl+C` para parar. Cada programa guarda su registro en `logs/`.

Windows puede avisar de que el programa es de un editor desconocido, porque no está firmado: «Más información» y «Ejecutar de todas formas».

`pbl-vision` abre HALCON, pero no lo cierra al parar. Con `[halcon] start = no` se abre a mano; entonces hay que definir antes `VISION_DIR` con la ruta de la carpeta `halcon`.

## Programa de HALCON

`pbl-vision/halcon/` lleva el programa, las plantillas y la configuración de la rama `pbl1/vision-final`, con la cámara en modo `gige`. **Si en el laboratorio hay una versión más nueva, copiarla encima** (`hdevelop/`, `modelos/` y `config/`). La calibración del disco también está en `pbl-servidor/vision.json`: tienen que coincidir.

## Si algo falla

| Mensaje | Qué mirar |
|---|---|
| `Falta un dato en config.ini` | queda un `PONER_...` |
| `Faltan certificados` | los tres ficheros de `certs/` y sus nombres |
| `Sin conexión con ...:5001` (o 5002) | IP del servidor, si está arrancado y su cortafuegos |
| `certificate verify failed` | certificados de otra CA, caducados, o la hora del equipo mal puesta |
| `KukaVarProxy no responde` | IP del robot y KukaVarProxy en marcha |
| `HALCON no se abre solo` | `[halcon]` en `config.ini` |

## Construirlos

GitHub los construye y los prueba en Windows y en Linux (`.github/workflows/ejecutables.yml`) con cada pull request que toque el código y en `main`. Se descargan de **Actions**, en la ejecución, apartado *Artifacts*. A mano, en cada sistema:

```bash
pip install -r deploy/requirements.txt
python deploy/construir.py
OUT=build/pki bash src/pki/generar_todo.sh     # certificados solo para la prueba
python deploy/probar.py build/pki/nodos
```

La prueba arranca los tres paquetes con TLS en un solo equipo, con HALCON y robot falsos.
