"""SessionRunner detection-info payload matches Web API schema."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "gui" / "backend" / "app" / "services" / "lag_session_cluster_runner.py"


def _load_runner_helpers():
    sys.path.insert(0, str(ROOT / "gui" / "backend"))
    sys.modules.setdefault("app.api.v1.websocket", types.SimpleNamespace(
        broadcast_battlefield_state=lambda *a, **k: None,
        broadcast_sync=lambda *a, **k: None,
    ))
    adapter = types.ModuleType("app.services.lag_snapshot_ws_adapter")
    for name in (
        "build_session_overlay_from_task",
        "cluster_snapshot_to_ws_state",
        "merge_search_session_overlay",
        "normalize_cluster_phase",
    ):
        setattr(adapter, name, lambda *a, **k: {})
    adapter.json_safe_float = lambda value, default=0.0: float(default if value is None else value)
    adapter._sanitize_float_tree = lambda value: value
    sys.modules["app.services.lag_snapshot_ws_adapter"] = adapter
    sys.modules["clustercontrol.overlay"] = types.SimpleNamespace(default_search_overlay=lambda **k: {})
    sys.modules["clustercontrol.session"] = types.SimpleNamespace(SessionRunner=object)

    spec = importlib.util.spec_from_file_location("lag_session_cluster_runner", RUNNER_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_default_detection_info_has_required_api_fields():
    mod = _load_runner_helpers()
    info = mod._default_detection_info(7)
    assert info["task_id"] == 7
    assert info["detection_capacity"] == 10
    assert info["targets"] == []


def test_targets_from_snapshot_maps_blue_agents():
    mod = _load_runner_helpers()
    snapshot = {
        "agents": [
            {
                "uid": "B0100",
                "color": "Blue",
                "alive": True,
                "geodetic": [120.1, 23.5, 1000.0],
                "velocity": [10.0, 0.0, 0.0],
                "aircraft_type": "uav",
            },
            {
                "uid": "A0100",
                "color": "Red",
                "alive": True,
                "geodetic": [120.101, 23.501, 1000.0],
                "velocity": [10.0, 0.0, 0.0],
                "aircraft_type": "uav",
            },
        ],
        "cluster_metrics": {"targets_identified": 1, "identified_target_uids": ["B0100"]},
    }
    targets = mod._targets_from_snapshot(snapshot)
    assert len(targets) == 1
    assert targets[0]["target_id"] == "B0100"
    assert targets[0]["recognized"] is True
    assert 0.55 <= targets[0]["confidence"] <= 0.98


def test_recognition_confidence_decreases_with_range():
    mod = _load_runner_helpers()
    near = {
        "agents": [
            {
                "uid": "B0100",
                "color": "Blue",
                "alive": True,
                "geodetic": [120.1, 23.5, 800.0],
                "velocity": [0.0, 0.0, 0.0],
                "aircraft_type": "fixed_wing",
            },
            {
                "uid": "A0100",
                "color": "Red",
                "alive": True,
                "geodetic": [120.1005, 23.5005, 800.0],
                "velocity": [0.0, 0.0, 0.0],
                "aircraft_type": "uav",
            },
        ],
        "cluster_metrics": {"identified_target_uids": ["B0100"]},
        "sensors": {
            "A0100": {
                "detection_range_m": 10000.0,
                "contacts": [{"target_uid": "B0100", "range_m": 800.0}],
            }
        },
    }
    far = {
        "agents": near["agents"],
        "cluster_metrics": near["cluster_metrics"],
        "sensors": {
            "A0100": {
                "detection_range_m": 10000.0,
                "contacts": [{"target_uid": "B0100", "range_m": 8500.0}],
            }
        },
    }
    near_conf = mod._targets_from_snapshot(near)[0]["confidence"]
    far_conf = mod._targets_from_snapshot(far)[0]["confidence"]
    assert near_conf > far_conf
    assert near_conf != 0.92 or far_conf != 0.92


def test_live_radar_contact_counts_as_recognized():
    """Radar FOV contact alone marks the blue target recognized (no sticky metrics yet)."""
    mod = _load_runner_helpers()
    snapshot = {
        "agents": [
            {
                "uid": "B0100",
                "color": "Blue",
                "alive": True,
                "geodetic": [120.1, 23.5, 1000.0],
                "velocity": [10.0, 0.0, 0.0],
                "aircraft_type": "uav",
            },
            {
                "uid": "B0200",
                "color": "Blue",
                "alive": True,
                "geodetic": [120.2, 23.6, 1000.0],
                "velocity": [5.0, 0.0, 0.0],
                "aircraft_type": "uav",
            },
        ],
        "cluster_metrics": {"targets_identified": 0, "identified_target_uids": []},
        "sensors": {
            "A0100": {
                "contacts": [{"target_uid": "B0100", "contact_type": "aircraft"}],
                "radar": {"contacts": [{"target_uid": "B0100"}], "tracked_uids": ["B0100"]},
            }
        },
    }
    targets = mod._targets_from_snapshot(snapshot)
    by_id = {t["target_id"]: t for t in targets}
    assert by_id["B0100"]["recognized"] is True
    assert by_id["B0200"]["recognized"] is False
    assert mod._identified_uids_from_snapshot(snapshot) == {"B0100"}


def test_recognition_windows_from_identified_targets():
    mod = _load_runner_helpers()
    snapshot = {
        "agents": [
            {
                "uid": "B0100",
                "color": "Blue",
                "alive": True,
                "geodetic": [120.1, 23.5, 1000.0],
                "velocity": [10.0, 0.0, 0.0],
                "aircraft_type": "fixed_wing",
            },
            {
                "uid": "B0200",
                "color": "Blue",
                "alive": True,
                "geodetic": [120.2, 23.6, 1000.0],
                "velocity": [5.0, 0.0, 0.0],
                "aircraft_type": "fixed_wing",
            },
        ],
        "cluster_metrics": {
            "targets_identified": 1,
            "identified_target_uids": ["B0200"],
        },
    }

    class _Runner:
        def get_snapshot(self):
            return snapshot

    class _Worker:
        runner = _Runner()

    runner = mod.LagSessionClusterRunner()
    runner._workers[3] = _Worker()
    windows = runner.get_recognition_windows(3)
    assert len(windows) == 1
    assert windows[0]["target_id"] == "B0200"
