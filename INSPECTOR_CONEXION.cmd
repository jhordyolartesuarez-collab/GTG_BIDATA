@echo off
rem GTG.BIDATA - inspector de conexion: backend, cada relay del Funnel, Netlify y Supabase.
rem Solo LEE (rutas de salud). Avisa con un pitido cuando un tramo se cae o vuelve;
rem los cambios quedan en logs\inspector_conexion.log. Cerrar la ventana o Ctrl+C para salir.
setlocal
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PYEXE=%ROOT%\backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo ERROR: no existe backend\.venv. Ver docs\LOCAL_RUN_GUIDE.md.
  pause
  exit /b 1
)
title Inspector de conexion GTG.BIDATA
"%PYEXE%" "%ROOT%\scripts\inspector_conexion.py" %*
pause
