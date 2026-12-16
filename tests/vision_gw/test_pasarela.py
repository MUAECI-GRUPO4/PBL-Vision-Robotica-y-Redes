#!/usr/bin/env python3
"""Pruebas de la pasarela de visión sin hardware.

La cadena es la real (pasarela-V, conductos del servidor y pasarela-R); solo
son falsos HALCON y el robot con su KukaVarProxy.

Desde la raíz del repositorio:
    python tests/vision_gw/test_pasarela.py
"""

import base64
import configparser
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "src", "server"), os.path.join(RAIZ, "tests", "gw_robot")]

from conductos import ServidorIntermedio  # noqa: E402
from src.gw_robot.pasarela import PasarelaRobot  # noqa: E402
from src.vision_gw.pasarela import PasarelaVision  # noqa: E402
from test_pasarela import KVPFalso, RobotFalso  # noqa: E402

ESPERA_S = 3.0
PIEZA = "20261215-100000-001"


class HalconFalso:
    """Cliente VCP/1: una petición, una respuesta, como 1_enlace.hdevsrc."""

    def __init__(self, puerto, sesion="s1"):
        self.sock = socket.create_connection(("127.0.0.1", puerto), timeout=ESPERA_S)
        self.f = self.sock.makefile("rb")
        self.seq = 0
        self.hola = self.pedir("hello", v=1, rol="vision", sesion=sesion)

    def pedir(self, t, seq=None, **campos):
        if seq is None:
            self.seq += 1
            seq = self.seq
        self.sock.sendall((json.dumps({"t": t, "seq": seq, "ts": "x", **campos}) + "\n").encode("utf-8"))
        resp = json.loads(self.f.readline())
        assert resp["re"] == seq, resp
        return resp

    def esperar(self, timeout=ESPERA_S, **campos):
        """Sondea get_estado hasta que tenga esos campos."""
        fin = time.monotonic() + timeout
        while True:
            e = self.pedir("get_estado")
            if all(e[k] == v for k, v in campos.items()):
                return e
            if time.monotonic() > fin:
                raise AssertionError("no se llegó a %s; último estado: %s" % (campos, e))
            time.sleep(0.03)

    def rotar(self, grados=15.0, pieza=PIEZA, **k):
        return self.pedir("cmd", pieza=pieza, cmd="ROTAR", grados=grados, **k)

    def apilar(self, clase, pieza=PIEZA, **k):
        return self.pedir("cmd", pieza=pieza, cmd="APILAR", clase=clase, clase_txt="x", **k)

    def cerrar(self):
        self.f.close()
        self.sock.close()


class TestPasarelaVision(unittest.TestCase):
    def setUp(self):
        self.cerrar = []
        self.robot = RobotFalso()
        self.cfg = configparser.ConfigParser()
        self.cfg.read(os.path.join(RAIZ, "config", "ejemplo.ini"), encoding="utf-8")
        self.cfg["server"].update({"host": "127.0.0.1", "port_vision": "0", "port_robot": "0"})
        self.cfg["protocol"].update({"heartbeat_s": "0.2", "ack_timeout_s": "0.5"})
        self.cfg["robot"].update({"kvp_host": "127.0.0.1", "kvp_timeout_s": "0.5", "poll_ms": "20", "reconnect_s": "0.1"})
        self.fotos = tempfile.TemporaryDirectory()
        self.addCleanup(self.fotos.cleanup)
        self.cfg["vision"].update({"local_port": "0", "reconnect_s": "0.1", "images_dir": self.fotos.name})

    def tearDown(self):
        for f in reversed(self.cerrar):
            f()

    def cfg_de(self, nodo):
        """Configuración de cada nodo; con TLS, cada uno lleva su certificado."""
        return self.cfg

    def arrancar_servidor(self):
        self.servidor = ServidorIntermedio(self.cfg_de("servidor"))
        self.servidor.iniciar()
        self.cerrar.append(self.servidor.detener)
        for nombre in ("vision", "robot"):  # puertos asignados: los usan las pasarelas y el rearranque
            self.cfg["server"]["port_" + nombre] = str(self.servidor.puertos[nombre])
        self.resultados = []
        self.web = []  # (instante, body) de cada VISION_EVENT
        self.servidor.al_evento_vision = lambda body: self.web.append((time.monotonic(), body))
        original = self.servidor._resultado_pieza
        self.servidor._resultado_pieza = lambda msg: (self.resultados.append(msg), original(msg))

    def arrancar_robot(self):
        self.kvp = KVPFalso(self.robot)
        self.cerrar += [self.kvp.server_close, self.kvp.shutdown]
        self.cfg["robot"]["kvp_port"] = str(self.kvp.server_address[1])
        self.gw_robot = PasarelaRobot(self.cfg_de("pasarela_r"))
        self.cerrar.append(self.gw_robot.detener)
        threading.Thread(target=self.gw_robot.ejecutar, daemon=True).start()

    def arrancar_vision(self):
        self.gw_vision = PasarelaVision(self.cfg_de("pasarela_v"))
        self.cerrar.append(self.gw_vision.detener)
        threading.Thread(target=self.gw_vision.ejecutar, daemon=True).start()
        fin = time.monotonic() + ESPERA_S
        while not self.gw_vision.entrada.puerto and time.monotonic() < fin:
            time.sleep(0.01)
        return self.conectar_halcon()

    def conectar_halcon(self, sesion="s1"):
        h = HalconFalso(self.gw_vision.entrada.puerto, sesion)
        self.cerrar.append(h.cerrar)
        return h

    def arrancar(self):
        self.arrancar_servidor()
        self.arrancar_robot()
        h = self.arrancar_vision()
        h.esperar(fase="EN_POSICION")
        return h

    # -------------------------------------------------------------- ciclo normal

    def test_ciclo_completo(self):
        h = self.arrancar()
        ciclo = h.esperar(fase="EN_POSICION", angulo=0.0)["ciclo"]
        self.assertEqual(h.pedir("pieza_ini", pieza=PIEZA, ciclo=ciclo)["t"], "ack")
        for n in (1, 2):
            r = h.rotar()
            self.assertEqual(r["t"], "ack")
            e = h.esperar(fase="EN_POSICION", seq_hecho=r["re"])
            self.assertEqual((e["angulo"], e["ciclo"]), (15.0 * n, ciclo))
        r = h.apilar(0)
        self.assertEqual(r["t"], "ack")
        h.esperar(seq_hecho=r["re"])
        h.esperar(fase="EN_POSICION", ciclo=ciclo + 1, angulo=0.0)
        self.assertEqual(self.robot.escrituras, [2, 2, 3])
        self.assertEqual([m["body"]["class"] for m in self.resultados], ["ROTATE", "ROTATE", "GOOD"])
        self.assertEqual({m["piece"] for m in self.resultados}, {"P" + PIEZA})

    def test_pieza_mala_e_indeterminada(self):
        h = self.arrancar()
        for clase in (2, 9):
            r = h.apilar(clase)
            self.assertEqual(r["t"], "ack")
            h.esperar(fase="EN_POSICION", seq_hecho=r["re"])
        self.assertEqual(self.robot.escrituras, [4, 4])

    def test_resultado_lleva_la_mejor_lectura(self):
        h = self.arrancar()
        for serie, coinc, conf in (("0381", 4, 0.9), ("038105243", 9, 0.8), ("", 0, 0.0)):
            h.pedir("imagen", pieza=PIEZA, serie=serie, coinc=coinc, conf=conf, roi_r1=80, roi_c1=120, roi_r2=140, roi_c2=320)
        h.apilar(0)
        self.assertEqual(self.resultados[0]["body"], {"text": "038105243", "confidence": 0.8,
                                                      "region": [120, 80, 200, 60], "class": "GOOD"})

    # -------------------------------------------------------------- órdenes que no llegan al robot

    def test_parametros_no_validos(self):
        h = self.arrancar()
        for r in (h.rotar(grados=30.0), h.rotar(grados="x"), h.apilar(7), h.apilar([0]), h.apilar(0, pieza=""),
                  h.pedir("cmd", pieza=PIEZA, cmd="OTRA"), h.pedir("nada")):
            self.assertEqual((r["t"], r["motivo"]), ("nak", "parametro"))
        self.assertEqual(self.robot.escrituras, [])

    def test_robot_no_listo_y_ocupado(self):
        self.robot.poner(0)
        self.arrancar_servidor()
        self.arrancar_robot()
        h = self.arrancar_vision()
        h.esperar(fase="LIBRE")
        self.assertEqual(h.rotar()["motivo"], "no_listo")
        self.robot.poner(1)
        h.esperar(fase="EN_POSICION")
        self.assertEqual(h.rotar()["t"], "ack")
        self.assertEqual(h.apilar(0)["motivo"], "ocupado")
        self.assertEqual(self.robot.escrituras, [2])

    def test_retransmision_no_repite_la_orden(self):
        h = self.arrancar()
        r = h.rotar()
        h.esperar(fase="EN_POSICION", seq_hecho=r["re"])
        h.cerrar()
        h = self.conectar_halcon()  # misma sesión: reenvía la orden con su seq
        self.assertEqual(h.rotar(seq=r["re"]), r)
        self.assertEqual(self.robot.escrituras, [2])
        h.cerrar()
        h = self.conectar_halcon(sesion="s2")  # HALCON reiniciado: el mismo seq ya es otra orden
        self.assertEqual(h.pedir("get_estado")["seq_hecho"], 0)
        self.assertEqual(h.rotar(seq=r["re"])["t"], "ack")
        self.assertEqual(self.robot.escrituras, [2, 2])

    def test_robot_que_no_confirma(self):
        h = self.arrancar()
        self.gw_robot._recibir_orden = lambda msg: None
        inicio = time.monotonic()
        self.assertEqual(h.rotar()["motivo"], "enlace_robot")
        self.assertLess(time.monotonic() - inicio, 1.0)

    def test_el_robot_rechaza(self):
        h = self.arrancar()
        self.gw_robot._recibir_orden = lambda msg: self.gw_robot._rechazar(msg, "ROBOT_BUSY", "x")
        self.assertEqual(h.rotar()["motivo"], "no_listo")

    # -------------------------------------------------------------- caídas: nunca un dato viejo

    def test_sin_servidor_y_reconexion(self):
        h = self.arrancar()
        self.servidor.detener()
        h.esperar(fase="DESCONOCIDO")
        self.assertEqual(h.rotar()["motivo"], "enlace_robot")
        time.sleep(0.6)  # el accept() del servidor parado retiene el puerto hasta 0,5 s
        self.arrancar_servidor()
        ciclo = h.esperar(fase="EN_POSICION")["ciclo"]
        self.assertEqual(ciclo, 1)  # sigue siendo la misma pieza
        self.assertEqual(self.robot.escrituras, [])  # la orden rechazada no se manda después

    def test_vision_conecta_despues_del_robot(self):
        self.arrancar_servidor()
        self.arrancar_robot()
        fin = time.monotonic() + ESPERA_S
        while self.servidor.enlaces["robot"].ultimo_estado is None and time.monotonic() < fin:
            time.sleep(0.01)
        self.arrancar_vision().esperar(fase="EN_POSICION")

    def test_cae_la_pasarela_del_robot(self):
        h = self.arrancar()
        self.gw_robot.detener()
        h.esperar(fase="DESCONOCIDO")
        self.arrancar_robot()
        h.esperar(fase="EN_POSICION")

    def test_cae_kukavarproxy_y_vuelve(self):
        h = self.arrancar()
        leer = self.robot.leer
        self.robot.leer = lambda nombre: None  # KukaVarProxy rechaza la lectura
        h.esperar(fase="DESCONOCIDO")
        self.robot.leer = leer
        h.esperar(fase="EN_POSICION")  # mismo ESTADO_G4 que antes de la caída

    # -------------------------------------------------------------- fotos y eventos para la web

    def foto(self, nombre, tam=40000):
        datos = b"\xff\xd8" + os.urandom(tam)
        with open(os.path.join(self.fotos.name, nombre), "wb") as f:
            f.write(datos)
        return datos

    def eventos(self, tipo, n=1, timeout=ESPERA_S):
        """Espera a que lleguen n VISION_EVENT de ese tipo y devuelve todos los (instante, body)."""
        fin = time.monotonic() + timeout
        while True:
            lista = [e for e in self.web if e[1]["halcon"]["t"] == tipo]
            if len(lista) >= n or time.monotonic() > fin:
                self.assertGreaterEqual(len(lista), n, tipo)
                return lista
            time.sleep(0.01)

    def test_la_foto_llega_entera_y_despues_de_la_orden(self):
        h = self.arrancar()
        vista, disco = self.foto("a_00.jpg"), self.foto("a_disco.jpg", 250000)
        h.pedir("pieza_ini", pieza=PIEZA, ciclo=1)
        h.pedir("imagen", pieza=PIEZA, paso=0, fichero="C:\\vision\\imagenes\\a_00.jpg")
        self.assertEqual(h.rotar()["t"], "ack")
        ack = time.monotonic()
        t, body = self.eventos("imagen")[0]
        self.assertEqual(base64.b64decode(body["jpeg"]), vista)
        self.assertEqual(body["respuesta"]["t"], "ack")
        self.assertGreater(t, ack - 0.02)  # sale al contestar a HALCON, nunca antes de la orden
        self.assertEqual(len(self.resultados), 1)
        h.pedir("pieza_fin", pieza=PIEZA, clase=0, disco="imagenes/a_disco.jpg")
        self.assertEqual(base64.b64decode(self.eventos("pieza_fin")[0][1]["jpeg"]), disco)
        orden = [b["halcon"]["t"] for _, b in self.web if b["halcon"]["t"] not in ("enlace", "get_estado")]
        self.assertEqual(orden, ["pieza_ini", "imagen", "cmd", "pieza_fin"])

    def test_foto_sin_orden_detras(self):
        h = self.arrancar()
        self.foto("a_00.jpg")
        h.pedir("imagen", pieza=PIEZA, paso=0, fichero="a_00.jpg")
        self.assertIn("jpeg", self.eventos("imagen")[0][1])

    def test_foto_que_no_se_puede_mandar(self):
        h = self.arrancar()
        self.foto("grande.jpg", 900000)
        with open(os.path.join(self.fotos.name, "texto.jpg"), "wb") as f:
            f.write(b"no es un jpeg")
        rutas = ["no_esta.jpg", "grande.jpg", "texto.jpg", "..", "/etc/passwd", "", 7, "a\0.jpg"]
        for paso, ruta in enumerate(rutas):
            self.assertEqual(h.pedir("imagen", pieza=PIEZA, paso=paso, fichero=ruta)["t"], "ack")
        for _, body in self.eventos("imagen", len(rutas)):
            self.assertNotIn("jpeg", body)
        self.assertEqual(h.rotar()["t"], "ack")  # el conducto sigue bien

    def test_fotos_guardadas_mientras_no_hay_servidor(self):
        h = self.arrancar()
        self.servidor.detener()
        h.esperar(fase="DESCONOCIDO")
        fotos = [self.foto("a_%02d.jpg" % n) for n in range(5)]
        for n in range(5):
            h.pedir("imagen", pieza=PIEZA, paso=n, fichero="a_%02d.jpg" % n)
        time.sleep(0.6)
        self.arrancar_servidor()
        llegan = [base64.b64decode(b["jpeg"]) for _, b in self.eventos("imagen", 5)]
        self.assertEqual(llegan, fotos)

    def test_envio_a_medias_corta_la_conexion(self):
        h = self.arrancar()
        self.foto("a_00.jpg", 250000)
        sock, tramos = self.gw_vision._sock, []

        class Falla:
            def __getattr__(self, nombre):
                return getattr(sock, nombre)

            def sendall(self, datos):
                if len(datos) == 16384:  # solo los tramos de la foto, no los latidos
                    tramos.append(1)
                if len(tramos) > 3:
                    raise socket.timeout("timed out")
                sock.sendall(datos)

        h.pedir("imagen", pieza=PIEZA, paso=0, fichero="a_00.jpg")
        self.gw_vision._sock = Falla()
        self.assertIn("jpeg", self.eventos("imagen")[0][1])  # reconecta y la repite entera
        self.assertEqual(len(tramos), 4)
        self.assertIsNot(self.gw_vision._sock, sock)
        h.esperar(fase="EN_POSICION")
        self.assertEqual(h.rotar()["t"], "ack")

    def test_la_web_sabe_si_halcon_esta(self):
        h = self.arrancar()
        h.cerrar()
        self.assertTrue(any(b["halcon"]["conectado"] for _, b in self.eventos("enlace", 2)))
        fin = time.monotonic() + ESPERA_S
        while self.eventos("enlace")[-1][1]["halcon"]["conectado"] and time.monotonic() < fin:
            time.sleep(0.01)
        self.assertFalse(self.eventos("enlace")[-1][1]["halcon"]["conectado"])

    # -------------------------------------------------------------- entrada local

    def test_lineas_partidas_juntas_y_no_validas(self):
        h = self.arrancar()
        datos = b'basura\n[1]\n' + b"x" * 20000 + b'\n{"t":"hb","seq":90}\n{"t":"hb","seq":91}\n'
        for i in range(0, len(datos), 1500):
            h.sock.sendall(datos[i:i + 1500])
            time.sleep(0.002)
        self.assertEqual([json.loads(h.f.readline())["re"] for _ in range(2)], [90, 91])

    def test_version_incompatible(self):
        h = self.arrancar()
        r = h.pedir("hello", v=2, sesion="s1")
        self.assertEqual((r["t"], r["ok"]), ("hello_ok", False))


@unittest.skipUnless(shutil.which("bash") and shutil.which("openssl"), "hacen falta bash y openssl")
class TestPasarelaVisionTLS(TestPasarelaVision):
    """Las mismas pruebas con TLS mutuo en los dos conductos y certificados de src/pki."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        subprocess.run(["bash", os.path.join(RAIZ, "src", "pki", "generar_todo.sh")], check=True,
                       capture_output=True, env={**os.environ, "OUT": cls.tmp.name})

    def cfg_de(self, nodo, certificado=None):
        cfg = configparser.ConfigParser()
        cfg.read_dict(self.cfg)
        certificado = certificado or nodo
        ruta = os.path.join(self.tmp.name, "nodos", certificado)
        cfg["tls"].update({"enabled": "yes", "ca": os.path.join(ruta, "ca.crt"),
                           "cert": os.path.join(ruta, certificado + ".crt"),
                           "key": os.path.join(ruta, certificado + ".key")})
        return cfg

    def test_el_conducto_va_cifrado(self):
        self.arrancar()
        self.assertEqual(self.gw_vision.info_tls["version"], "TLSv1.3")

    def test_certificado_de_otro_nodo_rechazado(self):
        self.arrancar_servidor()
        self.arrancar_robot()
        original = self.cfg_de
        self.cfg_de = lambda nodo: original(nodo, "pasarela_r")  # visión se presenta con el del robot
        h = self.arrancar_vision()
        time.sleep(1.0)
        self.assertEqual(h.pedir("get_estado")["fase"], "DESCONOCIDO")
        self.assertFalse(self.servidor.enlaces["vision"].conectado)
        self.assertEqual(h.rotar()["motivo"], "enlace_robot")


if __name__ == "__main__":
    unittest.main(verbosity=2)
