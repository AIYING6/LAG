"""Search mission termination — no combat wipe victory."""

from ..termination_conditions.termination_condition_base import BaseTerminationCondition


class SearchAgentLoss(BaseTerminationCondition):
    def get_termination(self, task, env, agent_id, info=None):
        info = dict(info or {})
        agent = env.agents[agent_id]
        if agent.is_shotdown:
            self.log_once(
                f"{agent_id}:shotdown",
                f"{agent_id} has been shot down! Total Steps={env.current_step}",
            )
            return True, False, info
        if agent.is_crash:
            self.log_once(
                f"{agent_id}:crash",
                f"{agent_id} has crashed! Total Steps={env.current_step}",
            )
            return True, False, info
        return False, False, info


class SearchMissionComplete(BaseTerminationCondition):
    def get_termination(self, task, env, agent_id, info=None):
        info = dict(info or {})
        if info.get("cluster_mission_complete"):
            return True, True, info
        return False, False, info
