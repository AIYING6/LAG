"""Formation keeping reward (minimal, adapted from CAC formation_reward.py)."""

import numpy as np

from ..systems.formation import FormationRole
from .reward_function_base import BaseRewardFunction


class FormationKeepingReward(BaseRewardFunction):
    """Reward wingmen for staying near desired formation slot (leaders get 0)."""

    def __init__(self, config):
        super().__init__(config)
        self.max_deviation = float(getattr(config, "formation_max_deviation_m", 2000.0))
        self.keeping_bonus = float(getattr(config, "formation_keeping_bonus", 0.05))
        self.deviation_penalty = float(getattr(config, "formation_deviation_penalty", -0.001))
        self.reward_item_names = ["FormationKeepingReward", "position_reward", "heading_reward"]

    def get_reward(self, task, env, agent_id):
        agent = env.agents[agent_id]
        if getattr(agent, "formation_role", FormationRole.FREE) != FormationRole.WINGMAN:
            return self._process(0.0, agent_id, (0.0, 0.0))

        formation = getattr(agent, "formation", None)
        leader = getattr(agent, "formation_leader", None)
        if formation is None or leader is None or not leader.is_alive or not agent.is_alive:
            return self._process(0.0, agent_id, (0.0, 0.0))

        try:
            desired = formation.get_wingman_desired_world_position(agent)
            deviation = float(np.linalg.norm(agent.get_position() - desired))
        except Exception:
            return self._process(0.0, agent_id, (0.0, 0.0))

        tolerance = float(getattr(env.system_configs.get_combat(), "formation_spacing_tolerance_m", 500.0))
        if deviation <= tolerance:
            position_reward = self.keeping_bonus
        elif deviation < self.max_deviation:
            normalized = deviation / max(self.max_deviation, 1.0)
            position_reward = self.deviation_penalty * self.max_deviation * normalized
        else:
            position_reward = self.deviation_penalty * self.max_deviation * 2.0

        heading_reward = 0.0
        leader_vel = leader.get_velocity()
        agent_vel = agent.get_velocity()
        leader_speed = float(np.linalg.norm(leader_vel))
        agent_speed = float(np.linalg.norm(agent_vel))
        if leader_speed > 10.0 and agent_speed > 10.0:
            cos_angle = float(np.clip(
                np.dot(leader_vel / leader_speed, agent_vel / agent_speed),
                -1.0,
                1.0,
            ))
            if cos_angle > 0.95:
                heading_reward = self.keeping_bonus * 0.5
            elif cos_angle > 0.7:
                heading_reward = self.keeping_bonus * 0.2
            elif cos_angle < 0.3:
                heading_reward = -self.keeping_bonus

        return self._process(position_reward + heading_reward, agent_id, (position_reward, heading_reward))
