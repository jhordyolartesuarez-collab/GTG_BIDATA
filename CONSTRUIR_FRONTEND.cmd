@echo off
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

echo === BD_MEJORADA - construir frontend (build de produccion) ===
echo Raiz del proyecto: %ROOT%

if not exist "%ROOT%\frontend\node_modules" (
  echo ERROR: no existe frontend\node_modules.
  echo   cd frontend
  echo   npm install
  exit /b 1
)

pushd "%ROOT%\frontend"
call npm run build
set "BUILD_RESULT=%ERRORLEVEL%"
popd

if not "%BUILD_RESULT%"=="0" (
  echo ERROR: npm run build fallo (codigo %BUILD_RESULT%^).
  exit /b %BUILD_RESULT%
)

if not exist "%ROOT%\frontend\dist\index.html" (
  echo ERROR: el build termino pero no existe frontend\dist\index.html.
  exit /b 1
)
echo OK: frontend\dist\index.html

if exist "%ROOT%\frontend\dist\manifest.webmanifest" (
  echo OK: frontend\dist\manifest.webmanifest
) else (
  echo ADVERTENCIA: no se encontro manifest.webmanifest en frontend\dist -- revisa vite.config.ts.
)

if exist "%ROOT%\frontend\dist\icons\icon-192.png" (
  echo OK: frontend\dist\icons\icon-192.png
) else (
  echo ADVERTENCIA: no se encontro frontend\dist\icons\icon-192.png.
)

if exist "%ROOT%\frontend\dist\icons\icon-512.png" (
  echo OK: frontend\dist\icons\icon-512.png
) else (
  echo ADVERTENCIA: no se encontro frontend\dist\icons\icon-512.png.
)

if exist "%ROOT%\frontend\dist\sw.js" (
  echo OK: frontend\dist\sw.js ^(service worker^)
) else (
  echo ADVERTENCIA: no se encontro frontend\dist\sw.js.
)

echo.
echo Build completado en: %ROOT%\frontend\dist
echo No se inicio ningun servidor. Usa INICIAR_BD_MEJORADA_PRODUCCION.cmd para levantar produccion local.
endlocal
exit /b 0
