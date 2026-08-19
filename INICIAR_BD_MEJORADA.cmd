@echo off
rem BD_MEJORADA - inicio de DESARROLLO local (backend con --reload en 8000 +
rem Vite dev server en 5173, origenes separados). Solo CMD, sin PowerShell.
rem Equivalente en batch de scripts\start_development.ps1 -- no lo reemplaza,
rem pero ese script ya no debe ser necesario para operar el proyecto.
rem Para producción de un solo origen usa INICIAR_BD_MEJORADA_PRODUCCION.cmd.
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "BACKEND_PORT=8000"
set "FRONTEND_PORT=5173"

echo === BD_MEJORADA - inicio de DESARROLLO local ===
echo Raiz del proyecto: %ROOT%

if not exist "%ROOT%\backend\.venv\Scripts\python.exe" (
  echo ERROR: no existe backend\.venv. Crealo con:
  echo   python -m venv backend\.venv
  echo   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
  exit /b 1
)
if not exist "%ROOT%\frontend\node_modules" (
  echo ERROR: no existe frontend\node_modules. Instala dependencias con:
  echo   cd frontend ^&^& npm install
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

set "BACKEND_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%BACKEND_PORT% .*LISTENING"') do set "BACKEND_PID=%%P"
if defined BACKEND_PID (
  echo Backend ya escuchando en el puerto %BACKEND_PORT% ^(PID !BACKEND_PID!^) -- no se inicia un segundo proceso.
) else (
  echo Iniciando backend ^(con recarga automatica^) en http://127.0.0.1:%BACKEND_PORT% ...
  start "BD_MEJORADA - backend (dev)" /MIN cmd /c "cd /d "%ROOT%\backend" && "%ROOT%\backend\.venv\Scripts\python.exe" -m uvicorn app.main:app --reload --host 127.0.0.1 --port %BACKEND_PORT% > "%ROOT%\logs\backend.log" 2>&1"
)

set "FRONTEND_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%FRONTEND_PORT% .*LISTENING"') do set "FRONTEND_PID=%%P"
if defined FRONTEND_PID (
  echo Frontend ya escuchando en el puerto %FRONTEND_PORT% ^(PID !FRONTEND_PID!^) -- no se inicia un segundo proceso.
) else (
  echo Iniciando frontend ^(Vite dev server^) en http://127.0.0.1:%FRONTEND_PORT% ...
  start "BD_MEJORADA - frontend (dev)" /MIN cmd /c "cd /d "%ROOT%\frontend" && npm run dev -- --host 127.0.0.1 --port %FRONTEND_PORT% > "%ROOT%\logs\frontend.log" 2>&1"
)

echo.
echo Backend:  http://127.0.0.1:%BACKEND_PORT%/docs
echo Frontend: http://127.0.0.1:%FRONTEND_PORT%
echo Logs en:  %ROOT%\logs
echo Usa ESTADO_BD_MEJORADA.cmd para verificar el estado y DETENER_BD_MEJORADA.cmd para detener.

endlocal
exit /b 0
