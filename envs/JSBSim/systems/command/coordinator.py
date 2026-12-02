"""Unified command subsystem: decision, execution, and action blending."""

from typing import Dict

from ...system_configs.scenario_loader import SystemConfigBundle
from ..path_planning.guidance import MissionGuidance
from .action_blender import ActionBlender
from .decision_coordinator import DecisionCoordinator
from .executor import CommandExecutor
from .reposition import CommandRepositionPolicy
from .tracking_modes import TrackingMode, resolve_tracking_mode


class CommandCoordinator:
    """Facade for tactical decision, task execution, and optional RL action blending."""

    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs
        self._decision = DecisionCoordinator(system_configs)
        self._reposition = CommandRepositionPolicy(system_configs)
        self._executor = CommandExecutor(system_configs)
        combat = system_configs.get_combat()
        self._guidance = MissionGuidance(combat)
        self._action_blender = (
            ActionBlender(combat) if getattr(combat, "enable_action_blender", False) else None
        )

    @classmethod
    def from_system_configs(cls, system_configs: SystemConfigBundle) -> "CommandCoordinator":
        return cls(system_configs)

    @property
    def enabled(self) -> bool:
        return self._decision.enabled or self._executor.enabled or self._reposition.enabled

    def reset(self, env) -> None:
        self._decision.reset(env)
        self._executor.reset(env)

    def update(self, env, ctx, event_bus=None) -> None:
        if self._decision.enabled:
            self._decision.update(env, ctx, event_bus)
        if self._reposition.enabled:
            self._reposition.apply(env, ctx)
        if self._executor.enabled:
            self._executor.update(env, ctx)
        self._publish_tracking_snapshot(env, ctx)

    def _publish_tracking_snapshot(self, env, ctx) -> None:
        combat = self.system_configs.get_combat()
        snapshot: Dict[str, dict] = {}
        for uid, agent in env.agents.items():
            if not agent.is_alive:
                continue
            mode = resolve_tracking_mode(agent, combat)
            snapshot[uid] = {
                "mode": mode.value,
                "active": getattr(agent, "mission_waypoint", None) is not None,
            }
        if snapshot:
            ctx.info["command_tracking"] = snapshot

    def blend_agent_action(self, agent, rl_action):
        if self._action_blender is None:
            return rl_action
        guidance = self._guidance.compute_guidance_action(agent)
        return self._action_blender.blend(rl_action, guidance)
