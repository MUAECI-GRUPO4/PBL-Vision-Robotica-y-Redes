# PBL Visión, Robótica y Redes (MUAECI, Grupo 4)

Comunicación segura cámara--robot con clasificación por OCR. Este repositorio contiene la parte de Redes de Comunicación Industriales: pasarelas, servidor intermedio con TLS mutuo e interfaz web de supervisión.

```
cámaras ─GigE─ PC visión ─ pasarela-V ══TLS══╗
                                              ╠═ servidor intermedio ══ interfaz web
robot KUKA ─KukaVarProxy─ pasarela-R ══TLS══╝
```

| Carpeta | Contenido |
|---|---|
| `docs/` | contratos de interfaz ([`contratos.md`](docs/contratos.md)) y diagramas |
| `config/` | configuración de ejemplo; la real es `config/<nodo>.ini` y no se versiona |
| `src/proto` | librería común: delimitación, tipos de mensaje, confirmaciones y latidos |
| `src/server`, `src/gw_robot`, `src/vision_gw` | servidor intermedio (un solo proceso: puente HALCON–KRC4, web de supervisión y conductos de Redes; ver `src/server/README.md`), pasarela del robot y pasarela de visión |
| `src/web` | interfaz web de supervisión |
| `src/pki` | scripts de la CA propia y de los certificados (sin claves privadas) |
| `src/sims` | simuladores: robot KVP falso, HALCON falso y de visión |
| `tests/servidor` | pruebas del servidor intermedio y su web (sin hardware) |
| `tests/gw_robot`, `tests/vision_gw` | pruebas de las pasarelas (sin hardware) |
| `deploy/` | un ejecutable por equipo para Windows y Linux ([`deploy/README.md`](deploy/README.md)) |

Normas de Git en [`CONTRIBUTING.md`](CONTRIBUTING.md).
