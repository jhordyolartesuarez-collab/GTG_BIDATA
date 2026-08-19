@echo off
rem BD_MEJORADA - estado de DESARROLLO local. Solo lectura.
setlocal enabledelayedexpansion

set "BACKEND_PORT=8000"
set "FRONTEND_PORT=5173"

echo === BD_MEJORADA - estado de DESARROLLO local ===

set "BACKEND_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%BACKEND_PORT% .*LISTENING"') do set "BACKEND_PID=%%P"
if defined BACKEND_PID (
  echo Backend  ^(puerto %BACKEND_PORT%^): EN EJECUCION ^(PID !BACKEND_PID!^)
) else (
  echo Backend  ^(puerto %BACKEND_PORT%^): NO INICIADO
)

set "FRONTEND_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%FRONTEND_PORT% .*LISTENING"') do set "FRONTEND_PID=%%P"
if defined FRONTEND_PID (
  echo Frontend ^(puerto %FRONTEND_PORT%^): EN EJECUCION ^(PID !FRONTEND_PID!^)
) else (
  echo Frontend ^(puerto %FRONTEND_PORT%^): NO INICIADO
)

echo.
echo Salud del backend (/api/health/live):
curl -s http://127.0.0.1:%BACKEND_PORT%/api/health/live 2>nul
if errorlevel 1 (echo   SIN RESPUESTA) else (echo.)

echo.
echo Backend:  http://127.0.0.1:%BACKEND_PORT%/docs
echo Frontend: http://127.0.0.1:%FRONTEND_PORT%

endlocal
exit /b 0
