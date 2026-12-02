"""Open-loop never folds situation bubbles; closed/human may when config allows."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from clustercontrol.avoidance_mission.threat_manager import ThreatManager
from envs.JSBSim.systems.path_planning.avoidance.models import CylindricalThreatZone


def _enemy(pos, vel=(0.0, 0.0, 0.0)):
    return SimpleNamespace(
        is_alive=True,
        get_position=lambda: np.array(pos, dtype=float),
        get_velocity=lambda: np.array(vel, dtype=float),
    )


def _env(mode: str, *, use_situation: bool = True, use_truth: bool = True, enemies=None):
    combat = SimpleNamespace(
        cluster_preset="cluster_avoidance",
        cluster_decision_mode=mode,
        avoidance_use_situation_threats=use_situation,
        path_use_situation_threats=False,
        avoidance_missile_threat_radius_m=2500.0,
        avoidance_air_threat_radius_m=2500.0,
        avoidance_blue_track_use_truth=use_truth,
    )
    agents = {"A0100": SimpleNamespace(is_alive=True)}
    enm_ids = []
    if enemies is None:
        enemies = {"B0100": _enemy([3000.0, 0.0, 1000.0])}
    for uid, agent in enemies.items():
        agents[uid] = agent
        enm_ids.append(uid)
    return SimpleNamespace(
        ego_ids=["A0100"],
        enm_ids=enm_ids,
        agents=agents,
        system_configs=SimpleNamespace(get_combat=lambda: combat),
        config=SimpleNamespace(threat_zones=[]),
        _tempsims={},
    )


def test_open_loop_ignores_situation_even_when_config_on():
    tm = ThreatManager()
    env = _env("open_loop", use_situation=True)
    tm.reset(env)
    ctx = SimpleNamespace(
        info={
            "situation": {
                "A0100": {"nearest_enemy_uid": "B0100", "known_hostile_missiles": []},
            }
        }
    )
    tm.update(env, ctx)
    assert tm.zones == []


def test_software_closed_ingests_situation_enemy_bubble():
    tm = ThreatManager()
    env = _env("software_closed", use_situation=True, use_truth=False)
    tm.reset(env)
    ctx = SimpleNamespace(
        info={
            "situation": {
                "A0100": {"nearest_enemy_uid": "B0100", "known_hostile_missiles": []},
            }
        }
    )
    changed = tm.update(env, ctx)
    assert changed
    assert any(z.source_id == "enemy:B0100" for z in tm.zones)
    assert all(isinstance(z, CylindricalThreatZone) for z in tm.zones)


def test_closed_respects_config_off():
    tm = ThreatManager()
    env = _env("software_closed", use_situation=False)
    tm.reset(env)
    ctx = SimpleNamespace(
        info={
            "situation": {
                "A0100": {"nearest_enemy_uid": "B0100", "known_hostile_missiles": []},
            }
        }
    )
    tm.update(env, ctx)
    assert tm.zones == []


def test_closed_ingests_all_known_enemy_aircraft():
    tm = ThreatManager()
    env = _env(
        "software_closed",
        use_situation=True,
        use_truth=False,
        enemies={
            "B0100": _enemy([3000.0, 0.0, 1000.0]),
            "B0200": _enemy([4000.0, 500.0, 1000.0]),
        },
    )
    tm.reset(env)
    ctx = SimpleNamespace(
        info={
            "situation": {
                "A0100": {
                    "nearest_enemy_uid": "B0100",
                    "known_enemy_aircraft": ["B0100", "B0200"],
                    "known_hostile_missiles": [],
                },
            }
        }
    )
    tm.update(env, ctx)
    source_ids = {z.source_id for z in tm.zones}
    assert source_ids == {"enemy:B0100", "enemy:B0200"}


def test_truth_mode_includes_all_alive_blue_without_situation_tracks():
    tm = ThreatManager()
    env = _env(
        "software_closed",
        use_situation=True,
        use_truth=True,
        enemies={
            "B0100": _enemy([3000.0, 0.0, 1000.0], vel=(100.0, 0.0, 0.0)),
            "B0200": _enemy([5000.0, 0.0, 1000.0], vel=(0.0, 80.0, 0.0)),
        },
    )
    tm.reset(env)
    ctx = SimpleNamespace(info={"situation": {"A0100": {"known_hostile_missiles": []}}})
    tm.update(env, ctx)
    source_ids = {z.source_id for z in tm.zones}
    assert source_ids == {"enemy:B0100", "enemy:B0200"}


def test_predicted_zones_swept_samples_for_dynamic_threat():
    tm = ThreatManager()
    env = _env(
        "software_closed",
        use_truth=True,
        enemies={"B0100": _enemy([0.0, 0.0, 1000.0], vel=(100.0, 0.0, 0.0))},
    )
    tm.reset(env)
    ctx = SimpleNamespace(info={"situation": {"A0100": {}}})
    tm.update(env, ctx)
    swept = tm.predicted_zones(10.0, samples=5)
    assert len(swept) == 5
    centers_n = [float(z.center_ne[0]) for z in swept]
    assert centers_n[0] == 0.0
    assert centers_n[-1] == 1000.0
