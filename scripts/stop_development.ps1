<#
.SYNOPSIS
    Detiene backend y frontend de BD_MEJORADA iniciados por start_development.ps1.
.DESCRIPTION
    Solo detiene los PID registrados en logs\backend.pid / logs\frontend.pid y
    sus procesos hijos reales -- nunca procesos ajenos, aunque compartan
    nombre (otro "python.exe" o "node.exe" de otro proyecto).
#>
[CmdletBinding()]
param()

. "$PSScriptRoot\_common.ps1"
$root = Get-ProjectRoot
Write-Host "=== BD_MEJORADA - detener desarrollo local ===" -ForegroundColor Cyan

foreach ($name in @('backend', 'frontend')) {
    $pidFile = Get-PidFilePath -ProjectRoot $root -Name $name
    if (-not (Test-Path -LiteralPath $pidFile)) {
        Write-Host "$name : sin PID registrado (no fue iniciado por este script, o ya se detuvo)." -ForegroundColor Yellow
        continue
    }
    $procId = (Get-Content -LiteralPath $pidFile -Raw).Trim()
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if (-not $proc) {
        Write-Host "$name : el proceso (PID $procId) ya no existe. Se limpia el archivo de PID."
        Remove-Item -LiteralPath $pidFile -Force
        continue
    }
    Write-Host "Deteniendo $name (PID $procId) y sus procesos hijos..."
    Stop-TrackedProcessTree -RootId $procId
    Remove-Item -LiteralPath $pidFile -Force
    Write-Host "$name detenido." -ForegroundColor Green
}

Write-Host "Listo. Solo se detuvieron los PID registrados por BD_MEJORADA y sus procesos hijos."
