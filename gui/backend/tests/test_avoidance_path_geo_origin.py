"""Avoidance path viz must use operational bbox / env center, not arctic defaults."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_adapter():
    path = Path(__file__).resolve().parents[1] / "app" / "services" / "lag_snapshot_ws_adapter.py"
    spec = importlib.util.spec_from_file_location("lag_snapshot_ws_adapter_under_test", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_resolve_path_geo_origin_prefers_env_center():
    mod = _load_adapter()
    snap = {"geo_origin": {"lon": 121.55, "lat": 23.95, "alt": 0.0}}
    meta = {
        "operational_bbox": {
            "min_lat": 23.9,
            "max_lat": 24.0,
            "min_lon": 121.5,
            "max_lon": 121.6,
        }
    }
    origin = mod._resolve_path_geo_origin(snap, meta)
    assert abs(origin["lat"] - 23.95) < 1e-6
    assert abs(origin["lon"] - 121.55) < 1e-6


def test_resolve_path_geo_origin_falls_back_from_arctic_default():
    """Legacy YAML (120,60) + far Web bbox → trust bbox (Taiwan etc.)."""
    mod = _load_adapter()
    snap = {"geo_origin": {"lon": 120.0, "lat": 60.0, "alt": 0.0}}
    meta = {
        "operational_bbox": {
            "min_lat": 23.9,
            "max_lat": 24.0,
            "min_lon": 121.5,
            "max_lon": 121.6,
        }
    }
    origin = mod._resolve_path_geo_origin(snap, meta)
    assert abs(origin["lat"] - 23.95) < 1e-6
    assert abs(origin["lon"] - 121.55) < 1e-6


def test_resolve_path_geo_origin_keeps_env_center_in_120_60_theater():
    """Real 120E/60N theaters must NOT be rewritten to a different bbox center."""
    mod = _load_adapter()
    snap = {"geo_origin": {"lon": 120.0, "lat": 60.0, "alt": 0.0}}
    meta = {
        "operational_bbox": {
            "min_lat": 59.95,
            "max_lat": 60.08,
            "min_lon": 119.92,
            "max_lon": 120.12,
        }
    }
    origin = mod._resolve_path_geo_origin(snap, meta)
    assert abs(origin["lat"] - 60.0) < 1e-9
    assert abs(origin["lon"] - 120.0) < 1e-9


def test_build_avoidance_viz_converts_neu_waypoints():
    mod = _load_adapter()
    origin = {"lon": 121.55, "lat": 23.95, "alt": 0.0}
    avoidance = {
        "algorithm": "weighted_astar",
        "active_path": {
            "valid": True,
            "algorithm": "weighted_astar",
            "waypoints": [[0.0, 0.0, 800.0], [5000.0, 0.0, 800.0], [10000.0, 0.0, 800.0]],
            "threat_version": 1,
        },
        "initial_path": None,
        "candidate_path": None,
    }
    viz = mod._build_avoidance_viz(avoidance, origin)
    points = viz["active_path"]["points"]
    assert len(points) == 3
    assert abs(points[0]["lat"] - 23.95) < 0.05
    assert points[-1]["lat"] > points[0]["lat"]


def test_build_avoidance_viz_emits_group_paths():
    mod = _load_adapter()
    origin = {"lon": 121.55, "lat": 23.95, "alt": 0.0}
    path_a = {
        "valid": True,
        "algorithm": "weighted_astar",
        "waypoints": [[0.0, 0.0, 800.0], [4000.0, 500.0, 800.0]],
        "threat_version": 1,
    }
    path_b = {
        "valid": True,
        "algorithm": "weighted_astar",
        "waypoints": [[0.0, 200.0, 800.0], [4000.0, -500.0, 800.0]],
        "threat_version": 1,
    }
    avoidance = {
        "group_count": 2,
        "group_paths": [
            {
                "group_id": "solo_A0100",
                "leader_id": "A0100",
                "member_ids": ["A0100"],
                "formation_type": "wedge",
                "active_path": path_a,
                "initial_path": path_a,
                "candidate_path": None,
            },
            {
                "group_id": "solo_A0200",
                "leader_id": "A0200",
                "member_ids": ["A0200"],
                "formation_type": "wedge",
                "active_path": path_b,
                "initial_path": path_b,
                "candidate_path": None,
            },
        ],
        "rtb_group_paths": [],
        "active_path": path_a,
    }
    viz = mod._build_avoidance_viz(avoidance, origin)
    assert viz["group_count"] == 2
    assert len(viz["group_paths"]) == 2
    assert viz["group_paths"][0]["group_id"] == "solo_A0100"
    assert len(viz["group_paths"][0]["active_path"]["points"]) == 2
    assert len(viz["group_paths"][1]["active_path"]["points"]) == 2
