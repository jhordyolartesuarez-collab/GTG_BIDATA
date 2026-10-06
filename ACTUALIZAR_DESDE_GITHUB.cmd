@echo off
rem ============================================================================
rem GTG.BIDATA - ACTUALIZAR DESDE GITHUB (todo el despliegue en un solo paso)
rem ============================================================================
rem Baja lo ultimo de la rama master de GitHub, reconstruye la pagina y vuelve
rem a arrancar el sistema (backend + Funnel). Pasos:
rem   1. Revisa que esta PC no tenga archivos modificados a mano (si los hay,
rem      se detiene SIN TOCAR NADA y los muestra).
rem   2. Muestra que hay de nuevo y pide escribir SI.
rem   3. Detiene el sistema, marca el punto actual con una rama de respaldo
rem      (respaldo-<commit>) y copia la base auxiliar a %USERPROFILE%\respaldo_gtg.
rem   4. Trae lo nuevo SOLO si avanza en linea recta (git merge --ff-only):
rem      nunca mezcla, nunca reescribe, nunca borra.
rem   5. Instala dependencias solo si cambiaron, construye y arranca.
rem   6. Si el build falla, vuelve sola a la version anterior y la arranca.
rem No toca el XLSM, el ZK ni .env. Nunca usa reset --hard ni clean.
rem ============================================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"
set "ROOT=%CD%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
set "RESPALDO_DIR=%USERPROFILE%\respaldo_gtg"

echo === GTG.BIDATA - actualizar desde GitHub ===
echo Carpeta del proyecto: %ROOT%
echo.

where git >nul 2>&1
if errorlevel 1 (
  echo ERROR: Git no esta instalado. Instalalo desde https://git-scm.com/download/win y vuelve a correr este archivo.
  pause
  exit /b 1
)

rem --- 1. Nada modificado a mano en esta PC ---
set "CAMBIOS=0"
for /f %%A in ('git status --porcelain --untracked-files^=no ^| find /c /v ""') do set "CAMBIOS=%%A"
if not "!CAMBIOS!"=="0" (
  echo ALTO: esta PC tiene archivos del proyecto modificados a mano. No se toco nada.
  git status --short --untracked-files=no
  echo Manda esta lista a soporte antes de actualizar.
  pause
  exit /b 1
)
for /f %%B in ('git branch --show-current') do set "RAMA=%%B"
if /i not "!RAMA!"=="master" (
  echo ALTO: la carpeta esta en la rama "!RAMA!" y no en master. No se toco nada.
  echo Para volver a master:  git switch master
  pause
  exit /b 1
)

rem --- 2. Que hay de nuevo ---
echo Consultando GitHub ...
git fetch origin master
if errorlevel 1 (
  echo ERROR: no se pudo consultar GitHub ^(sin internet o sin acceso^). No se toco nada.
  pause
  exit /b 1
)
set "NUEVOS=0"
for /f %%C in ('git rev-list --count HEAD..origin/master') do set "NUEVOS=%%C"
if "!NUEVOS!"=="0" (
  echo Ya esta al dia: no hay nada nuevo en GitHub.
  pause
  exit /b 0
)
echo.
echo Hay !NUEVOS! cambio^(s^) nuevo^(s^):
git log --oneline HEAD..origin/master
echo.
echo Al actualizar, el sistema se detiene unos minutos. Que nadie este guardando en el Excel.
set "OK="
set /p "OK=Escribe SI y Enter para actualizar ahora: "
if /i not "!OK!"=="SI" (
  echo Cancelado. No se toco nada.
  pause
  exit /b 0
)

rem --- 3. Detener y respaldar ---
for /f %%D in ('git rev-parse --short HEAD') do set "ANTES=%%D"
call "%ROOT%\DETENER_GTG_BIDATA_REMOTO.cmd"
git branch "respaldo-!ANTES!" >nul 2>&1
echo Punto de respaldo del codigo: rama respaldo-!ANTES!

set "BASE="
if exist "%ROOT%\.env" for /f "tokens=1,* delims==" %%K in ('findstr /b /c:"META_DB_PATH=" "%ROOT%\.env"') do set "BASE=%%L"
if not defined BASE set "BASE=%ROOT%\data\bd_mejorada_meta.sqlite3"
if not exist "%RESPALDO_DIR%" mkdir "%RESPALDO_DIR%"
if exist "!BASE!" (
  copy /y "!BASE!" "%RESPALDO_DIR%\meta_antes_!ANTES!.sqlite3" >nul
  echo Copia de la base auxiliar: %RESPALDO_DIR%\meta_antes_!ANTES!.sqlite3
) else (
  echo ADVERTENCIA: no se encontro la base auxiliar para copiarla ^(se sigue igual^).
)

rem --- 4. Traer lo nuevo (solo en linea recta) ---
git merge --ff-only origin/master
if errorlevel 1 (
  echo ERROR: lo de GitHub no avanza en linea recta desde esta PC. No se cambio el codigo.
  echo Se vuelve a arrancar la version de siempre. Avisa a soporte.
  call "%ROOT%\INICIAR_GTG_BIDATA_REMOTO.cmd"
  pause
  exit /b 1
)
for /f %%E in ('git rev-parse --short HEAD') do set "DESPUES=%%E"

rem --- 5. Dependencias (solo si cambiaron), build y arranque ---
git diff --quiet !ANTES! HEAD -- backend/requirements.txt
if errorlevel 1 (
  echo Instalando dependencias nuevas del backend ...
  "%PYEXE%" -m pip install -r "%ROOT%\backend\requirements.txt"
)
git diff --quiet !ANTES! HEAD -- frontend/package-lock.json
if errorlevel 1 (
  echo Instalando dependencias nuevas del frontend ...
  pushd "%ROOT%\frontend"
  call npm ci
  popd
)

call "%ROOT%\CONSTRUIR_FRONTEND.cmd"
if errorlevel 1 (
  echo.
  echo ERROR: no se pudo construir la version nueva. Volviendo a la anterior ^(!ANTES!^) ...
  git switch "respaldo-!ANTES!"
  call "%ROOT%\CONSTRUIR_FRONTEND.cmd"
  call "%ROOT%\INICIAR_GTG_BIDATA_REMOTO.cmd"
  echo Quedo funcionando la version anterior ^(rama respaldo-!ANTES!^). Avisa a soporte.
  echo Cuando este resuelto, para volver a master:  git switch master
  pause
  exit /b 1
)

call "%ROOT%\INICIAR_GTG_BIDATA_REMOTO.cmd"

echo.
echo ================================================================
echo  LISTO: version !ANTES! -^> !DESPUES!
echo ================================================================
git diff --name-only !ANTES! HEAD | findstr /x /c:"CREAR_USUARIO_EVENTURA.cmd" >nul
if not errorlevel 1 echo  NUEVO: corre UNA vez CREAR_USUARIO_EVENTURA.cmd ^(muestra la contrasena temporal^).
git diff --name-only !ANTES! HEAD | findstr /x /c:"OTORGAR_PERMISOS_CASOS.cmd" >nul
if not errorlevel 1 echo  NUEVO: corre UNA vez OTORGAR_PERMISOS_CASOS.cmd.
echo  Para volver atras si algo falla:
echo    DETENER_GTG_BIDATA_REMOTO.cmd
echo    git switch respaldo-!ANTES!
echo    CONSTRUIR_FRONTEND.cmd  y  INICIAR_GTG_BIDATA_REMOTO.cmd
echo.
pause
endlocal
exit /b 0
