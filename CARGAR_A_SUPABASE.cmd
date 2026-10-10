@echo off
rem Carga BD_PRODUCTOS (solo lectura del Excel) a Supabase y compara. Pide la clave sin guardarla en disco.
cd /d "%~dp0backend"
set SUPABASE_URL=https://ufexxvbxgulmjevlhufs.supabase.co
for /f "usebackq delims=" %%k in (`powershell -NoProfile -Command "$s=Read-Host 'Pega la service_role key y pulsa Enter' -AsSecureString; [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))"`) do set SUPABASE_SERVICE_KEY=%%k
.venv\Scripts\python.exe scripts\supabase_productos.py cargar
.venv\Scripts\python.exe scripts\supabase_productos.py comparar
echo.
echo Copia la linea "Excel=... diferencias=..." y pegala en el chat.
pause
