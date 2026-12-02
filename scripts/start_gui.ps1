# Start LAG GUI (backend + frontend), then open cluster control page.
# Usage:
#   .\scripts\start_gui.ps1
#   .\scripts\start_gui.ps1 -NoBrowser
# Desktop icon (无人机集群验证仿真平台):
#   .\scripts\install_desktop_shortcut.ps1

param(
    [switch]$NoBrowser,
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 3001,
    [int]$TimeoutSec = 90
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$clusterUrl = "http://localhost:${FrontendPort}/battlefield?mode=cluster"
$backendHealth = "http://127.0.0.1:${BackendPort}/health"
$frontendUrl = "http://127.0.0.1:${FrontendPort}/"

function Test-PortOpen([int]$Port) {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $iar = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
        $ok = $iar.AsyncWaitHandle.WaitOne(400)
        if ($ok -and $client.Connected) {
            $client.EndConnect($iar) | Out-Null
            $client.Close()
            return $true
        }
        $client.Close()
    } catch { }
    return $false
}

function Wait-HttpOk([string]$Url, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 500) {
                return $true
            }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

function Resolve-Python {
    $venvPy = Join-Path $root ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) { return $venvPy }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        $resolved = & py -3 -c "import sys; print(sys.executable)" 2>$null
        if ($resolved -and (Test-Path $resolved)) { return $resolved.Trim() }
    }
    throw "Python not found. Install Python or run .\scripts\setup_venv.ps1"
}

Write-Host "LAG root: $root"
Write-Host "Target: $clusterUrl"

if (-not (Test-Path "gui\backend\.env")) {
    Copy-Item "gui\backend\.env.example" "gui\backend\.env"
    Write-Host "Created gui\backend\.env from .env.example"
}

$python = Resolve-Python
Write-Host "Python: $python"

if (Test-PortOpen $BackendPort) {
    Write-Host "Backend already on port $BackendPort, skip start." -ForegroundColor Yellow
} else {
    Write-Host "Starting backend (port $BackendPort)..."
    $backendDir = Join-Path $root "gui\backend"
    $backendCmd = "Set-Location '$backendDir'; & '$python' main.py"
    Start-Process powershell -ArgumentList @(
        "-NoProfile", "-NoExit", "-ExecutionPolicy", "Bypass",
        "-Command", $backendCmd
    ) | Out-Null
}

$npm = Get-Command npm -ErrorAction SilentlyContinue
if (-not $npm) {
    throw "npm not found. Install Node.js first."
}
if (-not (Test-Path "gui\frontend\node_modules")) {
    Write-Host "First run: npm install..." -ForegroundColor Yellow
    Push-Location (Join-Path $root "gui\frontend")
    try { npm install } finally { Pop-Location }
}

if (Test-PortOpen $FrontendPort) {
    Write-Host "Frontend already on port $FrontendPort, skip start." -ForegroundColor Yellow
} else {
    Write-Host "Starting frontend (port $FrontendPort)..."
    $frontendDir = Join-Path $root "gui\frontend"
    $frontendCmd = "Set-Location '$frontendDir'; npm run dev -- --port $FrontendPort --strictPort"
    Start-Process powershell -ArgumentList @(
        "-NoProfile", "-NoExit", "-ExecutionPolicy", "Bypass",
        "-Command", $frontendCmd
    ) | Out-Null
}

Write-Host "Waiting for services (max ${TimeoutSec}s)..."
$beOk = Wait-HttpOk $backendHealth $TimeoutSec
if (-not $beOk) {
    Write-Host "WARN: backend health timeout ($backendHealth); still opening frontend." -ForegroundColor Yellow
} else {
    Write-Host "Backend ready." -ForegroundColor Green
}

$feOk = Wait-HttpOk $frontendUrl $TimeoutSec
if (-not $feOk) {
    throw "Frontend not ready within ${TimeoutSec}s: $frontendUrl"
}
Write-Host "Frontend ready." -ForegroundColor Green

if (-not $NoBrowser) {
    Start-Process $clusterUrl
    Write-Host "Opened browser: $clusterUrl" -ForegroundColor Green
}