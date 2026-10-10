@echo off
rem Prueba de equivalencia Excel <-> Supabase (solo lectura en ambos). Pide la clave sin guardarla en disco.
cd /d "%~dp0backend"
set SUPABASE_URL=https://ufexxvbxgulmjevlhufs.supabase.co
for /f "usebackq delims=" %%k in (`powershell -NoProfile -Command "$s=Read-Host 'Pega la service_role key y pulsa Enter' -AsSecureString; [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))"`) do set SUPABASE_SERVICE_KEY=%%k
.venv\Scripts\python.exe -m pytest tests\test_supabase_reader.py -q
echo.
echo Copia las ultimas lineas (passed / failed) y pegalas en el chat.
pause
