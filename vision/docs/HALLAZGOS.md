# Hallazgos técnicos (medidos en HALCON 26.05, Linux)

## Sockets genéricos
- `receive_data(S, 'z', D, F)` devuelve **lo que haya** en el búfer (hasta 1024 B por defecto): un
  mensaje partido llega en dos lecturas y dos mensajes pegados en una. No delimita por `\n`: hay que
  acumular y cortar en HALCON. Un NUL corta la cadena.
- Timeout (`set_socket_param 'timeout'` o parámetro de `open_socket_connect`): error **5619**; el socket
  sigue siendo usable. Cierre del par: error **5606**, repetido en cada lectura.
- `open_socket_connect` admite `tls_enable` y `tls_certificate` (verifica servidor, sin certificado de
  cliente): no se usa, el tramo HALCON–módulo es local y el TLS lo termina el módulo.

## HDevelop
- Excepciones: `catch (Ex)`; código en `Ex[0]`; mensaje con `dev_get_exception_data`.
- `read_dict` lee JSON anidado (números, texto, bool→1); una lista JSON llega como un único handle:
  no usar listas en la configuración (cadenas separadas por comas).
- `tuple_environment` da variables de entorno (vacía si no existe). `count_seconds` mide tiempo real.
- Clave inexistente en un dict: error 1302. Fichero inexistente en `read_dict`: error 5200.
- `tuple_join` para imprimir tuplas (sumar con una tupla vacía vacía toda la cadena).
- No existe `rename_file`.

## Visión sobre vistas simuladas (`tools/generar_vistas.py`, 72 vistas de 2 piezas)
- Modelo de forma escalado (giro 0–360°, escala 0,8–1,25) para «00» y «01», plantilla = dígitos + caja.
  Acierto de ~0,83–0,99; el modelo «00» sobre el sello «01» da ≤ 0,60 y viceversa ≤ 0,49: umbral 0,70.
  Sin falsos positivos en las vistas donde el sello no está (ni a score 0,3). ~20 ms por búsqueda.
- Cada sello es visible en ~50° de giro: el paso de giro debe ser ≤ 30–40°.
- Deep OCR con `detection_orientation = 'auto'` lee el código en cualquier giro (phi −52° … +49°):
  `038105243` con confianza ≥ 0,99 en la pieza A; en la B (menos resolución) da `03B105243`,
  `C3B105243/`, `C38105243` con confianza 0,36–0,87 → hay que normalizar (O,Q,D,C→0; B→8; I,L→1…).
- OCR en vista completa 768×608: 0,25–0,6 s por vista (CPU).
- El resultado de Deep OCR no trae confianza por palabra: está en `char_candidates` (dict por palabra →
  tupla de dicts por carácter con `candidate` y `confidence`). Confianza de palabra = mínimo de caracteres.

## Más trampas de HDevelop (sesión 1)
- Los comentarios del `.hdev` se guardan **con** el `*` dentro de `<c>`: sin él la línea es inválida
  («invalid program line: 1»). `tools/hdev_build.py` ya lo hace bien.
- Subcadena en línea: `Texto{0:7}` (no existe `substr()` como función; sí el operador `tuple_substr`).
- `set_socket_param` acepta **un** par nombre/valor por llamada (con dos da error 1402).
- `get_exception_data` no existe: es `dev_get_exception_data (Ex, 'error_message', Msg)` o `Ex[0]`.
- `open_file ... 'append'` exige que el fichero exista; no hay `rename_file`.
- Los argumentos de salida de un procedimiento local se asignan por orden: un cambio de orden en la
  llamada no da error y deja valores en la variable equivocada (causó el fallo de `robot_esperar_fin`).
- `pkill -f patrón` mata también la shell que lo lanza si el patrón sale en su línea de órdenes.
- DeepSeek (`deepseek -p`) no puede ejecutar `python3` en su sandbox («requires approval»): lo que
  escriba hay que ejecutarlo y probarlo aquí.
