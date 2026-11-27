@echo off
rem GTG.BIDATA - permiso de la mascota de la interfaz (ver docs/MASCOTA.md).
rem Idempotente: a quien ya lo tiene no le cambia nada. No cambia roles ni contrasenas.
rem   TODOS los usuarios activos -> MASCOTA (revision de pantallas y chat "Escribeme", con el poder de su rol)
rem   solo JOLARTE               -> MASCOTA_ARCHIVOS (la mascota con Gemini lee el codigo y los docs)
rem Un usuario nuevo no la recibe solo: volver a correr este archivo.
rem Para quitarsela a uno:  permisos_usuario.py USUARIO --revocar MASCOTA
rem Para quitarsela a todos: permisos_usuario.py --todos --revocar MASCOTA
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Crealo primero ^(ver README.md^).
  exit /b 1
)
echo === GTG.BIDATA - permiso de la mascota ===
"%PYEXE%" "%ROOT%\backend\scripts\permisos_usuario.py" --todos --otorgar MASCOTA
"%PYEXE%" "%ROOT%\backend\scripts\permisos_usuario.py" JOLARTE --otorgar MASCOTA_ARCHIVOS
echo.
pause
endlocal
exit /b 0
