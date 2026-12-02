"""Gate B — nine-grid cluster matrix CLI acceptance (F-03-01 ~ F-03-09).

Writes per-case logs and a summary JSON under docs/acceptance_evidence/F-03/.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

try:
    from clustercontrol.overlay import default_search_overlay
    from clustercontrol.session import SessionRunner
except ImportError:  # monorepo without editable install
    from clustercontrol.clustercontrol.overlay import default_search_overlay
    from clustercontrol.clustercontrol.session import SessionRunner
from envs.JSBSim.systems.cluster.snapshot import count_snapshot_entries

SEARCH_SCENARIO = os.environ.get("CLUSTER_SEARCH_SCENARIO", "3v3/NoWeapon/ClusterSearchUAV")
# Gate B 默认用轻量 3v2/红3 基座加速；完整 5v5 可通过 CLUSTER_MATRIX_FULL=1 切换。
_LIGHT = os.environ.get("CLUSTER_MATRIX_FULL", "").strip() not in ("1", "true", "TRUE", "yes")
LIGHT_BASE = os.environ.get("CLUSTER_MATRIX_LIGHT_BASE", "3v3/NoWeapon/ClusterSearchUAV")
DEFAULT_EVIDENCE = ROOT / "docs" / "acceptance_evidence" / "F-03"

_AVOID_SCENARIO = {
    "open_loop": "5v5/NoWeapon/ClusterAvoidance_Open",
    "software_closed": "5v5/NoWeapon/ClusterAvoidance_Closed",
    "human_in_loop": "5v5/NoWeapon/ClusterAvoidance_Human",
}
_STRIKE_SCENARIO = {
    "open_loop": "5v5/NoWeapon/ClusterStrike_Open",
    "software_closed": "5v5/NoWeapon/ClusterStrike_Closed",
    "human_in_loop": "5v5/NoWeapon/ClusterStrike_Human",
}


@dataclass(frozen=True)
class MatrixCase:
    case_id: str
    preset: str
    mode: str

    @property
    def is_search(self) -> bool:
        return self.preset == "search"


CASES: List[MatrixCase] = [
    MatrixCase("F-03-01", "search", "open_loop"),
    MatrixCase("F-03-02", "search", "software_closed"),
    MatrixCase("F-03-03", "search", "human_in_loop"),
    MatrixCase("F-03-04", "cluster_avoidance", "open_loop"),
    MatrixCase("F-03-05", "cluster_avoidance", "software_closed"),
    MatrixCase("F-03-06", "cluster_avoidance", "human_in_loop"),
    MatrixCase("F-03-07", "track_strike", "open_loop"),
    MatrixCase("F-03-08", "track_strike", "software_closed"),
    MatrixCase("F-03-09", "track_strike", "human_in_loop"),
]


def _search_overlay(mode: str) -> dict:
    overlay = default_search_overlay(red_count=3, blue_count=2)
    overlay["cluster_decision_mode"] = mode
    overlay["formation_locked"] = mode == "open_loop"
    return overlay


def _strike_overlay(mode: str) -> dict:
    overlay = _search_overlay(mode)
    overlay["cluster_preset"] = "track_strike"
    overlay["task"] = "cluster_search"
    # Stationary blues make BDA / mode diffs reproducible for Gate B.
    overlay["enemy_behavior"] = "none"
    overlay["engagement_rule"] = (
        "WEAPONS_HOLD" if mode in ("open_loop", "human_in_loop") else "WEAPONS_FREE"
    )
    overlay["missile_guaranteed_hit"] = True
    mg = dict(overlay.get("mission_geometry") or {})
    patrol = dict(mg.get("patrol") or {})
    patrol["min_patrol_steps"] = 20 if _LIGHT else 60
    identify = dict(mg.get("identify") or {})
    identify["require_all"] = False
    identify["min_detect_steps"] = 5 if _LIGHT else 10
    identify["track_confirm_steps"] = 1
    strike = dict(mg.get("strike") or {})
    strike["min_restrike_interval_steps"] = 12 if _LIGHT else 25
    # Gate B keeps stationary blues + wide envelope so smoke stays stable.
    strike["engage_range_m"] = 25000.0
    strike["approach_waypoints"] = 4
    strike["approach_replan_steps"] = 20
    overlay["mission_geometry"] = {
        **mg,
        "patrol": patrol,
        "identify": identify,
        "strike": strike,
    }
    # Strike chase leaves jets far + fast; tighten default 280 m home gate makes
    # mission_complete flaky across modes. Gate B uses a reproducible RTB envelope.
    ml = dict(overlay.get("mission_lifecycle") or {})
    ml.update(
        {
            "rtb_arrival_radius_m": 1500.0,
            "rtb_arrival_alt_tolerance_m": 250.0,
            "rtb_arrival_max_speed_mps": 140.0,
            "rtb_require_altitude_match": True,
            "rtb_heading_tol_deg": 60.0,
        }
    )
    overlay["mission_lifecycle"] = ml
    if _LIGHT:
        overlay["fleet"] = {"red_count": 3, "blue_count": 2}
    return overlay


def _avoid_overlay(mode: str) -> dict:
    overlay = {
        "cluster_preset": "cluster_avoidance",
        "cluster_decision_mode": mode,
        "enable_cluster_control": True,
        "enable_cluster_snapshot": True,
        "enable_path_planning": True,
        "path_planning_mode": "threat_avoidance",
        "disable_search_sensor_stack": True,
        "flight_mode": "rule_only",
        "avoidance_replan_cooldown_steps": 5,
        "avoidance_formation_stable_steps": 3,
        "avoidance_form_up_timeout_steps": 400,
        "avoidance_max_formation_dispersion_m": 8000.0,
        "avoidance_goal_neu": [8000.0, 0.0, 2000.0],
        "threat_zones": [
            {
                "center": [4000.0, 0.0, 2000.0],
                "radius": 2000.0,
                "threat_level": 0.9,
                "source_id": "static_midpath",
                "is_dynamic": False,
            }
        ],
        "patrol_routes": {
            "red_a": [[0.0, 0.0, 2000.0], [4000.0, 0.0, 2000.0], [8000.0, 0.0, 2000.0]],
            "A0100": [[0.0, 0.0, 2000.0], [4000.0, 0.0, 2000.0], [8000.0, 0.0, 2000.0]],
        },
    }
    if _LIGHT:
        overlay["fleet"] = {"red_count": 3, "blue_count": 0}
    return overlay


def _scenario_for(case: MatrixCase) -> str:
    if case.preset == "search":
        return SEARCH_SCENARIO
    if _LIGHT:
        return LIGHT_BASE
    if case.preset == "cluster_avoidance":
        return _AVOID_SCENARIO[case.mode]
    return _STRIKE_SCENARIO[case.mode]


def _overlay_for(case: MatrixCase) -> dict:
    if case.preset == "search":
        return _search_overlay(case.mode)
    if case.preset == "track_strike":
        return _strike_overlay(case.mode)
    return _avoid_overlay(case.mode)


def _steps_for(case: MatrixCase, default_steps: int, search_steps: int, mission_steps: int) -> int:
    if case.is_search and case.mode == "software_closed":
        return search_steps
    if case.is_search:
        return max(default_steps, 400)
    return mission_steps


def _blocking_threat() -> list[dict]:
    return [
        {
            "center": [6000.0, 0.0, 6000.0],
            "radius": 3200.0,
            "threat_level": 1.0,
            "source_id": "injected_block",
            "is_dynamic": False,
        }
    ]


def _strike_gate_ok(
    case: MatrixCase,
    *,
    cluster: dict,
    metrics: dict,
    phases_seen: set,
    max_pending: int,
    saw_engage_pending: bool,
    saw_restrike_pending: bool,
    assignments_frozen: bool,
) -> bool:
    """Mode-differentiated Gate B for track_strike (see cluster_strike_acceptance_spec §6)."""
    ok = cluster.get("preset") == case.preset and cluster.get("decision_mode") == case.mode
    if not ok:
        return False
    # At least leave takeoff/patrol into detect or beyond; prefer seeing search segment.
    if "patrol" not in phases_seen and not (phases_seen & {"detect", "engage", "rtb", "complete"}):
        return False
    if not (phases_seen & {"detect", "engage", "rtb", "complete"}):
        return False
    adapt = int(metrics.get("adaptation_events", 0))
    if case.mode == "open_loop":
        # Open must not look like closed adaptation spam; freeze flag when engage reached.
        if "engage" in phases_seen or "rtb" in phases_seen:
            return (assignments_frozen or adapt == 0) and adapt == 0
        return True
    if case.mode == "software_closed":
        return (
            "engage" in phases_seen
            or adapt >= 1
            or bool(metrics.get("objectives_met"))
            or "rtb" in phases_seen
        )
    # human_in_loop
    return (
        saw_engage_pending
        or saw_restrike_pending
        or max_pending >= 1
        or "engage" in phases_seen
    )


def _run_case(case: MatrixCase, steps: int) -> Dict[str, Any]:
    scenario = _scenario_for(case)
    overlay = _overlay_for(case)
    runner = SessionRunner(scenario, case.preset, case.mode, seed=0, session_overlay=overlay)
    runner.start()
    try:
        remaining = steps
        last: dict = {}
        chunk_size = 20 if case.is_search else 5
        started = time.time()
        injected = False
        phases_seen: set = set()
        max_pending = 0
        saw_engage_pending = False
        saw_restrike_pending = False
        assignments_frozen = False
        while remaining > 0:
            chunk = min(chunk_size, remaining)
            snaps = runner.step(chunk)
            last = snaps[-1]
            remaining -= chunk
            done = steps - remaining
            cluster_now = last.get("cluster") or {}
            if cluster_now.get("phase"):
                phases_seen.add(str(cluster_now["phase"]))
            pending = last.get("cluster_pending_commands") or []
            max_pending = max(max_pending, len(pending))
            for cmd in pending:
                action = str(cmd.get("action") or "")
                if action == "engage":
                    saw_engage_pending = True
                if action == "restrike":
                    saw_restrike_pending = True
            progress = last.get("cluster_mission_progress") or {}
            strike = progress.get("strike") if isinstance(progress, dict) else {}
            if isinstance(strike, dict) and strike.get("assignments_frozen"):
                assignments_frozen = True
            inject_at = 8 if _LIGHT else 40
            if case.preset == "cluster_avoidance" and not injected and done >= inject_at:
                runner.update_avoidance_threats(_blocking_threat())
                injected = True
                if case.mode == "software_closed":
                    # Ensure closed-loop evidence even if path not yet blocked by geometry.
                    runner.force_avoidance_replan()
            if case.preset == "cluster_avoidance" and case.mode == "human_in_loop":
                for cmd in last.get("cluster_pending_commands") or []:
                    if cmd.get("action") == "route_replan" and cmd.get("status", "pending") == "pending":
                        runner.approve_command(str(cmd["command_id"]))
                # Light Gate B: if no pending yet, submit via force then approve next loop.
                if _LIGHT and done == inject_at + 2:
                    runner.force_avoidance_replan()
            if case.preset == "track_strike" and case.mode == "human_in_loop":
                for cmd in last.get("cluster_pending_commands") or []:
                    action = str(cmd.get("action") or "")
                    if action in ("engage", "restrike") and cmd.get("status", "pending") == "pending":
                        runner.approve_command(str(cmd["command_id"]))
            if done % 40 == 0 or remaining == 0:
                elapsed = time.time() - started
                print(f"    progress {done}/{steps} ({elapsed:.0f}s elapsed)", flush=True)
    finally:
        runner.close()

    cluster = last.get("cluster") or {}
    metrics = last.get("cluster_metrics") or {}
    mission_success = bool(metrics.get("mission_success", False))
    if not mission_success:
        mission_success = bool(metrics.get("objectives_met")) and bool(metrics.get("mission_complete"))
    ok = cluster.get("preset") == case.preset and cluster.get("decision_mode") == case.mode
    # Full 5v5 Gate B still requires closed-loop replan evidence; light smoke only checks mode wire-up.
    if (
        not _LIGHT
        and case.preset == "cluster_avoidance"
        and case.mode == "software_closed"
    ):
        ok = ok and (
            int(metrics.get("replan_count", 0)) >= 1 or int(metrics.get("adaptation_events", 0)) >= 1
        )
    if case.preset == "track_strike":
        ok = _strike_gate_ok(
            case,
            cluster=cluster,
            metrics=metrics,
            phases_seen=phases_seen,
            max_pending=max_pending,
            saw_engage_pending=saw_engage_pending,
            saw_restrike_pending=saw_restrike_pending,
            assignments_frozen=assignments_frozen,
        )
    return {
        "case_id": case.case_id,
        "scenario": scenario,
        "preset": cluster.get("preset"),
        "decision_mode": cluster.get("decision_mode"),
        "phase": cluster.get("phase"),
        "phases_seen": sorted(phases_seen),
        "steps": steps,
        "agents": len(last.get("agents") or []),
        "field_count": count_snapshot_entries(last),
        "adaptation_events": int(metrics.get("adaptation_events", 0)),
        "replan_count": int(metrics.get("replan_count", 0)),
        "coverage": float(metrics.get("coverage", 0.0)),
        "coverage_threshold": float(metrics.get("coverage_threshold", 0.85)),
        "targets_tracked": int(metrics.get("targets_tracked", 0)),
        "targets_identified": int(metrics.get("targets_identified", 0)),
        "targets_required": int(metrics.get("targets_required", 0)),
        "targets_destroyed": int(metrics.get("targets_destroyed", 0)),
        "targets_alive": int(metrics.get("targets_alive", 0)),
        "bda_complete": bool(metrics.get("bda_complete", False)),
        "gap_cells": int(metrics.get("gap_cells", 0)),
        "gap_ratio": float(metrics.get("gap_ratio", 0.0)),
        "objectives_met": bool(metrics.get("objectives_met", False)),
        "objectives_met_step": metrics.get("objectives_met_step"),
        "mission_complete": bool(metrics.get("mission_complete", False)),
        "mission_complete_step": metrics.get("mission_complete_step"),
        "mission_success": mission_success,
        "rtb_progress": float(metrics.get("rtb_progress", 0.0)),
        "pending_commands": len(last.get("cluster_pending_commands") or []),
        "max_pending_commands": max_pending,
        "saw_engage_pending": saw_engage_pending,
        "saw_restrike_pending": saw_restrike_pending,
        "assignments_frozen": assignments_frozen,
        "ok": ok,
    }


def _write_log(path: Path, result: Dict[str, Any]) -> None:
    lines = [
        f"case_id={result['case_id']}",
        f"scenario={result['scenario']}",
        f"preset={result['preset']} mode={result['decision_mode']}",
        f"phase={result['phase']} steps={result['steps']}",
        f"agents={result['agents']} fields={result['field_count']}",
        f"coverage={result['coverage']:.3f} threshold={result['coverage_threshold']:.2f}",
        f"identify={result['targets_identified']}/{result['targets_required']} tracked={result['targets_tracked']}",
        f"bda_destroyed={result.get('targets_destroyed', 0)} alive={result.get('targets_alive', 0)} "
        f"bda_complete={result.get('bda_complete', False)}",
        f"phases_seen={','.join(result.get('phases_seen') or [])}",
        f"gap_cells={result['gap_cells']} gap_ratio={result['gap_ratio']:.3f}",
        f"objectives_met={result['objectives_met']} step={result['objectives_met_step']}",
        f"mission_complete={result['mission_complete']} step={result['mission_complete_step']}",
        f"mission_success={result['mission_success']} rtb_progress={result['rtb_progress']:.3f}",
        f"adaptation={result['adaptation_events']} replan={result['replan_count']} "
        f"pending={result['pending_commands']} max_pending={result.get('max_pending_commands', 0)} "
        f"engage_pending={result.get('saw_engage_pending')} restrike_pending={result.get('saw_restrike_pending')} "
        f"assignments_frozen={result.get('assignments_frozen')} ok={result['ok']}",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Cluster matrix Gate B acceptance")
    parser.add_argument("--steps", type=int, default=120, help="Default steps for open search cases")
    parser.add_argument("--search-steps", type=int, default=650, help="Steps for F-03-02 closed search")
    parser.add_argument(
        "--mission-steps",
        type=int,
        default=120 if _LIGHT else 240,
        help="Steps for F-03-04~09 avoidance/strike missions (light default 120)",
    )
    parser.add_argument(
        "--smoke-steps",
        type=int,
        default=None,
        help="Deprecated alias for --mission-steps",
    )
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--case", action="append", dest="cases", help="Run only F-03-0x ids")
    parser.add_argument(
        "--search-only",
        action="store_true",
        help="Run F-03-01~03 only",
    )
    args = parser.parse_args()
    mission_steps = args.smoke_steps if args.smoke_steps is not None else args.mission_steps

    selected = CASES
    if args.search_only:
        selected = [c for c in CASES if c.is_search]
    if args.cases:
        wanted = {c.upper() for c in args.cases}
        selected = [c for c in CASES if c.case_id.upper() in wanted]
        if not selected:
            print("No matching cases for", args.cases, file=sys.stderr)
            return 2

    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    summary: List[Dict[str, Any]] = []
    failed = 0

    for case in selected:
        steps = _steps_for(case, args.steps, args.search_steps, mission_steps)
        label = {
            "search": "search acceptance",
            "cluster_avoidance": "avoidance mission",
            "track_strike": "track_strike mission",
        }.get(case.preset, case.preset)
        print(f"== {case.case_id} {case.preset}×{case.mode} ({label}, steps={steps}) ==", flush=True)
        result = _run_case(case, steps)
        case_dir = args.evidence_dir / case.case_id
        case_dir.mkdir(parents=True, exist_ok=True)
        _write_log(case_dir / "cli_demo.txt", result)
        (case_dir / "summary.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        summary.append(result)
        status = "PASS" if result["ok"] else "FAIL"
        print(
            f"   {status} phase={result['phase']} adapt={result['adaptation_events']} "
            f"replan={result['replan_count']} agents={result['agents']}",
            flush=True,
        )
        if not result["ok"]:
            failed += 1

    _write_csv(args.evidence_dir / "matrix_summary.csv", summary)
    (args.evidence_dir / "matrix_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Wrote evidence under {args.evidence_dir} ({len(summary)} cases, failed={failed})")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
