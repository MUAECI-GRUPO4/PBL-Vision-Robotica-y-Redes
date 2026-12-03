# Resultados de la batería e2e (simulador + HALCON, 2026-11-18)

| Escenario | Qué se prueba | Resultado | s | Observaciones |
|---|---|---|---|---|
| normal | Dos piezas buenas, sin fallos | PASS | 17 |  |
| fragmentar | Respuestas del módulo enviadas byte a byte (P1) | PASS | 31 |  |
| pegar_basura | Respuestas pegadas con una antigua, y líneas basura y de 9000 bytes (P1) | PASS | 17 |  |
| silencio | El módulo deja de contestar 3 s a mitad de pieza (P4, P5, R1) | PASS | 21 | tras corregir el simulador (fallo de una sola vez) |
| cierre | El módulo cierra la conexión TCP a mitad de pieza (R1) | PASS | 16 |  |
| ack_perdido | Se pierde el ack de una orden: HALCON retransmite y no se ejecuta dos veces (P4) | PASS | 17 |  |
| nak | El robot rechaza la primera orden (no_listo): HALCON reintenta con otro seq | PASS | 15 |  |
| estado_viejo | Los primeros estados llegan viejos (DESCONOCIDO): no se actúa con ellos | PASS | 15 |  |
| robot_no_mueve | El robot nunca termina un giro: la pieza queda INDETERMINADA (P4) | PASS | 7 |  |
| robot_no_apila | El robot nunca termina de apilar: INDETERMINADA y sin repetir la orden | PASS | 11 |  |
| version | El módulo rechaza la versión del protocolo (P6) | PASS | 7 |  |
| sin_modulo | No hay módulo escuchando: reintenta con retroceso y se rinde sin romperse (R1) | PASS | 6 |  |
| camara_ausente | No hay imagen de cámara: pieza INDETERMINADA y apartada (clase 9) | PASS | 4 |  |
| rol_servidor | HALCON escucha y el módulo conecta (rol servidor) | PASS | 13 |  |
| defectos | Diez piezas: buenas y con falta de 00, de 01, de serie o serie mala | PASS | 125 |  |
