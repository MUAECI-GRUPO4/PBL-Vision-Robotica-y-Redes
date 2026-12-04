# Arquitectura (PBL 1)

## Redes: cámara–robot seguro (`src/`)
```
cámaras ─GigE─ PC visión ─ pasarela-V ══TLS══╗
                                              ╠═ servidor intermedio ══ interfaz web
robot KUKA ─KukaVarProxy─ pasarela-R ══TLS══╝
```
- Las dos pasarelas son **clientes TLS**; el servidor escucha en dos puertos (conducto 1 visión, conducto 2 robot). Ninguna zona abre puerto de entrada.
- Una conexión persistente por conducto con latidos; mensajes `longitud u32 BE + JSON UTF-8`. Detalle, tipos y ejemplos: `docs/contratos.md`.
- PKI propia (`src/pki/`): sin claves privadas en el repo.

## Visión: HALCON ↔ puente ↔ robot (`vision/`)
```
PC del laboratorio                          portátil (o el mismo PC)
HDevelop/HALCON ─VCP/1, TCP 5600─►  src/server ───KukaVarProxy :7000─► KRC4
   └─ guarda JPEG en halcon/imagenes     │   └─ web de solo lectura :8081 (SSE) ─► navegador
   └─ src/vision_gw/enviar_imagenes.py ──┘      (robot 3D, fotos, disco, estado)
```
- HALCON manda `pieza_ini`, `imagen`, `pieza_fin`, `cmd` (ROTAR / APILAR); el puente responde y escribe `ESTADO_G4` en el KRC4 (modo `g4pbl2`: 0 libre, 1 pieza presentada, 2 girar, 3 buena, 4 mala).
- Programa del robot (KRL `G4PBL2_Reviewed`): coge la pieza de la cinta, la presenta a la cámara, gira A6 de 15° en 15° bajo orden, y apila en OK o NOK. Los puntos enseñados se convierten a ejes y a la escena con `vision/tools/krl_a_puntos.py`.
- La web se alimenta solo de datos reales: ejes (`$AXIS_ACT` a 8 Hz), velocidades (`$VEL_ACT`, `$OV_PRO`) y eventos de HALCON. Es de solo lectura: nada en ella ordena nada al robot.
- HALCON y el robot real se prueban solo en el laboratorio; el resto va contra `src/sims/kvp_falso.py` y `halcon_falso.py`.
- Solo biblioteca estándar de Python en el puente (el Python portable de Windows no trae librerías).
