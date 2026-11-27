@echo off
rem GTG.BIDATA - permiso de la mascota de la interfaz (piloto 2026-10-23; ver
rem docs/MASCOTA.md). Idempotente: si ya lo tiene, no cambia nada.
rem No cambia roles ni contrasenas.
rem   JOLARTE -> MASCOTA (revision de pantallas y bot de texto "Escribeme")
rem   JOLARTE -> MASCOTA_ARCHIVOS (la mascota con Gemini lee el codigo y los docs)
rem Para abrirsela a otra persona: permisos_usuario.py OTRO_USUARIO --otorgar MASCOTA
rem Para quitarla:                 permisos_usuario.py JOLARTE --revocar MASCOTA
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Crealo primero ^(ver README.md^).
  exit /b 1
)
echo === GTG.BIDATA - permiso de la mascota ===
"%PYEXE%" "%ROOT%\backend\scripts\permisos_usuario.py" JOLARTE --otorgar MASCOTA
"%PYEXE%" "%ROOT%ackend\scripts\permisos_usuario.py" JOLARTE --otorgar MASCOTA_ARCHIVOS
echo.
pause
endlocal
exit /b 0
