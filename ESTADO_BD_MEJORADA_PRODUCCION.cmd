@echo off
rem BD_MEJORADA - estado de PRODUCCION LOCAL. Solo lectura: nunca detiene
rem ni inicia ningun proceso.
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PORT=8000"
set "PID_FILE=%ROOT%\logs\backend_prod.pid"

echo === BD_MEJORADA - estado de PRODUCCION LOCAL ===

if not exist "%PID_FILE%" (
  echo Backend de produccion: NO INICIADO ^(no existe %PID_FILE%^)
) else (
  set /p TRACKED_PID=<"%PID_FILE%"
  tasklist /FI "PID eq !TRACKED_PID!" 2>nul | findstr /B /I "python.exe" >nul
  if errorlevel 1 (
    echo Backend de produccion: PID !TRACKED_PID! registrado pero el proceso NO esta vivo.
  ) else (
    echo Backend de produccion: EN EJECUCION ^(PID !TRACKED_PID!^)
  )
)

set "PORT_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do set "PORT_PID=%%P"
if defined PORT_PID (
  echo Puerto %PORT%: OCUPADO ^(PID !PORT_PID!^)
) else (
  echo Puerto %PORT%: LIBRE ^(nadie escuchando^)
)

echo.
echo Salud (/api/health/live):
curl -s http://127.0.0.1:%PORT%/api/health/live 2>nul
if errorlevel 1 (
  echo   SIN RESPUESTA
) else (
  echo.
)

echo Salud (/api/health/ready):
curl -s http://127.0.0.1:%PORT%/api/health/ready 2>nul
if errorlevel 1 (
  echo   SIN RESPUESTA
) else (
  echo.
)

echo.
echo URL:  http://127.0.0.1:%PORT%
echo Modo: produccion local, un solo origen (frontend compilado + API bajo /api)
if exist "%ROOT%\.env" (
  findstr /R /C:"^WRITE_ENABLED=" "%ROOT%\.env"
  findstr /R /C:"^ALLOW_ORIGINAL_REPLACEMENT=" "%ROOT%\.env"
) else (
  echo ^(no se encontro .env en la raiz para leer WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT^)
)

endlocal
exit /b 0
