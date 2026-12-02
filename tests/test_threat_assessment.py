import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.step_context import StepContext
from envs.JSBSim.system_configs import CombatConfig, load_system_configs
from envs.JSBSim.systems.assessment import AssessmentCoordinator, ThreatAssessment


class _MockAircraft:
    def __init__(
        self,
        uid,
        color,
        position,
        velocity=None,
        alive=True,
        enemies=None,
        num_left_missiles=0,
    ):
        self.uid = uid
        self.color = color
        self._position = np.asarray(position, dtype=float)
        self._velocity = np.asarray(
            velocity if velocity is not None else [200.0, 0.0, 0.0],
            dtype=float,
        )
        self.is_alive = alive
        self.enemies = enemies or []
        self.num_left_missiles = num_left_missiles

    def get_position(self):
        return self._position

    def get_velocity(self):
        return self._velocity


class _MockMissile:
    def __init__(self, uid, position, velocity=None, target=None):
        self.uid = uid
        self.is_alive = True
        self.target_aircraft = target
        self._position = np.asarray(position, dtype=float)
        self._velocity = np.asarray(
            velocity if velocity is not None else [-300.0, 0.0, 0.0],
            dtype=float,
        )

    def get_position(self):
        return self._position

    def get_velocity(self):
        return self._velocity


class TestThreatAssessment:

    def test_close_head_on_threat_scores_higher_than_distant_target(self):
        combat = CombatConfig()
        assessor = ThreatAssessment(combat)
        ego = _MockAircraft("A0100", "Red", [0.0, 0.0, 5000.0])
        close = _MockAircraft(
            "B0100",
            "Blue",
            [4000.0, 0.0, 5000.0],
            velocity=[-250.0, 0.0, 0.0],
            num_left_missiles=2,
        )
        far = _MockAircraft(
            "B0200",
            "Blue",
            [40000.0, 0.0, 5000.0],
            velocity=[0.0, 200.0, 0.0],
            num_left_missiles=0,
        )

        _, close_score, _ = assessor.assess(ego, close)
        _, far_score, _ = assessor.assess(ego, far)
        assert close_score > far_score

    def test_incoming_missile_marks_imminent_threat(self):
        combat = CombatConfig()
        assessor = ThreatAssessment(combat)
        ego = _MockAircraft("A0100", "Red", [0.0, 0.0, 5000.0], enemies=[])
        missile = _MockMissile("M0001", [2500.0, 0.0, 5000.0], target=ego)

        summary = assessor.summarize_agent_threats(ego, [], [missile])
        assert summary["imminent_threat"] is True
        assert summary["threat_level"] == "critical"
        assert summary["top_threats"][0]["is_missile"] is True

    def test_sorted_threats_limits_to_five(self):
        combat = CombatConfig()
        assessor = ThreatAssessment(combat)
        ego = _MockAircraft("A0100", "Red", [0.0, 0.0, 5000.0])
        enemies = [
            _MockAircraft(f"B{i:04d}", "Blue", [5000.0 + i * 500.0, 0.0, 5000.0])
            for i in range(8)
        ]
        records = assessor.get_sorted_threats(ego, enemies)
        assert len(records) <= 5
        assert records[0]["score"] >= records[-1]["score"]


class TestAssessmentCoordinator:

    def test_disabled_by_default(self):
        scenario = type("Cfg", (), {"aircraft_configs": {}})()
        bundle = load_system_configs(scenario)
        coordinator = AssessmentCoordinator.from_system_configs(bundle)
        assert not coordinator.enabled

    def test_update_enriches_situation_when_enabled(self):
        combat = CombatConfig(enable_threat_assessment=True)
        bundle = load_system_configs(
            type("Cfg", (), {"aircraft_configs": {}})(),
            overrides={"combat": combat.to_dict()},
        )
        coordinator = AssessmentCoordinator.from_system_configs(bundle)

        enemy = _MockAircraft(
            "B0100",
            "Blue",
            [6000.0, 0.0, 5000.0],
            velocity=[-200.0, 0.0, 0.0],
            num_left_missiles=1,
        )
        ego = _MockAircraft(
            "A0100",
            "Red",
            [0.0, 0.0, 5000.0],
            enemies=[enemy],
        )
        env = type(
            "Env",
            (),
            {
                "agents": {"A0100": ego},
                "_tempsims": {},
            },
        )()
        ctx = StepContext(env=env, step_index=3, actions={}, info={
            "situation": {
                "A0100": {
                    "known_enemy_aircraft": ["B0100"],
                    "known_hostile_missiles": [],
                }
            }
        })

        coordinator.update(env, ctx, event_bus=None)

        situation = ctx.info["situation"]["A0100"]
        assert situation["threat_score"] > 0.0
        assert situation["top_threats"]
        assert situation["top_threats"][0]["target_id"] == "B0100"
        assert "threat_level" in situation

    def test_config_fields_load_from_overrides(self):
        combat = CombatConfig(
            enable_threat_assessment=True,
            threat_critical_distance_m=4000.0,
            threat_w_distance=0.4,
        )
        assessor = ThreatAssessment(combat)
        assert assessor.critical_distance == 4000.0
        assert assessor.w_distance == 0.4
