# Run a command with project .venv Python (CUDA torch when installed via setup_venv.ps1 -Train).
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Args
)

$ErrorActionPreference = "Stop"
$env:PYTHONNOUSERSITE = "1"
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (Test-Path $venvPython) {
    $python = $venvPython
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $python = "python"
} else {
    throw "No python found. Run .\scripts\setup_venv.ps1 -Train first."
}

try {
    & $python -c "import torch" 2>$null
    if ($LASTEXITCODE -ne 0) { throw "torch missing" }
} catch {
    throw "torch not installed. Run .\scripts\setup_venv.ps1 -Train (CUDA auto-detected)."
}

& $python @Args
exit $LASTEXITCODE
