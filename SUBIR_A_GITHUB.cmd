@echo off
rem ============================================================================
rem GTG.BIDATA - SUBIR A GITHUB (respaldo en repositorio privado)
rem ============================================================================
rem Sube solo lo COMMITEADO (nunca el XLSM, el ZK, la base auxiliar ni .env,
rem que no estan en git). Cambios sin commitear se quedan en esta PC.
rem Primera vez: pide la URL del repo privado vacio creado en github.com.
rem Siguientes veces: solo sube lo nuevo.
rem ============================================================================
setlocal
cd /d "%~dp0"

git remote get-url origin >nul 2>&1
if errorlevel 1 (
    echo Pega la URL del repo privado ^(ej. https://github.com/USUARIO/gtg-bidata.git^):
    set /p "URL="
    call git remote add origin "%%URL%%"
    if errorlevel 1 goto :error
)

echo.
echo Subiendo a:
git remote get-url origin
git push -u origin master
if errorlevel 1 goto :error

echo.
echo Listo: GitHub quedo al dia con los commits de esta PC.
pause
exit /b 0

:error
echo.
echo ERROR: no se pudo subir. Revisa la URL o el inicio de sesion de GitHub.
pause
exit /b 1
