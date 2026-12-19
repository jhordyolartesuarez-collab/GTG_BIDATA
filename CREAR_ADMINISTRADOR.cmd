@echo off
rem BD_MEJORADA - gestion del administrador (scripts\create_admin.py), sin
rem PowerShell. La contrasena SIEMPRE se pide oculta dentro del propio
rem script de Python -- nunca se pasa por argumento ni queda en este .cmd.
rem Uso (subcomando obligatorio, igual que scripts\create_admin.py):
rem   CREAR_ADMINISTRADOR.cmd create --username admin
rem   CREAR_ADMINISTRADOR.cmd status --username admin
rem   CREAR_ADMINISTRADOR.cmd reset-password --username admin
rem   CREAR_ADMINISTRADOR.cmd deactivate --username admin
rem   CREAR_ADMINISTRADOR.cmd activate --username admin
setlocal

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

if not exist "%ROOT%\backend\.venv\Scripts\python.exe" (
  echo ERROR: no existe backend\.venv. Crealo primero ^(ver README.md^).
  exit /b 1
)

echo === BD_MEJORADA - administrador ===
"%ROOT%\backend\.venv\Scripts\python.exe" "%ROOT%\scripts\create_admin.py" %*

endlocal
exit /b %ERRORLEVEL%
