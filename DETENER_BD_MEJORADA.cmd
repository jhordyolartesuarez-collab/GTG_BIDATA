@echo off
rem BD_MEJORADA - detener DESARROLLO local. Identifica los procesos por el
rem PUERTO que ocupan (8000/5173, vía netstat -ano) en vez de un archivo de
rem PID -- son los mismos puertos fijos que usa siempre el modo desarrollo
rem de este proyecto, así que el proceso que los ocupa es, por diseño, el
rem propio backend/frontend de BD_MEJORADA. "taskkill /T" detiene también
rem los hijos reales de ese proceso (p. ej. el node.exe que Vite genera bajo
rem el cmd.exe intermedio de "start").
setlocal enabledelayedexpansion

set "BACKEND_PORT=8000"
set "FRONTEND_PORT=5173"

echo === BD_MEJORADA - detener DESARROLLO local ===

set "STOPPED_ANY="

set "BACKEND_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%BACKEND_PORT% .*LISTENING"') do set "BACKEND_PID=%%P"
if defined BACKEND_PID (
  echo Deteniendo backend ^(PID !BACKEND_PID!, puerto %BACKEND_PORT%^) ...
  taskkill /PID !BACKEND_PID! /T /F >nul 2>&1
  set "STOPPED_ANY=1"
) else (
  echo Backend: no estaba en ejecucion en el puerto %BACKEND_PORT%.
)

set "FRONTEND_PID="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%FRONTEND_PORT% .*LISTENING"') do set "FRONTEND_PID=%%P"
if defined FRONTEND_PID (
  echo Deteniendo frontend ^(PID !FRONTEND_PID!, puerto %FRONTEND_PORT%^) ...
  taskkill /PID !FRONTEND_PID! /T /F >nul 2>&1
  set "STOPPED_ANY=1"
) else (
  echo Frontend: no estaba en ejecucion en el puerto %FRONTEND_PORT%.
)

if defined STOPPED_ANY (
  echo Listo.
) else (
  echo Nada que detener.
)

endlocal
exit /b 0
