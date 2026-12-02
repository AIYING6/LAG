"""SearchEnv — BaseEnv shell for F-03 (not MultipleCombatEnv)."""

from __future__ import annotations

from typing import Any, Dict, Tuple

import numpy as np

from ..core.step_context import StepContext
from ..envs.env_base import BaseEnv
from .factory import SEARCH_TASK_NAMES
from .red_actuator import RedActuator
from .task import SearchMissionTask


class SearchEnv(BaseEnv):
    IS_SEARCH_ENV = True

    def __init__(self, config_name: str, session_overlay=None):
        super().__init__(config_name, session_overlay=session_overlay)
        self._create_records = False

    @property
    def share_observation_space(self):
        return self.task.share_observation_space

    def load_task(self) -> None:
        taskname = str(getattr(self.config, "task", "") or "").strip().lower()
        if taskname not in SEARCH_TASK_NAMES:
            raise ValueError(
                f"SearchEnv requires task in {sorted(SEARCH_TASK_NAMES)}, got {taskname!r}"
            )
        self.task = SearchMissionTask(self.config)

    def reset(self) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray]]:
        self.current_step = 0
        self._on_episode_reset()
        self.reset_simulators()
        self.task.reset(self)
        self._step_info = {}
        obs = self.get_obs()
        share_obs = self.get_state()
        return self._pack(obs), self._pack(share_obs)

    def reset_simulators(self) -> None:
        for sim in self._jsbsims.values():
            sim.reload()
        self._tempsims.clear()

    def step(self, action: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict]:
        self.current_step += 1
        info: Dict[str, Any] = {"current_step": self.current_step}
        if hasattr(self, "_aircraft_catalog"):
            info["aircraft_catalog"] = self._aircraft_catalog
        unpacked_action = self._unpack(action)
        ctx = StepContext.from_env(self, unpacked_action, info)
        self._scheduler.run_physics_pipeline(self, ctx)
        info = ctx.info
        if hasattr(self, "_aircraft_catalog"):
            info["aircraft_catalog"] = self._aircraft_catalog
        self._step_info = info

        obs = self.get_obs()
        share_obs = self.get_state()

        rewards = {}
        for agent_id in self.agents.keys():
            reward, info = self.task.get_reward(self, agent_id, info)
            rewards[agent_id] = [reward]
        alive_ego_rewards = [rewards[ego_id][0] for ego_id in self.ego_ids if self.agents[ego_id].is_alive]
        alive_enm_rewards = [rewards[enm_id][0] for enm_id in self.enm_ids if self.agents[enm_id].is_alive]
        ego_reward = np.mean(alive_ego_rewards) if alive_ego_rewards else 0.0
        enm_reward = np.mean(alive_enm_rewards) if alive_enm_rewards else 0.0
        for ego_id in self.ego_ids:
            rewards[ego_id] = [ego_reward if self.agents[ego_id].is_alive else 0.0]
        for enm_id in self.enm_ids:
            rewards[enm_id] = [enm_reward if self.agents[enm_id].is_alive else 0.0]

        dones = {}
        for agent_id in self.agents.keys():
            done, info = self.task.get_termination(self, agent_id, info)
            dones[agent_id] = [done]

        info = self._apply_effectiveness_tracking(ctx, dones, info)
        info = self._publish_cluster_snapshot(info)

        return self._pack(obs), self._pack(share_obs), self._pack(rewards), self._pack(dones), info

    def blend_agent_action(self, agent, rl_action):
        ego_ids = getattr(self, "ego_ids", []) or []
        enm_ids = getattr(self, "enm_ids", []) or []
        if agent.uid in enm_ids:
            return self.task.normalize_action(self, agent.uid, rl_action)
        if agent.uid in ego_ids:
            return self._red_actuator().resolve(agent, rl_action)
        return self._command_coordinator.blend_agent_action(agent, rl_action)

    def _on_episode_reset(self) -> None:
        super()._on_episode_reset()
        self._red_actuator_obj = RedActuator(self)
        self._red_actuator_obj.reset()

    def _red_actuator(self) -> RedActuator:
        act = getattr(self, "_red_actuator_obj", None)
        if act is None:
            act = RedActuator(self)
            self._red_actuator_obj = act
        return act
