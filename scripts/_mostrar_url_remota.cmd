@echo off
rem Muestra la URL publica de Funnel si esta activa. Solo lectura, no cambia nada.
rem Reutiliza scripts\tailscale_remote_helper.py (subcomando `funnel-status`),
rem que ya es la unica fuente de verdad para parsear la salida de Tailscale --
rem el hostname publico nunca se escribe a mano en ningun archivo del proyecto.
rem `funnel-status` imprime "OFF" o "ON https://<host>".
setlocal enabledelayedexpansion
set "ROOT=%~dp0.."
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
set "HELPER=%ROOT%\scripts\tailscale_remote_helper.py"
set "TMPF=%TEMP%\gtg_url_remota.txt"

if not exist "%PYEXE%" goto :sin
if not exist "%HELPER%" goto :sin

"%PYEXE%" "%HELPER%" funnel-status > "%TMPF%" 2>nul
if errorlevel 1 goto :sin

for /f "usebackq tokens=1,2" %%A in ("%TMPF%") do (
  if /i "%%A"=="ON" (
    echo   Remoto : %%B
    del "%TMPF%" >nul 2>&1
    endlocal
    exit /b 0
  )
)

:sin
del "%TMPF%" >nul 2>&1
echo   Remoto : no activo
endlocal
exit /b 0
