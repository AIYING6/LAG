import sys
import os

import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.core.event_bus import SimEventType
from envs.JSBSim.core.scheduler import SimulationPhase, SimulationScheduler
from envs.JSBSim.core.step_context import StepContext


class _FakeAgent:
    def __init__(self):
        self.last_action = None

    def set_property_values(self, action_var, action):
        self.last_action = action


class _FakeTask:
    action_var = []
    step_called = False

    def normalize_action(self, env, agent_id, action):
        return action

    def step(self, env):
        _FakeTask.step_called = True


class _FakeEnv:
    agent_interaction_steps = 2
    current_step = 1

    def __init__(self):
        self.agents = {"A0100": _FakeAgent()}
        self.task = _FakeTask()
        self._jsbsims = {"A0100": _RunCounter()}
        self._tempsims = {"M0001": _RunCounter()}

    @property
    def time_interval(self):
        return 0.2


class _RunCounter:
    def __init__(self):
        self.runs = 0

    def run(self):
        self.runs += 1


class TestSimulationScheduler:

    def test_default_phase_order(self):
        scheduler = SimulationScheduler()
        env = _FakeEnv()
        _FakeTask.step_called = False
        ctx = StepContext.from_env(env, {"A0100": [1, 2, 3, 4]}, {"current_step": 1})

        scheduler.run_physics_pipeline(env, ctx)

        assert env.agents["A0100"].last_action == [1, 2, 3, 4]
        assert env._jsbsims["A0100"].runs == env.agent_interaction_steps
        assert env._tempsims["M0001"].runs == env.agent_interaction_steps
        assert _FakeTask.step_called is True

        event_types = [event["type"] for event in scheduler.event_bus.events]
        assert event_types == [
            SimEventType.STEP_BEGIN.value,
            SimEventType.ACTION_APPLIED.value,
            SimEventType.PHYSICS_TICK.value,
            SimEventType.SYSTEMS_UPDATE.value,
            SimEventType.TASK_STEP.value,
            SimEventType.STEP_END.value,
        ]

    def test_reset_clears_events(self):
        scheduler = SimulationScheduler()
        env = _FakeEnv()
        ctx = StepContext.from_env(env, {"A0100": [0]}, {"current_step": 1})
        scheduler.run_physics_pipeline(env, ctx)
        assert len(scheduler.event_bus.events) > 0
        scheduler.reset(env)
        assert len(scheduler.event_bus.events) == 0

    def test_unknown_phase_raises(self):
        scheduler = SimulationScheduler(phase_order=[SimulationPhase.APPLY_ACTION, "invalid"])
        env = _FakeEnv()
        ctx = StepContext.from_env(env, {"A0100": [0]}, {"current_step": 1})
        with pytest.raises(ValueError, match="Unknown simulation phase"):
            scheduler.run_physics_pipeline(env, ctx)

    def test_coordinated_pipeline_runs_weapon_after_physics(self):
        class _WeaponCounter:
            def __init__(self):
                self.updates = 0

            def update(self, env, ctx, event_bus):
                self.updates += 1

        class _CoordinatedEnv(_FakeEnv):
            def uses_coordinated_pipeline(self):
                return True

            def blend_agent_action(self, agent, rl_action):
                return rl_action

            def __init__(self):
                super().__init__()
                self._weapon_system = _WeaponCounter()

        scheduler = SimulationScheduler()
        env = _CoordinatedEnv()
        ctx = StepContext.from_env(env, {"A0100": [1, 2, 3, 4]}, {"current_step": 1})
        scheduler.run_physics_pipeline(env, ctx)

        assert env.agents["A0100"].last_action == [1, 2, 3, 4]
        assert env._weapon_system.updates == 1
        event_types = [event["type"] for event in scheduler.event_bus.events]
        systems_idx = event_types.index(SimEventType.SYSTEMS_UPDATE.value)
        physics_idx = event_types.index(SimEventType.PHYSICS_TICK.value)
        assert systems_idx < physics_idx
