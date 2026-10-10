@echo off
rem Mueve el XLSM y el ZK de la carpeta compartida a C:\GTG_BIDATA_DATOS (local del servidor).
rem Detiene el backend, copia con verificacion SHA-256, reescribe el .env (con respaldo) y lo vuelve a iniciar.
rem Los originales de la red NO se tocan. Si algo falla se restaura el .env y se inicia igual con lo de antes.
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
echo === Mover datos a local ===
echo No guardes cambios en la app hasta que termine.
call "%ROOT%\DETENER_GTG_BIDATA_REMOTO.cmd"
"%ROOT%\backend\.venv\Scripts\python.exe" "%ROOT%\scripts\mover_datos_a_local.py"
set RC=%ERRORLEVEL%
call "%ROOT%\INICIAR_GTG_BIDATA_REMOTO.cmd"
echo.
if %RC% NEQ 0 (echo FALLO el movimiento ^(codigo %RC%^). El sistema arranco con la configuracion anterior.) else (echo OK. Copia aqui el resultado y pegalo en el chat.)
pause
