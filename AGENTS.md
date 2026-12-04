# AGENTS.md — PBL Visión, Robótica y Redes (PBL 1, MUAECI Grupo 4)

Contexto compartido para cualquier asistente de IA (y para las personas). Si eres una IA: léelo entero (es corto) antes de tocar nada.

## Qué es este repo
- **Redes (`src/`, `docs/`)**: comunicación segura cámara–robot con OCR. Pasarela-V y pasarela-R (clientes TLS) y el **servidor intermedio** (`src/server`, un solo proceso: traduce VCP/1 a KukaVarProxy, sirve la web y abre los conductos de Redes). Contrato: `docs/contratos.md`.
- **Visión (`vision/`)**: programa HALCON (`vision/hdevelop`), KRL del robot (`vision/robot`), simuladores, `vision/tools/preparar_demo.py` (genera la demo del pendrive).

## Reglas duras
1. Español en todo lo que escribas; identificadores, rutas y errores literales.
2. Rama `pbl1/<ID>-tema`, commits `tipo(ID): descripción`. Nunca `push` a `main`; nunca abrir PR sin que la persona lo pida (avisa a tres compañeros).
3. Commits con la identidad Git de la persona que trabaja, no la de la IA. La política de atribución de IA está por decidir (`contexto/comun/equipo-y-normas.md`): no añadas `Co-Authored-By` salvo que la persona lo pida.
4. Repo público: nada de claves, `.env`, certificados, DNI, correos ni rutas personales.
5. El contrato manda: `docs/contratos.md` (Redes) y `vision/docs/PROTOCOLO_VCP.md` (Visión). Si hay duda o contradicción, avisa; no inventes campos ni valores.
6. Cambios mínimos. No refactorices ni añadas opciones que nadie pidió. Di siempre qué probaste y qué no.
7. **Cierre obligatorio, sin que te lo pidan:** al terminar cada tarea o sesión, actualiza `contexto/` siguiendo `contexto/comun/cierre.md` (decisiones, trampas, estado, bitácora) en el mismo commit que el código, y acaba tu respuesta con «Contexto actualizado: <ficheros>» o «Sin cambios de contexto». `contexto/comun/` se puede ampliar, pero se sincroniza con el otro repo (`tools/sync-contexto.sh`).

## Qué leer según la tarea
| Tarea | Lee |
|---|---|
| Cualquiera, al empezar | `contexto/comun/equipo-y-normas.md`, `contexto/estado.md` |
| Entender cómo encaja todo | `contexto/arquitectura.md` |
| Algo no funciona / comportamiento raro | `contexto/trampas.md` (puede estar ya resuelto) |
| Por qué se hizo así | `contexto/decisiones.md` |
| Escribir documentos o código | `contexto/comun/estilo.md` |
| Siglas | `contexto/comun/glosario.md` |
| Al terminar cualquier tarea | `contexto/comun/cierre.md` (o `/cierre` en Claude Code) |
| Retomar el trabajo de otra persona | `contexto/bitacora/` (las notas más recientes) |
| Pasarelas, servidor, TLS, web | `docs/contratos.md`, `src/server/README.md`, `src/pki/README.md` |
| Robot, HALCON, web 3D | `vision/docs/ESTADO.md`, `vision/docs/PROTOCOLO_VCP.md`, `vision/docs/HALLAZGOS.md` |

## Comandos útiles
- Servidor intermedio: `python3 src/server --kvp-host <IP> --modo g4pbl2` (ver `src/server/README.md`). Tests: `python3 tests/servidor/test_puente_g4.py`, `test_puente.py` y `test_web.py` (robot falso, sin hardware).
- Programa HALCON: `vision/tools/construir.sh`; pruebas `python3 vision/tests/e2e.py normal`.
- Demo del pendrive: `python3 vision/tools/preparar_demo.py <carpeta destino>`; después `sync` y expulsar antes de sacar el pendrive.
- Puntos del KRL a ejes y escena: `python3 vision/tools/krl_a_puntos.py <fichero .dat>`.
- Núcleo común entre repos: `tools/sync-contexto.sh --check <ruta del clon de PBL-Automa-y-Redes>`.
