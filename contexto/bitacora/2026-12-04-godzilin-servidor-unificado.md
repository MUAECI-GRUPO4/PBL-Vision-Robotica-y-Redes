# 2026-12-04 · godzilin · servidor intermedio unificado

**Hecho:** `vision/puente/` movido a `src/server` (vcp, hub, web, telemetría, kvp, depuración, `web/`), `conductos.py` (esqueleto de Redes) integrado con `--config-conductos`, fakes a `src/sims`, `enviar_imagenes.py` a `src/vision_gw`, tests a `tests/servidor`, KRL a `vision/robot`. Eliminada la vía 8082 de imágenes. Documentado en `src/server/README.md` y `vision/docs/ESTADO.md` (4/12).
**Probado:** `test_puente` 17, `test_puente_g4` 14, `test_web` 55 PASS; arranque unificado con conductos; diseño de carpetas del pendrive en una copia temporal.
**No probado:** `preparar_demo.py` completo ni el pendrive regenerado; HALCON real contra el servidor nuevo; `src/web` sigue siendo solo diseño.
**Queda:** conductos con `src/proto` y TLS; pasarela-V; reutilizar `kvp.py` en `src/gw_robot`.
