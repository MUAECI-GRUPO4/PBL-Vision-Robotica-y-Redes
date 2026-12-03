# PKI propia y TLS mutuo (tarea 1.2, DG)

CA del grupo y un certificado por nodo con SAN para los dos conductos TLS (requisitos S1–S6).
Aquí solo van los **scripts**: las claves privadas y los certificados generados no se versionan.

## Contenido previsto

| Fichero | Commit | Qué hace |
|---|---|---|
| `generar_ca.sh` | C1 | Crea la CA propia (ECDSA P-256, 10 años) |
| `generar_nodo.sh` | C1 | Emite el certificado de un nodo con su SAN y su uso (`serverAuth` o `clientAuth`) |
| `generar_todo.sh` | C2 | Emite los certificados del servidor y de las dos pasarelas |
| `tls_comun.py` | C3 | Contextos TLS mutuos reutilizables para el servidor y las pasarelas |
| `generar_pruebas.sh` | C4 | Certificados inválidos para las pruebas de rechazo (CA ajena, caducado, autofirmado, nombre incorrecto) |

## Uso

Requisitos: `bash` y OpenSSL 3. En Windows, ejecutar desde **Git Bash** (trae los dos).
Los scripts los ejecuta **solo quien gestiona la CA**, una vez; el resto de nodos recibe los ficheros ya hechos.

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

## Reglas

- `ca.key` no sale del equipo de quien gestiona la CA: a cada nodo solo llegan `ca.crt`, su `.crt` y su `.key`.
- Claves privadas con permisos `600` y carpeta `certs/` con `700`.
- Nada de `CERT_NONE` ni `check_hostname=False`: si falla la verificación, se arregla el certificado.
