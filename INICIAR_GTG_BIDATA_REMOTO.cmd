@echo off
rem GTG.BIDATA (BD_MEJORADA) - inicio de PRUEBA REMOTA via Tailscale Funnel.
rem Solo CMD, sin PowerShell (ni directa ni indirectamente). Publica
rem UNICAMENTE 127.0.0.1:8000 a traves de Funnel -- nunca abre puertos del
rem router, nunca hace bind a 0.0.0.0, nunca toca otra config Serve/Funnel
rem existente en esta maquina (ver docs/TAILSCALE_FUNNEL_OPERATIONS.md).
rem Este script NO exige escritura deshabilitada: informa el estado real de
rem WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT sin bloquear ni modificarlo
rem (produccion con escritura habilitada por decision del propietario,
rem confirmado 2026-08-07).
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PORT=8000"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
set "HELPER=%ROOT%\scripts\tailscale_remote_helper.py"
set "PID_FILE=%ROOT%\logs\backend_remote.pid"
set "LOG_FILE=%ROOT%\logs\backend_remote_v2.log"
set "FUNNEL_EVIDENCE=%ROOT%\logs\funnel_state_previo.txt"

echo === GTG.BIDATA - inicio de PRUEBA REMOTA (Tailscale Funnel) ===
echo Raiz del proyecto: %ROOT%
echo.

rem --- 1-3: build, venv ---
if not exist "%PYEXE%" (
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

rem --- Funnel opcional (2026-11-07): con TAILSCALE_FUNNEL=false en .env la entrada publica es el Cloudflare
rem Tunnel (servicio cloudflared -> 127.0.0.1:8000) y Tailscale deja de ser requisito para arrancar.
rem Sin esa linea, todo igual que antes.
set "FUNNEL_VAL=true"
findstr /R /C:"^TAILSCALE_FUNNEL=false" "%ROOT%\.env" >nul
if not errorlevel 1 set "FUNNEL_VAL=false"
if "%FUNNEL_VAL%"=="false" (
  echo Tailscale Funnel: APAGADO por .env ^(TAILSCALE_FUNNEL=false^). Entrada publica: Cloudflare Tunnel.
  set "TS_HOSTNAME="
  goto :sin_tailscale
)

rem --- 4-6: Tailscale instalado, servicio, conexion ---
if not exist "C:\Program Files\Tailscale\tailscale.exe" (
  echo ERROR: Tailscale no esta instalado en la ruta oficial esperada.
  echo Instala desde https://tailscale.com/download antes de continuar.
  exit /b 1
)
"%PYEXE%" "%HELPER%" diagnostico > "%TEMP%\gtg_ts_diag.txt" 2>&1
findstr /C:"BackendState: Running" "%TEMP%\gtg_ts_diag.txt" >nul
if errorlevel 1 (
  echo ERROR: Tailscale no esta en estado "Running" / conectado. Diagnostico:
  type "%TEMP%\gtg_ts_diag.txt"
  echo Ejecuta DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd para mas detalle.
  exit /b 1
)
findstr /C:"Online: True" "%TEMP%\gtg_ts_diag.txt" >nul
if errorlevel 1 (
  echo ERROR: el dispositivo no aparece Online en el tailnet.
  type "%TEMP%\gtg_ts_diag.txt"
  exit /b 1
)

rem --- Hostname real del tailnet (nunca supuesto, siempre de la salida real) ---
rem NOTA: se usa redireccion a archivo temporal, NUNCA
rem   for /f %%H in ('"%PYEXE%" ...') do ...
rem porque cuando el comando dentro de las comillas simples de for/f empieza
rem literalmente con '"' (ejecutable entre comillas por espacios en la ruta),
rem cmd.exe falla con "El nombre de archivo, el nombre de directorio o la
rem sintaxis de la etiqueta del volumen no son correctos" -- bug conocido de
rem cmd.exe, reproducido y confirmado durante esta fase.
set "TS_HOSTNAME="
"%PYEXE%" "%HELPER%" hostname > "%TEMP%\gtg_hostname.txt" 2>nul
set /p TS_HOSTNAME=<"%TEMP%\gtg_hostname.txt"
if not defined TS_HOSTNAME (
  echo ERROR: no se pudo obtener el hostname real de MagicDNS. Revisa que MagicDNS este habilitado.
  exit /b 1
)
echo Hostname de Funnel detectado: %TS_HOSTNAME%

rem --- Evidencia del estado PREVIO de Serve/Funnel (nunca se pisa sin registro) ---
if not exist "%ROOT%\logs" mkdir "%ROOT%\logs"
echo === Estado de Serve/Funnel ANTES de este inicio (%DATE% %TIME%) === >> "%FUNNEL_EVIDENCE%"
"%PYEXE%" "%HELPER%" diagnostico >> "%FUNNEL_EVIDENCE%" 2>&1
echo. >> "%FUNNEL_EVIDENCE%"

:sin_tailscale
rem --- 7-8: informar el estado REAL de escritura (nunca se bloquea ni se cambia aqui) ---
set "WRITE_ENABLED_VAL=false"
findstr /R /C:"^WRITE_ENABLED=true" "%ROOT%\.env" >nul
if not errorlevel 1 set "WRITE_ENABLED_VAL=true"
set "ALLOW_REPLACEMENT_VAL=false"
findstr /R /C:"^ALLOW_ORIGINAL_REPLACEMENT=true" "%ROOT%\.env" >nul
if not errorlevel 1 set "ALLOW_REPLACEMENT_VAL=true"
set "VITE_REAL_SAVE_VAL=false"
if exist "%ROOT%\frontend\.env.production" (
  findstr /R /C:"^VITE_ENABLE_REAL_SAVE=true" "%ROOT%\frontend\.env.production" >nul
  if not errorlevel 1 set "VITE_REAL_SAVE_VAL=true"
)
echo Estado real (informativo, no se modifica): WRITE_ENABLED=%WRITE_ENABLED_VAL%  ALLOW_ORIGINAL_REPLACEMENT=%ALLOW_REPLACEMENT_VAL%  VITE_ENABLE_REAL_SAVE=%VITE_REAL_SAVE_VAL%
if /I "%WRITE_ENABLED_VAL%%ALLOW_REPLACEMENT_VAL%"=="truetrue" (
  echo ADVERTENCIA: escritura real HABILITADA en produccion -- POST /api/save/commit puede reemplazar el Excel productivo real. No ejecutar un commit sin autorizacion explicita para esa operacion concreta.
)

rem --- 9: puerto libre o propio ---
set "ALREADY_RUNNING="
if exist "%PID_FILE%" (
  set /p TRACKED_PID=<"%PID_FILE%"
  tasklist /FI "PID eq !TRACKED_PID!" 2>nul | findstr /B /I "python.exe" >nul
  if not errorlevel 1 set "ALREADY_RUNNING=1"
)
if defined ALREADY_RUNNING (
  echo Backend remoto ya en ejecucion ^(PID !TRACKED_PID!^) -- no se inicia un segundo proceso.
  set "NEW_PID=!TRACKED_PID!"
  goto :wait_health
)
set "PORT_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do set "PORT_PID=%%P"
if defined PORT_PID (
  echo ERROR: el puerto %PORT% ya esta en uso por el PID !PORT_PID!, no iniciado por este script.
  exit /b 1
)
if exist "%PID_FILE%" del "%PID_FILE%" >nul 2>&1

rem --- 10-11: variables de entorno SOLO para este proceso (nunca se escriben en .env) ---
rem ALLOWED_HOSTS incluye el hostname real de Funnel ademas de 127.0.0.1/localhost
rem (desarrollo local sigue funcionando). API_DOCS_ENABLED=false apaga /docs,
rem /redoc, /openapi.json mientras dure la publicacion remota.
set "ALLOWED_HOSTS=127.0.0.1,localhost,%TS_HOSTNAME%"
set "API_DOCS_ENABLED=false"

echo Iniciando GTG.BIDATA (127.0.0.1:%PORT%, --proxy-headers desde 127.0.0.1 unicamente) ...
start "GTG.BIDATA - remoto" /MIN cmd /c "cd /d "%ROOT%\backend" && set "ALLOWED_HOSTS=%ALLOWED_HOSTS%" && set "API_DOCS_ENABLED=false" && "%PYEXE%" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT% --proxy-headers --forwarded-allow-ips=127.0.0.1 > "%LOG_FILE%" 2>&1"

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
    curl -s -o "%TEMP%\gtg_health.txt" -w "%%{http_code}" http://127.0.0.1:%PORT%/api/health/live > "%TEMP%\gtg_health_code.txt" 2>nul
    set /p HEALTH_CODE=<"%TEMP%\gtg_health_code.txt"
    if "!HEALTH_CODE!"=="200" ( set "HEALTH_OK=1" ) else ( ping -n 2 127.0.0.1 >nul )
  )
)
if not defined HEALTH_OK (
  echo ERROR: el backend no respondio a tiempo. Deteniendo el proceso que inicio este script...
  if defined NEW_PID taskkill /PID !NEW_PID! /T /F >nul 2>&1
  if exist "%PID_FILE%" del "%PID_FILE%" >nul 2>&1
  exit /b 1
)
echo Backend local: OK

if "%FUNNEL_VAL%"=="false" (
  "%PYEXE%" "%HELPER%" funnel-off %PORT% >nul 2>&1
  set "PUBLIC_URL=https://gtg-bidata.netlify.app"
  goto :verificar_publica
)
rem --- 12-13: activar Funnel SOLO hacia 127.0.0.1:%PORT% ---
echo Activando Tailscale Funnel (127.0.0.1:%PORT% -^> https://%TS_HOSTNAME%) ...
"%PYEXE%" "%HELPER%" funnel-on %PORT% > "%TEMP%\gtg_funnel_on.txt" 2>&1
findstr /C:"ON " "%TEMP%\gtg_funnel_on.txt" >nul
if errorlevel 1 (
  echo ERROR: no se pudo activar Funnel. Salida:
  type "%TEMP%\gtg_funnel_on.txt"
  echo Deteniendo el backend iniciado por este script para no dejar estado parcial...
  if defined NEW_PID taskkill /PID !NEW_PID! /T /F >nul 2>&1
  if exist "%PID_FILE%" del "%PID_FILE%" >nul 2>&1
  exit /b 1
)

rem --- 14-15: confirmar URL y accesibilidad ---
for /f "tokens=2" %%U in ('type "%TEMP%\gtg_funnel_on.txt" ^| findstr /C:"ON "') do set "PUBLIC_URL=%%U"
echo. >> "%FUNNEL_EVIDENCE%"
echo === Funnel ACTIVADO (%DATE% %TIME%): !PUBLIC_URL! === >> "%FUNNEL_EVIDENCE%"

:verificar_publica
set "REMOTE_OK="
for /l %%i in (1,1,10) do (
  if not defined REMOTE_OK (
    curl -s -o nul -w "%%{http_code}" "!PUBLIC_URL!/api/health/live" > "%TEMP%\gtg_remote_code.txt" 2>nul
    set /p REMOTE_CODE=<"%TEMP%\gtg_remote_code.txt"
    if "!REMOTE_CODE!"=="200" ( set "REMOTE_OK=1" ) else ( ping -n 2 127.0.0.1 >nul )
  )
)

echo.
echo ================================================================
if /I "%WRITE_ENABLED_VAL%%ALLOW_REPLACEMENT_VAL%"=="truetrue" (
  echo   PRODUCCION REMOTA -- ESCRITURA REAL HABILITADA, COMMIT REAL POSIBLE
) else (
  echo   MODO REMOTO DE PRUEBA -- EL EXCEL ORIGINAL NO SERA MODIFICADO
)
echo ================================================================
echo URL publica HTTPS:  !PUBLIC_URL!
if defined REMOTE_OK (
  echo Verificacion remota: OK (^/api/health/live respondio 200 via la URL publica^)
) else (
  echo ADVERTENCIA: no se pudo confirmar /api/health/live via la URL publica todavia.
  echo             Puede tardar unos segundos en propagarse -- prueba de nuevo manualmente.
)
if /I "%WRITE_ENABLED_VAL%%ALLOW_REPLACEMENT_VAL%"=="truetrue" (
  echo Escritura real:      HABILITADA -- POST /api/save/commit puede escribir el Excel real. No ejecutarlo sin autorizacion explicita para esa operacion.
) else (
  echo Escritura real:      DESHABILITADA (/api/save/commit responde 503^)
)
echo Documentacion API:   DESHABILITADA (API_DOCS_ENABLED=false en este proceso^)
echo PID backend:         !NEW_PID!
echo Log:                 %LOG_FILE%
echo.
echo Estado:    ESTADO_GTG_BIDATA_REMOTO.cmd
echo Detener:   DETENER_GTG_BIDATA_REMOTO.cmd   (recuerda apagar Funnel al terminar las pruebas)
echo.

endlocal
exit /b 0
