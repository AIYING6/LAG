import logging
from typing import List, Optional

from .event_bus import EventBus, SimEventType
from .step_context import StepContext

logger = logging.getLogger(__name__)


class SimulationPhase:
    APPLY_ACTION = "apply_action"
    PHYSICS_TICK = "physics_tick"
    SYSTEMS_UPDATE = "systems_update"
    WEAPON_UPDATE = "weapon_update"
    TASK_STEP = "task_step"


DEFAULT_PHASE_ORDER: List[str] = [
    SimulationPhase.APPLY_ACTION,
    SimulationPhase.PHYSICS_TICK,
    SimulationPhase.SYSTEMS_UPDATE,
    SimulationPhase.TASK_STEP,
]

COORDINATED_PHASE_ORDER: List[str] = [
    SimulationPhase.SYSTEMS_UPDATE,
    SimulationPhase.APPLY_ACTION,
    SimulationPhase.PHYSICS_TICK,
    SimulationPhase.WEAPON_UPDATE,
    SimulationPhase.TASK_STEP,
]


class SimulationScheduler:
    """Runs the fixed per-step simulation pipeline.

    Phase order:
        apply_action -> physics_tick -> systems_update -> task_step

    ``systems_update`` runs weapon and sensor subsystems when present.
    """

    def __init__(
        self,
        event_bus: Optional[EventBus] = None,
        phase_order: Optional[List[str]] = None,
        trace_phases: bool = False,
    ):
        self.event_bus = event_bus or EventBus()
        self.phase_order = list(phase_order or DEFAULT_PHASE_ORDER)
        self.trace_phases = trace_phases

    def reset(self, env) -> None:
        self.event_bus.clear()

    def run_physics_pipeline(self, env, ctx: StepContext) -> None:
        phase_order = self._resolve_phase_order(env)
        for phase in phase_order:
            if self.trace_phases:
                logger.debug("Simulation phase: %s (step=%s)", phase, ctx.step_index)
            if phase == SimulationPhase.APPLY_ACTION:
                self._apply_action(env, ctx)
            elif phase == SimulationPhase.PHYSICS_TICK:
                self._physics_tick(env, ctx)
            elif phase == SimulationPhase.SYSTEMS_UPDATE:
                self._systems_update(env, ctx)
            elif phase == SimulationPhase.WEAPON_UPDATE:
                self._weapon_update(env, ctx)
            elif phase == SimulationPhase.TASK_STEP:
                self._task_step(env, ctx)
            else:
                raise ValueError(f"Unknown simulation phase: {phase}")
        if hasattr(env, "_perception_coordinator"):
            env._perception_coordinator.finalize_comm_messages(env, ctx, self.event_bus)
        self.event_bus.emit(SimEventType.STEP_END, step=ctx.step_index)

    def _resolve_phase_order(self, env) -> List[str]:
        if hasattr(env, "uses_coordinated_pipeline") and env.uses_coordinated_pipeline():
            return COORDINATED_PHASE_ORDER
        return self.phase_order

    def _apply_action(self, env, ctx: StepContext) -> None:
        self.event_bus.emit(SimEventType.STEP_BEGIN, step=ctx.step_index)
        for agent_id in env.agents.keys():
            a_action = env.task.normalize_action(env, agent_id, ctx.actions[agent_id])
            if hasattr(env, "blend_agent_action"):
                a_action = env.blend_agent_action(env.agents[agent_id], a_action)
            agent = env.agents[agent_id]
            agent.set_property_values(env.task.action_var, a_action)
            if hasattr(env, "apply_rotary_collective"):
                env.apply_rotary_collective(agent, a_action)
        self.event_bus.emit(SimEventType.ACTION_APPLIED, step=ctx.step_index)

    def _physics_tick(self, env, ctx: StepContext) -> None:
        from ..systems.command.tracking_modes import (
            stabilize_jet_patrol_state,
            stabilize_rotary_patrol_state,
        )

        for _ in range(env.agent_interaction_steps):
            for sim in env._jsbsims.values():
                sim.run()
            for sim in env._tempsims.values():
                sim.run()
            for sim in env._jsbsims.values():
                stabilize_rotary_patrol_state(sim)
                stabilize_jet_patrol_state(sim)
        self.event_bus.emit(SimEventType.PHYSICS_TICK, step=ctx.step_index)

    def _systems_update(self, env, ctx: StepContext) -> None:
        """Run tactical subsystems before actions when coordinated pipeline is active.

        In coordinated mode (action blender / auto command / path planning), decisions
        for step N use the world state at the end of step N-1, then actions apply.
        """
        coordinated = hasattr(env, "uses_coordinated_pipeline") and env.uses_coordinated_pipeline()
        if not coordinated and hasattr(env, "_weapon_system"):
            env._weapon_system.update(env, ctx, self.event_bus)
        if hasattr(env, "_perception_coordinator"):
            env._perception_coordinator.update(env, ctx, self.event_bus)
        if hasattr(env, "_assessment_coordinator"):
            env._assessment_coordinator.update(env, ctx, self.event_bus)
        if hasattr(env, "_formation_manager"):
            env._formation_manager.update(env, ctx, self.event_bus)
        if hasattr(env, "_cluster_coordinator") and env._cluster_coordinator is not None:
            env._cluster_coordinator.pre_command(env, ctx)
        if hasattr(env, "_command_coordinator"):
            env._command_coordinator.update(env, ctx, self.event_bus)
        if hasattr(env, "_path_planning_coordinator"):
            env._path_planning_coordinator.update(env, ctx)
        if hasattr(env, "_cluster_coordinator") and env._cluster_coordinator is not None:
            env._cluster_coordinator.post_command(env, ctx)
        self.event_bus.emit(SimEventType.SYSTEMS_UPDATE, step=ctx.step_index)

    def _weapon_update(self, env, ctx: StepContext) -> None:
        if hasattr(env, "_weapon_system"):
            env._weapon_system.update(env, ctx, self.event_bus)

    def _task_step(self, env, ctx: StepContext) -> None:
        env.task.step(env)
        self.event_bus.emit(SimEventType.TASK_STEP, step=ctx.step_index)
