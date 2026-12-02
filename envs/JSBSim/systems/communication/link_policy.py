"""Apply communication link policies (RTB on sustained link loss)."""

from ...system_configs.scenario_loader import SystemConfigBundle
from ..command.decision_types import EngagementRule
from ..command.task_assignment import AssignedTask
from ..command.engagement import set_agent_engagement_rule


class CommLinkPolicy:
    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs

    def apply(self, env, ctx) -> None:
        combat = self.system_configs.get_combat()
        if not bool(getattr(combat, "enable_communication", False)):
            return
        if not bool(getattr(combat, "enable_sensor_system", False)):
            return

        threshold_s = float(getattr(combat, "comm_rtb_on_link_down_s", 0.0))
        if threshold_s <= 0.0:
            return

        comm_network = ctx.info.get("comm_network") or {}
        dt = float(env.time_interval)
        triggered = []

        for uid, agent in env.agents.items():
            if not agent.is_alive:
                agent._comm_link_down_elapsed = 0.0
                continue

            entry = comm_network.get(uid, {})
            if str(entry.get("link_state", "up")) == "down":
                elapsed = float(getattr(agent, "_comm_link_down_elapsed", 0.0)) + dt
                agent._comm_link_down_elapsed = elapsed
            else:
                agent._comm_link_down_elapsed = 0.0
                continue

            if agent._comm_link_down_elapsed < threshold_s:
                continue

            current = getattr(agent, "assigned_task", AssignedTask.FREE)
            if current in (AssignedTask.RTB, AssignedTask.EVADE):
                continue

            agent.assigned_task = AssignedTask.RTB
            agent.assigned_target = None
            agent.assigned_target_id = None
            agent.mission_waypoint = self._rtb_waypoint(agent)
            set_agent_engagement_rule(agent, EngagementRule.WEAPONS_HOLD)
            triggered.append(uid)

        if triggered:
            ctx.info.setdefault("comm_events", []).append(
                {
                    "type": "link_down_rtb",
                    "step_index": ctx.step_index,
                    "agent_uids": triggered,
                }
            )

    @staticmethod
    def _rtb_waypoint(agent):
        pos = agent.get_position()
        import numpy as np

        return np.array([0.0, 0.0, pos[2]], dtype=float)
