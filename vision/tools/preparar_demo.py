#!/usr/bin/env python3
"""Prepara la carpeta de la demostración (para el pendrive, Windows, sin instalar nada).

Uso: tools/preparar_demo.py DESTINO [--paquete ~/claude/entrega_prueba_robot]
Copia el HALCON actual (hdevelop/*.hdev, config, modelos, imágenes de demostración), el servidor intermedio de este repo (src/server, con su página web), el Python portable y el KRL del paquete de la prueba con el robot, genera los .bat (CRLF)
y los documentos.
Antes: tools/construir.sh. Borra y rehace DESTINO/halcon, DESTINO/documentos y los .bat.
"""
import argparse
import json
import shutil
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
REPO = RAIZ.parent
BUSCAR_HDEV = r"""set "HDEV=hdevelop.exe"
if defined HALCONROOT if exist "%HALCONROOT%\bin\%HALCONARCH%\hdevelop.exe" set "HDEV=%HALCONROOT%\bin\%HALCONARCH%\hdevelop.exe"
"""
BATS = {
    "1_DEMO_robot_y_camara.bat": r"""@echo off
rem Demostracion completa: puente + HALCON con la camara real y el robot. No hay que pulsar nada mas.
set "RAIZ=%~dp0"
start "Servidor HALCON-robot" "%RAIZ%puente.bat"
timeout /t 4 /nobreak >nul
start "" "http://localhost:8081"
set "VISION_DIR=%RAIZ%halcon"
set "VISION_CONFIG=%RAIZ%halcon\config\vision.json"
""" + BUSCAR_HDEV + r"""start "" "%HDEV%" -run "%RAIZ%halcon\hdevelop\pbl_final_vision.hdev"
""",
    "2_DEMO_disco_sin_robot.bat": r"""@echo off
rem Reconstruye el disco con 24 vistas reales grabadas el 26/11. No necesita robot ni camara.
set "VISION_DIR=%~dp0halcon"
set "VISION_CONFIG=%~dp0halcon\config\vision.json"
""" + BUSCAR_HDEV + r"""start "" "%HDEV%" -run "%~dp0halcon\hdevelop\demo_disco.hdev"
""",
    "3_DEMO_analisis_imagenes.bat": r"""@echo off
rem Analiza imagenes guardadas: clic izquierdo = siguiente imagen, derecho = pieza nueva, central = salir.
set "VISION_DIR=%~dp0halcon"
set "VISION_CONFIG=%~dp0halcon\config\vision_sin_camara.json"
""" + BUSCAR_HDEV + r"""start "" "%HDEV%" -run "%~dp0halcon\hdevelop\prueba_manual.hdev"
""",
    "0_autotest_comunicacion.bat": r"""@echo off
rem Prueba el servidor contra un robot falso (no necesita robot ni HALCON). Debe acabar con todo PASS.
"%~dp0python\python.exe" "%~dp0tests\servidor\test_puente_g4.py"
"%~dp0python\python.exe" "%~dp0tests\servidor\test_web.py"
pause
""",
    "4_probar_conexion_robot.bat": r"""@echo off
rem Lee ESTADO_G4 del KRC4 a traves de KukaVarProxy. Debe imprimir un numero.
call "%~dp0ip.bat"
"%~dp0python\python.exe" "%~dp0src\server\probar_kvp.py" %IP%
pause
""",
    "5_probar_ejes.bat": r"""@echo off
rem Lee $AXIS_ACT (los 6 ejes) del KRC4 a traves de KukaVarProxy. Debe imprimir 6 numeros en grados.
call "%~dp0ip.bat"
if not exist "%~dp0logs" mkdir "%~dp0logs"
"%~dp0python\python.exe" "%~dp0src\server\probar_ejes.py" %IP% > "%~dp0logs\probar_ejes.txt" 2>&1
type "%~dp0logs\probar_ejes.txt"
pause
""",
    "6_PC_HALCON_con_puente_en_portatil.bat": r"""@echo off
rem HALCON en ESTE PC; el puente y la pagina web estan en el portatil (alli: tools/puente_portatil.sh IP_DE_ESTE_PC).
rem Hace falta ip_portatil.txt (una linea con la IP del portatil) o la pregunta. Arranca antes el puente en el portatil.
set "RAIZ=%~dp0"
if exist "%RAIZ%ip_portatil.txt" (set /p IPP=<"%RAIZ%ip_portatil.txt") else (set /p IPP=IP del portatil: )
start "Imagenes al portatil" "%RAIZ%python\python.exe" "%RAIZ%src\vision_gw\enviar_imagenes.py" --destino %IPP%:5600 --carpeta "%RAIZ%halcon\imagenes"
powershell -NoProfile -Command "$p='%RAIZ%halcon\config\'; $t=[IO.File]::ReadAllText($p+'vision.json') -replace '127\.0\.0\.1','%IPP%'; [IO.File]::WriteAllText($p+'vision_remoto.json',$t,(New-Object Text.UTF8Encoding $false))"
set "VISION_DIR=%RAIZ%halcon"
set "VISION_CONFIG=%RAIZ%halcon\config\vision_remoto.json"
""" + BUSCAR_HDEV + r"""start "" "%HDEV%" -run "%RAIZ%halcon\hdevelop\pbl_final_vision.hdev"
""",
    "ip.bat": r"""@echo off
rem Fija IP: la de ip_krc4.txt (una linea) o, si no existe el fichero, la pregunta.
if exist "%~dp0ip_krc4.txt" (set /p IP=<"%~dp0ip_krc4.txt") else (set /p IP=IP del KRC4: )
""",
    "puente.bat": r"""@echo off
rem Servidor intermedio HALCON - KukaVarProxy + pagina web, modo G4PBL2 (sin variable de clase: apilar en standby). Dejar la ventana abierta.
call "%~dp0ip.bat"
"%~dp0python\python.exe" "%~dp0src\server" --modo g4pbl2 --kvp-host %IP% --var-clase "" --web-puerto 8081 --depurar --log-dir "%~dp0logs"
pause
""",
}
LEEME = """DEMOSTRACION PBL VISION (HALCON + puente + robot)  -- Windows, sin instalar nada (Python portable en python\\)
Requisito: HALCON 26.05 con licencia en el PC (hdevelop.exe).

1_DEMO_robot_y_camara.bat      Demostracion completa: abre el puente, abre HDevelop y arranca HALCON solo.
                               Antes: programa del robot en marcha (G4PBL2, T1) y pieza en la cinta.
                               La IP del KRC4 se lee de ip_krc4.txt (una linea); si no existe, la pregunta.
2_DEMO_disco_sin_robot.bat     Reconstruye el disco con 24 vistas reales grabadas el 26/11. Sin robot ni camara.
3_DEMO_analisis_imagenes.bat   Analisis de imagenes guardadas (clic izquierdo = siguiente, derecho = pieza nueva, central = salir).
0_autotest_comunicacion.bat    Puente contra un robot falso: debe acabar con todo PASS.
4_probar_conexion_robot.bat    Comprueba la conexion con el KRC4 (imprime ESTADO_G4).
5_probar_ejes.bat              Lee los 6 ejes ($AXIS_ACT) del KRC4: es lo que mueve el robot 3D de la pagina.

6_PC_HALCON_con_puente_en_portatil.bat   HALCON aqui y el puente + la pagina web en el portatil: primero en el portatil
                               tools/puente_portatil.sh <IP de este PC>; despues este .bat (pide la IP del portatil o lee ip_portatil.txt).
                               Este PC manda sus imagenes al portatil por el puerto 5600 (el mismo que HALCON; no hay que abrir nada en el cortafuegos); el portatil abre http://localhost:8081.

Pagina web del proceso (solo lectura): http://localhost:8081 (la abre 1_DEMO). Desde otro equipo o el movil de la misma red:
http://<IP de este PC>:8081 (la ventana del puente la imprime). La primera vez Windows pregunta si permite python.exe en la
red: aceptar en red privada. Muestra el robot 3D (modelo aproximado KR 16-2), las fotos de HALCON, el disco armandose y el estado.

REGISTROS TEMPORALES DE PRUEBA (para analizar y mejorar): logs\\puente_<fecha>.log (el servidor los escribe solo: KVP crudo,
latencias, mensajes de HALCON, peticiones web y errores del navegador) y logs\\probar_ejes.txt. Tras la prueba, llevar la
carpeta logs\\ y halcon\\logs.

Resultados: halcon\\logs (registro), halcon\\imagenes (vistas y <pieza>_disco.jpg).
Camara: halcon\\config\\vision.json (camara.modo gige; si no abre, ajustar camara.dispositivo).
Documentos: documentos\\ (guias del sistema, del codigo y del analisis, informe, informe de la prueba del 2/12, protocolo). KRL: krl\\.
Si algo falla: el log de halcon\\logs y la ventana del puente dicen que fue.
"""


def escribir_json(ruta, cfg, **cambios):
    cfg = json.loads(json.dumps(cfg))
    for clave, valor in cambios.items():
        seccion, nombre = clave.split("__")
        cfg[seccion][nombre] = valor
    ruta.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("destino")
    ap.add_argument("--paquete", default=str(Path.home() / "claude" / "entrega_prueba_robot"))
    a = ap.parse_args()
    dest, paq = Path(a.destino), Path(a.paquete)
    dest.mkdir(parents=True, exist_ok=True)
    for sub in ("halcon", "documentos"):
        shutil.rmtree(dest / sub, ignore_errors=True)
    h = dest / "halcon"
    (h / "hdevelop").mkdir(parents=True)
    for p in ("pbl_final_vision", "prueba_manual", "demo_disco"):
        shutil.copy2(RAIZ / "hdevelop" / f"{p}.hdev", h / "hdevelop")
    shutil.copytree(RAIZ / "modelos", h / "modelos", ignore=shutil.ignore_patterns("*.md"))
    shutil.copytree(RAIZ / "img_lab", h / "img_lab")
    (h / "img_real").mkdir()
    shutil.copy2(RAIZ / "img_real" / "vista_real.png", h / "img_real" / "captura_camexpert.png")
    vistas = h / "demo_vistas"
    vistas.mkdir()
    pieza = "20261126-164154-001"
    for k in range(24):
        shutil.copy2(RAIZ / "img_lab_2611" / "imagenes" / f"{pieza}_{k:02d}.jpg", vistas / f"vista_{k:02d}.jpg")
    cfg = json.loads((RAIZ / "config" / "vision.json").read_text(encoding="utf-8"))
    (h / "config").mkdir()
    escribir_json(h / "config" / "vision.json", cfg, camara__modo="gige", manual__imagenes="")
    escribir_json(h / "config" / "vision_sin_camara.json", cfg, camara__modo="archivo", manual__imagenes="img_lab")
    escribir_json(h / "config" / "prueba_foto_fija.json", cfg, camara__modo="archivo", camara__fichero="img_real/captura_camexpert.png",
                  ejecucion__max_piezas=1, ejecucion__visualizar=0, manual__imagenes="")
    for nombre in ("python", "krl"):
        shutil.rmtree(dest / nombre, ignore_errors=True)
        shutil.copytree(paq / nombre, dest / nombre)
    shutil.rmtree(dest / "puente", ignore_errors=True)
    shutil.rmtree(dest / "src", ignore_errors=True)
    shutil.rmtree(dest / "tests", ignore_errors=True)
    for sub in ("server", "sims", "vision_gw"):
        shutil.copytree(REPO / "src" / sub, dest / "src" / sub, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "README.md"))
    shutil.copytree(REPO / "tests" / "servidor", dest / "tests" / "servidor", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    docs = dest / "documentos"
    docs.mkdir()
    for origen, nombre in ((RAIZ / "guia_interna" / "guia_sistema.pdf", "guia_sistema.pdf"),
                           (RAIZ / "guia_interna" / "guia_codigo.pdf", "guia_codigo.pdf"),
                           (RAIZ / "guia_interna" / "guia_analisis.pdf", "guia_analisis.pdf"),
                           (RAIZ / "guia_interna" / "informe_prueba_2dic.pdf", "informe_prueba_2dic.pdf"),
                           (RAIZ / "informe_vision" / "informe.pdf", "informe.pdf"),
                           (RAIZ / "docs" / "PROTOCOLO_VCP.md", "PROTOCOLO_VCP.md")):
        shutil.copy2(origen, docs / nombre)
    for nombre, texto in {**BATS, "LEEME.txt": LEEME}.items():
        (dest / nombre).write_bytes(texto.replace("\n", "\r\n").encode("cp1252", errors="replace"))
    for viejo in ("2_puente.bat", "1_probar_kvp.bat", "3_halcon_camara.bat", "3_halcon_foto_fija.bat", "informe"):
        ruta = dest / viejo
        shutil.rmtree(ruta, ignore_errors=True) if ruta.is_dir() else ruta.unlink(missing_ok=True)
    print("demostracion preparada en", dest)


if __name__ == "__main__":
    main()
