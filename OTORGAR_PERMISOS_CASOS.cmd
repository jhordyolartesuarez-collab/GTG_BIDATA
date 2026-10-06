@echo off
rem GTG.BIDATA - permisos funcionales de los casos de Fotos de fuentes (Fase 4,
rem 2026-10-06; ver docs/CASOS_FOTOS_FUENTES.md). Idempotente: si ya los
rem tienen, no cambia nada. No cambia roles ni contrasenas.
rem   JSERNA   -> INFORMES_OT     (solucion, Orden de Trabajo, enviar informe)
rem   EVENTURA -> AUTORIDAD_CASOS (decision final; ya lo da CREAR_USUARIO_EVENTURA.cmd)
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Crealo primero ^(ver README.md^).
  exit /b 1
)
echo === GTG.BIDATA - permisos de los casos de Fotos de fuentes ===
"%PYEXE%" "%ROOT%\backend\scripts\permisos_usuario.py" JSERNA --otorgar INFORMES_OT
"%PYEXE%" "%ROOT%\backend\scripts\permisos_usuario.py" EVENTURA --otorgar AUTORIDAD_CASOS
echo.
pause
endlocal
exit /b 0
