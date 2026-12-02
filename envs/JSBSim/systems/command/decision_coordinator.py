"""Environment-level command decision coordinator."""

from typing import Dict

from ...system_configs.scenario_loader import SystemConfigBundle
from ..formation import FormationRole
from .decision import CommandDecisionSystem


class DecisionCoordinator:
    """Run rule-based command decisions for formation leaders each step."""

    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs
        self._systems: Dict[str, CommandDecisionSystem] = {}

    @property
    def enabled(self) -> bool:
        return bool(getattr(self.system_configs.get_combat(), "enable_command_decision", False))

    @classmethod
    def from_system_configs(cls, system_configs: SystemConfigBundle) -> "DecisionCoordinator":
        return cls(system_configs)

    def reset(self, env) -> None:
        self._systems.clear()
        if not self.enabled:
            return
        for uid, agent in env.agents.items():
            role = getattr(agent, "formation_role", FormationRole.FREE)
            if role.is_leader:
                system = CommandDecisionSystem(self.system_configs)
                system.reset()
                self._systems[uid] = system
                agent._command_decision_system = system

    def update(self, env, ctx, event_bus) -> None:
        if not self.enabled:
            return

        self._sync_leader_systems(env)

        current_time = float(ctx.step_index) * float(env.time_interval)
        leader_snapshot: Dict[str, dict] = {}
        agent_snapshot: Dict[str, dict] = {}

        for leader_uid, system in self._systems.items():
            leader = env.agents.get(leader_uid)
            if leader is None or not leader.is_alive:
                continue
            result = system.decide(leader, env, ctx)
            leader_snapshot[leader_uid] = result.to_dict()
            leader_snapshot[leader_uid]["engagement_rule"] = system._engagement_rule.name

        for uid in env.agents.keys():
            pending = []
            for system in self._systems.values():
                pending.extend(system.get_pending_for(uid, current_time))
            agent_snapshot[uid] = {
                "pending_commands": [command.to_dict() for command in pending],
                "is_leader": uid in self._systems,
            }

        ctx.info["command_decision"] = leader_snapshot
        ctx.info["commands"] = agent_snapshot

        command_plans = {}
        for leader_uid, snapshot in leader_snapshot.items():
            task_plan = snapshot.get("task_plan")
            if isinstance(task_plan, dict) and task_plan.get("plan_id"):
                command_plans[task_plan["plan_id"]] = {
                    "leader_uid": leader_uid,
                    **task_plan,
                }
        if command_plans:
            ctx.info["command_plans"] = command_plans

    def _sync_leader_systems(self, env) -> None:
        """Rebind decision systems when formation leader changes mid-episode."""
        current_leaders = {
            uid
            for uid, agent in env.agents.items()
            if agent.is_alive and getattr(agent, "formation_role", FormationRole.FREE).is_leader
        }
        for stale_uid in list(self._systems.keys()):
            if stale_uid not in current_leaders:
                stale_agent = env.agents.get(stale_uid)
                if stale_agent is not None and hasattr(stale_agent, "_command_decision_system"):
                    delattr(stale_agent, "_command_decision_system")
                del self._systems[stale_uid]

        for leader_uid in current_leaders:
            if leader_uid in self._systems:
                continue
            system = CommandDecisionSystem(self.system_configs)
            system.reset()
            self._systems[leader_uid] = system
            env.agents[leader_uid]._command_decision_system = system
