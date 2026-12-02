# Search mission smoke — trace must contain objectives_met + mission_complete
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..

$env:SEARCH_MISSION_TRACE = "1"
if (-not $env:SEARCH_MISSION_TRACE_DIR) {
    $env:SEARCH_MISSION_TRACE_DIR = Join-Path $PWD "logs\search_mission"
}

Write-Host "Search smoke: trace dir = $env:SEARCH_MISSION_TRACE_DIR"

python -c @"
import json
import sys
from pathlib import Path

from clustercontrol.overlay import DEFAULT_SEARCH_OPERATIONAL_BBOX, default_search_overlay
from clustercontrol.session import SessionRunner

overlay = default_search_overlay(red_count=3, blue_count=2)
overlay['operational_bbox'] = dict(DEFAULT_SEARCH_OPERATIONAL_BBOX)
runner = SessionRunner(
    '3v3/NoWeapon/ClusterSearchUAV',
    preset='search',
    decision_mode='software_closed',
    session_overlay=overlay,
    seed=0,
)
runner.start()
try:
    for _ in range(300):
        if runner.is_mission_finished():
            break
        runner.step(10)
finally:
    runner.close()

path = runner.trace_path
print(f'trace={path}')
if not path or not Path(path).exists():
    print('FAIL: trace file missing', file=sys.stderr)
    sys.exit(1)

events = {json.loads(line).get('t') for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()}
required = {'session_start', 'objectives_met', 'mission_complete', 'session_end'}
missing = required - events
if missing:
    print(f'FAIL: trace missing events: {sorted(missing)}', file=sys.stderr)
    sys.exit(1)
print('OK: trace lifecycle complete')
"@

if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "OK — logs/search_mission/*.trace.jsonl"
