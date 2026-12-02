import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.step_context import StepContext
from envs.JSBSim.system_configs import CombatConfig, load_system_configs
from envs.JSBSim.systems.formation import FormationDatalink, FormationManager, FormationRole, FormationType


class _MockAircraft:
    def __init__(self, uid, color="Red", position=None, alive=True, formation_role=FormationRole.FREE):
        self.uid = uid
        self.color = color
        self._position = np.asarray(position if position is not None else [0.0, 0.0, 0.0], dtype=float)
        self.is_alive = alive
        self.formation_role = formation_role
        self.formation_id = None
        self.formation_leader = None
        self.formation_wingmen = []
        self.formation = None

    def get_position(self):
        return self._position

    def get_rpy(self):
        return np.zeros(3)

    def get_velocity(self):
        return np.array([200.0, 0.0, 0.0], dtype=float)


class _MockEnv:
    def __init__(self, agents, formations=None):
        self.agents = agents
        self.config = type("Cfg", (), {"formations": formations})()
        self.time_interval = 0.2


def _manager(**combat_overrides):
    combat = CombatConfig(enable_formation_system=True, **combat_overrides)
    bundle = load_system_configs(type("Cfg", (), {"aircraft_configs": {}})(), overrides={"combat": combat.to_dict()})
    return FormationManager(bundle), bundle


class TestFormationOps:

    def test_split_formation(self):
        leader = _MockAircraft("A0100", formation_role=FormationRole.LEADER)
        wing_a = _MockAircraft("A0200", formation_role=FormationRole.WINGMAN)
        wing_b = _MockAircraft("A0300", formation_role=FormationRole.WINGMAN)
        env = _MockEnv(
            {"A0100": leader, "A0200": wing_a, "A0300": wing_b},
            {
                "red_a": {
                    "leader": "A0100",
                    "wingmen": ["A0200", "A0300"],
                    "formation_type": "line_astern",
                    "spacing": 900.0,
                }
            },
        )
        manager, _ = _manager()
        manager.reset(env)
        created = manager.split_formation(
            "red_a",
            [
                {"formation_id": "red_lead", "member_ids": ["A0100", "A0200"], "leader_id": "A0100"},
                {"formation_id": "red_trail", "member_ids": ["A0300"], "leader_id": "A0300"},
            ],
        )
        assert created == ["red_lead", "red_trail"]
        assert "red_a" not in manager.formations
        assert manager.formations["red_lead"].leader.uid == "A0100"
        assert manager.formations["red_trail"].leader.uid == "A0300"

    def test_merge_formations(self):
        leader_a = _MockAircraft("A0100", formation_role=FormationRole.LEADER)
        wing_a = _MockAircraft("A0200", formation_role=FormationRole.WINGMAN)
        leader_b = _MockAircraft("A0300", formation_role=FormationRole.LEADER, position=[5000, 0, 0])
        env = _MockEnv(
            {"A0100": leader_a, "A0200": wing_a, "A0300": leader_b},
            {
                "red_a": {"leader": "A0100", "wingmen": ["A0200"], "formation_type": "wedge", "spacing": 800.0},
                "red_b": {"leader": "A0300", "wingmen": [], "formation_type": "line_astern", "spacing": 800.0},
            },
        )
        manager, _ = _manager()
        manager.reset(env)
        merged = manager.merge_formations(["red_a", "red_b"], "red_merged", leader_id="A0100")
        assert merged == "red_merged"
        assert set(member.uid for member in manager.formations["red_merged"].alive_members) == {"A0100", "A0200", "A0300"}

    def test_auto_merge_singleton(self):
        leader = _MockAircraft("A0100", formation_role=FormationRole.LEADER, position=[0, 0, 0])
        wing_a = _MockAircraft("A0200", formation_role=FormationRole.WINGMAN, position=[-900, 0, 0])
        solo = _MockAircraft("A0300", formation_role=FormationRole.LEADER, position=[1000, 0, 0])
        env = _MockEnv(
            {"A0100": leader, "A0200": wing_a, "A0300": solo},
            {
                "red_a": {"leader": "A0100", "wingmen": ["A0200"], "formation_type": "line_astern", "spacing": 900.0},
                "red_b": {"leader": "A0300", "wingmen": [], "formation_type": "line_astern", "spacing": 900.0},
            },
        )
        manager, _ = _manager(enable_formation_auto_merge=True)
        manager.reset(env)
        ctx = StepContext(env=env, step_index=1, actions={}, info={})
        manager.update(env, ctx, None)
        assert "red_b" not in manager.formations
        merged = manager.formations["red_a"]
        assert set(member.uid for member in merged.alive_members) == {"A0100", "A0200", "A0300"}
        assert any(event.get("type") == "auto_merge" for event in ctx.info.get("formation_events", []))

    def test_formation_ops_queue(self):
        leader = _MockAircraft("A0100", formation_role=FormationRole.LEADER)
        wing_a = _MockAircraft("A0200", formation_role=FormationRole.WINGMAN)
        env = _MockEnv(
            {"A0100": leader, "A0200": wing_a},
            {"red_a": {"leader": "A0100", "wingmen": ["A0200"], "formation_type": "line_astern", "spacing": 900.0}},
        )
        manager, _ = _manager()
        manager.reset(env)
        ctx = StepContext(
            env=env,
            step_index=1,
            actions={},
            info={
                "formation_ops": [{
                    "type": "set_type",
                    "formation_id": "red_a",
                    "formation_type": "wedge",
                    "force": True,
                }]
            },
        )
        manager.update(env, ctx, None)
        assert manager.formations["red_a"].formation_type == FormationType.WEDGE

    def test_formation_datalink_shares_team_picture(self):
        leader = _MockAircraft("A0100", formation_role=FormationRole.LEADER)
        wing_a = _MockAircraft("A0200", formation_role=FormationRole.WINGMAN)
        solo = _MockAircraft("A0300", formation_role=FormationRole.LEADER, position=[5000, 0, 0])
        env = _MockEnv(
            {"A0100": leader, "A0200": wing_a, "A0300": solo},
            {
                "red_a": {"leader": "A0100", "wingmen": ["A0200"], "formation_type": "line_astern", "spacing": 900.0},
                "red_b": {"leader": "A0300", "wingmen": [], "formation_type": "line_astern", "spacing": 900.0},
            },
        )
        manager, _ = _manager(enable_formation_datalink=True, enable_formation_auto_merge=False)
        manager.reset(env)
        ctx = StepContext(
            env=env,
            step_index=1,
            actions={},
            info={"situation": {"A0100": {"threat_level": "low", "known_enemy_aircraft": ["B0100"]}}},
        )
        datalink = FormationDatalink()
        snapshot = datalink.share(env, manager, ctx)
        assert len(snapshot["A0200"]["team_formations"]) == 2
        assert snapshot["A0200"]["own_formation_id"] == "red_a"
        assert len(snapshot["A0200"]["peer_formations"]) == 1

    def test_formation_datalink_filters_by_comm_reachability(self):
        leader = _MockAircraft("A0100", formation_role=FormationRole.LEADER)
        wing_a = _MockAircraft("A0200", formation_role=FormationRole.WINGMAN)
        solo = _MockAircraft("A0300", formation_role=FormationRole.LEADER, position=[5000, 0, 0])
        env = _MockEnv(
            {"A0100": leader, "A0200": wing_a, "A0300": solo},
            {
                "red_a": {"leader": "A0100", "wingmen": ["A0200"], "formation_type": "line_astern", "spacing": 900.0},
                "red_b": {"leader": "A0300", "wingmen": [], "formation_type": "line_astern", "spacing": 900.0},
            },
        )
        manager, _ = _manager(enable_formation_datalink=True, enable_formation_auto_merge=False)
        manager.reset(env)
        ctx = StepContext(
            env=env,
            step_index=1,
            actions={},
            info={
                "situation": {"A0100": {"threat_level": "low"}},
                "comm_network": {
                    "A0200": {
                        "mesh_reachable": ["A0100"],
                        "partners_reachable": ["A0100"],
                    }
                },
            },
        )
        snapshot = FormationDatalink().share(env, manager, ctx)
        assert len(snapshot["A0200"]["team_formations"]) == 1
        assert snapshot["A0200"]["peer_formations"] == []
