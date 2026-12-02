# Slow JSBSim integration tests (minutes). Clears default "not slow" filter.
# PowerShell: quote -m "slow" — bare -m slow may be parsed as a file path.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
pytest tests/test_cluster_matrix.py -o "addopts=" -m "slow" -v
