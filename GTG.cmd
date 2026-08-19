@echo off
rem ============================================================================
rem GTG.BIDATA - PUNTO DE ENTRADA UNICO
rem ============================================================================
rem Una sola terminal para todo. Este script NO duplica ninguna logica: solo
rem llama a los scripts .cmd que ya existen y que siguen funcionando por su
rem cuenta si alguien los ejecuta directamente.
rem
rem Uso interactivo:   GTG.cmd
rem Uso directo:       GTG.cmd iniciar
rem                    GTG.cmd estado
rem                    GTG.cmd detener
rem                    GTG.cmd remoto | remoto-estado | remoto-detener
rem                    GTG.cmd fuentes [--publicar --usuario NOMBRE]
rem                    GTG.cmd precheck | build | admin | diagnostico
rem ============================================================================
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

if not "%~1"=="" (
  set "ACCION=%~1"
  goto :ejecutar
)

:menu
echo.
echo ================================================================
echo   GTG.BIDATA
echo ================================================================
echo.
echo   -- Servicio local ^(uso normal^) --
echo    1. Iniciar        - arranca backend + interfaz en 127.0.0.1:8000
echo    2. Estado         - dice si esta activo y como
echo    3. Detener
echo.
echo   -- Acceso remoto ^(solo cuando se necesita^) --
echo    4. Publicar por Tailscale Funnel
echo    5. Estado remoto
echo    6. Cerrar Funnel
echo.
echo   -- Mantenimiento --
echo    7. Actualizar fuentes productivas   ^(analiza; no copia nada^)
echo    8. Precheck de produccion           ^(solo lectura^)
echo    9. Reconstruir la interfaz
echo   10. Crear/administrar administrador
echo   11. Diagnostico remoto               ^(solo lectura^)
echo.
echo    0. Salir
echo.
set "OPCION="
set /p "OPCION=Elige una opcion: "

if "%OPCION%"=="1"  set "ACCION=iniciar"        & goto :ejecutar
if "%OPCION%"=="2"  set "ACCION=estado"         & goto :ejecutar
if "%OPCION%"=="3"  set "ACCION=detener"        & goto :ejecutar
if "%OPCION%"=="4"  set "ACCION=remoto"         & goto :ejecutar
if "%OPCION%"=="5"  set "ACCION=remoto-estado"  & goto :ejecutar
if "%OPCION%"=="6"  set "ACCION=remoto-detener" & goto :ejecutar
if "%OPCION%"=="7"  set "ACCION=fuentes"        & goto :ejecutar
if "%OPCION%"=="8"  set "ACCION=precheck"       & goto :ejecutar
if "%OPCION%"=="9"  set "ACCION=build"          & goto :ejecutar
if "%OPCION%"=="10" set "ACCION=admin"          & goto :ejecutar
if "%OPCION%"=="11" set "ACCION=diagnostico"    & goto :ejecutar
if "%OPCION%"=="0"  goto :fin
echo.
echo Opcion no reconocida: %OPCION%
goto :menu

:ejecutar
set "DESTINO="
if /i "%ACCION%"=="iniciar"        set "DESTINO=INICIAR_BD_MEJORADA_PRODUCCION.cmd"
if /i "%ACCION%"=="estado"         set "DESTINO=ESTADO_BD_MEJORADA_PRODUCCION.cmd"
if /i "%ACCION%"=="detener"        set "DESTINO=DETENER_BD_MEJORADA_PRODUCCION.cmd"
if /i "%ACCION%"=="remoto"         set "DESTINO=INICIAR_GTG_BIDATA_REMOTO.cmd"
if /i "%ACCION%"=="remoto-estado"  set "DESTINO=ESTADO_GTG_BIDATA_REMOTO.cmd"
if /i "%ACCION%"=="remoto-detener" set "DESTINO=DETENER_GTG_BIDATA_REMOTO.cmd"
if /i "%ACCION%"=="fuentes"        set "DESTINO=ACTUALIZAR_FUENTES_PRODUCTIVAS.cmd"
if /i "%ACCION%"=="precheck"       set "DESTINO=PREPARAR_GTG_BIDATA_PRODUCCION.cmd"
if /i "%ACCION%"=="build"          set "DESTINO=CONSTRUIR_FRONTEND.cmd"
if /i "%ACCION%"=="admin"          set "DESTINO=CREAR_ADMINISTRADOR.cmd"
if /i "%ACCION%"=="diagnostico"    set "DESTINO=DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd"

if "!DESTINO!"=="" (
  echo.
  echo ERROR: accion no reconocida: %ACCION%
  echo Acciones validas: iniciar estado detener remoto remoto-estado remoto-detener
  echo                   fuentes precheck build admin diagnostico
  endlocal
  exit /b 1
)

if not exist "%ROOT%\!DESTINO!" (
  echo.
  echo ERROR: no se encuentra !DESTINO! en %ROOT%
  endlocal
  exit /b 1
)

echo.
echo ---- !DESTINO! ----
echo.
call "%ROOT%\!DESTINO!" %2 %3 %4 %5
set "CODE=!ERRORLEVEL!"
echo.
echo ---- fin ^(codigo !CODE!^) ----

rem Si vino por argumento, es un uso scriptable: se devuelve el codigo y punto.
if not "%~1"=="" (
  endlocal & exit /b %CODE%
)

echo.
pause
goto :menu

:fin
endlocal
exit /b 0
