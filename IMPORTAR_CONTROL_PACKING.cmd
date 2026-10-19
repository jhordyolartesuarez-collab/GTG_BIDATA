@echo off
rem GTG.BIDATA - importa el Excel "Control Packing 2026" al dashboard de Control
rem Packing UL (2026-10-19). Arrastra el Excel sobre este archivo, o pasalo como
rem argumento. Solo escribe en la base auxiliar; se puede repetir sin problema.
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Crealo primero ^(ver README.md^).
  exit /b 1
)
if "%~1"=="" (
  echo Arrastra el Excel "Control Packing 2026" sobre este archivo.
  pause
  exit /b 1
)
echo === GTG.BIDATA - importar Control Packing ===
"%PYEXE%" "%ROOT%\backend\scripts\importar_control_packing.py" "%~1"
echo.
pause
endlocal
exit /b 0
