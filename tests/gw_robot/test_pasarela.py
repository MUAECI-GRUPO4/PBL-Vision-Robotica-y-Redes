#!/usr/bin/env python3
"""Pruebas de la pasarela del robot (tarea 1.4) sin hardware.

Monta un KukaVarProxy falso con un robot que sigue docs/variables-krl.md
(ESTADO_G4) y un servidor falso que manda órdenes por el conducto 2.

Desde la raíz del repositorio:
    python tests/gw_robot/test_pasarela.py
"""

import configparser
import os
import socket
import socketserver
import struct
import sys
import threading
import time
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, RAIZ)

from src.gw_robot.mensajes import Emisor, Lector, MensajeInvalido, codificar  # noqa: E402
from src.gw_robot.pasarela import PasarelaRobot  # noqa: E402

ESPERA_S = 3.0


# ---------------------------------------------------------------------- robot falso

class RobotFalso:
    """ESTADO_G4 como el programa KRL: 2 -> gira y vuelve a 1; 3 o 4 -> rutina, 0 y luego 1 (pieza nueva)."""

    def __init__(self, estado=1, t_giro=0.15, t_rutina=0.3, t_pieza=0.3):
        self.estado = estado
        self.t_giro, self.t_rutina, self.t_pieza = t_giro, t_rutina, t_pieza
        self.atascado = False      # la rutina no termina nunca
        self.escrituras = []
        self.sistema = {}          # variables de solo lectura ($AXIS_ACT...)
        self.lock = threading.Lock()

    def leer(self, nombre):
        if nombre.upper() != "ESTADO_G4":
            return self.sistema.get(nombre)
        with self.lock:
            return str(self.estado)

    def escribir(self, nombre, valor):
        if nombre.upper() != "ESTADO_G4":
            return False
        valor = int(valor)
        with self.lock:
            self.estado = valor
            self.escrituras.append(valor)
        threading.Thread(target=self._rutina, args=(valor,), daemon=True).start()
        return True

    def _rutina(self, valor):
        if self.atascado:
            return
        if valor == 2:
            time.sleep(self.t_giro)
            self.poner(1)
        elif valor in (3, 4):
            time.sleep(self.t_rutina)
            self.poner(0)
            time.sleep(self.t_pieza)
            self.poner(1)

    def poner(self, estado):
        with self.lock:
            self.estado = estado


class ManejadorKVP(socketserver.BaseRequestHandler):
    """Mismo formato de trama que src/gw_robot/kukavarproxy.py."""

    def leer_exacto(self, n):
        datos = b""
        while len(datos) < n:
            trozo = self.request.recv(n - len(datos))
            if not trozo:
                raise ConnectionError
            datos += trozo
        return datos

    def handle(self):
        robot = self.server.robot
        try:
            while True:
                id_msg, longitud = struct.unpack(">HH", self.leer_exacto(4))
                cuerpo = self.leer_exacto(longitud)
                modo, long_nombre = struct.unpack(">BH", cuerpo[:3])
                nombre = cuerpo[3:3 + long_nombre].decode("ascii")
                if modo == 0:
                    valor = robot.leer(nombre)
                    ok = valor is not None
                else:
                    (long_valor,) = struct.unpack(">H", cuerpo[3 + long_nombre:5 + long_nombre])
                    valor = cuerpo[5 + long_nombre:5 + long_nombre + long_valor].decode("ascii")
                    ok = robot.escribir(nombre, valor)
                vb = (valor or "").encode("ascii")
                resp = struct.pack(">BH", modo, len(vb)) + vb + bytes([0, 1, 1 if ok else 0])
                self.request.sendall(struct.pack(">HH", id_msg, len(resp)) + resp)
        except (ConnectionError, OSError):
            pass


class KVPFalso(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, robot):
        super().__init__(("127.0.0.1", 0), ManejadorKVP)
        self.robot = robot
        threading.Thread(target=self.serve_forever, daemon=True).start()


# ---------------------------------------------------------------------- servidor falso (conducto 2)

class ServidorFalso:
    def __init__(self):
        self.escucha = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.escucha.bind(("127.0.0.1", 0))
        self.escucha.listen(1)
        self.puerto = self.escucha.getsockname()[1]
        self.conn = None
        self.lector = None
        self.emisor = Emisor()
        self.recibidos = []

    def aceptar(self, timeout=ESPERA_S):
        self.escucha.settimeout(timeout)
        self.conn, _ = self.escucha.accept()
        self.lector = Lector()
        self.recibidos = []

    def enviar_orden(self, rutina, pieza="P20261209-100000-001"):
        msg = self.emisor.nuevo("ORDER", {"routine": rutina}, piece=pieza)
        self.conn.sendall(codificar(msg))
        return msg

    def esperar(self, tipo, timeout=ESPERA_S, **campos):
        """Lee hasta recibir un mensaje de `tipo` (y con esos campos en body). Devuelve el mensaje."""
        fin = time.monotonic() + timeout
        while True:
            for msg in self.recibidos:
                if msg["type"] == tipo and all(msg["body"].get(k) == v for k, v in campos.items()):
                    self.recibidos.remove(msg)
                    return msg
            restante = fin - time.monotonic()
            if restante <= 0:
                raise AssertionError("no llegó %s %s; recibidos: %s" % (tipo, campos, [m["type"] for m in self.recibidos]))
            self.conn.settimeout(restante)
            try:
                datos = self.conn.recv(4096)
            except socket.timeout:
                continue
            if not datos:
                raise AssertionError("la pasarela cerró la conexión")
            self.recibidos.extend(self.lector.alimentar(datos))

    def tipos_hasta(self, segundos):
        """Todos los tipos recibidos durante `segundos`."""
        try:
            self.esperar("NUNCA", timeout=segundos)
        except AssertionError:
            pass
        return [m["type"] for m in self.recibidos]

    def cerrar(self):
        for s in (self.conn, self.escucha):
            if s is not None:
                s.close()


# ---------------------------------------------------------------------- pruebas

class TestMensajes(unittest.TestCase):
    def test_fragmentados_y_juntos(self):
        e = Emisor()
        a, b = codificar(e.nuevo("HEARTBEAT")), codificar(e.nuevo("ACK", ref=1))
        lector = Lector()
        datos = a + b
        recibidos = []
        for i in range(len(datos)):  # byte a byte: el peor caso de fragmentación
            recibidos += lector.alimentar(datos[i:i + 1])
        self.assertEqual([m["type"] for m in recibidos], ["HEARTBEAT", "ACK"])
        self.assertEqual([m["type"] for m in Lector().alimentar(a + b)], ["HEARTBEAT", "ACK"])

    def test_sobre_comun(self):
        msg = Emisor().nuevo("ORDER", {"routine": "GOOD"}, piece="P1", ref=7)
        for campo in ("v", "type", "id", "ref", "piece", "ts", "body"):
            self.assertIn(campo, msg)
        self.assertTrue(msg["ts"].endswith("Z"))

    def test_demasiado_grande(self):
        with self.assertRaises(MensajeInvalido):
            Lector(max_bytes=10).alimentar(struct.pack(">I", 11) + b"x" * 11)

    def test_no_json(self):
        with self.assertRaises(MensajeInvalido):
            Lector().alimentar(struct.pack(">I", 3) + b"abc")


class TestPasarela(unittest.TestCase):
    def arrancar(self, robot=None, kvp_puerto=None, timeout_rutina=1.5, latido_s=1.0, telemetry_hz="0"):
        self.robot = robot or RobotFalso()
        self.kvp = KVPFalso(self.robot)
        self.servidor = ServidorFalso()
        cfg = configparser.ConfigParser()
        cfg.read(os.path.join(RAIZ, "config", "ejemplo.ini"), encoding="utf-8")
        cfg["server"]["port_robot"] = str(self.servidor.puerto)
        cfg["robot"].update({"server_host": "127.0.0.1", "kvp_host": "127.0.0.1",
                             "kvp_port": str(kvp_puerto or self.kvp.server_address[1]),
                             "kvp_timeout_s": "0.5", "poll_ms": "20", "reconnect_s": "0.2", "telemetry_hz": telemetry_hz})
        cfg["protocol"]["order_timeout_s"] = str(timeout_rutina)
        cfg["protocol"]["heartbeat_s"] = str(latido_s)
        self.pasarela = PasarelaRobot(cfg)
        threading.Thread(target=self.pasarela.ejecutar, daemon=True).start()
        self.servidor.aceptar()
        self.servidor.esperar("HELLO")

    def tearDown(self):
        self.pasarela.detener()
        self.servidor.cerrar()
        self.kvp.shutdown()
        self.kvp.server_close()

    def test_hello_y_estado_al_conectar(self):
        self.arrancar()
        self.servidor.esperar("ROBOT_STATUS", state="WAITING_CAMERA")

    def test_pieza_buena(self):
        self.arrancar()
        self.servidor.esperar("ROBOT_STATUS", state="WAITING_CAMERA")
        orden = self.servidor.enviar_orden("GOOD")
        ack = self.servidor.esperar("ORDER_ACK")
        self.assertTrue(ack["body"]["accepted"])
        self.assertEqual((ack["ref"], ack["piece"]), (orden["id"], orden["piece"]))
        hecho = self.servidor.esperar("ORDER_DONE")
        self.assertEqual((hecho["ref"], hecho["body"]["result"]), (orden["id"], "OK"))
        self.assertEqual(self.robot.escrituras, [3])
        self.servidor.esperar("ROBOT_STATUS", state="IDLE")

    def test_pieza_mala(self):
        self.arrancar()
        self.servidor.esperar("ROBOT_STATUS", state="WAITING_CAMERA")
        self.servidor.enviar_orden("BAD")
        self.servidor.esperar("ORDER_DONE")
        self.assertEqual(self.robot.escrituras, [4])

    def test_girar_vuelve_a_esperar(self):
        self.arrancar()
        self.servidor.esperar("ROBOT_STATUS", state="WAITING_CAMERA")
        self.servidor.enviar_orden("ROTATE")
        self.assertTrue(self.servidor.esperar("ORDER_ACK")["body"]["accepted"])
        self.servidor.esperar("ORDER_DONE")
        self.assertEqual(self.robot.escrituras, [2])
        self.servidor.esperar("ROBOT_STATUS", state="WAITING_CAMERA")

    def test_robot_no_espera_no_se_escribe(self):
        self.arrancar(RobotFalso(estado=0))
        self.servidor.esperar("ROBOT_STATUS", state="IDLE")
        self.servidor.enviar_orden("GOOD")
        self.assertFalse(self.servidor.esperar("ORDER_ACK")["body"]["accepted"])
        self.servidor.esperar("ERROR", code="ROBOT_BUSY")
        self.assertEqual(self.robot.escrituras, [])

    def test_segunda_orden_mientras_ejecuta(self):
        self.arrancar(RobotFalso(t_rutina=0.6))
        self.servidor.esperar("ROBOT_STATUS", state="WAITING_CAMERA")
        self.servidor.enviar_orden("GOOD", pieza="P-1")
        self.servidor.esperar("ORDER_ACK", accepted=True)
        self.servidor.enviar_orden("BAD", pieza="P-2")
        rechazo = self.servidor.esperar("ORDER_ACK", accepted=False)
        self.assertEqual(rechazo["piece"], "P-2")
        self.servidor.esperar("ERROR", code="ROBOT_BUSY")
        self.servidor.esperar("ORDER_DONE")
        self.assertEqual(self.robot.escrituras, [3])

    def test_rutina_desconocida(self):
        self.arrancar()
        self.servidor.enviar_orden("B")
        self.servidor.esperar("ERROR", code="BAD_ORDER")
        self.assertEqual(self.robot.escrituras, [])

    def test_rutina_que_no_termina(self):
        robot = RobotFalso()
        robot.atascado = True
        self.arrancar(robot, timeout_rutina=0.5)
        self.servidor.esperar("ROBOT_STATUS", state="WAITING_CAMERA")
        self.servidor.enviar_orden("GOOD")
        self.servidor.esperar("ORDER_ACK", accepted=True)
        self.servidor.esperar("ERROR", code="TIMEOUT")

    def test_kukavarproxy_caido(self):
        libre = socket.socket()
        libre.bind(("127.0.0.1", 0))
        puerto_cerrado = libre.getsockname()[1]
        libre.close()
        self.arrancar(kvp_puerto=puerto_cerrado)
        self.servidor.esperar("ERROR", code="KVP_DOWN")
        self.assertNotIn("ERROR", self.servidor.tipos_hasta(0.8), "KVP_DOWN se repite en cada reintento")

    def test_telemetria(self):
        robot = RobotFalso()
        robot.sistema = {"$AXIS_ACT": "{E6AXIS: A1 1.0}", "$VEL_ACT": "0.1"}  # $OV_PRO no la da
        self.arrancar(robot, telemetry_hz="50")
        muestras = [self.servidor.esperar("ROBOT_TELEMETRY")["body"] for _ in range(5)]
        self.assertEqual(muestras[0], {"estado_g4": 1, "vars": self.robot.sistema})
        self.assertEqual(muestras[1]["vars"], {"$AXIS_ACT": "{E6AXIS: A1 1.0}"})  # velocidades, una de cada cuatro
        self.assertIn("$VEL_ACT", muestras[4]["vars"])
        orden = self.servidor.enviar_orden("ROTATE")
        self.assertEqual(self.servidor.esperar("ORDER_DONE")["ref"], orden["id"])
        self.assertEqual(self.robot.escrituras, [2])  # la telemetría nunca escribe

    def test_envia_latidos(self):
        self.arrancar(latido_s=0.2)
        self.servidor.esperar("HEARTBEAT", timeout=0.5)

    def test_servidor_mudo_reconecta(self):
        # El servidor falso no manda latidos: tras 3 x 0,2 s la pasarela lo da por caído y vuelve a conectar
        self.arrancar(latido_s=0.2)
        antigua = self.servidor.conn
        self.servidor.aceptar(timeout=2.0)
        antigua.close()
        self.servidor.esperar("HELLO")

    def test_reconexion_con_el_servidor(self):
        self.arrancar()
        self.servidor.conn.close()
        self.servidor.aceptar()
        self.servidor.esperar("HELLO")
        self.servidor.esperar("ROBOT_STATUS", state="WAITING_CAMERA")


if __name__ == "__main__":
    unittest.main(verbosity=2)
