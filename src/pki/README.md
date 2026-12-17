# PKI propia y TLS mutuo (tarea 1.2, DG)

CA del grupo y un certificado por nodo con SAN para los dos conductos TLS (requisitos S1–S6).
Aquí solo van los **scripts**: las claves privadas y los certificados generados no se versionan.

## Contenido previsto

| Fichero | Commit | Qué hace |
|---|---|---|
| `generar_ca.sh` | C1 | Crea la CA propia (ECDSA P-256, 10 años) |
| `generar_nodo.sh` | C1 | Emite el certificado de un nodo con su SAN y su uso (`serverAuth` o `clientAuth`) |
| `generar_todo.sh` | C2 | Emite los certificados del servidor y de las dos pasarelas |
| `tls_comun.py` | C3 | TLS mutuo reutilizable para el servidor y las pasarelas |
| `generar_pruebas.sh` | C4 | Certificados inválidos para las pruebas de rechazo (CA ajena, caducado, autofirmado, nombre incorrecto) |

## Uso

Requisitos: `bash` y OpenSSL 3. En Windows, ejecutar desde **Git Bash** (trae los dos).
Los scripts los ejecuta **solo quien gestiona la CA**, una vez; el resto de nodos recibe los ficheros ya hechos.

### Paso a paso en Windows o en Linux

Conviene dejar la salida **fuera del repositorio** con `OUT` (ruta relativa o absoluta): así `private/ca.key` no acaba nunca en una copia del repositorio ni en `dist/`.

**Windows** (abrir *Git Bash* desde el menú Inicio; no sirven PowerShell ni `cmd`):

```bash
cd /d/ruta/al/PBL-Vision-Robotica-y-Redes        # la unidad D: es /d/ en Git Bash
OUT=/d/ruta/pki bash src/pki/generar_todo.sh     # también vale OUT=../pki o OUT=D:/ruta/pki
```

**Linux**:

```bash
cd ~/PBL-Vision-Robotica-y-Redes
OUT=~/pki bash src/pki/generar_todo.sh
chmod 700 ~/pki/nodos/* && chmod 600 ~/pki/nodos/*/*.key
```

En los dos casos tiene que salir `OK` para los tres nodos y quedar `<OUT>/nodos/{servidor,pasarela_v,pasarela_r}/` con tres ficheros cada una. Después, cada carpeta va por USB a `certs/` de su equipo (en Windows, por ejemplo, `Copy-Item F:\pki\pasarela_v\* C:\PBL\pbl-vision\certs\`). Al terminar, borrar el USB. `<OUT>/private/` se queda solo en este equipo.

> En Git Bash, `openssl.exe` es un programa de Windows y no entiende rutas como `/d/...`. Los scripts las convierten solos con `cygpath -m` (`/d/ruta` → `D:/ruta`); en Linux esa conversión no se hace porque `cygpath` no existe.

### Los tres nodos de una vez (C2)

```bash
cd src/pki
bash generar_todo.sh
# con la IP real del servidor en el laboratorio, cuando esté fijada:
SAN_SERVIDOR_EXTRA="IP:10.172.21.50" bash generar_todo.sh
```

`generar_todo.sh` crea la CA si no existe (si existe, la reutiliza: nunca la regenera), emite los certificados del servidor y de las dos pasarelas, comprueba cada uno con `openssl verify -purpose` y deja un **paquete por nodo**:

```
salida/nodos/servidor/     ca.crt  servidor.crt    servidor.key     (clave 600, carpeta 700)
salida/nodos/pasarela_v/   ca.crt  pasarela_v.crt  pasarela_v.key
salida/nodos/pasarela_r/   ca.crt  pasarela_r.crt  pasarela_r.key
```

Cada paquete se copia **entero** a `certs/` del nodo correspondiente (por un medio seguro, nunca por el repositorio) y encaja con la sección `[tls]` de su `config/<nodo>.ini`. En Linux, después de copiar: `chmod 700 certs && chmod 600 certs/*.key`. La clave de la CA no está en ningún paquete.

Los certificados de nodo se vuelven a emitir en cada ejecución (sirve para añadir una IP al SAN); hay que volver a repartir los paquetes. Variables: `OUT`, `DIAS` y `SAN_SERVIDOR_EXTRA`.

> En Windows (Git Bash, NTFS) `chmod` no restringe el acceso de verdad: los permisos 600/700 solo tienen efecto en Linux, que es donde se ejecutan los nodos.

### Un nodo suelto (C1)

```bash
# 1) CA del grupo (se niega a sobrescribir una existente; forzar con FORZAR=1)
bash generar_ca.sh

# 2) Un certificado por nodo: <nombre> <server|client> "<SAN>"
bash generar_nodo.sh servidor   server "DNS:servidor.pbl1.local,IP:127.0.0.1"
bash generar_nodo.sh pasarela_v client "DNS:pasarela-v.pbl1.local"

# 3) Comprobar
openssl verify -CAfile salida/ca.crt salida/servidor.crt salida/pasarela_v.crt
openssl x509 -in salida/servidor.crt -noout -text     # SAN, CA:FALSE y EKU
```

Variables opcionales: `OUT` (carpeta de salida, por defecto `./salida`), `CA_DIR` (dónde está la CA, por defecto `./salida`) y `DIAS` (validez: 3650 para la CA, 365 para los nodos).

Resultado (todo dentro de `salida/`, que git ignora):

```
salida/ca.crt                 # público: se copia a todos los nodos
salida/<nodo>.crt             # público: certificado del nodo
salida/private/ca.key         # secreto: no sale del equipo que gestiona la CA
salida/private/<nodo>.key     # secreto: solo al nodo correspondiente
```

Comprobaciones de rechazo útiles:

```bash
# un certificado de servidor no vale como cliente -> "unsuitable certificate purpose"
openssl verify -purpose sslclient -CAfile salida/ca.crt salida/servidor.crt
# un nombre que no está en el SAN -> "hostname mismatch"
openssl verify -CAfile salida/ca.crt -verify_hostname otro.pbl1.local salida/servidor.crt
```

## Nombres y rutas (los que usa `generar_todo.sh`; pendiente de confirmar con Di y Se)

Sigue la sección `[tls]` de [`config/ejemplo.ini`](../../config/ejemplo.ini): cada nodo lee sus ficheros de `certs/`, que no se versiona.

| Nodo | SAN | Rol TLS | Ficheros en el nodo |
|---|---|---|---|
| Servidor intermedio | `DNS:servidor.pbl1.local`, `IP:127.0.0.1` (pruebas en un equipo) | servidor en los dos conductos (puertos 5001 y 5002) | `certs/ca.crt`, `certs/servidor.crt`, `certs/servidor.key` |
| Pasarela de visión | `DNS:pasarela-v.pbl1.local` | cliente del conducto 1 | `certs/ca.crt`, `certs/pasarela_v.crt`, `certs/pasarela_v.key` |
| Pasarela del robot | `DNS:pasarela-r.pbl1.local` | cliente del conducto 2 | `certs/ca.crt`, `certs/pasarela_r.crt`, `certs/pasarela_r.key` |

- La IP real del servidor se añade al SAN con `SAN_SERVIDOR_EXTRA` cuando esté fijada (las pasarelas conectan a esa IP y la verifican). Las pasarelas no necesitan IP en su SAN: el servidor comprueba su nombre DNS.
- El servidor comprobará el SAN del cliente según el puerto: en el 5001 solo acepta `pasarela-v`; en el 5002, solo `pasarela-r`.
- Hasta el hito H3 los conductos van en claro (acuerdo del reparto); después basta con apuntar la configuración a los certificados.

## Módulo TLS para los nodos (C3): `tls_comun.py`

Solo biblioteca estándar (`ssl`), Python 3.7 o superior. Las rutas salen de la sección `[tls]` de la configuración (R5).

```python
from src.pki import tls_comun

# Servidor intermedio: un contexto; el nombre esperado del cliente depende del puerto
ctx = tls_comun.contexto_servidor(**tls_comun.rutas_desde_config(cfg))
tls = tls_comun.aceptar(conn, ctx, "pasarela-v.pbl1.local")   # puerto 5001 (5002: pasarela-r)

# Pasarela (cliente)
ctx = tls_comun.contexto_cliente(**tls_comun.rutas_desde_config(cfg))
tls = tls_comun.conectar(host, 5001, ctx, "servidor.pbl1.local")

tls_comun.info(tls)   # para la web: version, suite, par_san, par_caduca, par_dias_restantes, handshake_ms
```

**Integración mínima en el servidor y las pasarelas** (una línea en su `_envolver()`; todo sale de `[tls]` y `[server]`):

```python
# servidor intermedio: el conducto (y por tanto qué pasarela se espera) se deduce del puerto local
return tls_comun.envolver_servidor(self.cfg, sock)
# pasarela: comprueba en el servidor el nombre [tls] server_name (por defecto servidor.pbl1.local)
return tls_comun.envolver_cliente(self.cfg, sock)
```

En el servidor, un cliente rechazado lanza `ssl.SSLError` (hereda de `OSError`): hay que cerrar esa conexión y seguir aceptando.
Claves opcionales en `[tls]`: `min_version` (1.3), `peer_vision`, `peer_robot` y `server_name`.

| Función | Qué hace |
|---|---|
| `envolver_servidor(cfg, sock)` / `envolver_cliente(cfg, sock)` | Todo en un paso, leyendo la configuración; el contexto se crea una vez |
| `contexto_servidor` / `contexto_cliente` | TLS ≥ 1.3 por defecto (`min_version = 1.2` en `[tls]` si hiciera falta), `CERT_REQUIRED`, solo la CA del grupo, certificado propio |
| `aceptar(sock, ctx, nombre)` | Handshake del servidor y comprobación del SAN del cliente para ese conducto; si no coincide lanza `IdentidadIncorrecta` y cierra |
| `conectar(host, puerto, ctx, nombre)` | TCP + handshake del cliente; verifica cadena, caducidad, EKU y nombre del servidor |
| `info(tls)` | Versión, suite, certificado del otro extremo, caducidad y duración del handshake en ms (R4) |

## Reglas

- `ca.key` no sale del equipo de quien gestiona la CA: a cada nodo solo llegan `ca.crt`, su `.crt` y su `.key`.
- Claves privadas con permisos `600` y carpeta `certs/` con `700`.
- Nada de `CERT_NONE` ni `check_hostname=False`: si falla la verificación, se arregla el certificado.
