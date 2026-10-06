@echo off
rem GTG.BIDATA - mediciones de rendimiento (Fase 2, docs\RENDIMIENTO_FASE2.md).
rem Solo LEE: no toca el XLSM, el ZK, BIGDATA ni la base auxiliar reales.
rem   1. Resumen del log de tiempos del backend (logs\tiempos_peticiones.log).
rem   2. Red hacia el backend LOCAL (127.0.0.1:8000), si esta encendido.
rem   3. Banco del backend con datos SINTETICOS en una carpeta temporal (~5 min).
rem Para medir Tailscale Funnel de verdad: boton "Medir mi conexion" en Ayuda,
rem desde el celular, o scripts\medir_red.py desde una PC SIN Tailscale.
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Ver docs\LOCAL_RUN_GUIDE.md.
  exit /b 1
)
if not exist "%ROOT%\logs" mkdir "%ROOT%\logs"

echo === 1. Tiempos reales del backend (lo mas lento primero) ===
"%PYEXE%" "%ROOT%\backend\scripts\resumir_tiempos.py" --top 25
echo.

echo === 2. Red hacia el backend local ===
"%PYEXE%" "%ROOT%\scripts\medir_red.py" http://127.0.0.1:8000 --repeticiones 10 --salida "%ROOT%\logs\medicion_red_local.json"
echo.

echo === 3. Banco del backend con datos sinteticos (unos 5 minutos) ===
"%PYEXE%" "%ROOT%\backend\scripts\medir_rendimiento.py" --salida "%ROOT%\logs\medicion_rendimiento.json"
echo.
echo Resultados guardados en logs\medicion_red_local.json y logs\medicion_rendimiento.json
endlocal
exit /b 0
