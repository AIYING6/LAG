import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.event_bus import SimEventType
from envs.JSBSim.core.step_context import StepContext
from envs.JSBSim.system_configs import CombatConfig, load_system_configs
from envs.JSBSim.systems.effectiveness import CombatEffectivenessTracker


class _MockAgent:
    def __init__(self, uid, color, alive=True, enemies=None, is_shotdown=False):
        self.uid = uid
        self.color = color
        self.is_alive = alive
        self.is_shotdown = is_shotdown
        self.enemies = enemies or []

    def get_position(self):
        return [0.0, 0.0, 5000.0]

    def get_velocity(self):
        return [200.0, 0.0, 0.0]


class TestCombatEffectivenessTracker:

    def test_missile_events_update_hit_and_exchange_ratio(self):
        combat = CombatConfig(enable_effectiveness_eval=True)
        tracker = CombatEffectivenessTracker(combat)
        red = _MockAgent("A0100", "Red")
        blue = _MockAgent("B0100", "Blue", alive=False)
        env = type("Env", (), {"agents": {"A0100": red, "B0100": blue}})()
        tracker.reset(env)

        tracker.process_events(
            [
                {
                    "type": SimEventType.MISSILE_LAUNCHED.value,
                    "step": 1,
                    "missile_uid": "M0001",
                    "parent_uid": "A0100",
                },
                {
                    "type": SimEventType.MISSILE_HIT.value,
                    "step": 2,
                    "missile_uid": "M0001",
                    "parent_uid": "A0100",
                    "target_uid": "B0100",
                },
            ]
        )
        tracker.update_step(env, StepContext(env=env, step_index=2, info={}))

        summary = tracker.get_summary(env, episode_done=True)
        assert summary["agents"]["A0100"]["missiles_fired"] == 1
        assert summary["agents"]["A0100"]["missiles_hit"] == 1
        assert summary["agents"]["A0100"]["first_shot_hit"] is True
        assert summary["teams"]["Red"]["kills"] == 1
        assert summary["summary"]["missile_efficiency"] == 1.0

    def test_first_shot_miss_does_not_count_as_first_shot_hit(self):
        combat = CombatConfig(enable_effectiveness_eval=True)
        tracker = CombatEffectivenessTracker(combat)
        red = _MockAgent("A0100", "Red")
        env = type("Env", (), {"agents": {"A0100": red}})()
        tracker.reset(env)
        tracker.process_events(
            [
                {
                    "type": SimEventType.MISSILE_LAUNCHED.value,
                    "step": 1,
                    "missile_uid": "M0001",
                    "parent_uid": "A0100",
                },
                {
                    "type": SimEventType.MISSILE_MISS.value,
                    "step": 2,
                    "missile_uid": "M0001",
                    "parent_uid": "A0100",
                    "target_uid": "B0100",
                },
            ]
        )
        assert tracker.get_summary(env)["agents"]["A0100"]["first_shot_hit"] is False

    def test_target_detected_increments_detection_count(self):
        combat = CombatConfig(enable_effectiveness_eval=True, effectiveness_track_sa=True)
        tracker = CombatEffectivenessTracker(combat)
        red = _MockAgent("A0100", "Red", enemies=[_MockAgent("B0100", "Blue")])
        env = type("Env", (), {"agents": {"A0100": red}})()
        tracker.reset(env)
        tracker.process_events(
            [
                {
                    "type": SimEventType.TARGET_DETECTED.value,
                    "step": 1,
                    "observer_uid": "A0100",
                    "target_uid": "B0100",
                }
            ]
        )
        ctx = StepContext(
            env=env,
            step_index=1,
            info={"situation": {"A0100": {"known_enemy_aircraft": ["B0100"], "threat_score": 0.5}}},
        )
        tracker.update_step(env, ctx)
        assert tracker.get_summary(env)["agents"]["A0100"]["detection_count"] == 1
        assert tracker.get_summary(env)["agents"]["A0100"]["sa_score"] > 0.0

    def test_loss_counted_when_agent_dies(self):
        combat = CombatConfig(enable_effectiveness_eval=True)
        tracker = CombatEffectivenessTracker(combat)
        red = _MockAgent("A0100", "Red", alive=False, is_shotdown=True)
        env = type("Env", (), {"agents": {"A0100": red}})()
        tracker.reset(env)
        tracker.update_step(env, StepContext(env=env, step_index=1, info={}))
        summary = tracker.get_summary(env)
        assert summary["teams"]["Red"]["losses"] == 1
        assert summary["agents"]["A0100"]["times_hit"] == 1

    def test_disabled_by_default_in_bundle(self):
        bundle = load_system_configs(type("Cfg", (), {"aircraft_configs": {}})())
        combat = bundle.get_combat()
        assert combat.enable_effectiveness_eval is False
