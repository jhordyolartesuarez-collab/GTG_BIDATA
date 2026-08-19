@echo off
rem BD_MEJORADA - inicio de PRODUCCION LOCAL (un solo origen: FastAPI sirve
rem el frontend compilado + la API bajo el mismo host:puerto). Solo CMD,
rem sin PowerShell. No accede a produccion, no cambia WRITE_ENABLED /
rem ALLOW_ORIGINAL_REPLACEMENT, no expone el puerto fuera de 127.0.0.1.
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PORT=8000"
set "PID_FILE=%ROOT%\logs\backend_prod.pid"
set "LOG_FILE=%ROOT%\logs\backend_prod.log"

echo === BD_MEJORADA - inicio de PRODUCCION LOCAL ===
echo Raiz del proyecto: %ROOT%

if not exist "%ROOT%\backend\.venv\Scripts\python.exe" (
  echo ERROR: no existe backend\.venv. Crealo con:
  echo   python -m venv backend\.venv
  echo   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
  exit /b 1
)

if not exist "%ROOT%\frontend\dist\index.html" (
  echo ERROR: no existe frontend\dist compilado. Ejecuta CONSTRUIR_FRONTEND.cmd primero.
  exit /b 1
)

if not exist "%ROOT%\.env" (
  echo ERROR: no existe .env en la raiz del proyecto. Copia .env.example a .env y completalo.
  exit /b 1
)

findstr /R /C:"^WRITE_ENABLED=false" "%ROOT%\.env" >nul
if errorlevel 1 echo ADVERTENCIA: WRITE_ENABLED no esta en 'false' en .env -- revisa antes de continuar.
findstr /R /C:"^ALLOW_ORIGINAL_REPLACEMENT=false" "%ROOT%\.env" >nul
if errorlevel 1 echo ADVERTENCIA: ALLOW_ORIGINAL_REPLACEMENT no esta en 'false' en .env -- revisa antes de continuar.

if not exist "%ROOT%\logs" mkdir "%ROOT%\logs"

rem --- ya hay un backend de produccion registrado por este script y vivo? ---
set "ALREADY_RUNNING="
if exist "%PID_FILE%" (
  set /p TRACKED_PID=<"%PID_FILE%"
  tasklist /FI "PID eq !TRACKED_PID!" 2>nul | findstr /B /I "python.exe" >nul
  if not errorlevel 1 set "ALREADY_RUNNING=1"
)

if defined ALREADY_RUNNING (
  echo Backend de produccion ya en ejecucion ^(PID !TRACKED_PID!^) -- no se inicia un segundo proceso.
  goto :wait_health
)

rem --- puerto ya ocupado por algo que no iniciamos nosotros? ---
set "PORT_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do set "PORT_PID=%%P"
if defined PORT_PID (
  echo ERROR: el puerto %PORT% ya esta en uso por el PID !PORT_PID!, que no fue iniciado por este script.
  echo No se detiene automaticamente. Libera el puerto o usa ESTADO_BD_MEJORADA_PRODUCCION.cmd para revisar.
  exit /b 1
)

if exist "%PID_FILE%" del "%PID_FILE%" >nul 2>&1

echo Iniciando backend de produccion (frontend + API bajo http://127.0.0.1:%PORT%) ...
start "BD_MEJORADA - produccion local" /MIN cmd /c "cd /d "%ROOT%\backend" && "%ROOT%\backend\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT% > "%LOG_FILE%" 2>&1"

rem --- da tiempo a que el proceso empiece a escuchar, luego captura su PID via netstat (sin WMIC ni PowerShell) ---
set "NEW_PID="
for /l %%i in (1,1,15) do (
  if not defined NEW_PID (
    for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do set "NEW_PID=%%P"
    if not defined NEW_PID ping -n 2 127.0.0.1 >nul
  )
)

if not defined NEW_PID (
  echo ERROR: el backend no llego a escuchar en el puerto %PORT%. Revisa el log: %LOG_FILE%
  exit /b 1
)
echo !NEW_PID!> "%PID_FILE%"
echo Backend iniciado (PID !NEW_PID!^). Log: %LOG_FILE%

:wait_health
echo Esperando a que /api/health/live responda ...
set "HEALTH_OK="
for /l %%i in (1,1,30) do (
  if not defined HEALTH_OK (
    curl -s -o "%TEMP%\bdm_health_live.txt" -w "%%{http_code}" http://127.0.0.1:%PORT%/api/health/live > "%TEMP%\bdm_health_code.txt" 2>nul
    set /p HEALTH_CODE=<"%TEMP%\bdm_health_code.txt"
    if "!HEALTH_CODE!"=="200" (
      set "HEALTH_OK=1"
    ) else (
      ping -n 2 127.0.0.1 >nul
    )
  )
)

if not defined HEALTH_OK (
  echo ERROR: el backend no respondio a tiempo en /api/health/live. Revisa el log: %LOG_FILE%
  exit /b 1
)

echo.
echo Backend de produccion listo.
echo URL:              http://127.0.0.1:%PORT%
echo Documentacion API: http://127.0.0.1:%PORT%/docs
echo Log:              %LOG_FILE%
echo Estado:            ESTADO_BD_MEJORADA_PRODUCCION.cmd
echo Detener:           DETENER_BD_MEJORADA_PRODUCCION.cmd
echo.
start http://127.0.0.1:%PORT%

endlocal
exit /b 0
