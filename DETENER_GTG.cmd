@echo off
rem ============================================================================
rem GTG.BIDATA - DETENER (un solo doble clic)
rem ============================================================================
rem Cierra el acceso remoto (Funnel) y detiene el backend, sin importar en cual
rem de los dos modos se hubiera arrancado. No duplica logica: llama a los
rem scripts oficiales, que solo tocan los PID que ellos mismos registraron y
rem NUNCA el puerto :5443 preexistente y ajeno de este equipo.
rem ============================================================================
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

echo.
echo ================================================================
echo   GTG.BIDATA - deteniendo
echo ================================================================
echo.

rem Primero el remoto: apaga Funnel y, si fue el que arranco, tambien el backend.
if exist "%ROOT%\logs\backend_remote.pid" (
  call "%ROOT%\DETENER_GTG_BIDATA_REMOTO.cmd"
) else (
  echo No habia backend remoto registrado. Apagando Funnel por si quedo activo ...
  "%ROOT%\backend\.venv\Scripts\python.exe" "%ROOT%\scripts\tailscale_remote_helper.py" funnel-off 8000 >nul 2>&1
)

rem Despues el local, por si se arranco en modo LOCAL (o quedo algo suelto).
if exist "%ROOT%\logs\backend_prod.pid" (
  echo.
  call "%ROOT%\DETENER_BD_MEJORADA_PRODUCCION.cmd"
)

echo.
echo ================================================================
echo   GTG.BIDATA detenido. Los dos Excel no fueron tocados.
echo ================================================================
echo.
rem `pause` en vez de `timeout`: no depende del PATH (en este equipo el
rem `timeout` de Git Bash tapa al de Windows).
pause
endlocal
exit /b 0
