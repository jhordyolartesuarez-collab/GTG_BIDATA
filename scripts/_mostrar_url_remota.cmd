@echo off
rem Muestra la URL publica si el acceso remoto esta activo. Solo lectura, no cambia nada.
rem Con TAILSCALE_FUNNEL=false en .env (2026-11-07) la entrada publica es el Cloudflare Tunnel
rem (Netlify -> api.gtgbidata.org -> 127.0.0.1:8000): se confirma pidiendo /api/health/live por
rem esa URL, igual que INICIAR_GTG_BIDATA_REMOTO.cmd. Antes se miraba solo Funnel y el remoto
rem salia "no activo" aunque Cloudflare respondia.
rem Si no, reutiliza scripts\tailscale_remote_helper.py (subcomando `funnel-status`, que
rem imprime "OFF" o "ON https://<host>"), unica fuente de verdad para la salida de Tailscale.
setlocal enabledelayedexpansion
set "ROOT=%~dp0.."
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
set "HELPER=%ROOT%\scripts\tailscale_remote_helper.py"
set "TMPF=%TEMP%\gtg_url_remota.txt"

findstr /R /C:"^TAILSCALE_FUNNEL=false" "%ROOT%\.env" >nul 2>&1
if not errorlevel 1 goto :cloudflare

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

:cloudflare
set "URL_CF=https://gtg-bidata.netlify.app"
set "CODE="
rem -m 30: el proxy de Netlify puede tardar ~26 s en frio.
curl -s -o nul -m 30 -w "%%{http_code}" "%URL_CF%/api/health/live" > "%TMPF%" 2>nul
set /p CODE=<"%TMPF%"
del "%TMPF%" >nul 2>&1
if "!CODE!"=="200" (
  echo   Remoto : %URL_CF% ^(Cloudflare Tunnel, responde^)
) else (
  echo   Remoto : %URL_CF% ^(Cloudflare Tunnel, SIN respuesta todavia, codigo !CODE!^)
)
endlocal
exit /b 0
