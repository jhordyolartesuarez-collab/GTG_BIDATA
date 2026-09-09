@echo off
rem GTG.BIDATA - detiene la prueba remota. Orden obligatorio: Funnel OFF ->
rem confirmar -> backend OFF (nunca al reves, salvo recuperacion ante fallo).
rem Nunca usa "funnel reset"/"serve reset" (borraria otras configuraciones
rem Serve/Funnel ajenas a este proyecto que pudieran existir en la maquina).
rem Nunca detiene Tailscale completo ni procesos que este script no inicio.
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PORT=8000"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
set "HELPER=%ROOT%\scripts\tailscale_remote_helper.py"
set "PID_FILE=%ROOT%\logs\backend_remote.pid"
set "FUNNEL_EVIDENCE=%ROOT%\logs\funnel_state_previo.txt"

echo === GTG.BIDATA - deteniendo PRUEBA REMOTA ===

echo Paso 1/3: apagando Tailscale Funnel (puerto %PORT% unicamente) ...
"%PYEXE%" "%HELPER%" funnel-off %PORT% > "%TEMP%\gtg_funnel_off.txt" 2>&1
type "%TEMP%\gtg_funnel_off.txt"

echo Paso 2/3: confirmando que la URL ya no publica ...
findstr /C:"OFF" "%TEMP%\gtg_funnel_off.txt" >nul
if errorlevel 1 (
  echo ADVERTENCIA: no se pudo confirmar que Funnel quedo apagado. Revisa manualmente:
  echo   "%PYEXE%" "%HELPER%" funnel-status
) else (
  echo Funnel confirmado OFF.
)
echo. >> "%FUNNEL_EVIDENCE%"
echo === Funnel DESACTIVADO (%DATE% %TIME%) === >> "%FUNNEL_EVIDENCE%"
"%PYEXE%" "%HELPER%" diagnostico >> "%FUNNEL_EVIDENCE%" 2>&1

echo Paso 3/3: deteniendo backend remoto (solo el PID registrado por este proyecto) ...
if not exist "%PID_FILE%" (
  echo No hay backend remoto registrado ^(%PID_FILE% no existe^). Nada que detener.
  goto :fin
)
set /p TRACKED_PID=<"%PID_FILE%"
tasklist /FI "PID eq %TRACKED_PID%" 2>nul | findstr /B /I "python.exe" >nul
if errorlevel 1 (
  echo El PID registrado ^(%TRACKED_PID%^) ya no corresponde a un proceso vivo. Limpiando PID file.
  del "%PID_FILE%" >nul 2>&1
  goto :fin
)
taskkill /PID %TRACKED_PID% /T /F >nul 2>&1
del "%PID_FILE%" >nul 2>&1
echo Backend remoto (PID %TRACKED_PID%) detenido. Logs conservados en logs\backend_remote_v2.log.

:fin
set "PORT_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do set "PORT_PID=%%P"
if defined PORT_PID (
  echo ADVERTENCIA: el puerto %PORT% sigue en uso por el PID !PORT_PID! -- revisa manualmente.
) else (
  echo Puerto %PORT% libre.
)
echo.
echo === Prueba remota detenida. Excel/ZK no fueron tocados. ===
endlocal
exit /b 0
