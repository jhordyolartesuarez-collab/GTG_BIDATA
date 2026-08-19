@echo off
rem GTG.BIDATA - preparacion de PRODUCCION (fase de endurecimiento, 2026-08-06).
rem 100% de solo lectura: valida entorno, ejecuta el precheck productivo,
rem muestra los interruptores de escritura y confirma que el archivo LEGACY
rem esta fuera del destino autorizado. NUNCA copia el XLSM nuevo, NUNCA
rem modifica .env, NUNCA inicia Funnel, NUNCA habilita escritura, NUNCA crea
rem un administrador, NUNCA toca el archivo legacy. Ver docs/PRIMER_DESPLIEGUE_PRODUCCION.md
rem para el procedimiento completo (ejecutado en una sesion FUTURA autorizada).
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
set "PRECHECK=%ROOT%\scripts\production_readiness_check.py"

echo ================================================================
echo   GTG.BIDATA - PREPARACION DE PRODUCCION (solo lectura)
echo   Esta fase NO copia el XLSM nuevo ni habilita escritura.
echo ================================================================
echo Raiz del proyecto: %ROOT%
echo.

echo -- 1) Entorno --
if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Crealo con:
  echo   python -m venv backend\.venv
  echo   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
  exit /b 1
)
echo OK: backend\.venv

if not exist "%ROOT%\frontend\dist\index.html" (
  echo ADVERTENCIA: frontend\dist no esta compilado. Ejecuta CONSTRUIR_FRONTEND.cmd si vas a servir produccion local.
) else (
  echo OK: frontend\dist\index.html
)

echo.
echo -- 2) Configuracion de escritura (.env real, sin modificar nada) --
if exist "%ROOT%\.env" (
  findstr /R /C:"^WRITE_ENABLED=" "%ROOT%\.env"
  findstr /R /C:"^ALLOW_ORIGINAL_REPLACEMENT=" "%ROOT%\.env"
  findstr /R /C:"^DRY_RUN=" "%ROOT%\.env"
  findstr /R /C:"^ENFORCE_PRODUCTION_PATH_GUARD=" "%ROOT%\.env" || echo ENFORCE_PRODUCTION_PATH_GUARD= ^(no configurado -- por defecto false^)
  findstr /R /C:"^PRODUCTION_ROOT=" "%ROOT%\.env" || echo PRODUCTION_ROOT= ^(no configurado^)
) else (
  echo ERROR: no existe .env en la raiz del proyecto.
  exit /b 1
)

echo.
echo -- 3) Precheck productivo completo (production_readiness_service, solo lectura) --
"%PYEXE%" "%PRECHECK%"
set "PRECHECK_RESULT=%ERRORLEVEL%"

echo.
echo -- 4) Confirmacion adicional: el archivo LEGACY nunca es el destino --
echo El precheck de arriba ya incluye la barrera de ruta (production_path_guard),
echo que rechaza LEGACY_EXCEL_PATH si estuviera configurado. Revisa la linea
echo "Barrera de ruta" en el resultado anterior.

echo.
echo ================================================================
if "%PRECHECK_RESULT%"=="0" (
  echo   PRECHECK: OK ^(no BLOQUEADO^) -- ver nivel exacto arriba.
) else (
  echo   PRECHECK: BLOQUEADO -- revisa los items marcados [!!] arriba antes de continuar.
)
echo   Ningun Excel fue copiado ni modificado. .env real sin cambios.
echo   WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT NO se activaron por este script.
echo   Siguiente paso (sesion FUTURA, con autorizacion explicita):
echo     ver docs\PRIMER_DESPLIEGUE_PRODUCCION.md
echo ================================================================

endlocal
exit /b %PRECHECK_RESULT%
