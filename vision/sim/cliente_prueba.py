#!/usr/bin/env python3
"""Cliente síncrono de prueba para un `robot_sim.py` ya en marcha.

Cubre el requisito P1 (delimitación por `\\n`) y el diálogo básico del protocolo
VCP/1. Cada prueba imprime PASS/FAIL y el proceso sale con código distinto de
cero si alguna falla.

La prueba (6) cierra la conexión TCP, por lo que se ejecuta en una conexión
propia y al final.
"""
from __future__ import annotations

import argparse
import json
import socket
import sys
import time
from datetime import datetime

MAX_LINEA = 8192


def ts() -> str:
    """Hora local ISO-8601 con milisegundos."""
    return datetime.now().isoformat(timespec="milliseconds")


class ConexionCerrada(Exception):
    """El servidor cerró la conexión antes de enviar la respuesta esperada."""


class Cliente:
    """Cliente síncrono con delimitación de mensajes por `\\n`."""

    def __init__(self, host: str, puerto: int) -> None:
        self.host = host
        self.puerto = puerto
        self.seq = 0
        self.buf = bytearray()
        self.sock: socket.socket | None = None

    def conectar(self) -> None:
        self.sock = socket.create_connection((self.host, self.puerto), timeout=5)
        self.sock.settimeout(10)

    def cerrar(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        self.buf = bytearray()

    def nuevo_seq(self) -> int:
        self.seq += 1
        return self.seq

    def enviar(self, obj: dict) -> None:
        """Envía un objeto JSON como una línea terminada en `\\n`."""
        self.sock.sendall((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))

    def enviar_bytes(self, datos: bytes) -> None:
        self.sock.sendall(datos)

    def recibir_mensaje(self, re_esperado=None) -> dict:
        """Lee líneas y devuelve la primera respuesta con el `re` pedido.

        Descarta líneas de más de 8192 bytes, líneas no JSON y respuestas cuyo
        `re` no coincide (tardías o duplicadas por el fallo `pegar`).
        """
        while True:
            msg = self._recibir_json()
            if re_esperado is None or msg.get("re") == re_esperado:
                return msg

    def _recibir_json(self) -> dict:
        while True:
            nl = self.buf.find(b"\n")
            if nl < 0:
                datos = self.sock.recv(4096)
                if not datos:
                    raise ConexionCerrada("conexión cerrada por el servidor")
                self.buf.extend(datos)
                continue
            linea = bytes(self.buf[:nl])
            del self.buf[:nl + 1]
            if len(linea) > MAX_LINEA:
                continue  # línea demasiado larga: se descarta
            try:
                msg = json.loads(linea.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue  # línea no JSON: se descarta
            if isinstance(msg, dict) and "t" in msg:
                return msg

    def conexion_cerrada(self, timeout: float = 3.0) -> bool:
        """True si el servidor ya cerró su lado de la conexión."""
        self.sock.settimeout(timeout)
        try:
            return self.sock.recv(1) == b""
        except (socket.timeout, OSError):
            return False


# --------------------------------------------------------------------------- #
# Pruebas                                                                     #
# --------------------------------------------------------------------------- #
def sondeo_estado(cli: Cliente, condicion, timeout: float = 15.0):
    """Sondea `get_estado` hasta que se cumpla `condicion` (o agote el tiempo)."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        seq = cli.nuevo_seq()
        cli.enviar({"t": "get_estado", "seq": seq, "ts": ts()})
        r = cli.recibir_mensaje(re_esperado=seq)
        if condicion(r):
            return r
        time.sleep(0.02)
    return None


def prueba_1(cli: Cliente):
    """(1) hello -> hello_ok ok=true."""
    seq = cli.nuevo_seq()
    cli.enviar({"t": "hello", "seq": seq, "ts": ts(), "v": 1,
                "rol": "vision", "prog": "prueba/1.0", "sesion": "s"})
    r = cli.recibir_mensaje(re_esperado=seq)
    return r.get("t") == "hello_ok" and r.get("ok") is True, f"respuesta={r}"


def prueba_2(cli: Cliente):
    """(2) petición partida en 3 trozos con 50 ms -> una respuesta correcta."""
    seq = cli.nuevo_seq()
    linea = (json.dumps({"t": "get_estado", "seq": seq, "ts": ts()}) + "\n").encode("utf-8")
    a, b = len(linea) // 3, 2 * len(linea) // 3
    for trozo in (linea[:a], linea[a:b], linea[b:]):
        cli.enviar_bytes(trozo)
        time.sleep(0.05)
    r = cli.recibir_mensaje(re_esperado=seq)
    return r.get("t") == "estado", f"respuesta={r}"


def prueba_3(cli: Cliente):
    """(3) dos peticiones en un solo send -> dos respuestas en orden."""
    s1, s2 = cli.nuevo_seq(), cli.nuevo_seq()
    payload = (json.dumps({"t": "get_estado", "seq": s1, "ts": ts()}) + "\n"
               + json.dumps({"t": "get_estado", "seq": s2, "ts": ts()}) + "\n")
    cli.enviar_bytes(payload.encode("utf-8"))
    r1 = cli.recibir_mensaje(re_esperado=s1)
    r2 = cli.recibir_mensaje(re_esperado=s2)
    ok = r1.get("t") == "estado" and r2.get("t") == "estado"
    return ok, f"r1={r1.get('t')}, r2={r2.get('t')}"


def prueba_4(cli: Cliente):
    """(4) línea basura seguida de petición válida -> respuesta correcta."""
    seq = cli.nuevo_seq()
    cli.enviar_bytes(b"esto es basura sin JSON\n")
    cli.enviar({"t": "get_estado", "seq": seq, "ts": ts()})
    r = cli.recibir_mensaje(re_esperado=seq)
    return r.get("t") == "estado", f"respuesta={r}"


def prueba_5(cli: Cliente):
    """(5) línea de 9000 bytes seguida de petición válida -> respuesta correcta."""
    seq = cli.nuevo_seq()
    cli.enviar_bytes(b"X" * 9000 + b"\n")
    cli.enviar({"t": "get_estado", "seq": seq, "ts": ts()})
    r = cli.recibir_mensaje(re_esperado=seq)
    return r.get("t") == "estado", f"respuesta={r}"


def prueba_6(host: str, puerto: int):
    """(6) hello con v=2 -> ok=false, motivo=version y la conexión se cierra."""
    cli = Cliente(host, puerto)
    cli.conectar()
    try:
        seq = cli.nuevo_seq()
        cli.enviar({"t": "hello", "seq": seq, "ts": ts(), "v": 2,
                    "rol": "vision", "prog": "p/1", "sesion": "s"})
        r = cli.recibir_mensaje(re_esperado=seq)
        ok = (r.get("t") == "hello_ok" and r.get("ok") is False
              and r.get("motivo") == "version")
        cerrada = cli.conexion_cerrada()
        return ok and cerrada, f"respuesta={r}, conexion_cerrada={cerrada}"
    finally:
        cli.cerrar()


def prueba_7(cli: Cliente, estado: dict):
    """(7) ciclo completo: ROTAR 30° y APILAR clase 0."""
    r = sondeo_estado(cli, lambda r: r.get("fase") == "EN_POSICION")
    if r is None:
        return False, "el robot no llegó a EN_POSICION"
    pieza = "20261117-000000-001"

    seq_rot = cli.nuevo_seq()
    cli.enviar({"t": "cmd", "seq": seq_rot, "ts": ts(), "pieza": pieza,
                "cmd": "ROTAR", "grados": 30.0})
    ack_rot = cli.recibir_mensaje(re_esperado=seq_rot)
    if ack_rot.get("t") != "ack":
        return False, f"ROTAR no obtuvo ack: {ack_rot}"

    r = sondeo_estado(cli, lambda r: r.get("seq_hecho") == seq_rot
                      and abs(float(r.get("angulo", 0)) - 30.0) < 0.5)
    if r is None:
        return False, "ROTAR no terminó (seq_hecho/angulo)"

    seq_ap = cli.nuevo_seq()
    cli.enviar({"t": "cmd", "seq": seq_ap, "ts": ts(), "pieza": pieza,
                "cmd": "APILAR", "clase": 0, "clase_txt": "OK"})
    ack_ap = cli.recibir_mensaje(re_esperado=seq_ap)
    if ack_ap.get("t") != "ack":
        return False, f"APILAR no obtuvo ack: {ack_ap}"

    r = sondeo_estado(cli, lambda r: r.get("seq_hecho") == seq_ap
                      and r.get("fase") == "LIBRE")
    if r is None:
        return False, "APILAR no terminó (seq_hecho/fase LIBRE)"

    estado["seq_rot"] = seq_rot
    estado["ack_rot"] = ack_rot
    estado["pieza"] = pieza
    return True, "ROTAR 30° y APILAR clase 0 completados"


def prueba_8(cli: Cliente, estado: dict):
    """(8) cmd repetido con el mismo seq -> misma respuesta y no se mueve otra vez."""
    seq_rot = estado["seq_rot"]
    pieza = estado["pieza"]
    antes = sondeo_estado(cli, lambda r: True)
    if antes is None:
        return False, "sin estado antes de repetir"

    cli.enviar({"t": "cmd", "seq": seq_rot, "ts": ts(), "pieza": pieza,
                "cmd": "ROTAR", "grados": 30.0})
    r = cli.recibir_mensaje(re_esperado=seq_rot)
    misma_respuesta = (r == estado["ack_rot"])

    despues = sondeo_estado(cli, lambda r: True)
    if despues is None:
        return False, "sin estado después de repetir"
    no_se_movio = (despues.get("fase") != "MOVIENDO"
                   and abs(float(despues.get("angulo", 0))
                           - float(antes.get("angulo", 0))) < 0.5)
    ok = misma_respuesta and no_se_movio
    return ok, (f"misma_respuesta={misma_respuesta}, no_se_movio={no_se_movio}, "
                f"angulo_antes={antes.get('angulo')}, angulo_despues={despues.get('angulo')}")


# --------------------------------------------------------------------------- #
# Ejecución                                                                   #
# --------------------------------------------------------------------------- #
def ejecutar(nombre: str, fn, *args) -> bool:
    try:
        ok, detalle = fn(*args)
    except Exception as exc:  # noqa: BLE001 — cualquier error vuelve FAIL la prueba
        ok, detalle = False, f"excepción: {exc!r}"
    print(f"[{'PASS' if ok else 'FAIL'}] {nombre}: {detalle}", flush=True)
    return ok


def main() -> int:
    p = argparse.ArgumentParser(
        description="Prueba un simulador robot_sim.py ya en marcha. "
                    "AVISO: la prueba (6) cierra la conexión y se ejecuta en una conexión propia.")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--puerto", type=int, default=5600)
    args = p.parse_args()

    cli = Cliente(args.host, args.puerto)
    cli.conectar()
    estado: dict = {}

    resultados = [
        ejecutar("(1) hello -> hello_ok ok=true", prueba_1, cli),
        ejecutar("(2) petición partida en 3 trozos", prueba_2, cli),
        ejecutar("(3) dos peticiones en un solo send", prueba_3, cli),
        ejecutar("(4) línea basura + petición válida", prueba_4, cli),
        ejecutar("(5) línea de 9000 bytes + petición válida", prueba_5, cli),
        ejecutar("(7) ciclo completo ROTAR+APILAR", prueba_7, cli, estado),
        ejecutar("(8) cmd repetido idempotente", prueba_8, cli, estado),
    ]
    # La (6) va en una conexión propia y al final (cierra la conexión).
    resultados.append(ejecutar("(6) hello v=2 cierra conexión", prueba_6, args.host, args.puerto))

    cli.cerrar()
    fallos = sum(1 for ok in resultados if not ok)
    print(f"\n{len(resultados) - fallos}/{len(resultados)} pruebas superadas", flush=True)
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
