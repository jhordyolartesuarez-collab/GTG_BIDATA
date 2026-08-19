# Funciones compartidas por los scripts operativos de BD_MEJORADA (Etapa 7).
# Se importa con dot-sourcing (". $PSScriptRoot\_common.ps1"); no hace nada por si solo.

function Get-ProjectRoot {
    (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
}

function Read-EnvValue {
    param([string]$EnvPath, [string]$Key)
    if (-not (Test-Path -LiteralPath $EnvPath)) { return $null }
    $line = Get-Content -LiteralPath $EnvPath -Encoding utf8 |
        Where-Object { $_ -match "^\s*$([regex]::Escape($Key))=" } | Select-Object -First 1
    if (-not $line) { return $null }
    return ($line -split '=', 2)[1].Trim()
}

function Get-ProcessOnPort {
    # Devuelve el proceso que escucha en $Port, o $null si el puerto esta libre.
    param([int]$Port)
    $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if (-not $conns) { return $null }
    $procId = ($conns | Select-Object -ExpandProperty OwningProcess -Unique | Select-Object -First 1)
    if (-not $procId) { return $null }
    Get-Process -Id $procId -ErrorAction SilentlyContinue
}

function Get-PidFilePath {
    param([string]$ProjectRoot, [string]$Name)
    Join-Path $ProjectRoot "logs\$Name.pid"
}

function Get-TrackedProcess {
    # Solo devuelve el proceso si el PID guardado por ESTE proyecto sigue vivo.
    # No asume que un PID reciclado por Windows sea "nuestro" proceso mas alla
    # de comprobar que sigue existiendo -- el propio archivo de PID es la
    # unica fuente de "esto lo inicio BD_MEJORADA".
    param([string]$ProjectRoot, [string]$Name)
    $pidFile = Get-PidFilePath -ProjectRoot $ProjectRoot -Name $Name
    if (-not (Test-Path -LiteralPath $pidFile)) { return $null }
    $raw = (Get-Content -LiteralPath $pidFile -Raw -ErrorAction SilentlyContinue)
    if (-not $raw) { return $null }
    $procId = $raw.Trim()
    if (-not $procId) { return $null }
    Get-Process -Id $procId -ErrorAction SilentlyContinue
}

function Get-DescendantProcessIds {
    param([int]$ParentId)
    $result = @()
    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId=$ParentId" -ErrorAction SilentlyContinue
    foreach ($c in $children) {
        $result += [int]$c.ProcessId
        $result += Get-DescendantProcessIds -ParentId $c.ProcessId
    }
    return $result
}

function Stop-TrackedProcessTree {
    # Detiene EXACTAMENTE el PID indicado y sus procesos hijos reales
    # (segun Win32_Process.ParentProcessId) -- nunca procesos ajenos, aunque
    # compartan nombre (p.ej. otro "node.exe" de otro proyecto).
    param([int]$RootId)
    $ids = @($RootId) + (Get-DescendantProcessIds -ParentId $RootId)
    foreach ($procId in $ids) {
        try { Stop-Process -Id $procId -Force -ErrorAction Stop } catch { }
    }
}
