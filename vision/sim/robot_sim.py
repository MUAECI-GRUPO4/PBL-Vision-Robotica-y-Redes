#!/usr/bin/env python3
"""Simulador de la célula robot y del módulo de comunicaciones VCP/1.

Implementa, para poder probar un programa HALCON sin hardware:
  * un robot simulado (máquina de estados asíncrona independiente del TCP),
  * una cámara simulada (con `tools/generar_vistas.vista`),
  * el módulo de comunicaciones del protocolo VCP/1 (JSON plano por línea),
  * inyección de fallos de red para probar la robustez de HALCON.

Solo usa biblioteca estándar + numpy + PIL y no accede a la red salvo localhost.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from PIL import Image, ImageFilter

# Permite importar tools/ y resolver las rutas relativas del escenario.
RUTA_PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RUTA_PROYECTO)

from tools.generar_vistas import vista  # noqa: E402

MAX_LINEA = 8192  # longitud máxima de una línea del protocolo, en bytes


def ahora_iso() -> str:
    """Hora local ISO-8601 con milisegundos, como pide el sobre del protocolo."""
    return datetime.now().isoformat(timespec="milliseconds")


# --------------------------------------------------------------------------- #
# Fallos inyectables                                                          #
# --------------------------------------------------------------------------- #
@dataclass
class Fallos:
    """Conjunto de fallos activos; los `None` significan fallo desactivado."""

    fragmentar: bool = False
    pegar: bool = False
    basura: bool = False
    silencio: Optional[int] = None
    cierre: Optional[int] = None
    no_mueve: bool = False
    no_apila: bool = False
    nak: Optional[int] = None
    ack_perdido: bool = False
    estado_viejo: Optional[int] = None
    version: bool = False


def parsear_fallos(lista: list[str]) -> Fallos:
    """Convierte la lista de `--fallo NOMBRE[:N]` en un objeto `Fallos`."""
    fallos = Fallos()
    numericos = {"silencio", "cierre", "nak", "estado_viejo"}
    for item in lista or []:
        nombre, sep, num = item.partition(":")
        valor = int(num) if sep and num.isdigit() else None
        if nombre in numericos and valor is None:
            raise SystemExit(f"--fallo {nombre} necesita un número ({nombre}:N)")
        if nombre == "fragmentar":
            fallos.fragmentar = True
        elif nombre == "pegar":
            fallos.pegar = True
        elif nombre == "basura":
            fallos.basura = True
        elif nombre == "silencio":
            fallos.silencio = valor
        elif nombre == "cierre":
            fallos.cierre = valor
        elif nombre == "no_mueve":
            fallos.no_mueve = True
        elif nombre == "no_apila":
            fallos.no_apila = True
        elif nombre == "nak":
            fallos.nak = valor
        elif nombre == "ack_perdido":
            fallos.ack_perdido = True
        elif nombre == "estado_viejo":
            fallos.estado_viejo = valor
        elif nombre == "version":
            fallos.version = True
        else:
            raise SystemExit(f"--fallo desconocido: {nombre}")
    return fallos


# --------------------------------------------------------------------------- #
# Configuración, registro y resumen                                           #
# --------------------------------------------------------------------------- #
def parsear_argumentos() -> argparse.Namespace:
    """Devuelve los argumentos de línea de órdenes con sus valores por defecto."""
    p = argparse.ArgumentParser(description="Simulador de célula robot + módulo VCP/1.")
    p.add_argument("--rol", choices=["servidor", "cliente"], default="servidor")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--puerto", type=int, default=5600)
    p.add_argument("--escenario", default="sim/escenarios/demo.json")
    p.add_argument("--camara", default="sim/camara/actual.png")
    p.add_argument("--log", default="sim/logs/sim.log")
    p.add_argument("--resumen", default="sim/logs/resumen.json")
    p.add_argument("--t-pick", type=float, default=1.0)
    p.add_argument("--t-giro-base", type=float, default=0.4)
    p.add_argument("--t-giro-por-grado", type=float, default=0.01)
    p.add_argument("--t-apilar", type=float, default=1.0)
    p.add_argument("--t-silencio", type=float, default=10.0)
    p.add_argument("--max-piezas", type=int, default=0)
    p.add_argument("--max-tiempo", type=float, default=0.0)
    p.add_argument("--fallo", action="append", default=[])
    p.add_argument("--silencio-s", type=float, default=5.0)
    return p.parse_args()


def resolver_ruta(ruta: str) -> str:
    """Acepta rutas absolutas o relativas a la carpeta del proyecto."""
    if os.path.isabs(ruta):
        return ruta
    candidata = os.path.join(RUTA_PROYECTO, ruta)
    return candidata if os.path.exists(candidata) else ruta


def cargar_escenario(ruta: str) -> dict:
    """Lee el escenario JSON y valida lo imprescindible de cada pieza."""
    with open(resolver_ruta(ruta), encoding="utf-8") as f:
        escenario = json.load(f)
    for pieza in escenario.get("piezas", []):
        for campo in ("nombre", "foto", "centro", "radio_hueco", "angulo_inicial"):
            if campo not in pieza:
                raise SystemExit(f"pieza de escenario sin campo obligatorio: {campo}")
    return escenario


class Registro:
    """Escribe cada línea con hora en stdout y en el fichero de log."""

    def __init__(self, ruta: str):
        os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
        self._fh = open(ruta, "a", encoding="utf-8")

    def escribir(self, texto: str) -> None:
        linea = f"{ahora_iso()} {texto}"
        print(linea, flush=True)
        self._fh.write(linea + "\n")
        self._fh.flush()

    def cerrar(self) -> None:
        self._fh.close()


class Resumen:
    """Acumula las métricas y el historial de piezas para `--resumen`."""

    def __init__(self) -> None:
        self.conexiones = 0
        self.mensajes_rx = 0
        self.descartes = 0
        self.piezas: list[dict[str, Any]] = []

    def actual(self) -> Optional[dict[str, Any]]:
        return self.piezas[-1] if self.piezas else None

    def nueva_pieza(self, ciclo: int, nombre: str) -> None:
        self.piezas.append({
            "ciclo": ciclo, "nombre": nombre, "pieza": None,
            "comandos": [], "clase": None, "giro_total": 0.0, "pieza_fin": None,
        })

    def registrar_pieza_id(self, pieza_id: Any) -> None:
        pieza = self.actual()
        if pieza and pieza["pieza"] is None and pieza_id:
            pieza["pieza"] = pieza_id

    def registrar_rotar(self, seq: Any, grados: float, pieza_id: Any) -> None:
        pieza = self.actual()
        if not pieza:
            return
        self.registrar_pieza_id(pieza_id)
        pieza["comandos"].append({"seq": seq, "cmd": "ROTAR", "grados": grados})
        pieza["giro_total"] = round(pieza["giro_total"] + grados, 6)

    def registrar_apilar(self, seq: Any, clase: int, pieza_id: Any) -> None:
        pieza = self.actual()
        if not pieza:
            return
        self.registrar_pieza_id(pieza_id)
        pieza["comandos"].append({"seq": seq, "cmd": "APILAR", "clase": clase})
        pieza["clase"] = clase

    def registrar_pieza_fin(self, msg: dict) -> None:
        pieza = self.actual()
        if pieza:
            pieza["pieza_fin"] = msg
            self.registrar_pieza_id(msg.get("pieza"))

    def a_diccionario(self) -> dict:
        return {
            "conexiones": self.conexiones,
            "mensajes_rx": self.mensajes_rx,
            "descartes": self.descartes,
            "piezas": self.piezas,
        }


def escribir_resumen(ruta: str, resumen: Resumen) -> None:
    """Vuelca el resumen de forma atómica (fichero temporal + `os.replace`)."""
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(resumen.a_diccionario(), f, ensure_ascii=False, indent=2)
    os.replace(tmp, ruta)


# --------------------------------------------------------------------------- #
# Robot simulado                                                              #
# --------------------------------------------------------------------------- #
@dataclass
class Control:
    """Señal de parada y código de salida compartidos por las tareas."""

    parada: asyncio.Event
    codigo: int = 0


class Robot:
    """Máquina de estados del robot, independiente de las conexiones TCP.

    Estados de `fase`: LIBRE, EN_POSICION, MOVIENDO, APILANDO. El robot guarda
    una instantánea (`fase`, `ciclo`, `seq_hecho`, `angulo`) que refresca en cada
    transición y cada 100 ms; `get_estado` responde con ella y su `edad_ms`.
    """

    def __init__(self, args, escenario, resumen, registro, fallos, control):
        self.args = args
        self.escenario = escenario["piezas"]
        self.resumen = resumen
        self.registro = registro
        self.fallos = fallos
        self.control = control
        self.camara = args.camara
        self.t_pick = args.t_pick
        self.t_giro_base = args.t_giro_base
        self.t_giro_por_grado = args.t_giro_por_grado
        self.t_apilar = args.t_apilar
        self.max_piezas = args.max_piezas

        self.fase = "LIBRE"
        self.ciclo = 0
        self.seq_hecho = 0
        self.angulo = 0.0
        self.pieza_actual: Optional[Any] = None

        self.lock = asyncio.Lock()
        self._snapshot = {"fase": self.fase, "ciclo": 0, "seq_hecho": 0, "angulo": 0.0}
        self._snapshot_ts = time.monotonic()
        self._evento_libre = asyncio.Event()
        self.apiladas = 0
        self._indice_pieza = -1
        self._pieza_info: Optional[dict] = None
        self._fotos = [self._cargar_foto(pieza) for pieza in self.escenario]

    @staticmethod
    def _cargar_foto(pieza: dict):
        return Image.open(resolver_ruta(pieza["foto"])).convert("L")

    def _snap(self) -> None:
        """Refresca la instantánea (debe llamarse con el `lock` tomado)."""
        self._snapshot = {
            "fase": self.fase, "ciclo": self.ciclo,
            "seq_hecho": self.seq_hecho, "angulo": self.angulo,
        }
        self._snapshot_ts = time.monotonic()

    async def instantanea(self) -> dict:
        """Instantánea del robot con su antigüedad en milisegundos."""
        async with self.lock:
            snap = dict(self._snapshot)
            edad = int((time.monotonic() - self._snapshot_ts) * 1000)
        snap["edad_ms"] = edad
        return snap

    async def _periodo_snapshot(self) -> None:
        """Refresca la instantánea cada 100 ms."""
        while True:
            await asyncio.sleep(0.1)
            async with self.lock:
                self._snap()

    async def run(self) -> None:
        """Bucle de presentación: LIBRE -> (t_pick) -> pieza nueva -> EN_POSICION."""
        while True:
            await asyncio.sleep(self.t_pick)
            await self._presentar()
            await self._evento_libre.wait()
            self._evento_libre.clear()

    async def _presentar(self) -> None:
        """Presenta la siguiente pieza del escenario (cíclica, módulo).

        El fotograma se escribe ANTES de publicar la fase EN_POSICION: la cámara
        real ya tiene la imagen cuando el robot dice «pieza quieta».
        """
        ciclo = self.ciclo + 1
        self._indice_pieza = (ciclo - 1) % len(self._fotos)
        self._pieza_info = self.escenario[self._indice_pieza]
        await self._escribir_fotograma(0.0)
        async with self.lock:
            self.ciclo = ciclo
            self.angulo = 0.0
            self.pieza_actual = None
            self.fase = "EN_POSICION"
            self._snap()
        self.resumen.nueva_pieza(ciclo, self._pieza_info["nombre"])
        self.registro.escribir(
            f"robot: pieza {ciclo} presentada ({self._pieza_info['nombre']})"
        )

    async def aceptar_cmd(self, msg: dict) -> Optional[str]:
        """Valida y acepta un `cmd`. Devuelve el motivo de `nak` o `None` si ok."""
        cmd = msg.get("cmd")
        async with self.lock:
            if self.fase != "EN_POSICION":
                return "no_listo"
            if cmd == "ROTAR":
                return self._aceptar_rotar(msg)
            if cmd == "APILAR":
                return self._aceptar_apilar(msg)
            return "parametro"

    def _aceptar_rotar(self, msg: dict) -> Optional[str]:
        grados = msg.get("grados")
        if isinstance(grados, bool) or not isinstance(grados, (int, float)) \
                or not (0 < grados <= 360):
            return "parametro"
        pieza = msg.get("pieza")
        if self.pieza_actual is None:
            self.pieza_actual = pieza
        elif pieza != self.pieza_actual:
            return "pieza_distinta"
        self.fase = "MOVIENDO"
        self._snap()
        grados_f = float(grados)
        seq = msg.get("seq")
        asyncio.get_running_loop().create_task(self._ejecutar_rotar(seq, grados_f))
        self.resumen.registrar_rotar(seq, grados_f, pieza)
        return None

    def _aceptar_apilar(self, msg: dict) -> Optional[str]:
        clase = msg.get("clase")
        if isinstance(clase, bool) or clase not in (0, 1, 2, 3, 4, 9):
            return "parametro"
        pieza = msg.get("pieza")
        if self.pieza_actual is None:
            self.pieza_actual = pieza
        self.fase = "APILANDO"
        self._snap()
        seq = msg.get("seq")
        asyncio.get_running_loop().create_task(self._ejecutar_apilar(seq, clase))
        self.resumen.registrar_apilar(seq, clase, pieza)
        return None

    def _duracion_rotar(self, grados: float) -> float:
        return self.t_giro_base + self.t_giro_por_grado * abs(grados)

    async def _ejecutar_rotar(self, seq, grados: float) -> None:
        """Fotograma de movimiento, espera y finalización del giro."""
        await self._escribir_fotograma(self.angulo, extra=grados / 2.0, blur=True)
        if self.fallos.no_mueve:
            self.registro.escribir("fallo no_mueve: ROTAR nunca termina")
            await asyncio.Event().wait()
            return
        await asyncio.sleep(self._duracion_rotar(grados))
        angulo_final = self.angulo + grados
        await self._escribir_fotograma(angulo_final)  # antes de publicar EN_POSICION
        async with self.lock:
            self.angulo = angulo_final
            self.seq_hecho = seq
            self.fase = "EN_POSICION"
            self._snap()

    async def _ejecutar_apilar(self, seq, clase: int) -> None:
        """Espera de apilado y vuelta a LIBRE; registra el resultado."""
        if self.fallos.no_apila:
            self.registro.escribir("fallo no_apila: APILAR nunca termina")
            await asyncio.Event().wait()
            return
        await asyncio.sleep(self.t_apilar)
        async with self.lock:
            self.seq_hecho = seq
            self.fase = "LIBRE"
            self.pieza_actual = None
            self._snap()
        self.apiladas += 1
        self.registro.escribir(f"robot: pieza {self.ciclo} apilada, clase={clase}")
        self._evento_libre.set()
        if self.max_piezas > 0 and self.apiladas >= self.max_piezas:
            self.registro.escribir(f"máximo de {self.max_piezas} piezas alcanzado")
            await asyncio.sleep(1.0)
            self.control.parada.set()

    async def _escribir_fotograma(self, angulo_robot: float, extra: float = 0.0,
                                  blur: bool = False) -> None:
        """Genera y guarda atómicamente el fotograma de cámara (en un hilo)."""
        pieza = self._pieza_info
        indice = self._indice_pieza
        angulo_vista = pieza["angulo_inicial"] + angulo_robot + extra
        await asyncio.to_thread(self._generar_fotograma, indice, pieza, angulo_vista, blur)

    def _generar_fotograma(self, indice: int, pieza: dict, angulo_vista: float,
                           blur: bool) -> None:
        """Vista de cámara según `tools.generar_vistas.vista`; guardado atómico."""
        img = vista(self._fotos[indice], tuple(pieza["centro"]),
                    pieza["radio_hueco"], angulo_vista)
        if blur:
            img = img.filter(ImageFilter.GaussianBlur(6))
        tmp = self.camara + ".tmp"
        img.save(tmp, format="PNG")  # formato explícito: la extensión .tmp no lo indica
        os.replace(tmp, self.camara)


# --------------------------------------------------------------------------- #
# Módulo de comunicaciones (TCP)                                              #
# --------------------------------------------------------------------------- #
@dataclass
class Conexion:
    """Estado por conexión TCP (delimitación, silencio y fallos de red)."""

    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    peticiones: int = 0
    silencio_hasta: Optional[float] = None
    silencio_activado: bool = False
    ultima_respuesta: Optional[bytes] = None


class Modulo:
    """Atiende el protocolo VCP/1 por TCP (rol servidor o cliente)."""

    def __init__(self, args, robot, resumen, registro, fallos):
        self.args = args
        self.robot = robot
        self.resumen = resumen
        self.registro = registro
        self.fallos = fallos
        self.seq_respuesta = 0
        self.cmd_respuestas: dict[Any, dict] = {}
        self.cmd_recibidos = 0
        self.estado_enviados = 0
        self.peticiones_global = 0
        self.ack_perdido_aplicado = False
        self.cierre_aplicado = False
        self.silencio_aplicado = False

    # ---- puesta en marcha ------------------------------------------------- #
    async def servir(self) -> None:
        server = await asyncio.start_server(self._manejar_conexion,
                                            self.args.host, self.args.puerto)
        self.registro.escribir(f"escuchando en {self.args.host}:{self.args.puerto}")
        async with server:
            await server.serve_forever()

    async def conectar(self) -> None:
        """Cliente: conecta a HALCON reintentando cada 0.5 s."""
        while True:
            try:
                reader, writer = await asyncio.open_connection(
                    self.args.host, self.args.puerto)
            except OSError:
                await asyncio.sleep(0.5)
                continue
            self.resumen.conexiones += 1
            self.registro.escribir(f"conectado a HALCON en {self.args.host}:{self.args.puerto}")
            await self._leer(Conexion(reader, writer))
            await self._cerrar(reader, writer)
            self.registro.escribir("conexión con HALCON cerrada; reintentando")

    async def _manejar_conexion(self, reader, writer) -> None:
        self.resumen.conexiones += 1
        self.registro.escribir(f"conexión abierta desde {writer.get_extra_info('peername')}")
        await self._leer(Conexion(reader, writer))
        await self._cerrar(reader, writer)
        self.registro.escribir("conexión cerrada")

    async def _cerrar(self, reader, writer) -> None:
        try:
            writer.close()
            await writer.wait_closed()
        except (ConnectionError, OSError):
            pass

    # ---- delimitación ----------------------------------------------------- #
    async def _leer(self, conn: Conexion) -> None:
        """Acumula bytes y corta por `\\n`; tolera mensajes partidos y varios por paquete."""
        buf = bytearray()
        while True:
            try:
                datos = await asyncio.wait_for(conn.reader.read(4096),
                                               timeout=self.args.t_silencio)
            except asyncio.TimeoutError:
                self.registro.escribir(
                    f"silencio de {self.args.t_silencio}s: cierre de conexión")
                return
            if not datos:
                return
            buf.extend(datos)
            while True:
                nl = buf.find(b"\n")
                if nl < 0:
                    break
                linea = bytes(buf[:nl])
                del buf[:nl + 1]
                if not await self._procesar_linea(conn, linea):
                    return

    async def _procesar_linea(self, conn: Conexion, linea: bytes) -> bool:
        """Procesa una línea; devuelve False solo si hay que cerrar la conexión."""
        if len(linea) > MAX_LINEA:
            self.resumen.descartes += 1
            self.registro.escribir(f"línea de {len(linea)} bytes descartada (>8192)")
            return True
        try:
            msg = json.loads(linea.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self.resumen.descartes += 1
            self.registro.escribir("línea no JSON descartada")
            return True
        if not isinstance(msg, dict) or "t" not in msg:
            self.resumen.descartes += 1
            self.registro.escribir("línea sin campo 't' descartada")
            return True
        self.resumen.mensajes_rx += 1
        self.registro.escribir("<< " + json.dumps(msg, ensure_ascii=False))
        return await self._manejar_mensaje(conn, msg)

    # ---- manejo de peticiones --------------------------------------------- #
    async def _manejar_mensaje(self, conn: Conexion, msg: dict) -> bool:
        self.peticiones_global += 1
        if (self.fallos.cierre is not None and not self.cierre_aplicado
                and self.peticiones_global == self.fallos.cierre):
            self.cierre_aplicado = True
            self.registro.escribir(f"fallo cierre:{self.fallos.cierre}: cierre sin respuesta")
            return False

        conn.peticiones += 1
        if conn.silencio_hasta is not None and time.monotonic() < conn.silencio_hasta:
            self.registro.escribir("petición descartada (silencio activo)")
            return True

        t = msg.get("t")
        cerrar = False
        if t == "hello":
            cerrar = await self._manejar_hello(conn, msg)
        elif t == "hb":
            await self._enviar(conn, self._respuesta(msg, "hb_ok"))
        elif t == "get_estado":
            await self._manejar_estado(conn, msg)
        elif t == "cmd":
            await self._manejar_cmd(conn, msg)
        elif t in ("pieza_ini", "imagen", "pieza_fin", "evento"):
            if t == "pieza_ini":
                self.resumen.registrar_pieza_id(msg.get("pieza"))
            elif t == "pieza_fin":
                self.resumen.registrar_pieza_fin(msg)
            await self._enviar(conn, self._respuesta(msg, "ack"))
        else:
            await self._enviar(conn, self._nak(msg, "parametro"))

        if cerrar:
            return False
        if (self.fallos.silencio is not None and conn.peticiones == self.fallos.silencio
                and not self.silencio_aplicado):  # una sola vez, no en cada reconexión
            self.silencio_aplicado = True
            conn.silencio_activado = True
            conn.silencio_hasta = time.monotonic() + self.args.silencio_s
            self.registro.escribir(
                f"fallo silencio:{self.fallos.silencio}: {self.args.silencio_s}s sin responder")
        return True

    async def _manejar_hello(self, conn: Conexion, msg: dict) -> bool:
        v = msg.get("v")
        if self.fallos.version or v != 1:
            await self._enviar(conn, self._respuesta(msg, "hello_ok",
                                                     ok=False, v=v, motivo="version"))
            self.registro.escribir(f"hello v={v} rechazado: cierre de conexión")
            return True
        await self._enviar(conn, self._respuesta(msg, "hello_ok", ok=True, v=v))
        return False

    async def _manejar_estado(self, conn: Conexion, msg: dict) -> None:
        self.estado_enviados += 1
        resp = self._respuesta(msg, "estado")
        resp.update(await self.robot.instantanea())
        if self.fallos.estado_viejo is not None \
                and self.estado_enviados <= self.fallos.estado_viejo:
            resp["fase"] = "DESCONOCIDO"
            resp["edad_ms"] = 60000
        await self._enviar(conn, resp)

    async def _manejar_cmd(self, conn: Conexion, msg: dict) -> None:
        seq = msg.get("seq")
        if seq in self.cmd_respuestas:  # idempotencia: no se vuelve a ejecutar
            self.registro.escribir(f"cmd seq={seq} repetido: respuesta cacheada")
            await self._enviar(conn, self.cmd_respuestas[seq])
            return
        self.cmd_recibidos += 1
        if self.fallos.nak is not None and self.cmd_recibidos == self.fallos.nak:
            resp = self._nak(msg, "no_listo")
            self.cmd_respuestas[seq] = resp
            self.registro.escribir(f"fallo nak:{self.fallos.nak}: cmd seq={seq} rechazado")
            await self._enviar(conn, resp)
            return
        error = await self.robot.aceptar_cmd(msg)
        if error is not None:
            resp = self._nak(msg, error)
            self.cmd_respuestas[seq] = resp
            await self._enviar(conn, resp)
            return
        resp = self._respuesta(msg, "ack")
        self.cmd_respuestas[seq] = resp
        if self.fallos.ack_perdido and not self.ack_perdido_aplicado:
            self.ack_perdido_aplicado = True
            self.registro.escribir(f"fallo ack_perdido: ack del cmd seq={seq} no enviado")
            return
        await self._enviar(conn, resp)

    # ---- respuestas ------------------------------------------------------- #
    def _respuesta(self, msg: dict, tipo: str, **extra) -> dict:
        self.seq_respuesta += 1
        resp = {"t": tipo, "seq": self.seq_respuesta, "re": msg.get("seq"),
                "ts": ahora_iso()}
        resp.update(extra)
        return resp

    def _nak(self, msg: dict, motivo: str) -> dict:
        return self._respuesta(msg, "nak", motivo=motivo)

    async def _enviar(self, conn: Conexion, resp: dict) -> None:
        """Serializa y envía una respuesta aplicando los fallos de red.

        `fragmentar` y `pegar` actúan sobre las *respuestas* (no sobre la
        basura, que se envía en un único `write`), para no fragmentar los 9000
        caracteres y conservar el ritmo del protocolo.
        """
        linea = (json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8")
        self.registro.escribir(">> " + json.dumps(resp, ensure_ascii=False))
        if self.fallos.basura:
            conn.writer.write(b"esto no es JSON\n" + (b"X" * 9000 + b"\n"))
        blob = linea
        if self.fallos.pegar and conn.ultima_respuesta is not None:
            blob = conn.ultima_respuesta + blob  # respuesta anterior con su `re` viejo
        if self.fallos.fragmentar:
            for b in blob:  # byte a byte con 2 ms entre bytes
                conn.writer.write(bytes((b,)))
                await conn.writer.drain()
                await asyncio.sleep(0.002)
        else:
            conn.writer.write(blob)
            await conn.writer.drain()
        conn.ultima_respuesta = linea


# --------------------------------------------------------------------------- #
# Entrada principal                                                           #
# --------------------------------------------------------------------------- #
async def vigilar_tiempo(segundos: float, control: Control, registro: Registro) -> None:
    await asyncio.sleep(segundos)
    control.codigo = 2
    registro.escribir(f"máximo de tiempo {segundos}s alcanzado, saliendo")
    control.parada.set()


async def principal(args) -> int:
    escenario = cargar_escenario(args.escenario)
    os.makedirs(os.path.dirname(args.camara) or ".", exist_ok=True)
    registro = Registro(args.log)
    resumen = Resumen()
    fallos = parsear_fallos(args.fallo)
    control = Control(asyncio.Event(), 0)
    robot = Robot(args, escenario, resumen, registro, fallos, control)
    modulo = Modulo(args, robot, resumen, registro, fallos)

    tareas = [
        asyncio.create_task(robot.run()),
        asyncio.create_task(robot._periodo_snapshot()),
        asyncio.create_task(modulo.servir() if args.rol == "servidor" else modulo.conectar()),
    ]
    if args.max_tiempo > 0:
        tareas.append(asyncio.create_task(vigilar_tiempo(args.max_tiempo, control, registro)))

    for senal in (signal.SIGINT, signal.SIGTERM):  # también si el lanzador dejó SIGINT ignorado
        asyncio.get_running_loop().add_signal_handler(senal, control.parada.set)
    try:
        await control.parada.wait()
    finally:
        for tarea in tareas:
            tarea.cancel()
        await asyncio.gather(*tareas, return_exceptions=True)
        escribir_resumen(args.resumen, resumen)
        registro.escribir(f"resumen escrito en {args.resumen}")
        registro.cerrar()
    return control.codigo


def main() -> None:
    args = parsear_argumentos()
    try:
        codigo = asyncio.run(principal(args))
    except KeyboardInterrupt:
        codigo = 0
    sys.exit(codigo)


if __name__ == "__main__":
    main()
