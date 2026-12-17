@echo off
rem Crea los tres ejecutables de Windows en dist\. Uso: doble clic, o deploy\construir.bat
rem Hace falta Python 3.12 o superior (python.org) y Git; PyInstaller se instala aparte, en build\venv-windows.
setlocal
cd /d "%~dp0.."
set "VENV=build\venv-windows"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
if not exist "%VENV%\Scripts\python.exe" %PY% -m venv "%VENV%" || goto error
"%VENV%\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r deploy\requirements.txt || goto error
"%VENV%\Scripts\python.exe" deploy\construir.py || goto error
echo.
echo Listo: dist\pbl-vision, dist\pbl-robot y dist\pbl-servidor, y un .zip de cada uno para llevarlo a su equipo.
if not defined CI pause
exit /b 0
:error
echo.
echo ERROR: no se han creado los ejecutables. El motivo esta mas arriba.
if not defined CI pause
exit /b 1
