@echo off
rem GTG.BIDATA - diagnostico de PRUEBA REMOTA. 100% solo lectura: no cambia
rem configuracion de Tailscale, no inicia ni detiene el backend. Seguro de
rem ejecutar cuantas veces se quiera antes de cada prueba.
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PORT=8000"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
set "HELPER=%ROOT%\scripts\tailscale_remote_helper.py"

echo === GTG.BIDATA - DIAGNOSTICO REMOTO (solo lectura) ===
echo Fecha: %DATE% %TIME%
echo.

echo -- 1) Tailscale --
if not exist "C:\Program Files\Tailscale\tailscale.exe" (
  echo Tailscale: NO INSTALADO en la ruta oficial esperada.
) else (
  if not exist "%PYEXE%" (
    echo ADVERTENCIA: falta backend\.venv -- no se puede ejecutar el helper de diagnostico.
  ) else (
    "%PYEXE%" "%HELPER%" diagnostico
  )
)

echo.
echo -- 2) Backend local --
if not exist "%PYEXE%" (
  echo backend\.venv: NO EXISTE
) else (
  echo backend\.venv: OK
)
if not exist "%ROOT%\frontend\dist\index.html" (
  echo frontend\dist: NO COMPILADO ^(ejecuta CONSTRUIR_FRONTEND.cmd^)
) else (
  echo frontend\dist: OK
)
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do echo Puerto %PORT%: en uso, PID %%P
curl -s -o "%TEMP%\gtg_diag_health.txt" -w "%%{http_code}" http://127.0.0.1:%PORT%/api/health/ready > "%TEMP%\gtg_diag_code.txt" 2>nul
set /p DIAG_CODE=<"%TEMP%\gtg_diag_code.txt"
echo /api/health/ready local: !DIAG_CODE!

echo.
echo -- 3) Configuracion de seguridad (.env) --
if exist "%ROOT%\.env" (
  findstr /R /C:"^WRITE_ENABLED=" "%ROOT%\.env"
  findstr /R /C:"^ALLOW_ORIGINAL_REPLACEMENT=" "%ROOT%\.env"
  findstr /R /C:"^AUTH_COOKIE_SAMESITE=" "%ROOT%\.env"
  findstr /R /C:"^RATE_LIMIT_ENABLED=" "%ROOT%\.env"
) else (
  echo .env NO EXISTE -- copia .env.example primero.
)
if exist "%ROOT%\frontend\.env.production" (
  findstr /R /C:"^VITE_ENABLE_REAL_SAVE=" "%ROOT%\frontend\.env.production"
)

echo.
echo -- 4) API docs (deben quedar inaccesibles en modo remoto) --
curl -s -o nul -w "/docs local: %%{http_code}\n" http://127.0.0.1:%PORT%/docs 2>nul

echo.
echo -- 5) Logs recientes --
if exist "%ROOT%\logs\backend_remote_v2.log" (
  "%PYEXE%" -c "import sys;sys.stdout.reconfigure(errors='replace');import pathlib;p=pathlib.Path(r'%ROOT%\logs\backend_remote_v2.log');lines=p.read_text(encoding='utf-8',errors='replace').splitlines();print(chr(10).join(lines[-5:]))"
) else (
  echo Sin logs\backend_remote_v2.log todavia.
)

echo.
echo === FIN DIAGNOSTICO -- ninguna configuracion fue modificada ===
endlocal
exit /b 0
