# Decisiones (solo se añade al final)
Formato: `AAAA-MM-DD · decisión · motivo · quién`.

- 2026-11 · Pasarelas como clientes TLS y servidor con dos puertos · ninguna zona abre puerto de entrada · grupo (`docs/contratos.md`).
- 2026-11 · Mensajes con longitud delante (u32 BE) y JSON, no separador · el payload puede llevar cualquier carácter · godzilin.
- 2026-12-03 · Web del puente con Server-Sent Events, no WebSocket · solo biblioteca estándar y la web es de solo lectura · godzilin.
- 2026-12-03 · Robot 3D sin suavizado inventado: interpola entre muestras reales de `$AXIS_ACT` · que la página muestre lo que hace el robot · godzilin.
- 2026-12-03 · Robot real = KUKA KR 6/2; el modelo 3D es un KR 16-2 rotulado «aproximado» · no hay URDF público del KR 6/2 · godzilin.
- 2026-12-03 · Escena 3D alineada con los puntos enseñados del KRL (`vision/tools/krl_a_puntos.py`) · una sola fuente para robot falso y escena · godzilin.
- 2026-12-03 · Imágenes de HALCON remoto por el mismo puerto 5600 (`img_push`) en vez del 8082 · el cortafuegos del PC descarta entradas · godzilin.
- 2026-12-03 · Puente y web en el portátil, HALCON en el PC (`--halcon-ip`, `--recibir-imagenes`) · la demo del laboratorio · godzilin.
- 2026-12-04 · Servidor intermedio unificado en `src/server` (puente HALCON–KRC4 + web + conductos de Redes en un proceso); `vision/puente/` desaparece · una sola pieza que defender y que Redes pueda ampliar con TLS y pasarelas · godzilin.
- 2026-12-04 · Se elimina la vía de imágenes por el 8082 (`servidor_imagenes.py`, `--imagenes-url`) · `img_push` por el 5600 hace lo mismo sin abrir puertos · godzilin.
- 2026-12-04 · Módulos del servidor con imports planos y `python3 src/server` (no `-m`) · funciona igual con el Python embebido de Windows · godzilin.
- 2026-12-04 · Web rehecha con criterios ISA-101 (fondo gris, color solo para NOK/alarma, forma además de color), 5 pantallas y ficha de pieza imprimible · trazabilidad de cada pieza (resultado, serie, vistas, disco) y lectura clara en laboratorio · godzilin.
- 2026-12-04 · Historial y eventos persistidos en JSONL dentro de `--log-dir`, sin base de datos ni librerías · solo biblioteca estándar y sobrevive a reinicios · godzilin.
