"""Gate A — true 11v11 (22 agents) fleet / multi-formation / mixed airframe."""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

try:
    from clustercontrol.formation_service import FormationService
    from clustercontrol.overlay import default_search_overlay
    from clustercontrol.session import SessionRunner
    from clustercontrol.types import ClusterDecisionMode
except ImportError:
    from clustercontrol.clustercontrol.formation_service import FormationService
    from clustercontrol.clustercontrol.overlay import default_search_overlay
    from clustercontrol.clustercontrol.session import SessionRunner
    from clustercontrol.clustercontrol.types import ClusterDecisionMode


def test_11v11_yaml_files_exist():
    root = os.path.join(
        os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
        "envs",
        "JSBSim",
        "configs",
        "11v11",
        "NoWeapon",
    )
    for name in (
        "CommandAcceptance.yaml",
        "CommandMixedFleet.yaml",
        "ClusterSearch_Closed.yaml",
        "ClusterAcceptance.yaml",
    ):
        assert os.path.isfile(os.path.join(root, name)), name


@pytest.mark.slow
def test_11v11_command_acceptance_loads_22_agents():
    from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

    env = MultipleCombatEnv("11v11/NoWeapon/CommandAcceptance")
    try:
        env.reset()
        assert len(env.agents) == 22
        formations = getattr(env.config, "formations", {}) or {}
        assert len(formations) >= 6
        types = {str((formations[fid] or {}).get("formation_type", "")) for fid in formations}
        assert len(types) >= 3
    finally:
        env.close()


@pytest.mark.slow
def test_11v11_mixed_fleet_has_two_airframe_types():
    from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

    env = MultipleCombatEnv("11v11/NoWeapon/CommandMixedFleet")
    try:
        env.reset()
        assert len(env.agents) == 22
        models = set()
        for cfg in (getattr(env.config, "aircraft_configs", {}) or {}).values():
            if isinstance(cfg, dict):
                models.add(str(cfg.get("model", "")).lower())
        assert "f16" in models
        assert "ah1s" in models
    finally:
        env.close()


@pytest.mark.slow
def test_11v11_cluster_search_resolves_and_splits():
    from envs.JSBSim.search_mission.env import SearchEnv

    overlay = default_search_overlay(red_count=11, blue_count=11)
    overlay["cluster_decision_mode"] = "software_closed"
    overlay["formation_locked"] = False
    runner = SessionRunner(
        "11v11/NoWeapon/ClusterSearch_Closed",
        "search",
        "software_closed",
        seed=0,
        session_overlay=overlay,
    )
    runner.start()
    try:
        assert isinstance(runner._env, SearchEnv)
        assert len(runner._env.agents) == 22
        runner.step(10)
        snap = runner.get_snapshot()
        store = snap.get("formation_store") or snap.get("formations") or {}
        red_ids = [fid for fid in store if str(fid).startswith("red")]
        assert len(red_ids) >= 2

        svc = FormationService(runner._env, ClusterDecisionMode.SOFTWARE_CLOSED)
        source = red_ids[0]
        entry = store.get(source) or {}
        members = list(entry.get("member_ids") or entry.get("wingmen") or [])
        leader = entry.get("leader_id") or entry.get("leader")
        if leader and str(leader) not in members:
            members = [str(leader)] + [str(m) for m in members]
        if len(members) >= 2:
            groups = [
                {"member_ids": members[:1], "formation_type": "line_astern", "leader": members[0]},
                {"member_ids": members[1:], "formation_type": "wedge", "leader": members[1]},
            ]
            result = svc.split(source, groups, reason="test_11v11_split", step=10)
            assert result.ok or result.created is not None
            runner.step(2)
            snap2 = runner.get_snapshot()
            store2 = snap2.get("formation_store") or snap2.get("formations") or {}
            red_after = [fid for fid in store2 if str(fid).startswith("red")]
            assert len(red_after) >= len(red_ids)
    finally:
        runner.close()
