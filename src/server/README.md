# Servidor intermedio (tarea 1.3)

Un solo proceso que reúne lo que antes eran el esqueleto de Redes (`src/server`) y el puente con la web de Visión (`vision/puente`):

```
HALCON ─VCP/1, TCP 5600─►  vcp.py ──KukaVarProxy :7000──► KRC4
(PC visión)                  │  ▲
                             │  └─ telemetria.py: ejes y fase (8 Hz)
                             ▼
                          hub.py ─► web.py ─ SSE + /img ─► navegador (:8081, solo lectura)
pasarela-V ══conducto 1══╗
                          ╠═ conductos.py (esqueleto de Redes, opcional)
pasarela-R ══conducto 2══╝
```

Guía didáctica con dibujos y ejemplos: `docs/guia_servidor/guia_servidor.pdf` (fuente LaTeX en la misma carpeta, `tectonic guia_servidor.tex`).

## Ficheros

| Fichero | Qué hace |
|---|---|
| `__main__.py` | Arranque y argumentos. `python3 src/server ...` |
| `vcp.py` | Protocolo VCP/1: `Puente` (modo `v`, variables `V_*`) y `PuenteG4` (modo `g4pbl2`, `ESTADO_G4`); servidor TCP del puerto 5600 y recepción de `img_push` |
| `kvp.py` | Cliente de KukaVarProxy |
| `telemetria.py` | Hilo que lee ejes (`$AXIS_ACT`), velocidades y fase del KRC4 para la web |
| `hub.py` | Estado compartido y reparto de eventos a los navegadores (cola por suscriptor) |
| `web.py`, `web/` | Servidor HTTP de solo lectura (`/`, `/events`, `/img/<n>.jpg`, `/api/estado`) y la página (robot 3D, física, fotos, disco) |
| `conductos.py` | Los dos conductos de Redes (visión y robot), esqueleto de la tarea 1.3; TLS pendiente (H3) |
| `depuracion.py` | Registro temporal `--depurar` |
| `probar_kvp.py`, `probar_ejes.py` | Comprobar la conexión con el KRC4 sin HALCON |

Fuera de esta carpeta: `src/sims/` (`kvp_falso.py` robot falso, `halcon_falso.py`, `puntos_krl.json`), `src/vision_gw/enviar_imagenes.py` (corre en el PC de HALCON), `tests/servidor/` (pruebas).
Los módulos se importan entre sí por nombre (sin paquete), así que funciona igual con el Python portable de Windows: `python src\server`.

## Uso

```
python3 src/server --kvp-host 10.172.21.202 --modo g4pbl2 --var-clase ""      # HALCON en el mismo equipo
python3 src/server --kvp-host IP_KRC4 --modo g4pbl2 --host 0.0.0.0 --halcon-ip IP_PC --recibir-imagenes   # HALCON en otro PC
python3 src/server --kvp-host IP_KRC4 --config-conductos config/ejemplo.ini    # y además los conductos de Redes
python3 src/server/conductos.py --config config/ejemplo.ini                    # solo los conductos, como antes
```
Argumentos principales: `--puerto` (5600), `--web-puerto` (8081; 0 = sin web), `--web-host`, `--imagenes`, `--halcon-ip`, `--recibir-imagenes`, `--depurar`, `--log-dir`, `--config` (`vision.json`, para leer `disco.*`). Sin `--imagenes`, `--config` ni `--log-dir`, usa `halcon/…` y `logs/` de `vision/` (repo) o de la raíz de la demo.
En el PC de HALCON: `python src/vision_gw/enviar_imagenes.py --destino IP_SERVIDOR:5600 --carpeta halcon/imagenes`.

## Pruebas
`python3 tests/servidor/test_puente.py`, `test_puente_g4.py` y `test_web.py` (robot y HALCON falsos; no necesitan hardware ni fotos reales).

## Cambios de la unificación (4/12/2026)
Detalle completo en `vision/docs/ESTADO.md` (sección «4/12: servidor intermedio unificado»). En corto: todo `vision/puente/` se movió aquí (`git mv`, historial intacto);
`main()` pasó de `puente_kvp.py` a `__main__.py`; `conductos.py` es el antiguo `servidor.py` más un `main()` propio y un enganche opcional a `/api/estado`;
se eliminó la vía de imágenes por el puerto 8082 (`servidor_imagenes.py`, `--imagenes-url`), que `img_push` por el 5600 sustituye; ninguna otra función se quitó.

## Pendiente (sin cambiar de sitio)
- Los conductos siguen siendo un esqueleto que reenvía bytes; falta `src/proto`, el contrato de `docs/contratos.md` y TLS mutuo.
- `src/gw_robot/kukavarproxy.py` es un esqueleto: `kvp.py` ya hace ese trabajo y podría reutilizarse cuando se implemente la pasarela-R.
- La web de Redes prevista en `src/web/README.md` (pestañas Estado, Piezas, Robot, Eventos, Métricas) no existe; hoy se usa la página 3D de `web/`.
