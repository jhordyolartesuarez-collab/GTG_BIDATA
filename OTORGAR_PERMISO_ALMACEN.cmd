@echo off
rem GTG.BIDATA - permiso de encargado del almacen de repuestos (2026-10-22; ver
rem docs/ALMACEN_REPUESTOS.md). Idempotente: si ya lo tiene, no cambia nada.
rem No cambia roles ni contrasenas.
rem   JSERNA -> ALMACEN_REPUESTOS (ingresos, salidas, ajustes, solicitudes)
rem Para un respaldo de JSERNA: permisos_usuario.py OTRO_USUARIO --otorgar ALMACEN_REPUESTOS
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Crealo primero ^(ver README.md^).
  exit /b 1
)
echo === GTG.BIDATA - permiso del almacen de repuestos ===
"%PYEXE%" "%ROOT%\backend\scripts\permisos_usuario.py" JSERNA --otorgar ALMACEN_REPUESTOS
echo.
pause
endlocal
exit /b 0
