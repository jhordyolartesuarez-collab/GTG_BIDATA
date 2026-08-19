@echo off
rem GTG.BIDATA - actualizacion selectiva de los DOS Excel oficiales hacia la
rem carpeta productiva (seccion 16 del encargo, 2026-08-07).
rem
rem Por defecto SOLO ANALIZA: compara el local autorizado contra el productivo
rem y dice que haria. Publicar de verdad exige el parametro --publicar.
rem
rem   sin cambios            -> "DATA ya se encuentra actualizada", no copia nada
rem   solo ZK cambio         -> publica solo ZK
rem   solo el XLSM cambio    -> publica solo el XLSM
rem   cambiaron los dos      -> operacion coordinada (ZK primero, XLSM despues)
rem
rem NUNCA copia ningun archivo distinto de esos dos. NUNCA toca el legacy de la
rem carpeta padre. Si el XLSM productivo contiene cambios ya guardados por
rem GTG.BIDATA, se BLOQUEA (copiarlo encima los descartaria) y pide decision
rem explicita del usuario en vez de resolverlo por su cuenta.
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
set "SCRIPT=%ROOT%\scripts\publicar_fuentes_productivas.py"

echo ================================================================
echo   GTG.BIDATA - ACTUALIZAR FUENTES PRODUCTIVAS
echo ================================================================
echo Raiz del proyecto: %ROOT%
echo.

if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Crealo con:
  echo   python -m venv backend\.venv
  echo   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
  exit /b 1
)
if not exist "%SCRIPT%" (
  echo ERROR: no se encuentra scripts\publicar_fuentes_productivas.py
  exit /b 1
)

"%PYEXE%" "%SCRIPT%" %*
set "CODE=%ERRORLEVEL%"

echo.
if "%CODE%"=="0" echo Resultado: OK (analisis o publicacion completada).
if "%CODE%"=="2" echo Resultado: BLOQUEADO - requiere decision explicita, no se copio nada.
if not "%CODE%"=="0" if not "%CODE%"=="2" echo Resultado: ERROR (codigo %CODE%).
echo.
echo Para publicar de verdad:
echo   ACTUALIZAR_FUENTES_PRODUCTIVAS.cmd --publicar --usuario TU_NOMBRE
exit /b %CODE%
