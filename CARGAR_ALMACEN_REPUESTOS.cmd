@echo off
rem GTG.BIDATA - carga inicial del almacen de repuestos (2026-10-22; ver
rem docs/ALMACEN_REPUESTOS.md). Lee la carpeta REPUESTOS_MIGRACION (los Excel solo
rem se leen). Primero hace un ENSAYO sobre una copia de la base; si no hay
rem bloqueantes, pregunta si cargar de verdad (hay que escribir CONFIRMAR).
rem Una sola vez: si la base ya tiene repuestos, no hace nada.
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Crealo primero ^(ver README.md^).
  exit /b 1
)
echo === GTG.BIDATA - carga inicial del almacen de repuestos ===
"%PYEXE%" "%ROOT%\backend\scripts\cargar_almacen_repuestos.py" "%ROOT%\REPUESTOS_MIGRACION" --detalle
echo.
choice /C SN /M "Cargar de verdad en la base (solo si el ensayo no tuvo bloqueantes)"
if errorlevel 2 goto fin
"%PYEXE%" "%ROOT%\backend\scripts\cargar_almacen_repuestos.py" "%ROOT%\REPUESTOS_MIGRACION" --aplicar
:fin
echo.
pause
endlocal
exit /b 0
