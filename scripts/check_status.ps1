<#
.SYNOPSIS
    Muestra el estado operativo de BD_MEJORADA: procesos, puertos, health HTTP,
    configuracion de escritura y ultimas lineas de log.
.PARAMETER Tail
    Cuantas lineas finales de cada log mostrar (por defecto 20, no cientos).
#>
[CmdletBinding()]
param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173,
    [int]$Tail = 20
)

. "$PSScriptRoot\_common.ps1"
$root = Get-ProjectRoot
$envPath = Join-Path $root '.env'
$logDir = Join-Path $root 'logs'

Write-Host "=== BD_MEJORADA - estado ===" -ForegroundColor Cyan

function Show-ProcessStatus {
    param([string]$Name, [int]$Port)
    $pidFile = Get-PidFilePath -ProjectRoot $root -Name $Name
    $trackedId = $null
    if (Test-Path -LiteralPath $pidFile) { $trackedId = (Get-Content -LiteralPath $pidFile -Raw).Trim() }
    $proc = if ($trackedId) { Get-Process -Id $trackedId -ErrorAction SilentlyContinue } else { $null }
    $portProc = Get-ProcessOnPort -Port $Port

    Write-Host ""
    Write-Host "-- $Name --"
    if ($proc) {
        Write-Host "  Proceso: EN EJECUCION (PID $($proc.Id), $($proc.ProcessName))" -ForegroundColor Green
    } else {
        Write-Host "  Proceso: NO EN EJECUCION (sin PID registrado, o ya se detuvo)" -ForegroundColor Yellow
    }
    if ($portProc) {
        $coincide = ($trackedId -and ($portProc.Id -eq [int]$trackedId))
        $marca = if ($coincide) { '(coincide con el PID registrado)' } else { '(NO coincide con el PID registrado -- puede ser otro proceso)' }
        Write-Host "  Puerto $Port : OCUPADO por PID $($portProc.Id) $marca"
    } else {
        Write-Host "  Puerto $Port : libre"
    }
}

Show-ProcessStatus -Name 'backend' -Port $BackendPort
Show-ProcessStatus -Name 'frontend' -Port $FrontendPort

Write-Host ""
Write-Host "-- Configuracion de escritura (.env) --"
foreach ($key in @('WRITE_ENABLED', 'ALLOW_ORIGINAL_REPLACEMENT', 'DRY_RUN', 'APP_ENV', 'AUTH_ENABLED')) {
    Write-Host "  $key = $(Read-EnvValue -EnvPath $envPath -Key $key)"
}

Write-Host ""
Write-Host "-- Health check HTTP --"
try {
    $resp = Invoke-RestMethod -Uri "http://127.0.0.1:$BackendPort/" -TimeoutSec 3
    Write-Host "  Backend responde: $($resp.servicio) - modo $($resp.modo)" -ForegroundColor Green
} catch {
    Write-Host "  Backend no responde en http://127.0.0.1:$BackendPort/ ($($_.Exception.Message))" -ForegroundColor Yellow
}
try {
    $null = Invoke-WebRequest -Uri "http://127.0.0.1:$FrontendPort/" -TimeoutSec 3 -UseBasicParsing
    Write-Host "  Frontend responde en http://127.0.0.1:$FrontendPort/" -ForegroundColor Green
} catch {
    Write-Host "  Frontend no responde en http://127.0.0.1:$FrontendPort/ ($($_.Exception.Message))" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "-- Ultimas $Tail lineas de logs --"
foreach ($logName in @('backend.log', 'backend.err.log', 'frontend.log', 'frontend.err.log')) {
    $p = Join-Path $logDir $logName
    if (Test-Path -LiteralPath $p) {
        Write-Host ""
        Write-Host "  [$logName]" -ForegroundColor DarkCyan
        Get-Content -LiteralPath $p -Tail $Tail | ForEach-Object { Write-Host "    $_" }
    }
}
Write-Host ""
Write-Host "Rutas de logs completos: $logDir"
