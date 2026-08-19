<#
.SYNOPSIS
    Corre la suite de aceptacion local de BD_MEJORADA: pytest, vitest, lint,
    typecheck, build y (opcional) Playwright critico -- con verificacion de
    hash del XLSM/ZK antes y despues.
.DESCRIPTION
    No modifica los Excel originales: solo los lee para calcular su hash.
    No habilita escritura real. Backend y frontend deben poder iniciarse por
    separado (los tests de integracion abren los Excel reales en modo lectura,
    no requieren que start_development.ps1 este corriendo).
#>
[CmdletBinding()]
param(
    [switch]$SkipPlaywright
)

. "$PSScriptRoot\_common.ps1"
$root = Get-ProjectRoot
$reportDir = Join-Path $root 'reports'
New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$logFile = Join-Path $reportDir "acceptance_run_$stamp.log"

function Write-Section {
    param([string]$Title)
    "" | Out-File -FilePath $logFile -Append -Encoding utf8
    "=== $Title ===" | Tee-Object -FilePath $logFile -Append | Write-Host -ForegroundColor Cyan
}

function Get-Hashes {
    param([string]$Label)
    $xlsm = Join-Path $root 'Información de datos técnicos.xlsm'
    $zk = Join-Path $root 'ZK_ORDENAMIENTO.xlsx'
    $hXlsm = (Get-FileHash -LiteralPath $xlsm -Algorithm SHA256).Hash
    $hZk = (Get-FileHash -LiteralPath $zk -Algorithm SHA256).Hash
    "$Label XLSM=$hXlsm" | Tee-Object -FilePath $logFile -Append | Write-Host
    "$Label ZK=$hZk" | Tee-Object -FilePath $logFile -Append | Write-Host
    return @{ xlsm = $hXlsm; zk = $hZk }
}

Write-Host "=== BD_MEJORADA - aceptacion local ===" -ForegroundColor Cyan
Write-Host "Log completo: $logFile"

$before = Get-Hashes -Label 'HASH INICIAL'

Write-Section 'Backend: pytest'
& "$root\backend\.venv\Scripts\python.exe" -m pytest "$root\backend\tests" -v 2>&1 |
    Tee-Object -FilePath $logFile -Append
$backendExit = $LASTEXITCODE

Push-Location (Join-Path $root 'frontend')

Write-Section 'Frontend: vitest'
npm run test 2>&1 | Tee-Object -FilePath $logFile -Append
$vitestExit = $LASTEXITCODE

Write-Section 'Frontend: lint'
npm run lint 2>&1 | Tee-Object -FilePath $logFile -Append
$lintExit = $LASTEXITCODE

Write-Section 'Frontend: typecheck'
npm run typecheck 2>&1 | Tee-Object -FilePath $logFile -Append
$typecheckExit = $LASTEXITCODE

Write-Section 'Frontend: build'
npm run build 2>&1 | Tee-Object -FilePath $logFile -Append
$buildExit = $LASTEXITCODE

$playwrightExit = $null
if (-not $SkipPlaywright) {
    Write-Section 'Frontend: Playwright critico (1 worker)'
    npx playwright test --workers=1 2>&1 | Tee-Object -FilePath $logFile -Append
    $playwrightExit = $LASTEXITCODE
}

Pop-Location

$after = Get-Hashes -Label 'HASH FINAL'

Write-Section 'Resumen'
"Backend pytest    : exit=$backendExit"    | Tee-Object -FilePath $logFile -Append | Write-Host
"Frontend vitest    : exit=$vitestExit"    | Tee-Object -FilePath $logFile -Append | Write-Host
"Frontend lint      : exit=$lintExit"      | Tee-Object -FilePath $logFile -Append | Write-Host
"Frontend typecheck : exit=$typecheckExit" | Tee-Object -FilePath $logFile -Append | Write-Host
"Frontend build     : exit=$buildExit"     | Tee-Object -FilePath $logFile -Append | Write-Host
if ($null -ne $playwrightExit) {
    "Playwright critico : exit=$playwrightExit" | Tee-Object -FilePath $logFile -Append | Write-Host
}

if ($before.xlsm -ne $after.xlsm -or $before.zk -ne $after.zk) {
    Write-Host "ALERTA CRITICA: el hash de un Excel cambio durante la corrida de aceptacion. Deten cualquier otro proceso y revisa antes de continuar." -ForegroundColor Red
    exit 1
}
Write-Host "Hashes de XLSM/ZK identicos antes y despues -- integridad confirmada." -ForegroundColor Green
Write-Host "Log completo: $logFile"
