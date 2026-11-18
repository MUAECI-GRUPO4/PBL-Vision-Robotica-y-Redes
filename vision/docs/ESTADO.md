# Estado del proyecto final de Visión (PBL) — 2026-11-18

Proyecto: `~/claude/pbl_vision_final` (git local, rama `main`, sin remoto). Enunciados en
`~/claude/PBLs/vision+redes+robotica/`. Informe: `informe/informe.tex` → `informe/informe.pdf` (`tectonic informe.tex`).

## Hecho y comprobado (todo en simulación)
- Programa HDevelop `hdevelop/pbl_final_vision.hdev` (generado con `tools/construir.sh` desde `hdevelop/src/*.hdevsrc`).
- Protocolo VCP/1 en `docs/PROTOCOLO_VCP.md`; simulador `sim/robot_sim.py`; defectos `tools/crear_defectos.py`.
- `python3 tests/e2e.py`: **15/15** escenarios (resultados en `docs/resultados_e2e.md`); `tests/run.sh t_comun` 25/25;
  `python3 sim/cliente_prueba.py` 8/8 contra el simulador en marcha.
- Escenario de defectos: 10 piezas clasificadas [0,1,2,3,4,0,1,2,3,4] como se esperaba.
- Ventana de HDevelop (`ejecucion.visualizar=1`) probada con `hrun` sin avisos; no se ha mirado a ojo en la GUI.
- Informe LaTeX de 10 páginas con diagramas, tablas y medidas reales.

## Pendiente
1. **Portada y reparto**: nombres y DNI de la pareja y reparto del trabajo (marcados en rojo en el informe).
2. Probar en el laboratorio: cámara GigE (`camara.modo=gige`, sin probar), fotos reales ampliadas, defectos reales; rehacer las
   plantillas `modelos/sello_*.png` y los umbrales (`score_sello_min`, `conf_min`, `paso_grados`) con ellas.
3. Acordar con Redes/Robótica el protocolo I2 y las variables KRL (informe, sección 3); etiquetar `v1.0` cuando se entregue.
4. Abrir `hdevelop/pbl_final_vision.hdev` en HDevelop con `python3 sim/robot_sim.py` en marcha y revisar la ventana a ojo.

## Retomar
```
cd ~/claude/pbl_vision_final && git log --oneline | head
tools/construir.sh && python3 tests/e2e.py normal
python3 tools/crear_defectos.py          # regenera sim/fotos/ y sim/escenarios/defectos.json
cd informe && tectonic informe.tex
```
Trampas de HDevelop y medidas: `docs/HALLAZGOS.md`.
