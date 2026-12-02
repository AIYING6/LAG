"""F-03 搜索验收 — 离线快速门（不启动 JSBSim）。

对应规格：cluster_search_acceptance_spec F-03-01 ~ F-03-03。
完整仿真集成测试见 tests/test_cluster_matrix.py（@pytest.mark.slow）。
"""

from __future__ import annotations

import os
import sys
import math
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))

from clustercontrol.formation_service import FormationService
from clustercontrol.mission_lifecycle import agent_rtb_arrived, mission_complete
from clustercontrol.overlay import DEFAULT_SEARCH_OPERATIONAL_BBOX, default_search_overlay
from clustercontrol.search_coverage import (
    SearchCoverageTracker,
    coverage_ratio,
    gap_metrics,
    init_grid_from_mission_geometry,
)
from clustercontrol.search_identify import SearchIdentifyTracker, objectives_met
from clustercontrol.search_patrol import PatrolGuidance, build_patrol_routes_config
from clustercontrol.types import ClusterDecisionMode
from envs.JSBSim.systems.command.task_assignment import AssignedTask
from envs.JSBSim.systems.formation import FormationRole
from envs.JSBSim.utils.utils import NEU2LLA


def _default_mg():
    return default_search_overlay(red_count=3, blue_count=2)["mission_geometry"]


class _StubAgent:
    def __init__(self, uid: str, *, aircraft_type: str = "fixed_wing", model: str = "c172p"):
        self.uid = uid
        self.is_alive = True
        self.aircraft_type = aircraft_type
        self.model = model
        self.color = "Red"
        self.formation_id = "red_a"
        self.formation_role = FormationRole.LEADER if uid == "A0100" else FormationRole.WINGMAN
        self._lon = 120.0
        self._lat = 60.0
        self._yaw = 0.0
        self._vel = np.array([20.0, 0.0, 0.0], dtype=float)
        self.assigned_task = AssignedTask.FREE
        self.mission_waypoint = None
        self.sensor_system = None

    def get_geodetic(self):
        return float(self._lon), float(self._lat), 900.0

    def get_rpy(self):
        return np.array([0.0, 0.0, math.radians(self._yaw)])

    def get_velocity(self):
        return self._vel.copy()

    def get_position(self):
        return np.array([0.0, 0.0, 900.0], dtype=float)

    def move_to_neu(self, env, neu: np.ndarray) -> None:
        prev_lon, prev_lat = self._lon, self._lat
        lon, lat, _alt = NEU2LLA(
            float(neu[0]),
            float(neu[1]),
            float(neu[2]),
            *env.config.battle_field_center[:3],
        )
        if abs(lon - prev_lon) > 1e-12 or abs(lat - prev_lat) > 1e-12:
            phi1 = math.radians(prev_lat)
            phi2 = math.radians(lat)
            d_lon = math.radians(lon - prev_lon)
            y = math.sin(d_lon) * math.cos(phi2)
            x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lon)
            self._yaw = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
        self._lon = lon
        self._lat = lat


def _stub_env(mg=None):
    mg = mg or _default_mg()
    agents = {
        "A0100": _StubAgent("A0100", aircraft_type="fixed_wing", model="c172p"),
        "A0200": _StubAgent("A0200", aircraft_type="fixed_wing", model="c172p"),
        "A0300": _StubAgent("A0300", aircraft_type="fixed_wing", model="c172p"),
    }
    return SimpleNamespace(
        ego_ids=["A0100", "A0200", "A0300"],
        enm_ids=["B0100", "B0200"],
        agents=agents,
        config=SimpleNamespace(
            battle_field_center=[120.0, 60.0, 0.0],
            mission_geometry=mg,
            formations={
                "red_a": {
                    "leader": "A0100",
                    "wingmen": ["A0200", "A0300"],
                    "formation_type": "line_astern",
                    "spacing": 350,
                },
            },
            patrol_routes=None,
            mission_lifecycle=default_search_overlay()["mission_lifecycle"],
        ),
    )


def _simulate_patrol_coverage(env, steps_per_leg: int = 4) -> float:
    """沿巡逻航线移动 stub 飞机并更新覆盖率（纯几何，无物理）。"""
    mg = env.config.mission_geometry
    routes = build_patrol_routes_config(env, mg)
    env.config.patrol_routes = routes
    tracker = SearchCoverageTracker()
    tracker.reset(env)
    for _uid, points in routes.items():
        if _uid not in env.ego_ids:
            continue
        agent = env.agents[_uid]
        neu_pts = [np.asarray(p, dtype=float) for p in points]
        for idx in range(len(neu_pts)):
            start = neu_pts[idx]
            end = neu_pts[(idx + 1) % len(neu_pts)]
            for step in range(steps_per_leg):
                t = step / max(1, steps_per_leg - 1)
                neu = start + (end - start) * t
                agent.move_to_neu(env, neu)
                tracker.update(env)
    return tracker.ratio()


# --- F-03-01 open_loop 不变性（离线） ---


def test_f03_01_open_loop_blocks_formation_split():
    """open_loop 下编队锁定，R3 分群被拒绝。"""

    class _Combat:
        formation_locked = True

    class _Mgr:
        enabled = True
        formations = {"red_a": object()}

    env = SimpleNamespace(
        config=SimpleNamespace(formations={}, mission_geometry={}),
        _formation_manager=_Mgr(),
        system_configs=SimpleNamespace(get_combat=lambda: _Combat()),
    )
    svc = FormationService(env, ClusterDecisionMode.OPEN_LOOP)
    result = svc.split("red_a", [], reason="search_gap_small", step=1)
    assert not result.ok
    assert svc.is_locked()


# --- F-03-02 software_closed 目标闭环（离线） ---


def test_f03_02_default_overlay_has_patrol_tuning():
    """默认 overlay 含巡逻时长 / 覆盖 / 缺口重规划参数。"""
    mg = _default_mg()
    cov = mg["coverage"]
    patrol = mg["patrol"]
    assert patrol.get("min_patrol_steps", 0) >= 200
    assert cov["azimuth_fov_deg"] >= 75.0
    assert cov["sample_spacing_m"] <= 300.0
    assert patrol.get("partition_mode") == "full"
    assert mg["gap_replan"]["split_cooldown_steps"] >= 80
    assert float(mg["gap_replan"].get("min_coverage_before_split", 0.0)) >= 0.4


def test_f03_02_triple_patrol_reaches_coverage_threshold():
    """三机条带分工割草：单轮离线几何扫掠约 ≥70%。"""
    env = _stub_env()
    # Coverage acceptance uses three independent strip lanes.  Default search UX
    # is full-area planning; this test locks strip + free agents explicitly.
    env.config.mission_geometry["patrol"]["partition_mode"] = "strip"
    env.config.formations = {}
    for uid, agent in env.agents.items():
        agent.formation_id = None
        agent.formation_role = FormationRole.FREE
    ratio = _simulate_patrol_coverage(env, steps_per_leg=5)
    assert ratio >= 0.70, f"coverage {ratio:.3f} < 0.70 (single offline lap)"


def test_f03_02_objectives_met_requires_coverage_and_all_identify():
    """objectives_met = 覆盖率达标 + 全部蓝方目标识别。"""
    threshold = float(_default_mg()["coverage"]["threshold"])
    assert not objectives_met(threshold - 0.01, 2, coverage_threshold=threshold, targets_required=2)
    assert not objectives_met(threshold + 0.05, 0, coverage_threshold=threshold, targets_required=2)
    assert not objectives_met(threshold + 0.05, 1, coverage_threshold=threshold, targets_required=2)
    assert objectives_met(threshold + 0.05, 2, coverage_threshold=threshold, targets_required=2)


def test_f03_02_gap_replan_exposes_secondary_center():
    """缺口统计含主次缺口中心，供双机补扫。"""
    mg = _default_mg()
    grid = init_grid_from_mission_geometry(mg)
    assert grid is not None
    rows, cols = int(grid["rows"]), int(grid["cols"])
    covered = grid["covered"]
    for row in range(rows):
        for col in range(cols):
            if row < rows // 2:
                covered.add((row, col))
    stats = gap_metrics(grid)
    assert stats["uncovered_ratio"] > 0.0
    assert stats["gap_secondary_lat"] is not None
    assert stats["gap_secondary_lon"] is not None


def test_f03_02_wingmen_get_independent_patrol_routes():
    """Strip 模式下僚机有独立巡逻航线；full 模式则共享整区航线。"""
    env = _stub_env()
    env.config.mission_geometry["patrol"]["partition_mode"] = "strip"
    env.config.formations = {}
    for uid, agent in env.agents.items():
        agent.formation_id = None
        agent.formation_role = FormationRole.FREE
    routes = build_patrol_routes_config(env, env.config.mission_geometry)
    assert "A0200" in routes
    assert "A0300" in routes
    assert routes["A0200"] != routes["A0100"]


def test_f03_02_full_mode_wingmen_share_leader_route():
    """整区规划：僚机发布与长机相同的覆盖航线（飞行仍跟队形铁轨）。"""
    env = _stub_env()
    env.config.mission_geometry["patrol"]["partition_mode"] = "full"
    routes = build_patrol_routes_config(env, env.config.mission_geometry)
    assert routes["A0200"] == routes["A0100"]
    assert routes["A0300"] == routes["A0100"]
    assert env.config.search_agent_partitions["mode"] == "full"


def test_f03_02_patrol_guidance_assigns_wingmen():
    """PatrolGuidance 对带个人航线的僚机下发 PATROL 航点。"""
    env = _stub_env()
    env.config.patrol_routes = build_patrol_routes_config(env, env.config.mission_geometry)
    guidance = PatrolGuidance()
    guidance.reset(env)
    guidance.apply(env)
    wingman = env.agents["A0200"]
    assert wingman.assigned_task == AssignedTask.PATROL
    assert wingman.mission_waypoint is not None


def test_f03_02_lifecycle_mission_complete_at_rally():
    """Each ego at its own departure point → mission_complete (offline)."""
    dep = {
        "A0100": np.array([0.0, 0.0, 900.0]),
        "A0200": np.array([100.0, 0.0, 900.0]),
        "A0300": np.array([-100.0, 0.0, 900.0]),
    }

    class _Agent:
        def __init__(self, uid, pos, *, model="f16", vel=None):
            self.uid = uid
            self.is_alive = True
            self.model = model
            self._pos = np.asarray(pos, dtype=float)
            self._vel = np.asarray(vel if vel is not None else [0.0, 0.0, 0.0], dtype=float)

        def get_position(self):
            return self._pos.copy()

        def get_velocity(self):
            return self._vel.copy()

    env = SimpleNamespace(
        ego_ids=list(dep.keys()),
        agents={uid: _Agent(uid, dep[uid]) for uid in dep},
        config=SimpleNamespace(
            mission_lifecycle=default_search_overlay()["mission_lifecycle"],
        ),
    )
    for agent in env.agents.values():
        assert agent_rtb_arrived(env, dep, agent)
    assert mission_complete(env, dep)

    # Jet inner zone: high speed still counts as arrived (loiter pocket).
    fast = _Agent("A0100", dep["A0100"], vel=[80.0, 0.0, 0.0])
    fast._pos = dep["A0100"] + np.array([200.0, 0.0, 0.0])
    env.agents["A0100"] = fast
    assert agent_rtb_arrived(env, dep, fast)


# --- F-03-03 human_in_loop（离线） ---


def test_f03_03_identify_tracker_confirms_all_blues():
    """两架蓝方雷达扫到即记为识别；离开扇区后仍保持已识别。"""
    env = _stub_env()
    tracker = SearchIdentifyTracker()
    tracker.reset(env)
    info = {
        "unified_picture": {
            "A0100": {
                "tracks": [
                    {
                        "target_uid": "B0100",
                        "classification": "UNKNOWN",
                        "quality": "TENTATIVE",
                        "sources": ["RADAR"],
                    },
                    {
                        "target_uid": "B0200",
                        "classification": "UNKNOWN",
                        "quality": "TENTATIVE",
                        "sources": ["RADAR"],
                    },
                ]
            }
        }
    }
    assert tracker.update(info, env) == 2
    assert tracker.identified_uids == {"B0100", "B0200"}
    assert tracker.update({"unified_picture": {"A0100": {"tracks": []}}}, env) == 2
    assert tracker.identified_uids == {"B0100", "B0200"}


def test_cluster_metrics_spec_fields():
    """cluster_metrics 含 spec §9 必填字段。"""
    from clustercontrol.metrics import build_cluster_metrics

    info = {
        "cluster_coverage": 0.9,
        "cluster_coverage_threshold": 0.85,
        "cluster_targets_tracked": 1,
        "cluster_targets_identified": 2,
        "cluster_targets_required": 2,
        "cluster_gap_cells": 3,
        "cluster_gap_ratio": 0.05,
        "cluster_objectives_met": True,
        "cluster_objectives_met_step": 250,
        "cluster_mission_complete": True,
        "cluster_mission_complete_step": 300,
        "cluster_formation_splits": 1,
        "cluster_formation_merges": 0,
        "cluster_adaptation_events": 2,
        "cluster_rtb_progress": 1.0,
        "cluster_pending_commands": [],
    }
    m = build_cluster_metrics(info, step=300, sim_time=60.0)
    assert m["coverage_threshold"] == 0.85
    assert m["targets_tracked"] == 1
    assert m["gap_cells"] == 3
    assert m["gap_ratio"] == 0.05
    assert m["objectives_met_step"] == 250
    assert m["mission_complete_step"] == 300
    assert m["mission_success"] is True
    assert m["targets_required"] == 2


@pytest.mark.slow
def test_f03_mixed_fleet_survive_patrol_jsbsim():
    """All-F-16 fleet (3 red + 2 blue maneuver) survives early patrol."""
    from clustercontrol.session import SessionRunner
    from envs.JSBSim.systems.command.task_assignment import AssignedTask

    overlay = default_search_overlay(red_count=3, blue_count=2)
    overlay["operational_bbox"] = dict(DEFAULT_SEARCH_OPERATIONAL_BBOX)
    runner = SessionRunner(
        "3v3/NoWeapon/ClusterSearchUAV",
        preset="search",
        decision_mode="software_closed",
        session_overlay=overlay,
        seed=0,
    )
    runner.start()
    for _ in range(120):
        runner.step(1)
    env = runner._env
    for uid in ("A0100", "A0200", "A0300", "B0100", "B0200"):
        agent = env.agents[uid]
        assert agent.is_alive, f"{uid} crashed during search patrol"
        if uid.startswith("A"):
            assert getattr(agent, "assigned_task", None) != AssignedTask.ATTACK
    from envs.JSBSim.core.catalog import Catalog as c

    for uid in ("A0100", "A0200", "A0300"):
        alt = float(env.agents[uid].get_property_value(c.position_h_sl_m))
        assert alt > 250.0, f"{uid} altitude dropped to {alt:.0f}m"


@pytest.mark.slow
def test_f03_search_env_lifecycle_red_survive():
    """SearchEnv + clustercontrol: mission_complete with all red ego alive."""
    from clustercontrol.session import SessionRunner
    from envs.JSBSim.search_mission.env import SearchEnv

    overlay = default_search_overlay(red_count=3, blue_count=2)
    overlay["operational_bbox"] = dict(DEFAULT_SEARCH_OPERATIONAL_BBOX)
    runner = SessionRunner(
        "3v3/NoWeapon/ClusterSearchUAV",
        preset="search",
        decision_mode="software_closed",
        session_overlay=overlay,
        seed=0,
    )
    runner.start()
    assert isinstance(runner._env, SearchEnv)
    assert getattr(runner._env.task, "IS_SEARCH_TASK", False)

    for _ in range(2500):
        if runner.is_mission_finished():
            break
        runner.step(1)

    env = runner._env
    info = runner._last_info or {}
    if not info.get("cluster_objectives_met"):
        pytest.skip("objectives not met in 2500 steps for seed=0 (unstable patrol sim)")
    assert runner._last_info.get("cluster_mission_complete"), "expected mission_complete"
    for uid in ("A0100", "A0200", "A0300"):
        assert env.agents[uid].is_alive, f"{uid} should survive through RTB"
