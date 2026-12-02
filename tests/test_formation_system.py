import sys
import os

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.step_context import StepContext
from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv
from envs.JSBSim.envs.singlecombat_env import SingleCombatEnv
from envs.JSBSim.system_configs import CombatConfig, load_system_configs
from envs.JSBSim.systems.formation import FormationManager, FormationRole, FormationType
from envs.JSBSim.systems.formation.formation import Formation
from envs.JSBSim.systems.formation.formation_manager import FormationDatalink


class _MockAircraft:
    def __init__(self, uid, partners=None, position=None, yaw_deg=0.0, alive=True,
                 formation_role=FormationRole.FREE, formation_id=None):
        self.uid = uid
        self.partners = partners or []
        self._position = np.asarray(position if position is not None else [0.0, 0.0, 0.0], dtype=float)
        self._yaw_deg = yaw_deg
        self.is_alive = alive
        self.formation_role = formation_role
        self.formation_id = formation_id
        self.formation_leader = None
        self.formation_wingmen = []

    def get_position(self):
        return self._position

    def get_rpy(self):
        return np.array([0.0, 0.0, np.radians(self._yaw_deg)], dtype=float)

    def get_velocity(self):
        return np.array([200.0, 0.0, 0.0], dtype=float)


class _MockEnv:
    def __init__(self, agents, formations=None):
        self.agents = agents
        self.config = type("Cfg", (), {"formations": formations})()
        self.time_interval = 0.2


class TestFormationManagerUnit:

    def test_init_from_explicit_config(self):
        leader = _MockAircraft("A0100", position=[0, 0, 0], formation_role=FormationRole.LEADER, formation_id="red_a")
        wing_a = _MockAircraft("A0200", position=[-900, 0, 0], formation_role=FormationRole.WINGMAN, formation_id="red_a")
        env = _MockEnv(
            {"A0100": leader, "A0200": wing_a},
            formations={
                "red_a": {
                    "leader": "A0100",
                    "wingmen": ["A0200"],
                    "formation_type": "line_astern",
                    "spacing": 900.0,
                }
            },
        )
        combat = CombatConfig(enable_formation_system=True, formation_spacing_tolerance_m=500.0)
        bundle = load_system_configs(type("Cfg", (), {"aircraft_configs": {}})(), overrides={"combat": combat.to_dict()})
        manager = FormationManager(bundle)
        manager.reset(env)

        assert "red_a" in manager.formations
        assert manager.formations["red_a"].leader.uid == "A0100"
        assert [wingman.uid for wingman in manager.formations["red_a"].wingmen] == ["A0200"]

        ctx = StepContext(env=env, step_index=1, actions={}, info={})
        manager.update(env, ctx, event_bus=None)
        assert ctx.info["formation"]["A0100"]["role"] == "LEADER"
        assert ctx.info["formation"]["A0200"]["role"] == "WINGMAN"
        assert ctx.info["formation"]["A0200"]["leader"] == "A0100"
        assert "formations" in ctx.info
        assert ctx.info["formations"]["red_a"]["formation_type"] == "LINE_ASTERN"

    def test_leader_death_promotes_wingman_and_syncs_roles(self):
        leader = _MockAircraft("A0100", position=[0, 0, 0], formation_role=FormationRole.LEADER, formation_id="red_a")
        wing_a = _MockAircraft("A0200", position=[-900, 0, 0], formation_role=FormationRole.WINGMAN, formation_id="red_a")
        wing_b = _MockAircraft("A0300", position=[-1800, 0, 0], formation_role=FormationRole.WINGMAN, formation_id="red_a")
        env = _MockEnv(
            {"A0100": leader, "A0200": wing_a, "A0300": wing_b},
            formations={
                "red_a": {
                    "leader": "A0100",
                    "wingmen": ["A0200", "A0300"],
                    "formation_type": "line_astern",
                    "spacing": 900.0,
                }
            },
        )
        combat = CombatConfig(enable_formation_system=True)
        bundle = load_system_configs(type("Cfg", (), {"aircraft_configs": {}})(), overrides={"combat": combat.to_dict()})
        manager = FormationManager(bundle)
        manager.reset(env)

        leader.is_alive = False
        ctx = StepContext(env=env, step_index=2, actions={}, info={})
        manager.update(env, ctx, event_bus=None)

        formation = manager.formations["red_a"]
        assert formation.leader.uid == "A0200"
        assert wing_a.formation_role == FormationRole.LEADER
        assert wing_b.formation_role == FormationRole.WINGMAN
        assert wing_b.formation_leader is wing_a
        assert ctx.info["formation"]["A0200"]["role"] == "LEADER"
        assert ctx.info["formation"]["A0200"]["leader"] == "A0200"
        assert ctx.info["formation_events"] == [
            {
                "type": "leader_lost",
                "formation_id": "red_a",
                "uid": "A0100",
            },
            {
                "type": "leader_promoted",
                "formation_id": "red_a",
                "uid": "A0200",
                "previous_leader": "A0100",
            },
            {
                "formation_id": "red_a",
                "type": "leader_changed",
                "old_leader": "A0100",
                "new_leader": "A0200",
            },
        ]

    def test_disabled_skips_info(self):
        leader = _MockAircraft("A0100")
        env = _MockEnv({"A0100": leader})
        combat = CombatConfig(enable_formation_system=False)
        bundle = load_system_configs(type("Cfg", (), {"aircraft_configs": {}})(), overrides={"combat": combat.to_dict()})
        manager = FormationManager(bundle)

        ctx = StepContext(env=env, step_index=1, actions={}, info={})
        manager.update(env, ctx, event_bus=None)
        assert "formation" not in ctx.info


class TestFormationUnit:

    def test_normalized_name(self):
        assert FormationType.normalized_name("wedge") == "wedge"
        assert FormationType.normalized_name("WEDGE") == "wedge"
        assert FormationType.normalized_name(FormationType.ECHELON) == "echelon"
        # Web UI aliases: 线形 / 纵队
        assert FormationType.from_string("line") == FormationType.LINE_ABREAST
        assert FormationType.from_string("column") == FormationType.LINE_ASTERN
        assert FormationType.normalized_name("line") == "line_abreast"
        assert FormationType.normalized_name("column") == "line_astern"

    def test_wedge_and_abreast_slots_differ(self):
        leader = _MockAircraft("A0100")
        formation = Formation(
            formation_id="red_a",
            leader=leader,
            wingmen=[_MockAircraft("A0200"), _MockAircraft("A0300")],
            formation_type=FormationType.LINE_ABREAST,
            spacing=500.0,
        )
        abreast = formation.get_desired_position(0)
        formation.formation_type = FormationType.WEDGE
        wedge = formation.get_desired_position(0)
        assert not np.allclose(abreast, wedge)

    def test_set_formation_type_respects_cooldown(self):
        leader = _MockAircraft("A0100")
        formation = Formation(
            formation_id="red_a",
            leader=leader,
            wingmen=[_MockAircraft("A0200")],
            formation_type=FormationType.LINE_ASTERN,
            spacing=500.0,
        )
        formation.configure_runtime(switch_cooldown_s=5.0)
        formation.update(0.2)
        formation.set_formation_type(FormationType.WEDGE)
        assert formation.formation_type == FormationType.WEDGE
        formation._update_formation_for_tactical_state()
        assert formation.formation_type == FormationType.WEDGE
        formation._current_time = 10.0
        formation._tactical_state = "engage"
        formation._dynamic_formation_enabled = True
        formation._update_formation_for_tactical_state()
        assert formation.formation_type == FormationType.WEDGE

    def test_reorganize_downgrades_wedge_after_loss(self):
        leader = _MockAircraft("A0100")
        wing_a = _MockAircraft("A0200")
        wing_b = _MockAircraft("A0300")
        wing_c = _MockAircraft("A0400")
        formation = Formation(
            formation_id="red_a",
            leader=leader,
            wingmen=[wing_a, wing_b, wing_c],
            formation_type=FormationType.WEDGE,
            spacing=500.0,
        )
        formation.configure_runtime(auto_adjust=True)
        wing_b.is_alive = False
        wing_c.is_alive = False
        formation.update(0.2)
        assert formation.formation_type == FormationType.LINE_ASTERN
        assert len(formation.wingmen) == 1

    def test_heading_tolerance_affects_in_formation(self):
        leader = _MockAircraft("A0100", position=[0, 0, 0], yaw_deg=0.0)
        wingman = _MockAircraft("A0200", position=[-900, 0, 0], yaw_deg=0.0)
        wingman.get_velocity = lambda: np.array([-200.0, 0.0, 0.0])
        formation = Formation(
            formation_id="red_a",
            leader=leader,
            wingmen=[wingman],
            formation_type=FormationType.LINE_ASTERN,
            spacing=900.0,
        )
        in_slot, _ = formation.check_wingman_position(wingman, tolerance=500.0)
        assert in_slot
        in_slot_with_heading, _ = formation.check_wingman_position(
            wingman,
            tolerance=500.0,
            heading_tolerance_deg=45.0,
        )
        assert not in_slot_with_heading


class TestFormationIntegration:

    def test_3v3_formation_info_after_step(self):
        env = MultipleCombatEnv("3v3/NoWeapon/FormationSelfplay")
        env.seed(0)
        env.reset()
        actions = [env.action_space.sample() for _ in range(env.num_agents)]
        result = env.step(actions)
        info = result[-1]

        assert "formation" in info
        assert "formations" in info
        assert set(info["formation"].keys()) == set(env.agents.keys())
        assert info["formation"]["A0100"]["role"] == "LEADER"
        assert info["formation"]["A0200"]["role"] == "WINGMAN"
        assert info["formation"]["B0100"]["role"] == "LEADER"
        assert info["formation"]["A0200"]["leader"] == "A0100"
        assert info["formations"]["red_a"]["leader"]["uid"] == "A0100"

    def test_1v1_has_no_formation_when_disabled(self):
        env = SingleCombatEnv("1v1/NoWeapon/Selfplay")
        env.seed(0)
        env.reset()
        actions = [env.action_space.sample() for _ in range(env.num_agents)]
        info = env.step(actions)[-1]
        assert "formation" not in info

    def test_formation_disabled_matches_baseline(self):
        env = MultipleCombatEnv("3v3/NoWeapon/Selfplay")
        env.seed(0)
        env.reset()
        info = env.step([env.action_space.sample() for _ in range(env.num_agents)])[-1]
        assert "formation" not in info
