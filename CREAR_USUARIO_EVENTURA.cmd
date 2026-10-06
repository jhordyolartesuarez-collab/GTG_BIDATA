@echo off
rem GTG.BIDATA - crea el usuario EVENTURA (Fase 3, 2026-10-06; ver
rem docs/USUARIO_EVENTURA.md). Mismo rol que el resto del equipo de calidad
rem (CONTROL_CALIDAD) + permiso funcional AUTORIDAD_CASOS (decision final en
rem los casos de Fotos de fuentes; sin permisos de administracion global).
rem La contrasena es TEMPORAL: se genera aqui, se muestra UNA sola vez en esta
rem ventana y el sistema obliga a cambiarla en el primer ingreso. Se guarda
rem como hash, nunca en texto plano. Si EVENTURA ya existe, no crea otro ni
rem cambia nada.
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Crealo primero ^(ver README.md^).
  exit /b 1
)
if not exist "%ROOT%\.env" (
  echo ERROR: no existe .env en la raiz del proyecto.
  exit /b 1
)
echo === GTG.BIDATA - crear usuario EVENTURA ===
"%PYEXE%" "%ROOT%\backend\scripts\crear_usuario.py" EVENTURA --rol CONTROL_CALIDAD --temporal --permiso AUTORIDAD_CASOS
set "RESULTADO=%ERRORLEVEL%"
echo.
pause
endlocal
exit /b %RESULTADO%
