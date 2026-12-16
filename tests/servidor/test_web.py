#!/usr/bin/env python3
"""Prueba de la página web del puente: eventos SSE, /img, rutas peligrosas y que el puente no dependa de la web. Sale 1 si algo falla."""
import http.client
import base64
import json
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
SERVIDOR = RAIZ / "src" / "server"
SIMS = RAIZ / "src" / "sims"
VGW = RAIZ / "src" / "vision_gw"
fallos = []


def check(nombre, cond):
    print(("PASS " if cond else "FAIL ") + nombre)
    if not cond:
        fallos.append(nombre)


def libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(puerto, ruta, metodo="GET"):
    c = http.client.HTTPConnection("127.0.0.1", puerto, timeout=5)
    c.request(metodo, ruta)
    r = c.getresponse()
    cuerpo = r.read()
    c.close()
    return r.status, r.getheader("Content-Type"), cuerpo


class Sse(threading.Thread):
    def __init__(self, puerto):
        super().__init__(daemon=True)
        self.s = socket.create_connection(("127.0.0.1", puerto), timeout=5)
        self.s.sendall(b"GET /events HTTP/1.0\r\nHost: x\r\n\r\n")
        self.eventos, self.cabecera, self.parar = [], b"", False

    def run(self):
        f = self.s.makefile("rb")
        try:
            while True:
                linea = f.readline()
                if not linea:
                    return
                if linea.startswith(b"HTTP/") or (not self.eventos and not linea.startswith(b"data:") and b":" in linea):
                    self.cabecera += linea
                if linea.startswith(b"data: "):
                    self.eventos.append(json.loads(linea[6:]))
        except OSError:
            pass


def main():
    kp, pp, wp = libre(), libre(), libre()
    tmp = Path(tempfile.mkdtemp())
    imagenes = tmp / "imagenes"
    cfg = tmp / "vision.json"
    cfg.write_text(json.dumps({"disco": {"eje_fila": 648, "eje_col": -376, "sentido": -1}, "vision": {"paso_grados": 15}}))
    procs = [subprocess.Popen([sys.executable, str(SIMS / "kvp_falso.py"), "--modo", "g4pbl2", "--puerto", str(kp),
                               "--t-pick", "0.5", "--t-giro", "0.1", "--t-apilar", "0.3"], stdout=subprocess.DEVNULL)]
    time.sleep(0.5)
    procs.append(subprocess.Popen([sys.executable, str(SERVIDOR), "--modo", "g4pbl2", "--puerto", str(pp),
                                   "--kvp-host", "127.0.0.1", "--kvp-puerto", str(kp), "--web-puerto", str(wp),
                                   "--web-host", "127.0.0.1", "--imagenes", str(imagenes), "--config", str(cfg), "--log-dir", str(tmp / "logs")],
                                  stdout=subprocess.DEVNULL))
    time.sleep(1.0)
    try:
        sse = Sse(wp)
        sse.start()
        time.sleep(0.5)
        check("SSE: primer evento = snapshot con calibración del disco",
              bool(sse.eventos) and sse.eventos[0]["t"] == "snapshot" and sse.eventos[0]["disco"]["sentido"] == -1
              and sse.eventos[0]["grados_paso"] == 15)
        check("SSE: cabeceras text/event-stream", b"text/event-stream" in sse.cabecera)
        disco = tmp / "disco.jpg"
        disco.write_bytes(b"\xff\xd8\xff\xe0JFIF")
        vistas = tmp / "vistas"
        vistas.mkdir()
        for k in range(24):
            (vistas / f"t_{k:02d}.jpg").write_bytes(b"\xff\xd8\xff\xe0JFIF" + bytes([k]) * 2000)
        r = subprocess.run([sys.executable, str(SIMS / "halcon_falso.py"), "--puente", f"127.0.0.1:{pp}",
                            "--imagenes", str(imagenes), "--vistas", str(vistas), "--prefijo", "t", "--disco", str(disco), "--piezas", "1"],
                           capture_output=True, text=True, timeout=120)
        check("halcon_falso termina una pieza", r.returncode == 0)
        if r.returncode:
            print(r.stdout[-500:], r.stderr[-800:])
        time.sleep(0.8)
        ev = list(sse.eventos)
        tipos = [e["t"] for e in ev]
        check("SSE: pieza_ini antes de las imágenes y pieza_fin al final",
              "pieza_ini" in tipos and "pieza_fin" in tipos and tipos.index("pieza_ini") < tipos.index("imagen")
              and max(i for i, t in enumerate(tipos) if t == "imagen") < tipos.index("pieza_fin"))
        imgs = [e for e in ev if e["t"] == "imagen"]
        check("SSE: 24 imágenes con url /img/...jpg y ángulos 0..345",
              len(imgs) == 24 and all(e["url"].startswith("/img/") and e["url"].endswith(".jpg") for e in imgs)
              and [e["angulo"] for e in imgs] == [15.0 * i for i in range(24)])
        check("SSE: enlace HALCON a true", any(e["t"] == "enlace" and e["halcon"] for e in ev))
        ejes = [e for e in ev if e["t"] == "ejes" and e["a"]]
        check("SSE: ejes con velocidades (°/s, m/s y override del controlador)", any(e.get("v") and len(e["v"]) == 6 and e.get("ov") == 100 and isinstance(e.get("tcp"), float) for e in ev if e["t"] == "ejes"))
        check("SSE: ejes reales de 6 valores y se mueven", len(ejes) > 3 and all(len(e["a"]) == 6 for e in ejes)
              and len({tuple(e["a"]) for e in ejes}) > 3)
        check("SSE: fases con estado_g4", any(e["t"] == "fase" and e["estado_g4"] == 1 for e in ev))
        fin = [e for e in ev if e["t"] == "pieza_fin"]
        check("SSE: pieza_fin con disco_url, clase 0 y kpi", len(fin) == 1 and fin[0]["clase"] == 0
              and fin[0]["disco_url"].endswith("_disco.jpg") and fin[0]["kpi"]["buenas"] == 1)
        check("SSE: evento de la orden APILAR aceptada", any(e["t"] == "evento" and "APILAR" in e["texto"] for e in ev))

        tarde = Sse(wp)
        tarde.start()
        time.sleep(0.5)
        sn = tarde.eventos[0] if tarde.eventos else {}
        check("cliente tardío: snapshot con la pieza (24 vistas y fin) y kpi",
              sn.get("pieza") and len(sn["pieza"]["vistas"]) == 24 and sn["pieza"]["fin"] and sn["kpi"]["piezas"] == 1
              and len(sn["ultimas"]) == 1)
        check("cliente tardío: el robot figura vivo y con ejes", sn.get("enlace", {}).get("robot") and len(sn.get("ejes") or []) == 6)

        s, tipo, cuerpo = get(wp, imgs[0]["url"])
        check("/img sirve el JPEG", s == 200 and tipo == "image/jpeg" and len(cuerpo) > 1000)
        s, tipo, cuerpo = get(wp, fin[0]["disco_url"])
        check("/img sirve el disco", s == 200 and cuerpo.startswith(b"\xff\xd8"))
        for ruta in ("/img/../vcp.py", "/img/%2e%2e/hub.py", "/img/..%2fvcp.py", "/img/a.png",
                     "/img/inexistente.jpg", "/img/", "/img//etc/passwd", "/img/..%5cvcp.py", "/img/x.jpg%00.png",
                     "/../hub.py", "/%2e%2e/hub.py", "/..%2fhub.py", "/..%5chub.py", "//etc/passwd", "/vendor/",
                     "/vendor/..%2f..%2fhub.py", "/hub.py", "/img/%E0%A4%A.jpg", "/img/CON.jpg", "/img/nul.jpg", "/img/C:x.jpg", "/NUL.html"):
            s = get(wp, ruta)[0]
            check(f"404 en {ruta}", s == 404)
        check("POST no está permitido", get(wp, "/", "POST")[0] in (405, 501))
        s, tipo, cuerpo = get(wp, "/api/estado")
        api = json.loads(cuerpo)
        check("/api/estado: JSON con kpi y suscriptores", s == 200 and api["kpi"]["piezas"] == 1 and api["suscriptores"] >= 2)
        s, tipo, cuerpo = get(wp, "/api/historial")
        hist = json.loads(cuerpo)
        check("/api/historial: la pieza terminada con sus vistas", s == 200 and len(hist) == 1 and hist[0]["pieza"] == fin[0]["pieza"] and len(hist[0]["detalle"]) == 24)
        check("historial.jsonl y eventos.jsonl en --log-dir", (tmp / "logs" / "historial.jsonl").is_file() and (tmp / "logs" / "eventos.jsonl").is_file())
        if (SERVIDOR / "web" / "index.html").exists():
            s, tipo, cuerpo = get(wp, "/")
            check("/ sirve index.html", s == 200 and tipo.startswith("text/html") and b"<html" in cuerpo.lower())
            s, tipo, _ = get(wp, "/kr16/kr16_2.urdf")
            check("estático dentro de web/ (URDF)", s == 200 and tipo == "application/xml")

        for c in (sse, tarde):
            c.s.shutdown(socket.SHUT_RDWR)
        time.sleep(3)
        check("SSE: al cerrar los clientes se dan de baja", json.loads(get(wp, "/api/estado")[2])["suscriptores"] == 0)

        muchos = [Sse(wp) for _ in range(22)]
        for m in muchos:
            m.start()
        time.sleep(1.0)
        check("más de 20 clientes SSE: el exceso recibe 503", any(b"503" in m.cabecera for m in muchos))
        for m in muchos:
            m.s.shutdown(socket.SHUT_RDWR)
    finally:
        for p in procs:
            p.terminate()

    pp2, kp2 = libre(), libre()
    procs = [subprocess.Popen([sys.executable, str(SIMS / "kvp_falso.py"), "--modo", "g4pbl2", "--puerto", str(kp2)], stdout=subprocess.DEVNULL)]
    time.sleep(0.5)
    procs.append(subprocess.Popen([sys.executable, str(SERVIDOR), "--modo", "g4pbl2", "--puerto", str(pp2),
                                   "--kvp-host", "127.0.0.1", "--kvp-puerto", str(kp2), "--web-puerto", "0"], stdout=subprocess.DEVNULL))
    time.sleep(0.8)
    try:
        s = socket.create_connection(("127.0.0.1", pp2), timeout=5)
        f = s.makefile("rwb")
        f.write(b'{"t":"hello","seq":1,"ts":"x","v":1}\n')
        f.flush()
        check("--web-puerto 0: el puente sigue contestando a HALCON", json.loads(f.readline())["ok"] is True)
    finally:
        for p in procs:
            p.terminate()
    pp3, kp3, wp3 = libre(), libre(), libre()
    logs = tmp / "logs"
    procs = [subprocess.Popen([sys.executable, str(SIMS / "kvp_falso.py"), "--modo", "g4pbl2", "--puerto", str(kp3)], stdout=subprocess.DEVNULL)]
    time.sleep(0.5)
    procs.append(subprocess.Popen([sys.executable, str(SERVIDOR), "--modo", "g4pbl2", "--puerto", str(pp3),
                                   "--kvp-host", "127.0.0.1", "--kvp-puerto", str(kp3), "--web-puerto", str(wp3), "--web-host", "127.0.0.1",
                                   "--imagenes", str(imagenes), "--config", str(cfg), "--depurar", "--log-dir", str(logs)], stdout=subprocess.DEVNULL))
    time.sleep(1.5)
    try:
        s = socket.create_connection(("127.0.0.1", pp3), timeout=5)
        f = s.makefile("rwb")
        f.write(b'{"t":"hello","seq":1,"ts":"x","v":1}\n')
        f.flush()
        f.readline()
        c = http.client.HTTPConnection("127.0.0.1", wp3, timeout=5)
        c.request("POST", "/api/clientlog", body=b"prueba-navegador", headers={"Content-Type": "text/plain"})
        check("--depurar: POST /api/clientlog aceptado", c.getresponse().status == 204)
        c.close()
        check("--depurar: POST a otra ruta rechazado", get(wp3, "/", "POST")[0] in (405, 501))
        check("--depurar: el snapshot avisa al navegador", json.loads(get(wp3, "/api/estado")[2]).get("depurar") is True)
        time.sleep(1.5)
        ficheros = list(logs.glob("puente_*.log"))
        texto = ficheros[0].read_text(encoding="utf-8") if ficheros else ""
        check("--depurar: un fichero de registro con KVP crudo, VCP, HTTP y navegador",
              len(ficheros) == 1 and all(k in texto for k in (" inicio ", " kvp LEER ESTADO_G4 =", "<< {", " http ", " cliente ", "prueba-navegador", " telemetria ")))
        check("--depurar: lee $AXIS_ACT y las velocidades", "$AXIS_ACT" in texto and "$VEL_ACT" in texto and "$OV_PRO" in texto)
    finally:
        for p in procs:
            p.terminate()
    local = tmp / "local_imagenes"
    kp4, pp4, wp4 = libre(), libre(), libre()
    procs = [subprocess.Popen([sys.executable, str(SIMS / "kvp_falso.py"), "--modo", "g4pbl2", "--puerto", str(kp4)], stdout=subprocess.DEVNULL)]
    time.sleep(0.5)
    procs.append(subprocess.Popen([sys.executable, str(SERVIDOR), "--modo", "g4pbl2", "--puerto", str(pp4),
                                   "--kvp-host", "127.0.0.1", "--kvp-puerto", str(kp4), "--web-puerto", str(wp4), "--web-host", "127.0.0.1",
                                   "--imagenes", str(local), "--config", str(cfg), "--halcon-ip", "10.9.9.9"], stdout=subprocess.DEVNULL))
    time.sleep(1.2)
    try:
        check("imagen inexistente = 404", get(wp4, "/img/nada.jpg")[0] == 404)
        s4 = socket.create_connection(("127.0.0.1", pp4), timeout=3)
        s4.sendall(b'{"t":"hello","seq":1,"ts":"x","v":1}\n')
        s4.settimeout(2)
        try:
            resp = s4.recv(100)
        except OSError:
            resp = b""
        check("--halcon-ip: una IP no permitida se queda sin respuesta", resp == b"")
    finally:
        for p in procs:
            p.terminate()
    pc2, local2 = tmp / "pc2", tmp / "local2"
    pc2.mkdir()
    kp5, pp5, wp5 = libre(), libre(), libre()
    procs = [subprocess.Popen([sys.executable, str(SIMS / "kvp_falso.py"), "--modo", "g4pbl2", "--puerto", str(kp5)], stdout=subprocess.DEVNULL)]
    time.sleep(0.5)
    procs.append(subprocess.Popen([sys.executable, str(SERVIDOR), "--modo", "g4pbl2", "--puerto", str(pp5),
                                   "--kvp-host", "127.0.0.1", "--kvp-puerto", str(kp5), "--web-puerto", str(wp5), "--web-host", "127.0.0.1",
                                   "--imagenes", str(local2), "--config", str(cfg), "--halcon-ip", "127.0.0.1", "--recibir-imagenes"], stdout=subprocess.DEVNULL))
    time.sleep(1.2)
    procs.append(subprocess.Popen([sys.executable, str(VGW / "enviar_imagenes.py"), "--destino", f"127.0.0.1:{pp5}", "--carpeta", str(pc2)], stdout=subprocess.DEVNULL))
    time.sleep(0.8)
    try:
        (pc2 / "pieza_07.jpg").write_bytes(b"\xff\xd8\xff\xe0JFIF" + bytes(range(256)) * 300)
        st, tipo, cuerpo = get(wp5, "/img/pieza_07.jpg")
        check("imagenes por el puerto de HALCON: el JPEG del PC llega y la web lo sirve (espera a que llegue)", st == 200 and len(cuerpo) > 70000 and (local2 / "pieza_07.jpg").is_file())
        s5 = socket.create_connection(("127.0.0.1", pp5), timeout=3)
        s5.settimeout(3)
        malos = []
        for nombre, datos in (("../x.jpg", b"\xff\xd8x"), ("a.jpg", b"no es jpeg"), ("CON.jpg", b"\xff\xd8x")):
            s5.sendall((json.dumps({"t": "img_push", "nombre": nombre, "b64": base64.b64encode(datos).decode()}) + "\n").encode())
            malos.append(b"nak" in s5.recv(200))
        check("img_push: nombre con ruta, no JPEG y nombre reservado se rechazan", all(malos) and not (tmp / "x.jpg").exists() and not (local2 / "a.jpg").exists())
        check("img_push: la web da 404 a una imagen que nunca llega", get(wp5, "/img/nunca.jpg")[0] == 404)
    finally:
        for p in procs:
            p.terminate()
    ini = tmp / "conductos.ini"
    ini.write_text("[node]\nlog_level = WARNING\n[server]\nhost = 127.0.0.1\nport_vision = 0\nport_robot = 0\n", encoding="utf-8")
    kp6, pp6, wp6 = libre(), libre(), libre()
    procs = [subprocess.Popen([sys.executable, str(SIMS / "kvp_falso.py"), "--modo", "g4pbl2", "--puerto", str(kp6)], stdout=subprocess.DEVNULL)]
    time.sleep(0.5)
    procs.append(subprocess.Popen([sys.executable, str(SERVIDOR), "--modo", "g4pbl2", "--puerto", str(pp6), "--kvp-host", "127.0.0.1",
                                   "--kvp-puerto", str(kp6), "--web-puerto", str(wp6), "--web-host", "127.0.0.1", "--imagenes", str(tmp / "i6"),
                                   "--config", str(cfg), "--config-conductos", str(ini)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    time.sleep(1.5)
    try:
        api = json.loads(get(wp6, "/api/estado")[2])
        check("--config-conductos: /api/estado trae los dos conductos de Redes", sorted(api.get("conductos", {}).get("enlaces", {})) == ["robot", "vision"])
    finally:
        for p in procs:
            p.terminate()
    # con las pasarelas: el servidor no conecta con el robot; los ejes llegan por el conducto 2
    kp7, wp7, pv7, pr7 = libre(), libre(), libre(), libre()
    ini7 = tmp / "pasarelas.ini"
    ini7.write_text(f"[node]\nlog_level = ERROR\n[server]\nhost = 127.0.0.1\nport_vision = {pv7}\nport_robot = {pr7}\n[protocol]\n"
                    f"[robot]\nkvp_host = 127.0.0.1\nkvp_port = {kp7}\nserver_host = 127.0.0.1\nreconnect_s = 0.3\n", encoding="utf-8")
    pp7 = libre()
    servidor = [sys.executable, str(SERVIDOR), "--puerto", str(pp7), "--web-puerto", str(wp7), "--web-host", "127.0.0.1", "--imagenes", str(tmp / "i7"),
                "--config", str(cfg), "--log-dir", str(tmp / "logs7"), "--config-conductos", str(ini7)]
    procs = [subprocess.Popen([sys.executable, str(SIMS / "kvp_falso.py"), "--modo", "g4pbl2", "--puerto", str(kp7), "--t-pick", "3"], stdout=subprocess.DEVNULL)]
    time.sleep(0.5)
    procs.append(subprocess.Popen(servidor, stdout=subprocess.DEVNULL))
    time.sleep(1.0)
    try:
        check("pasarelas: sin telemetría el robot sale desconectado", json.loads(get(wp7, "/api/estado")[2])["enlace"]["robot"] is False)
        gw = subprocess.Popen([sys.executable, "-m", "src.gw_robot", "--config", str(ini7)], cwd=RAIZ, stdout=subprocess.DEVNULL)
        procs.append(gw)
        sse7 = Sse(wp7)
        sse7.start()
        time.sleep(4.5)
        api = json.loads(get(wp7, "/api/estado")[2])
        check("pasarelas: ejes, velocidad y fase llegan por el conducto 2", api["enlace"]["robot"] and len(api["ejes"] or []) == 6
              and api["vel"]["tcp"] is not None and api["vel"]["ov"] == 100 and api["fase"] == "EN_POSICION")
        distintos = {tuple(e["a"]) for e in sse7.eventos if e["t"] == "ejes" and e["a"]}
        check("pasarelas: la web recibe el movimiento del robot", len(distintos) >= 12)
        with socket.socket() as s7:
            check("pasarelas: el puerto de HALCON (5600) no se abre", s7.connect_ex(("127.0.0.1", pp7)) != 0)
        gw.terminate()
        time.sleep(2.0)
        check("pasarelas: si cae la pasarela del robot, la web lo enseña", json.loads(get(wp7, "/api/estado")[2])["enlace"]["robot"] is False)
    finally:
        for p in procs:
            p.terminate()
    ini7.write_text(ini7.read_text(encoding="utf-8") + "[tls]\nenabled = yes\n", encoding="utf-8")
    r = subprocess.run(servidor + ["--kvp-host", "127.0.0.1"], capture_output=True, timeout=10)
    check("con TLS no se admite --kvp-host", r.returncode == 2 and b"TLS" in r.stderr)
    r = subprocess.run([sys.executable, str(SERVIDOR)], capture_output=True, timeout=10)
    check("sin --kvp-host ni --config-conductos no arranca", r.returncode == 2)
    print("RESULTADO:", "FALLOS " + str(len(fallos)) if fallos else "todo PASS")
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
