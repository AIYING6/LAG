# Fast cluster search acceptance — no JSBSim physics (seconds, not minutes).
# Slow integration: .\scripts\slow_integration.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
pytest clustercontrol/tests/test_search_acceptance_offline.py `
    clustercontrol/tests/test_search_coverage.py `
    clustercontrol/tests/test_search_gap.py `
    clustercontrol/tests/test_search_identify.py `
    clustercontrol/tests/test_overlay.py `
    clustercontrol/tests/test_formation_service.py `
    clustercontrol/tests/test_coordinator_gap.py `
    tests/test_lag_snapshot_ws_adapter.py `
    -q
