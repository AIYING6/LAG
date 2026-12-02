# Three-tier regression gate for LAG simulation maintenance (no cluster orchestration).
# Usage:
#   .\scripts\smoke_regression.ps1              # quick (~15-30 min)
#   .\scripts\smoke_regression.ps1 -Tier subsystems
#   .\scripts\smoke_regression.ps1 -Tier full
param(
    [ValidateSet("quick", "subsystems", "full")]
    [string]$Tier = "quick"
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
    throw "No python found. Run .\scripts\setup_venv.ps1 first."
}

function Invoke-Pytest {
    param([string[]]$PytestArgs)
    Write-Host ""
    Write-Host (">> $python -m pytest " + ($PytestArgs -join " ")) -ForegroundColor Cyan
    & $python -m pytest @PytestArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

switch ($Tier) {
    "quick" {
        Invoke-Pytest @(
            "tests/test_scheduler.py",
            "tests/test_system_configs.py",
            "tests/test_weapon_system.py",
            "tests/test_defect_fixes.py",
            "tests/test_subsystems_integration.py",
            "tests/test_assessment_integration.py",
            "tests/test_benchmark_metrics.py",
            "tests/test_cluster_snapshot.py",
            "-q"
        )
    }
    "subsystems" {
        Invoke-Pytest @(
            "tests/test_perception_measurement.py",
            "tests/test_sensor_fusion.py",
            "tests/test_perception_phase3.py",
            "tests/test_perception_integration.py",
            "tests/test_communication_phase1.py",
            "tests/test_communication_phase2.py",
            "tests/test_communication_phase3.py",
            "tests/test_communication_message_events.py",
            "tests/test_command_phase1.py",
            "tests/test_command_phase2.py",
            "tests/test_command_phase3.py",
            "tests/test_command_decision.py",
            "tests/test_path_planning.py",
            "tests/test_coordination.py",
            "tests/test_formation_system.py",
            "tests/test_threat_assessment.py",
            "tests/test_battlefield_assessment.py",
            "tests/test_combat_effectiveness.py",
            "-q",
            "-k", "not test_3v3_comm_acceptance_reset_step"
        )
    }
    "full" {
        Invoke-Pytest @(
            "tests/",
            "-q",
            "-k", "not test_3v3_comm_acceptance_reset_step"
        )
    }
}

Write-Host ""
Write-Host "Regression tier '$Tier' passed." -ForegroundColor Green
