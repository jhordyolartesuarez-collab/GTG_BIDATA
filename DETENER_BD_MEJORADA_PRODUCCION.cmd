@echo off
rem BD_MEJORADA - detener PRODUCCION LOCAL. Solo detiene el PID que este
rem propio flujo registro en logs\backend_prod.pid (y su arbol de procesos
rem real via "taskkill /T") -- nunca un proceso ajeno, aunque comparta
rem nombre de imagen (otro python.exe de otro proyecto).
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PID_FILE=%ROOT%\logs\backend_prod.pid"

echo === BD_MEJORADA - detener PRODUCCION LOCAL ===

if not exist "%PID_FILE%" (
  echo No hay PID registrado ^(%PID_FILE% no existe^) -- nada que detener.
  exit /b 0
)

set /p TRACKED_PID=<"%PID_FILE%"
tasklist /FI "PID eq !TRACKED_PID!" 2>nul | findstr /B /I "python.exe" >nul
if errorlevel 1 (
  echo El proceso registrado ^(PID !TRACKED_PID!^) ya no esta vivo. Limpiando archivo de PID.
  del "%PID_FILE%" >nul 2>&1
  exit /b 0
)

echo Deteniendo backend de produccion ^(PID !TRACKED_PID!, con su arbol de procesos^) ...
taskkill /PID !TRACKED_PID! /T /F >nul 2>&1
if errorlevel 1 (
  echo ERROR: no se pudo detener el proceso PID !TRACKED_PID!.
  exit /b 1
)

del "%PID_FILE%" >nul 2>&1
echo Backend de produccion detenido.
endlocal
exit /b 0
