<#
.SYNOPSIS
    Inicia backend (uvicorn) y frontend (vite) de BD_MEJORADA en local.
.DESCRIPTION
    No accede a produccion. No cambia WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT.
    No mata procesos ajenos: si un puerto ya esta ocupado por un proceso que
    este script no inicio, se detiene e informa en vez de terminarlo.
#>
[CmdletBinding()]
param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173,
    [switch]$NoReload
)

. "$PSScriptRoot\_common.ps1"
$root = Get-ProjectRoot
$envPath = Join-Path $root '.env'
$logDir = Join-Path $root 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

Write-Host "=== BD_MEJORADA - inicio de desarrollo local ===" -ForegroundColor Cyan
Write-Host "Raiz del proyecto: $root"

# --- Verificaciones previas -------------------------------------------------
$venvPython = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host "ERROR: no existe backend\.venv. Crealo con:" -ForegroundColor Red
    Write-Host "  python -m venv backend\.venv"
    Write-Host "  backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt"
    exit 1
}

$nodeModules = Join-Path $root 'frontend\node_modules'
if (-not (Test-Path -LiteralPath $nodeModules)) {
    Write-Host "ERROR: no existe frontend\node_modules. Instala dependencias con:" -ForegroundColor Red
    Write-Host "  cd frontend; npm install"
    exit 1
}

if (-not (Test-Path -LiteralPath $envPath)) {
    Write-Host "ERROR: no existe .env en la raiz del proyecto. Copia .env.example a .env y completalo." -ForegroundColor Red
    exit 1
}

$writeEnabled = Read-EnvValue -EnvPath $envPath -Key 'WRITE_ENABLED'
$allowReplace = Read-EnvValue -EnvPath $envPath -Key 'ALLOW_ORIGINAL_REPLACEMENT'
Write-Host "WRITE_ENABLED=$writeEnabled  ALLOW_ORIGINAL_REPLACEMENT=$allowReplace"
if ($writeEnabled -ne 'false' -or $allowReplace -ne 'false') {
    Write-Host "ADVERTENCIA: WRITE_ENABLED o ALLOW_ORIGINAL_REPLACEMENT no estan en 'false' en .env -- revisa antes de continuar." -ForegroundColor Yellow
}

# --- Backend -----------------------------------------------------------------
$backendTracked = Get-TrackedProcess -ProjectRoot $root -Name 'backend'
if ($backendTracked) {
    Write-Host "Backend ya en ejecucion (PID $($backendTracked.Id)) -- no se inicia un segundo proceso." -ForegroundColor Yellow
} else {
    $portProc = Get-ProcessOnPort -Port $BackendPort
    if ($portProc) {
        Write-Host "ERROR: el puerto $BackendPort ya esta ocupado por PID $($portProc.Id) ($($portProc.ProcessName)), que no fue iniciado por este script." -ForegroundColor Red
        Write-Host "No se detiene automaticamente. Libera el puerto manualmente o usa -BackendPort <otro>."
        exit 1
    }
    $reloadArgs = if ($NoReload) { @() } else { @('--reload') }
    $backendLog = Join-Path $logDir 'backend.log'
    $backendErrLog = Join-Path $logDir 'backend.err.log'
    $args = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$BackendPort") + $reloadArgs
    try {
        $proc = Start-Process -FilePath $venvPython -ArgumentList $args -WorkingDirectory (Join-Path $root 'backend') `
            -RedirectStandardOutput $backendLog -RedirectStandardError $backendErrLog -WindowStyle Hidden -PassThru -ErrorAction Stop
    } catch {
        Write-Host "ERROR: no se pudo iniciar el backend ($($_.Exception.Message))." -ForegroundColor Red
        exit 1
    }
    if (-not $proc -or -not $proc.Id) {
        Write-Host "ERROR: Start-Process no devolvio un proceso valido para el backend -- no se registra PID." -ForegroundColor Red
        exit 1
    }
    Set-Content -LiteralPath (Get-PidFilePath -ProjectRoot $root -Name 'backend') -Value $proc.Id
    Write-Host "Backend iniciado (PID $($proc.Id)). Log: $backendLog"
}

# --- Frontend ------------------------------------------------------------------
$frontendTracked = Get-TrackedProcess -ProjectRoot $root -Name 'frontend'
if ($frontendTracked) {
    Write-Host "Frontend ya en ejecucion (PID $($frontendTracked.Id)) -- no se inicia un segundo proceso." -ForegroundColor Yellow
} else {
    $portProc = Get-ProcessOnPort -Port $FrontendPort
    if ($portProc) {
        Write-Host "ERROR: el puerto $FrontendPort ya esta ocupado por PID $($portProc.Id) ($($portProc.ProcessName)), que no fue iniciado por este script." -ForegroundColor Red
        Write-Host "No se detiene automaticamente. Libera el puerto manualmente o usa -FrontendPort <otro>."
        exit 1
    }
    $npmCmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $npmCmd) { $npmCmd = Get-Command npm -ErrorAction Stop }
    $frontendLog = Join-Path $logDir 'frontend.log'
    $frontendErrLog = Join-Path $logDir 'frontend.err.log'
    $npmArgs = @('run', 'dev', '--', '--host', '127.0.0.1', '--port', "$FrontendPort")
    try {
        $proc = Start-Process -FilePath $npmCmd.Source -ArgumentList $npmArgs -WorkingDirectory (Join-Path $root 'frontend') `
            -RedirectStandardOutput $frontendLog -RedirectStandardError $frontendErrLog -WindowStyle Hidden -PassThru -ErrorAction Stop
    } catch {
        Write-Host "ERROR: no se pudo iniciar el frontend ($($_.Exception.Message))." -ForegroundColor Red
        exit 1
    }
    if (-not $proc -or -not $proc.Id) {
        Write-Host "ERROR: Start-Process no devolvio un proceso valido para el frontend -- no se registra PID." -ForegroundColor Red
        exit 1
    }
    Set-Content -LiteralPath (Get-PidFilePath -ProjectRoot $root -Name 'frontend') -Value $proc.Id
    Write-Host "Frontend iniciado (PID $($proc.Id)). Log: $frontendLog"
}

Write-Host ""
Write-Host "Backend:  http://127.0.0.1:$BackendPort/docs"
Write-Host "Frontend: http://127.0.0.1:$FrontendPort"
Write-Host "Logs en: $logDir"
Write-Host "Usa scripts\check_status.ps1 para verificar el estado y scripts\stop_development.ps1 para detener."
