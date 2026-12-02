# Cluster matrix Gate B — preset × mode (F-03-01 ~ F-03-09)
param(
    [int]$Steps = 120,
    [int]$SearchSteps = 650,
    [string]$EvidenceDir = "docs/acceptance_evidence/F-03",
    [string[]]$Case = @()
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent)

pip install -e ./clustercontrol -q | Out-Null

$gateBArgs = @(
    "scripts/demo/cluster_matrix_acceptance.py",
    "--steps", $Steps,
    "--search-steps", $SearchSteps,
    "--evidence-dir", $EvidenceDir
)
foreach ($id in $Case) {
    $gateBArgs += @("--case", $id)
}

python @gateBArgs
exit $LASTEXITCODE
