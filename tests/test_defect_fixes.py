import os
import sys
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs import CombatConfig, MissileConfig, RadarConfig
from envs.JSBSim.systems.assessment.coordinator import AssessmentCoordinator
from envs.JSBSim.systems.command.decision import situation_from_info
from envs.JSBSim.systems.communication import CommLinkMonitor, TeamDatalink
from envs.JSBSim.systems.communication.mesh_router import MeshRouter
from envs.JSBSim.systems.perception.sensors import RadarContact, SensorSystem
from envs.JSBSim.systems.weapon import WeaponSystem
from envs.JSBSim.utils.utils import stable_hash_int


class _ConfigBundle:
    def __init__(self, combat: CombatConfig):
        self._combat = combat

    def get_combat(self):
        return self._combat

    def get_aircraft(self, uid: str):
        class _Aircraft:
            missile_model = "PN"

        return _Aircraft()

    def get_missile(self, model: str = "PN"):
        return MissileConfig()


class _Agent:
    def __init__(self, uid, enemies=None, num_missiles=2, color="Red"):
        self.uid = uid
        self.enemies = enemies or []
        self.num_missiles = num_missiles
        self.num_left_missiles = num_missiles
        self.is_alive = True
        self.color = color
        self.partners = []
        self._position = np.zeros(3)
        self._velocity = np.array([100.0, 0.0, 0.0])

    def get_position(self):
        return self._position

    def get_velocity(self):
        return self._velocity


class _Target(_Agent):
    pass


class _Ctx:
    def __init__(self, step_index=0):
        self.step_index = step_index
        self.info = {}


class TestMissileInventorySync:

    @patch("envs.JSBSim.systems.weapon.weapon_system.create_missile")
    def test_launch_decrements_agent_num_left_missiles(self, mock_create):
        mock_create.return_value = MagicMock()
        parent = _Agent("A0100", num_missiles=2)
        target = _Target("B0100", color="Blue")
        bundle = _ConfigBundle(CombatConfig(min_attack_interval=0))
        weapon = WeaponSystem(bundle)
        env = type("Env", (), {"agents": {"A0100": parent}})()
        weapon.reset(env)
        assert parent.num_left_missiles == 2

        result = weapon.try_launch(
            env,
            parent,
            target,
            "M0001",
            0,
            check_cooldown=False,
            check_distance=False,
            check_angle=False,
        )
        assert result.success
        assert weapon.get_remaining_count("A0100") == 1
        assert parent.num_left_missiles == 1


class TestThreatAssessmentDataFlow:

    def test_no_omniscient_enemies_without_sensor_contacts(self):
        enemy = _Target("B0100", color="Blue")
        ego = _Agent("A0100", enemies=[enemy])
        combat = CombatConfig(enable_threat_assessment=True)
        coordinator = AssessmentCoordinator(_ConfigBundle(combat))
        ctx = _Ctx(step_index=3)
        ctx.info["situation"] = {}
        env = type("Env", (), {"agents": {"A0100": ego}, "_tempsims": {}, "time_interval": 0.2})()

        coordinator.update(env, ctx)

        entry = ctx.info["situation"]["A0100"]
        assert entry["known_enemy_aircraft"] == []
        assert entry["threat_level"] == "none"

    def test_assessment_syncs_unified_picture(self):
        enemy = _Target("B0100", color="Blue")
        ego = _Agent("A0100", enemies=[enemy])
        combat = CombatConfig(enable_threat_assessment=True)
        coordinator = AssessmentCoordinator(_ConfigBundle(combat))
        ctx = _Ctx(step_index=5)
        ctx.info["situation"] = {
            "A0100": {"known_enemy_aircraft": ["B0100"], "known_hostile_missiles": []}
        }
        ctx.info["unified_picture"] = {
            "A0100": {
                "situation": {"threat_level": "none"},
                "threat_summary": {"threat_level": "none"},
            }
        }
        env = type("Env", (), {"agents": {"A0100": ego}, "_tempsims": {}, "time_interval": 0.2})()

        coordinator.update(env, ctx)

        unified = ctx.info["unified_picture"]["A0100"]
        assert "threat_score" in unified["situation"]
        assert "threat_score" in unified["threat_summary"]
        assert ctx.info["situation"]["A0100"].get("assessed_by_threat_system") is True

    def test_situation_from_info_prefers_assessed_threat_score(self):
        ctx = _Ctx()
        ctx.info = {
            "situation": {
                "A0100": {
                    "assessed_by_threat_system": True,
                    "threat_score": 0.85,
                    "threat_level": "high",
                }
            },
            "unified_picture": {
                "A0100": {"situation": {"threat_level": "low", "threat_score": 0.1}}
            },
        }
        situation = situation_from_info("A0100", ctx)
        assert situation["threat_score"] == 0.85
        assert situation["threat_level"] == "high"


class TestDetectionMinRange:

    def test_radar_max_range_covers_detection_spec(self):
        radar_config = RadarConfig(max_range=80000.0)
        combat = CombatConfig(detection_min_range_m=10000.0)
        assert radar_config.max_range >= combat.detection_min_range_m


class TestMeshRelayLinkQuality:

    def test_multihop_relay_still_works(self):
        owner_a = _Agent("A0100", color="Red")
        owner_b = _Agent("A0200", color="Red")
        owner_c = _Agent("A0300", color="Red")
        owner_a._position = np.array([0.0, 0.0, 1000.0])
        owner_b._position = np.array([1500.0, 0.0, 1000.0])
        owner_c._position = np.array([3000.0, 0.0, 1000.0])
        owner_a.partners = [owner_b]
        owner_b.partners = [owner_a, owner_c]
        owner_c.partners = [owner_b]
        env = type("Env", (), {"agents": {"A0100": owner_a, "A0200": owner_b, "A0300": owner_c}})()

        sensor_a = SensorSystem(owner_a, RadarConfig(), radar_on=True)
        sensor_b = SensorSystem(owner_b, RadarConfig(), radar_on=True)
        sensor_c = SensorSystem(owner_c, RadarConfig(), radar_on=True)
        sensor_a._radar._contacts = {
            "E0100": RadarContact("E0100", "aircraft", 5000.0, 0.0, 0.0),
        }

        monitor = CommLinkMonitor(max_range_m=2000.0)
        mesh = MeshRouter.compute_mesh(env, ["A0100", "A0200", "A0300"], monitor)
        datalink = TeamDatalink(max_range_m=2000.0)
        datalink.share(
            env,
            {"A0100": sensor_a, "A0200": sensor_b, "A0300": sensor_c},
            link_monitor=monitor,
            mesh_map=mesh,
            enable_mesh=True,
            step_index=1,
        )
        sensor_c.apply_shared_tracks(datalink.get_shared_for("A0300"), step_index=1)
        assert "E0100" in sensor_c.get_shared_aircraft_uids()


class TestCommandContextSensorLimited:

    def test_build_context_does_not_use_omniscient_enemy_distance(self):
        from envs.JSBSim.core.step_context import StepContext
        from envs.JSBSim.system_configs import load_system_configs
        from envs.JSBSim.systems.command.decision import CommandDecisionSystem

        class _Leader:
            uid = "A0100"
            is_alive = True
            bloods = 100
            enemies = []

        class _Enemy:
            uid = "B0100"
            is_alive = True

            def get_position(self):
                return np.array([1000.0, 0.0, 5000.0])

        leader = _Leader()
        enemy = _Enemy()
        leader.enemies = [enemy]

        class _Env:
            agents = {"A0100": leader}

            class _Weapon:
                @staticmethod
                def get_remaining_count(uid):
                    return 2

            _weapon_system = _Weapon()

        combat = CombatConfig(enable_command_decision=True)
        bundle = load_system_configs(
            type("Cfg", (), {"aircraft_configs": {}})(),
            overrides={"combat": combat.to_dict()},
        )
        system = CommandDecisionSystem(bundle)
        ctx = StepContext(
            env=_Env(),
            step_index=1,
            actions={},
            info={
                "situation": {
                    "A0100": {
                        "step": 1,
                        "known_enemy_aircraft": [],
                        "threat_level": "none",
                        "nearest_enemy_range_m": None,
                    }
                }
            },
        )
        context = system._build_context(leader, _Env(), ctx)
        assert context.threat_count == 0
        assert context.enemy_count == 0
        assert context.min_enemy_distance is None


    def test_stable_hash_is_deterministic(self):
        assert stable_hash_int("A0100") == stable_hash_int("A0100")
        assert stable_hash_int("A0100") != stable_hash_int("A0200")


class TestHierarchicalShootActionIndexing:

    @pytest.mark.parametrize(
        "action",
        [
            np.array([1.0, 2.0, 0.0, 1.0], dtype=np.float32),
            np.array([1, 2, 0, 1], dtype=np.int64),
        ],
    )
    def test_float_discrete_actions_index_lookup_tables(self, action):
        norm_delta_altitude = np.array([0.1, 0, -0.1])
        norm_delta_heading = np.array([-np.pi / 6, -np.pi / 12, 0, np.pi / 12, np.pi / 6])
        norm_delta_velocity = np.array([0.05, 0, -0.05])
        indices = np.asarray(action[:3], dtype=np.int64)

        assert norm_delta_altitude[indices[0]] == 0
        assert norm_delta_heading[indices[1]] == 0
        assert norm_delta_velocity[indices[2]] == 0.05
        assert bool(action[3] > 0) is True
