"""Registro de depuración TEMPORAL del puente (--depurar): un fichero por ejecución, una línea por hecho, vaciado al disco en cada línea.

Sirve para analizar una prueba real (formato de $AXIS_ACT, latencias del KRC4, errores del navegador) y mejorar. Desactivado no cuesta nada.
Formato: `HH:MM:SS.mmm categoría texto`. Categorías: inicio, puente, kvp, kvp-err, kvp-resumen, telemetria, web, http, cliente.
"""
import platform
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

MAX_TXT = 700
_lock = threading.Lock()
_f = None
_ruta = None
_kvp = {}
_stats = {}


def activo():
    return _f is not None


def reg(cat, txt):
    if _f is None:
        return
    try:
        linea = f"{datetime.now().strftime('%H:%M:%S.%f')[:-3]} {cat} {str(txt).replace(chr(10), ' ')[:MAX_TXT]}\n"
        with _lock:
            _f.write(linea)
            _f.flush()
    except (OSError, ValueError):
        pass


def kvp(nombre, modo, enviado, respuesta, ms):
    """Cada escritura, y de las lecturas solo: las primeras 3, cuando cambia el valor o cada 5 s ($-variables: como mucho cada 0,5 s)."""
    if _f is None:
        return
    ahora = time.monotonic()
    with _lock:
        s = _stats.setdefault(nombre, [0, 0.0, 0.0, 0])
        s[0] += 1
        s[1] += ms
        s[2] = max(s[2], ms)
        previo = _kvp.get(nombre)
        n = previo[2] + 1 if previo else 1
        if modo == 1 or previo is None or n <= 3:
            registrar = True
        elif nombre.startswith("$"):
            registrar = ahora - previo[1] >= 0.5
        else:
            registrar = respuesta != previo[0] or ahora - previo[1] >= 5.0
        if registrar:
            _kvp[nombre] = (respuesta, ahora, n)
        else:
            _kvp[nombre] = (previo[0], previo[1], n)
    if registrar:
        reg("kvp", f"{'ESCR' if modo == 1 else 'LEER'} {nombre}" + (f" <- {enviado!r}" if modo == 1 else "") + f" = {respuesta!r} ({ms:.1f} ms)")


def kvp_error(nombre, e):
    if _f is None:
        return
    with _lock:
        _stats.setdefault(nombre, [0, 0.0, 0.0, 0])[3] += 1
    reg("kvp-err", f"{nombre}: {e}")


def _resumen():
    while True:
        time.sleep(10)
        with _lock:
            fila = {k: v[:] for k, v in _stats.items()}
            _stats.clear()
        for nombre, (n, suma, mx, err) in sorted(fila.items()):
            reg("kvp-resumen", f"{nombre}: {n} lecturas/10 s, {suma / n if n else 0:.1f} ms medio, {mx:.1f} ms máx, {err} errores")


def activar(carpeta, args=None):
    """Abre `carpeta/puente_AAAAMMDD-HHMMSS.log` y devuelve su ruta, o None (sin registro) si no se puede escribir."""
    global _f, _ruta
    try:
        carpeta = Path(carpeta)
        carpeta.mkdir(parents=True, exist_ok=True)
        _ruta = carpeta / f"puente_{datetime.now().strftime('%Y%m%d-%H%M%S')}.log"
        _f = open(_ruta, "a", encoding="utf-8", errors="replace")
    except OSError as e:
        print(f"depuración: no se puede escribir en {carpeta}: {e}", flush=True)
        _f = None
        return None
    reg("inicio", f"python {sys.version.split()[0]} · {platform.platform()} · {platform.node()}")
    reg("inicio", f"argumentos: {args}")
    threading.Thread(target=_resumen, daemon=True).start()
    return _ruta
