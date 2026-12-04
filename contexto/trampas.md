# Trampas conocidas (síntoma · causa · arreglo)

- **El KRC4 rechaza `$VEL_AXIS_ACT`** · no existe en este controlador · leer `$VEL_ACT` y `$OV_PRO`; el puente deja de pedir la otra tras 3 fallos.
- **La web no muestra imágenes con HALCON en otro PC** (`imagen remota ...: timed out` en el log) · el cortafuegos de Windows descarta entradas al 8082 · las imágenes viajan por el 5600 con `src/vision_gw/enviar_imagenes.py` + `--recibir-imagenes`. La vía antigua por el 8082 (`servidor_imagenes.py`) se eliminó el 4/12.
- **No se puede abrir la web desde otro equipo** · `ufw` del portátil: abrir 5600 solo desde la IP del PC y 8081 desde la red del laboratorio.
- **Ejes por cinemática inversa con la muñeca girada 180°** · el vector de giro se anula a 180°, el residuo parece 0 · usar la diferencia de matrices de rotación (`vision/tools/cinematica_kr.py`).
- **Posición del TCP 43 mm más baja de lo real** · el URDF del KR 16-2 tiene el hombro más bajo que el KR 6/2 · el robot 3D va sobre una zapata de 43 mm.
- **Euler KUKA** · `R = Rz(A)·Ry(B)·Rx(C)`; los bits `T` fijan el signo de cada eje y por eso A6 puede dar vueltas grandes entre puntos.
- **Python portable de Windows (3.14 embebido) sin librerías** · solo biblioteca estándar en el puente.
- **Archivos de 0 KB en el pendrive** · se sacó antes de terminar de escribir · `sync` y «Expulsar» antes de sacarlo.
- **El laboratorio edita en el pendrive** (`Prueba_robot_26nov`), no en el repo · antes de regenerar la demo, comparar los `.hdev` y la configuración del pendrive con el repo.
- **HALCON: el programa `.hdev` se genera** con `vision/tools/construir.sh` desde `vision/hdevelop/src/*.hdevsrc`; no editar el `.hdev` a mano.
