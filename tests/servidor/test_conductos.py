#!/usr/bin/env python3
"""Pruebas de los conductos del servidor intermedio (tarea 1.3, C5): mensajes, latidos y tiempos.

Dos clientes falsos hacen de pasarela de visión y de pasarela del robot.
Desde la raíz del repositorio:
    python tests/servidor/test_conductos.py
"""

import configparser
import os
import socket
import sys
import threading
import time
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(RAIZ, "src", "server"))
try:
    import conductos as srv  # nombre tras el #18
except ImportError:
    import servidor as srv

ESPERA_S = 3.0
LATIDO_S = 0.2


class Cliente:
    """Una pasarela falsa: envía mensajes y espera los que le llegan del servidor.

    Mientras espera manda HEARTBEAT cada LATIDO_S, como una pasarela real (salvo con latidos=False).
    """

    def __init__(self, puerto, latidos=True):
        self.sock = socket.create_connection(("127.0.0.1", puerto), timeout=ESPERA_S)
        self.lector = srv.Lector()
        self.recibidos = []
        self.ids = 0
        self.latidos = latidos
        self.ultimo_tx = time.monotonic()
        self.lock = threading.Lock()
        self.cerrado = False

    def latir(self):
        """Manda HEARTBEAT en segundo plano, para cuando el test espera en otro cliente."""
        def bucle():
            while not self.cerrado:
                try:
                    self.enviar("HEARTBEAT")
                except OSError:
                    return
                time.sleep(LATIDO_S)
        threading.Thread(target=bucle, daemon=True).start()

    def enviar(self, tipo, body=None, piece=None, ref=None, v=1):
        with self.lock:
            self.ids += 1
            msg = {"v": v, "type": tipo, "id": self.ids, "ts": srv.marca_tiempo(), "body": body or {}}
            if piece is not None:
                msg["piece"] = piece
            if ref is not None:
                msg["ref"] = ref
            self.sock.sendall(srv.codificar(msg))
            self.ultimo_tx = time.monotonic()
        return msg

    def esperar(self, tipo, timeout=ESPERA_S, **campos):
        fin = time.monotonic() + timeout
        while True:
            for msg in self.recibidos:
                if msg["type"] == tipo and all(msg["body"].get(k) == v for k, v in campos.items()):
                    self.recibidos.remove(msg)
                    return msg
            restante = fin - time.monotonic()
            if restante <= 0:
                raise AssertionError("no llegó %s %s; recibidos: %s" % (tipo, campos, [m["type"] for m in self.recibidos]))
            if self.latidos and time.monotonic() - self.ultimo_tx >= LATIDO_S:
                self.enviar("HEARTBEAT")
            self.sock.settimeout(min(restante, LATIDO_S / 2))
            try:
                datos = self.sock.recv(4096)
            except socket.timeout:
                continue
            if not datos:
                raise ConnectionError("el servidor cerró la conexión")
            self.recibidos.extend(self.lector.alimentar(datos))

    def cerrado_por_servidor(self, timeout=ESPERA_S):
        try:
            while True:
                self.esperar("NUNCA", timeout=timeout)
        except ConnectionError:
            return True
        except (AssertionError, OSError):
            return False

    def cerrar(self):
        self.cerrado = True
        self.sock.close()


class TestConductos(unittest.TestCase):
    def setUp(self):
        cfg = configparser.ConfigParser()
        cfg.read(os.path.join(RAIZ, "config", "ejemplo.ini"), encoding="utf-8")
        cfg["server"].update({"host": "127.0.0.1", "port_vision": "0", "port_robot": "0"})
        cfg["protocol"].update({"heartbeat_s": str(LATIDO_S), "missed_beats": "3",
                                "ack_timeout_s": "0.5", "order_timeout_s": "1.5"})
        self.servidor = srv.ServidorIntermedio(cfg)
        self.servidor.iniciar()
        self.clientes = []

    def tearDown(self):
        for c in self.clientes:
            c.cerrar()
        self.servidor.detener()

    def conectar(self, nombre, hello=True, latidos=True):
        c = Cliente(self.servidor.puertos[nombre], latidos)
        self.clientes.append(c)
        if hello:
            c.enviar("HELLO", {"role": nombre, "node": "pasarela_" + nombre})
            c.esperar("HELLO_ACK")
        return c

    def eventos(self, tipo):
        return [e for e in self.servidor.eventos if e["tipo"] == tipo]

    # -------------------------------------------------------------- presentación y latidos

    def test_hello_ack_con_periodo_de_latido(self):
        c = self.conectar("robot", hello=False)
        hello = c.enviar("HELLO", {"role": "robot", "node": "pasarela_r"})
        ack = c.esperar("HELLO_ACK")
        self.assertEqual((ack["ref"], ack["body"]["heartbeat_s"]), (hello["id"], LATIDO_S))
        self.assertEqual(self.servidor.enlaces["robot"].nodo["node"], "pasarela_r")

    def test_version_incompatible_cierra(self):
        c = self.conectar("vision", hello=False)
        c.enviar("HELLO", {"role": "vision"}, v=2)
        c.esperar("ERROR", code="VERSION")
        self.assertTrue(c.cerrado_por_servidor())

    def test_el_servidor_envia_latidos(self):
        c = self.conectar("vision")
        c.esperar("HEARTBEAT", timeout=LATIDO_S * 3)
        c.esperar("HEARTBEAT", timeout=LATIDO_S * 3)

    def test_enlace_mudo_se_corta(self):
        c = self.conectar("robot", latidos=False)
        self.assertTrue(c.cerrado_por_servidor(timeout=LATIDO_S * 8))
        self.assertTrue(self.eventos("latidos_perdidos"))
        fin = time.monotonic() + 1.0
        while self.servidor.enlaces["robot"].conectado and time.monotonic() < fin:
            time.sleep(0.02)
        self.assertFalse(self.servidor.enlaces["robot"].conectado)

    def test_enlace_con_latidos_sigue_vivo(self):
        c = self.conectar("robot")
        fin = time.monotonic() + LATIDO_S * 6
        while time.monotonic() < fin:
            c.enviar("HEARTBEAT")
            time.sleep(LATIDO_S)
        self.assertTrue(self.servidor.enlaces["robot"].conectado)
        self.assertFalse(self.eventos("latidos_perdidos"))

    # -------------------------------------------------------------- ciclo de una pieza

    def test_ciclo_completo_de_una_pieza(self):
        vision, robot = self.conectar("vision"), self.conectar("robot")
        resultado = vision.enviar("PIECE_RESULT", {"text": "AB-1234", "confidence": 0.97, "class": "GOOD"}, piece="P-1")
        ack = vision.esperar("ACK")
        self.assertEqual((ack["ref"], ack["piece"]), (resultado["id"], "P-1"))

        orden = robot.esperar("ORDER", routine="GOOD")
        self.assertEqual(orden["piece"], "P-1")
        robot.enviar("ORDER_ACK", {"accepted": True}, piece="P-1", ref=orden["id"])
        robot.enviar("ROBOT_STATUS", {"state": "RUNNING", "estado_g4": 3}, piece="P-1")
        self.assertEqual(vision.esperar("ROBOT_STATUS", state="RUNNING")["piece"], "P-1")
        hecho = robot.enviar("ORDER_DONE", {"result": "OK", "elapsed_ms": 900}, piece="P-1", ref=orden["id"])
        self.assertEqual(robot.esperar("ACK")["ref"], hecho["id"])

        time.sleep(0.1)
        terminadas = self.eventos("pieza_terminada")
        self.assertEqual([e["pieza"] for e in terminadas], ["P-1"])
        self.assertIsNone(self.servidor._orden)

    def test_robot_desconectado(self):
        vision = self.conectar("vision")
        vision.enviar("PIECE_RESULT", {"class": "BAD"}, piece="P-2")
        vision.esperar("ACK")
        vision.esperar("ERROR", code="ROBOT_LINK_DOWN")

    def test_clase_desconocida(self):
        vision, robot = self.conectar("vision"), self.conectar("robot")
        vision.enviar("PIECE_RESULT", {"class": "A"}, piece="P-3")
        vision.esperar("ERROR", code="BAD_CLASS")
        with self.assertRaises(AssertionError):
            robot.esperar("ORDER", timeout=0.3)

    def test_segunda_pieza_con_orden_en_curso(self):
        vision, robot = self.conectar("vision"), self.conectar("robot")
        vision.enviar("PIECE_RESULT", {"class": "GOOD"}, piece="P-4")
        orden = robot.esperar("ORDER")
        robot.enviar("ORDER_ACK", {"accepted": True}, piece="P-4", ref=orden["id"])
        vision.enviar("PIECE_RESULT", {"class": "BAD"}, piece="P-5")
        error = vision.esperar("ERROR", code="ROBOT_BUSY")
        self.assertEqual(error["piece"], "P-5")

    def test_sin_order_ack_timeout(self):
        vision, robot = self.conectar("vision"), self.conectar("robot")
        vision.enviar("PIECE_RESULT", {"class": "GOOD"}, piece="P-6")
        robot.esperar("ORDER")
        robot.latir()  # el robot sigue vivo pero no confirma la orden
        error = vision.esperar("ERROR", code="TIMEOUT", timeout=2.0)
        self.assertEqual(error["piece"], "P-6")
        self.assertIsNone(self.servidor._orden)
        with self.assertRaises(AssertionError):  # no se reenvía la orden en silencio (P4)
            robot.esperar("ORDER", timeout=0.5)

    def test_rutina_que_no_termina(self):
        vision, robot = self.conectar("vision"), self.conectar("robot")
        vision.enviar("PIECE_RESULT", {"class": "BAD"}, piece="P-7")
        orden = robot.esperar("ORDER")
        robot.enviar("ORDER_ACK", {"accepted": True}, piece="P-7", ref=orden["id"])
        fin = time.monotonic() + 2.5
        while time.monotonic() < fin and not self.eventos("timeout"):
            robot.enviar("HEARTBEAT")
            vision.enviar("HEARTBEAT")
            time.sleep(LATIDO_S)
        self.assertEqual([e["pieza"] for e in self.eventos("timeout")], ["P-7"])
        vision.esperar("ERROR", code="TIMEOUT")

    def test_error_del_robot_llega_a_vision(self):
        vision, robot = self.conectar("vision"), self.conectar("robot")
        vision.enviar("PIECE_RESULT", {"class": "GOOD"}, piece="P-8")
        orden = robot.esperar("ORDER")
        robot.enviar("ORDER_ACK", {"accepted": False}, piece="P-8", ref=orden["id"])
        robot.enviar("ERROR", {"code": "ROBOT_BUSY", "msg": "ESTADO_G4 = 0"}, piece="P-8", ref=orden["id"])
        self.assertEqual(vision.esperar("ERROR", code="ROBOT_BUSY")["piece"], "P-8")
        time.sleep(0.1)
        self.assertIsNone(self.servidor._orden)

    def test_mensaje_invalido_cierra(self):
        c = self.conectar("vision")
        c.sock.sendall(srv.CABECERA.pack(3) + b"abc")
        self.assertTrue(c.cerrado_por_servidor())
        self.assertTrue(self.eventos("mensaje_invalido"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
