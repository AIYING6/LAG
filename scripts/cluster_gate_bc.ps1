# Gate B + Gate C cluster search acceptance (F-03-01 ~ F-03-03)
param(
    [int]$Steps = 120,
    [int]$SearchSteps = 650,
    [int]$SmokeSteps = 10,
    [int]$GateCSteps = 400,
    [string]$EvidenceDir = "docs/acceptance_evidence/F-03",
    [switch]$FullNineGrid
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

Write-Host "=== Fast offline (Gate A subset) ==="
& "$PSScriptRoot\fast_acceptance.ps1"

if ($FullNineGrid) {
    Write-Host "=== Gate B: CLI nine-grid (F-03-01~09; 04~09 smoke ~5 min each, not hung) ==="
} else {
    Write-Host "=== Gate B: CLI search x3 (F-03-01~03) ==="
}
$gateBArgs = @(
    "scripts/demo/cluster_matrix_acceptance.py",
    "--steps", $Steps,
    "--search-steps", $SearchSteps,
    "--smoke-steps", $SmokeSteps,
    "--evidence-dir", $EvidenceDir
)
if (-not $FullNineGrid) {
    $gateBArgs += "--search-only"
}
python @gateBArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "=== Gate C: Web snapshot fields (search x3) ==="
python scripts/demo/cluster_matrix_gate_c.py `
    --steps $GateCSteps `
    --closed-steps $SearchSteps `
    --evidence-dir "$EvidenceDir/gate_c"
exit $LASTEXITCODE
