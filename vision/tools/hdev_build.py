#!/usr/bin/env python3
"""Convierte un fuente legible (.hdevsrc) en un programa HDevelop (.hdev).

Formato del fuente:
  * texto            -> comentario
  (línea vacía)      -> comentario vacío
  procedure nombre (io: A, B; oo: C; ic: D; oc: E, F)   -> abre un procedimiento
  end procedure                                          -> lo cierra
  cualquier otra     -> línea de código (sangría conservada)
Fuera de un procedimiento solo se admiten comentarios (*) y líneas vacías.
El primer procedimiento del primer fichero debe llamarse main. Varios ficheros de entrada se unen en uno.
Uso: hdev_build.py salida.hdev entrada1.hdevsrc [entrada2.hdevsrc ...]
"""
import re
import sys
from xml.sax.saxutils import escape

CABECERA = re.compile(r"^procedure\s+(\w+)\s*\((.*)\)\s*$")
SECCIONES = {"io": "io", "oo": "oo", "ic": "ic", "oc": "oc"}


def parsear_interfaz(texto):
    """'io: A, B; oc: X' -> {'io': ['A','B'], 'oc': ['X']}"""
    res = {k: [] for k in SECCIONES}
    for trozo in filter(None, (t.strip() for t in texto.split(";"))):
        clave, _, nombres = trozo.partition(":")
        clave = clave.strip()
        if clave not in SECCIONES:
            raise ValueError(f"sección de interfaz desconocida: {clave!r}")
        res[clave] = [n.strip() for n in nombres.split(",") if n.strip()]
    return res


def linea(texto):
    if texto.strip() == "":
        return "<c></c>"
    if texto.lstrip().startswith("*"):
        return "<c>" + escape(texto.strip()) + "</c>"   # HDevelop guarda el '*' dentro del comentario
    return "<l>" + escape(texto.rstrip()) + "</l>"


def interfaz_xml(iface):
    if not any(iface.values()):
        return "<interface/>"
    out = ["<interface>"]
    for sec, tipo in (("io", "iconic"), ("oo", "iconic"), ("ic", "ctrl"), ("oc", "ctrl")):
        if iface[sec]:
            out.append(f"<{sec}>")
            out += [f'<par name="{n}" base_type="{tipo}" dimension="0"/>' for n in iface[sec]]
            out.append(f"</{sec}>")
    out.append("</interface>")
    return "\n".join(out)


def construir(fuente):
    procs, actual = [], None
    for n, crudo in enumerate(fuente.splitlines(), 1):
        m = CABECERA.match(crudo.strip())
        if m:
            if actual:
                raise ValueError(f"línea {n}: procedimiento anidado")
            actual = {"nombre": m.group(1), "iface": parsear_interfaz(m.group(2)), "lineas": []}
        elif crudo.strip() == "end procedure":
            if not actual:
                raise ValueError(f"línea {n}: 'end procedure' sin abrir")
            procs.append(actual)
            actual = None
        elif actual is not None:
            actual["lineas"].append(linea(crudo))
        elif crudo.strip() and not crudo.lstrip().startswith("*"):
            raise ValueError(f"línea {n}: código fuera de un procedimiento")
    if actual:
        raise ValueError("procedimiento sin cerrar")
    if not procs or procs[0]["nombre"] != "main":
        raise ValueError("el primer procedimiento debe ser main")
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<hdevelop file_version="1.2" halcon_version="26.05.0.0">']
    for p in procs:
        pars = [n for sec in ("io", "oo", "ic", "oc") for n in p["iface"][sec]]
        xml += [f'<procedure name="{p["nombre"]}">', interfaz_xml(p["iface"]), "<body>"]
        xml += p["lineas"]
        xml += ["</body>", f'<docu id="{p["nombre"]}">', "<parameters>"]
        xml += [f'<parameter id="{n}"/>' for n in pars]
        xml += ["</parameters>", "</docu>", "</procedure>"]
    xml.append("</hdevelop>")
    return "\n".join(xml) + "\n"


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    fuentes = []
    for ruta in sys.argv[2:]:
        with open(ruta, encoding="utf-8") as f:
            fuentes.append(f.read())
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        f.write(construir("\n".join(fuentes)))
