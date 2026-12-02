"""Gate C — validate ClusterSnapshot fields for Web visualization (F-03 search).

Exports final snapshot JSON per search mode for manual / E2E review.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from clustercontrol.clustercontrol.overlay import default_search_overlay
from clustercontrol.clustercontrol.session import SessionRunner
from envs.JSBSim.systems.cluster.snapshot import count_snapshot_entries

DEFAULT_EVIDENCE = ROOT / "docs" / "acceptance_evidence" / "F-03" / "gate_c"

SEARCH_MODES = [
    ("F-03-01", "open_loop"),
    ("F-03-02", "software_closed"),
    ("F-03-03", "human_in_loop"),
]

# cluster_search_acceptance_spec §6.4 / Gate C checklist (search preset)
REQUIRED_TOP = (
    "schema_version",
    "step",
    "scenario",
    "cluster",
    "agents",
    "cluster_metrics",
)
SEARCH_CLUSTER_KEYS = ("preset", "phase", "decision_mode", "flight_mode")
SEARCH_METRIC_KEYS = (
    "coverage",
    "coverage_threshold",
    "targets_tracked",
    "targets_identified",
    "targets_required",
    "gap_cells",
    "gap_ratio",
    "objectives_met",
    "mission_complete",
    "mission_success",
)


def _overlay(mode: str) -> dict:
    overlay = default_search_overlay(red_count=3, blue_count=2)
    overlay["cluster_decision_mode"] = mode
    overlay["formation_locked"] = mode == "open_loop"
    return overlay


def _validate_snapshot(snap: Dict[str, Any], *, mode: str) -> List[str]:
    errors: List[str] = []
    for key in REQUIRED_TOP:
        if key not in snap:
            errors.append(f"missing top-level field: {key}")
    cluster = snap.get("cluster") or {}
    for key in SEARCH_CLUSTER_KEYS:
        if key not in cluster:
            errors.append(f"missing cluster.{key}")
    metrics = snap.get("cluster_metrics") or {}
    for key in SEARCH_METRIC_KEYS:
        if key not in metrics:
            errors.append(f"missing cluster_metrics.{key}")
    if count_snapshot_entries(snap) < 15:
        errors.append("snapshot field count < 15")
    cells = snap.get("coverage_grid_cells") or snap.get("cluster_coverage_grid_cells")
    if not cells:
        errors.append("missing coverage grid cells for 2D overlay")
    mg = snap.get("mission_geometry") or {}
    if not mg.get("search_area"):
        errors.append("missing mission_geometry.search_area")
    if mode == "software_closed" and cluster.get("phase") == "complete":
        if not metrics.get("mission_success"):
            errors.append("complete phase but mission_success is false")
        if metrics.get("objectives_met_step") is None:
            errors.append("missing objectives_met_step at complete")
        if metrics.get("mission_complete_step") is None:
            errors.append("missing mission_complete_step at complete")
    if snap.get("departure_points") is None:
        errors.append("missing departure_points in snapshot")
    return errors


def _run(case_id: str, mode: str, steps: int) -> Dict[str, Any]:
    runner = SessionRunner(
        "3v3/NoWeapon/ClusterSearchUAV",
        "search",
        mode,
        seed=0,
        session_overlay=_overlay(mode),
    )
    runner.start()
    trace_path = runner.trace_path
    try:
        remaining = steps
        last: dict = {}
        while remaining > 0:
            chunk = min(25, remaining)
            snaps = runner.step(chunk)
            last = snaps[-1]
            remaining -= chunk
    finally:
        runner.close()

    errors = _validate_snapshot(last, mode=mode)
    trace_events: List[str] = []
    if trace_path:
        trace_file = Path(trace_path)
        if trace_file.exists():
            import json as _json

            for line in trace_file.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    trace_events.append(str(_json.loads(line).get("t")))
                except _json.JSONDecodeError:
                    pass
        else:
            errors.append(f"trace file missing: {trace_path}")
    else:
        errors.append("session trace_path is empty")
    if mode == "software_closed" and "mission_complete" not in trace_events:
        errors.append("trace missing mission_complete event")
    return {
        "case_id": case_id,
        "mode": mode,
        "steps": steps,
        "field_count": count_snapshot_entries(last),
        "phase": (last.get("cluster") or {}).get("phase"),
        "coverage": (last.get("cluster_metrics") or {}).get("coverage"),
        "trace_path": trace_path,
        "trace_events": trace_events,
        "errors": errors,
        "ok": not errors,
        "snapshot": last,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Cluster matrix Gate C snapshot validation")
    parser.add_argument("--steps", type=int, default=400)
    parser.add_argument("--closed-steps", type=int, default=650)
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE)
    args = parser.parse_args()

    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    report: List[Dict[str, Any]] = []
    failed = 0

    for case_id, mode in SEARCH_MODES:
        steps = args.closed_steps if mode == "software_closed" else args.steps
        print(f"=== Gate C {case_id} mode={mode} steps={steps} ===")
        result = _run(case_id, mode, steps)
        out_dir = args.evidence_dir / case_id
        out_dir.mkdir(parents=True, exist_ok=True)
        snap_path = out_dir / "snapshot_final.json"
        snap_path.write_text(
            json.dumps(result["snapshot"], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        meta = {k: v for k, v in result.items() if k != "snapshot"}
        (out_dir / "gate_c_report.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        if result.get("trace_path"):
            trace_src = Path(result["trace_path"])
            if trace_src.exists():
                (out_dir / "mission.trace.jsonl").write_text(
                    trace_src.read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
        print(json.dumps(meta, ensure_ascii=False))
        report.append(meta)
        if not result["ok"]:
            failed += 1
            for err in result["errors"]:
                print(f"  ERROR: {err}", file=sys.stderr)

    summary_path = args.evidence_dir / "gate_c_summary.json"
    summary_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {summary_path}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
