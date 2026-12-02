import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.step_context import StepContext
from envs.JSBSim.system_configs import CombatConfig, load_system_configs
from envs.JSBSim.systems.assessment import AssessmentCoordinator, BattlefieldAdvantage, BattlefieldAssessment
from envs.JSBSim.systems.assessment.threat import ThreatAssessment
from envs.JSBSim.systems.command import CommandDecisionSystem
from envs.JSBSim.systems.formation import FormationRole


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
        bloods=100.0,
        formation_role=FormationRole.FREE,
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
        self.bloods = bloods
        self.max_bloods = 100.0
        self.fuel_norm = 1.0
        self.formation_role = formation_role

    def get_position(self):
        return self._position

    def get_velocity(self):
        return self._velocity


class _MockMissile:
    def __init__(self, uid, position, target=None, velocity=None):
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


class TestBattlefieldAssessment:

    def test_numerical_superiority_scores_positive(self):
        combat = CombatConfig(enable_threat_assessment=True)
        assessor = BattlefieldAssessment(combat, ThreatAssessment(combat))
        red_team = [
            _MockAircraft("A0100", "Red", [0.0, 0.0, 6000.0], num_left_missiles=2),
            _MockAircraft("A0200", "Red", [1000.0, 0.0, 6000.0], num_left_missiles=2),
            _MockAircraft("A0300", "Red", [2000.0, 0.0, 6000.0], num_left_missiles=2),
        ]
        blue_team = [
            _MockAircraft("B0100", "Blue", [10000.0, 0.0, 3000.0], num_left_missiles=1),
            _MockAircraft("B0200", "Blue", [11000.0, 0.0, 3000.0], num_left_missiles=1),
        ]
        result = assessor.assess(red_team, blue_team)
        assert result.force_comparison.numerical_ratio == 1.5
        assert result.overall_score > 0.0
        assert result.overall_advantage >= BattlefieldAdvantage.NEUTRAL
        assert result.recommended_phase in ("engagement", "pursuit", "approach")

    def test_incoming_missile_recommends_defensive(self):
        combat = CombatConfig(enable_threat_assessment=True)
        assessor = BattlefieldAssessment(combat, ThreatAssessment(combat))
        red = _MockAircraft("A0100", "Red", [0.0, 0.0, 5000.0])
        blue = _MockAircraft("B0100", "Blue", [20000.0, 0.0, 5000.0])
        missile = _MockMissile("M0001", [3000.0, 0.0, 5000.0], target=red)
        result = assessor.assess([red], [blue], [missile])
        assert result.imminent_threat is True
        assert result.recommended_phase == "defensive"

    def test_trend_improves_after_score_increase(self):
        combat = CombatConfig(enable_threat_assessment=True)
        assessor = BattlefieldAssessment(combat, ThreatAssessment(combat))
        weak_enemy = [_MockAircraft("B0100", "Blue", [30000.0, 0.0, 1000.0])]
        strong_team = [_MockAircraft("A0100", "Red", [0.0, 0.0, 8000.0], num_left_missiles=4)]

        assessor.assess([_MockAircraft("A0100", "Red", [0.0, 0.0, 1000.0])], weak_enemy)
        assessor.assess([_MockAircraft("A0100", "Red", [0.0, 0.0, 2000.0])], weak_enemy)
        result = assessor.assess(strong_team, weak_enemy)
        assert result.trend in ("improving", "stable")


class TestAssessmentCoordinatorBattlefield:

    def test_writes_team_and_leader_battlefield_blocks(self):
        combat = CombatConfig(
            enable_threat_assessment=True,
            enable_battlefield_assessment=True,
            battlefield_update_interval_s=0.0,
        )
        bundle = load_system_configs(
            type("Cfg", (), {"aircraft_configs": {}})(),
            overrides={"combat": combat.to_dict()},
        )
        coordinator = AssessmentCoordinator.from_system_configs(bundle)

        enemy = _MockAircraft("B0100", "Blue", [12000.0, 0.0, 4000.0], num_left_missiles=1)
        leader = _MockAircraft(
            "A0100",
            "Red",
            [0.0, 0.0, 7000.0],
            enemies=[enemy],
            num_left_missiles=2,
            formation_role=FormationRole.LEADER,
        )
        wingman = _MockAircraft(
            "A0200",
            "Red",
            [1000.0, 0.0, 7000.0],
            enemies=[enemy],
            num_left_missiles=2,
        )
        enemy.enemies = [leader, wingman]
        env = type(
            "Env",
            (),
            {
                "agents": {"A0100": leader, "A0200": wingman, "B0100": enemy},
                "_tempsims": {},
                "time_interval": 0.2,
            },
        )()
        ctx = StepContext(env=env, step_index=2, actions={}, info={})

        coordinator.update(env, ctx, event_bus=None)

        assert "Red" in ctx.info["battlefield"]
        assert ctx.info["battlefield"]["Red"]["overall_score"] > 0.0
        assert ctx.info["battlefield"]["A0100"]["recommended_phase"]
        assert "situation" in ctx.info


class TestCommandBattlefieldIntegration:

    def test_withdrawal_phase_triggers_rtb_when_enabled(self):
        leader = _MockAircraft("A0100", "Red", [0.0, 0.0, 5000.0], formation_role=FormationRole.LEADER)
        env = type("Env", (), {"time_interval": 0.2})()
        combat = CombatConfig(
            enable_command_decision=True,
            command_decision_interval=0.0,
            command_use_battlefield_assessment=True,
        )
        bundle = load_system_configs(type("Cfg", (), {"aircraft_configs": {}})(), overrides={"combat": combat.to_dict()})
        system = CommandDecisionSystem(bundle)
        ctx = StepContext(
            env=env,
            step_index=1,
            actions={},
            info={
                "battlefield": {
                    "Red": {
                        "overall_score": -0.6,
                        "recommended_phase": "withdrawal",
                        "advantage": "OVERWHELMING_DISADVANTAGE",
                        "imminent_threat": False,
                    }
                },
                "formation": {"A0100": {"formation_id": "red_a", "role": "LEADER"}},
            },
        )
        result = system.decide(leader, env, ctx)
        assert result.recommended_action == "rtb"
