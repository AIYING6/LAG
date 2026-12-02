"""unified_picture → cluster_unified_picture (T-VIS-01) adapter tests."""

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


def test_unified_picture_to_ws_converts_neu_and_dedupes():
    mod = _load_adapter()
    origin = {"lon": 121.55, "lat": 23.95, "alt": 0.0}
    snapshot = {
        "geo_origin": origin,
        "agents": [
            {"uid": "A0100", "color": "Red"},
            {"uid": "A0200", "color": "Red"},
            {"uid": "B0100", "color": "Blue"},
        ],
        "unified_picture": {
            "A0100": {
                "reliable_track_count": 1,
                "threat_summary": {"threat_level": "medium"},
                "tracks": [
                    {
                        "track_id": "t_B0100",
                        "target_uid": "B0100",
                        "contact_type": "aircraft",
                        "position": [0.0, 0.0, 6000.0],
                        "quality": "CONFIRMED",
                        "confidence": 0.7,
                        "sources": ["RADAR"],
                        "is_hostile": True,
                        "classification": "AIRCRAFT",
                    }
                ],
            },
            "A0200": {
                "reliable_track_count": 1,
                "threat_summary": {"threat_level": "high"},
                "tracks": [
                    {
                        "track_id": "t_B0100_b",
                        "target_uid": "B0100",
                        "contact_type": "aircraft",
                        "position": [1000.0, 0.0, 6000.0],
                        "quality": "RELIABLE",
                        "confidence": 0.9,
                        "sources": ["RADAR", "DATALINK"],
                        "is_hostile": True,
                        "classification": "AIRCRAFT",
                    }
                ],
            },
            # Blue observer must be filtered out for search/strike/avoidance presets.
            "B0100": {
                "threat_summary": {"threat_level": "critical"},
                "tracks": [
                    {
                        "track_id": "t_A0100",
                        "target_uid": "A0100",
                        "position": [500.0, 500.0, 5000.0],
                        "quality": "RELIABLE",
                        "confidence": 0.95,
                        "sources": ["RADAR"],
                        "is_hostile": True,
                    }
                ],
            },
        },
    }

    out = mod.unified_picture_to_ws(snapshot, geo_origin=origin, preset="search")
    assert out["track_count"] == 1
    assert out["threat_level"] == "high"
    assert len(out["tracks"]) == 1
    track = out["tracks"][0]
    assert track["target_uid"] == "B0100"
    assert track["quality"] == "RELIABLE"
    assert abs(track["lat"] - 23.95) < 0.05 or abs(track["lat"] - (23.95 + 1000 / 111000)) < 0.05
    assert "RADAR" in track["sources"]
    assert "DATALINK" in track["sources"]
    assert set(track["observer_uids"]) == {"A0100", "A0200"}


def test_unified_picture_to_ws_empty_when_missing():
    mod = _load_adapter()
    out = mod.unified_picture_to_ws({}, geo_origin={"lon": 120.0, "lat": 60.0, "alt": 0.0}, preset="track_strike")
    assert out["track_count"] == 0
    assert out["tracks"] == []
    assert out["threat_level"] == "none"


def test_cluster_snapshot_to_ws_state_includes_unified_picture():
    mod = _load_adapter()
    origin = {"lon": 121.55, "lat": 23.95, "alt": 0.0}
    snapshot = {
        "schema_version": 1,
        "step": 10,
        "sim_time": 1.0,
        "scenario": "5v5/NoWeapon/ClusterSearch_Closed",
        "geo_origin": origin,
        "cluster": {"preset": "search", "decision_mode": "software_closed", "phase": "patrol"},
        "agents": [
            {
                "uid": "A0100",
                "color": "Red",
                "alive": True,
                "geodetic": [121.55, 23.95, 6000.0],
                "velocity": [100.0, 0.0, 0.0],
                "heading_deg": 90.0,
            }
        ],
        "unified_picture": {
            "A0100": {
                "reliable_track_count": 1,
                "threat_summary": {"threat_level": "low"},
                "tracks": [
                    {
                        "track_id": "t1",
                        "target_uid": "B0100",
                        "position": [0.0, 2000.0, 5000.0],
                        "quality": "CONFIRMED",
                        "confidence": 0.8,
                        "sources": ["RADAR"],
                        "is_hostile": True,
                    }
                ],
            }
        },
    }
    state = mod.cluster_snapshot_to_ws_state(
        snapshot,
        task_meta={
            "preset_mission_type": "search",
            "operational_bbox": {
                "min_lat": 23.9,
                "max_lat": 24.0,
                "min_lon": 121.5,
                "max_lon": 121.6,
            },
        },
    )
    picture = state["cluster_unified_picture"]
    assert picture["track_count"] == 1
    assert picture["tracks"][0]["target_uid"] == "B0100"
    assert isinstance(picture["tracks"][0]["lat"], float)
    assert isinstance(picture["tracks"][0]["lon"], float)
