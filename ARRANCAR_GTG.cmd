@echo off
rem ============================================================================
rem GTG.BIDATA - ARRANCAR (un solo doble clic)
rem ============================================================================
rem Levanta el servicio en modo LOCAL y REMOTO a la vez y abre la interfaz.
rem A partir de ahi todo se decide dentro de la aplicacion, no en la terminal.
rem
rem   Local  : http://127.0.0.1:8000       (siempre)
rem   Remoto : https://<host>.ts.net       (si Tailscale Funnel puede activarse)
rem
rem Si Funnel no puede activarse (Tailscale sin sesion, sin red, politica del
rem tailnet), NO se aborta: se arranca igual en modo LOCAL para poder trabajar,
rem y se avisa. El acceso remoto depende de un servicio externo; el local no.
rem
rem No duplica logica: llama a los scripts oficiales que ya existen.
rem ============================================================================
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PORT=8000"
set "URL_LOCAL=http://127.0.0.1:%PORT%"

echo.
echo ================================================================
echo   GTG.BIDATA - arrancando
echo ================================================================
echo.

rem --- Si ya esta arriba, no se relanza: solo se abre la interfaz. ---
netstat -ano | findstr /R /C:"TCP.*:%PORT% .*LISTENING" >nul 2>&1
if not errorlevel 1 (
  echo El servicio YA estaba en ejecucion en el puerto %PORT%.
  echo No se relanza nada.
  goto :abrir
)

echo Paso 1 de 2: arrancando backend + acceso remoto ...
echo.
call "%ROOT%\INICIAR_GTG_BIDATA_REMOTO.cmd"
set "CODE=!ERRORLEVEL!"

if "!CODE!"=="0" (
  set "MODO=LOCAL + REMOTO"
  goto :abrir
)

echo.
echo ----------------------------------------------------------------
echo   No se pudo activar el acceso REMOTO ^(codigo !CODE!^).
echo   Se continua en modo LOCAL para no bloquear el trabajo.
echo ----------------------------------------------------------------
echo.

netstat -ano | findstr /R /C:"TCP.*:%PORT% .*LISTENING" >nul 2>&1
if not errorlevel 1 (
  set "MODO=LOCAL ^(el remoto quedo sin activar^)"
  goto :abrir
)

echo Arrancando solo en modo LOCAL ...
echo.
call "%ROOT%\INICIAR_BD_MEJORADA_PRODUCCION.cmd"
if errorlevel 1 (
  echo.
  echo ERROR: tampoco se pudo arrancar en modo local. Revisa el mensaje de arriba.
  echo.
  pause
  endlocal
  exit /b 1
)
set "MODO=LOCAL ^(el remoto quedo sin activar^)"

:abrir
echo.
echo ================================================================
echo   GTG.BIDATA EN EJECUCION
echo ================================================================
if defined MODO echo   Modo   : !MODO!
echo   Local  : %URL_LOCAL%
call "%ROOT%\scripts\_mostrar_url_remota.cmd" 2>nul
echo.
echo   Para cerrar: DETENER_GTG.cmd ^(o el acceso directo del escritorio^)
echo ================================================================
echo.

rem `start ""` NO espera al navegador; el titulo vacio es obligatorio, si no cmd
rem interpreta la URL como titulo de ventana.
start "" "%URL_LOCAL%"

echo El servicio sigue corriendo en segundo plano aunque cierres esta ventana.
echo.
rem `pause` en vez de `timeout`: no depende del PATH (en este equipo el
rem `timeout` de Git Bash tapa al de Windows) y deja leer la URL remota con
rem calma antes de cerrar.
pause
endlocal
exit /b 0
