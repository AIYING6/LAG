# Create or refresh project .venv and install dependencies.
# Usage:
#   .\scripts\setup_venv.ps1                    # simulation + tests only
#   .\scripts\setup_venv.ps1 -Train             # + train deps + CUDA torch (auto)
#   .\scripts\setup_venv.ps1 -Train -Cpu        # CPU torch instead
#   .\scripts\setup_venv.ps1 -Train -CudaIndex cu124
param(
    [switch]$Train,
    [switch]$Cpu,
    [string]$CudaIndex = "cu124"
)

$ErrorActionPreference = "Stop"
$env:PYTHONNOUSERSITE = "1"
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
$venvPip = Join-Path $repoRoot ".venv\Scripts\pip.exe"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "python not found on PATH"
}

$needCreate = (-not (Test-Path $venvPython)) -or (-not (Test-Path $venvPip))
if ($needCreate) {
    Write-Host "Creating .venv ..." -ForegroundColor Yellow
    if (Test-Path ".venv") {
        Remove-Item -Recurse -Force ".venv"
    }
    python -m venv .venv
}

if (-not (Test-Path $venvPip)) {
    throw ".venv is incomplete (missing pip). Delete .venv and rerun this script."
}

function Test-NvidiaGpu {
    if (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
        return $false
    }
    & nvidia-smi 1>$null 2>$null
    return $LASTEXITCODE -eq 0
}

function Install-Torch {
    param([bool]$UseCuda)

    if ($UseCuda) {
        $index = "https://download.pytorch.org/whl/$CudaIndex"
        Write-Host "Installing PyTorch (CUDA $CudaIndex) from $index ..." -ForegroundColor Cyan
        & $venvPip install torch torchvision torchaudio --index-url $index
    } else {
        Write-Host "Installing PyTorch (CPU) ..." -ForegroundColor Cyan
        & $venvPip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
    }
}

Write-Host "Upgrading pip ..." -ForegroundColor Cyan
& $venvPython -m pip install --upgrade pip

Write-Host "Installing requirements.txt ..." -ForegroundColor Cyan
& $venvPip install -r requirements.txt

if ($Train) {
    Write-Host "Installing requirements-train.txt ..." -ForegroundColor Cyan
    & $venvPip install -r requirements-train.txt

    $useCuda = (-not $Cpu) -and (Test-NvidiaGpu)
    if (-not $Cpu -and -not $useCuda) {
        Write-Host "No NVIDIA GPU detected; falling back to CPU torch." -ForegroundColor Yellow
    }
    Install-Torch -UseCuda $useCuda
}

Write-Host ""
Write-Host "Verifying imports ..." -ForegroundColor Cyan
& $venvPython -c "import gymnasium, jsbsim, pymap3d, numpy, yaml, pytest; print('simulation deps OK')"

if ($Train) {
    & $venvPython -c @"
import torch
print('torch', torch.__version__)
print('cuda_available', torch.cuda.is_available())
if torch.cuda.is_available():
    print('cuda_device', torch.cuda.get_device_name(0))
"@
}

Write-Host ""
Write-Host "Done. Activate with: .\.venv\Scripts\Activate.ps1" -ForegroundColor Green
Write-Host "Regression: .\scripts\smoke_regression.ps1" -ForegroundColor Green
