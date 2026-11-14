@echo off
rem GTG.BIDATA - estado de la prueba remota. Solo lectura: nunca detiene
rem procesos ni cambia configuracion. Nunca imprime tokens/claves/contrasena/
rem cookies/certificados -- solo estado operativo.
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PORT=8000"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
set "HELPER=%ROOT%\scripts\tailscale_remote_helper.py"
set "PID_FILE=%ROOT%\logs\backend_remote.pid"
set "LOG_FILE=%ROOT%\logs\backend_remote_v2.log"

echo === GTG.BIDATA - estado de PRUEBA REMOTA ===
echo.

echo -- Backend --
if exist "%PID_FILE%" (
  set /p TRACKED_PID=<"%PID_FILE%"
  tasklist /FI "PID eq !TRACKED_PID!" 2>nul | findstr /B /I "python.exe" >nul
  if errorlevel 1 (
    echo Estado:  INACTIVO ^(PID registrado !TRACKED_PID! ya no existe^)
  ) else (
    echo Estado:  ACTIVO
    echo PID:     !TRACKED_PID!
  )
) else (
  echo Estado:  INACTIVO ^(sin PID registrado^)
)
echo Puerto local esperado: %PORT%
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do echo Puerto %PORT% escuchando, PID %%P

echo.
echo -- Salud local --
curl -s -o "%TEMP%\gtg_estado_health.txt" -w "%%{http_code}" http://127.0.0.1:%PORT%/api/health/ready > "%TEMP%\gtg_estado_code.txt" 2>nul
set /p ESTADO_CODE=<"%TEMP%\gtg_estado_code.txt"
if "!ESTADO_CODE!"=="200" (
  echo /api/health/ready: 200 OK
) else (
  echo /api/health/ready: sin respuesta ^(codigo: !ESTADO_CODE!^)
)

echo.
echo -- Acceso remoto --
call "%ROOT%\scripts\_mostrar_url_remota.cmd"

echo.
echo -- Tailscale / Funnel --
"%PYEXE%" "%HELPER%" funnel-status
"%PYEXE%" "%HELPER%" diagnostico | findstr /C:"BackendState" /C:"Online" /C:"MagicDNS" /C:"DNSName"

echo.
rem Desde el despliegue productivo (2026-08-07) estos dos interruptores estan en
rem true a proposito: el guardado real esta habilitado. La etiqueta anterior decia
rem "siempre debe decir false/503", que dejo de ser cierta ese dia y contradecia
rem tanto a la propia salida del script como al banner de la aplicacion.
echo -- Configuracion de escritura (doble candado: ambos true = guardado real habilitado) --
findstr /R /C:"^WRITE_ENABLED=" "%ROOT%\.env" 2>nul
findstr /R /C:"^ALLOW_ORIGINAL_REPLACEMENT=" "%ROOT%\.env" 2>nul

echo.
echo -- Locks activos --
if exist "%ROOT%\locks" (
  set "LOCK_COUNT=0"
  for %%F in ("%ROOT%\locks\*.lock") do set /a LOCK_COUNT+=1
  echo Archivos de lock: !LOCK_COUNT!
) else (
  echo Carpeta locks no existe.
)

echo.
echo -- Ultimas 10 lineas del log remoto --
if exist "%LOG_FILE%" (
  rem Sin PowerShell: usa el propio Python del venv para imprimir las
  rem ultimas 10 lineas del log.
  "%PYEXE%" -c "import sys;sys.stdout.reconfigure(errors='replace');import pathlib;lines=pathlib.Path(r'%LOG_FILE%').read_text(encoding='utf-8',errors='replace').splitlines();print(chr(10).join(lines[-10:]))"
) else (
  echo Sin log remoto todavia.
)

endlocal
exit /b 0
