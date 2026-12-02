import numpy as np
from typing import Tuple, Dict, Any
from .env_base import BaseEnv
from ..core.step_context import StepContext
from ..tasks.multiplecombat_task import (
    HierarchicalMultipleCombatShootTask,
    HierarchicalMultipleCombatTask,
    MultipleCombatShootTask,
    MultipleCombatTask,
)


class MultipleCombatEnv(BaseEnv):
    """
    MultipleCombatEnv is an multi-player competitive environment.
    """
    def __init__(self, config_name: str, session_overlay=None):
        super().__init__(config_name, session_overlay=session_overlay)
        # Env-Specific initialization here!
        self._create_records = False

    @property
    def share_observation_space(self):
        return self.task.share_observation_space

    def load_task(self):
        taskname = str(getattr(self.config, "task", "") or "").strip().lower()
        if taskname in ("cluster_search", "search"):
            raise NotImplementedError(
                f"task={taskname!r} must use SearchEnv "
                "(from envs.JSBSim.search_mission import SearchEnv or clustercontrol SessionRunner)."
            )
        if taskname == "multiplecombat":
            self.task = MultipleCombatTask(self.config)
        elif taskname == "hierarchical_multiplecombat":
            self.task = HierarchicalMultipleCombatTask(self.config)
        elif taskname == "multiplecombat_shoot":
            self.task = MultipleCombatShootTask(self.config)
        elif taskname == "hierarchical_multiplecombat_shoot":
            self.task = HierarchicalMultipleCombatShootTask(self.config)
        else:
            raise NotImplementedError(f"Unknown taskname: {taskname}")

    def reset(self) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray]]:
        """Resets the state of the environment and returns an initial observation.

        Returns:
            obs (dict): {agent_id: initial observation}
            share_obs (dict): {agent_id: initial state}
        """
        self.current_step = 0
        self._on_episode_reset()
        self.reset_simulators()
        self.task.reset(self)
        self._step_info = {}
        obs = self.get_obs()
        share_obs = self.get_state()
        return self._pack(obs), self._pack(share_obs)

    def reset_simulators(self):
        # Assign new initial condition here!
        for sim in self._jsbsims.values():
            sim.reload()
        self._tempsims.clear()

    def step(self, action: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
        """Run one timestep of the environment's dynamics. When end of
        episode is reached, you are responsible for calling `reset()`
        to reset this environment's observation. Accepts an action and
        returns a tuple (observation, reward_visualize, done, info).

        Args:
            action (dict): the agents' actions, each key corresponds to an agent_id

        Returns:
            (tuple):
                obs: agents' observation of the current environment
                share_obs: agents' share observation of the current environment
                rewards: amount of rewards returned after previous actions
                dones: whether the episode has ended, in which case further step() calls are undefined
                info: auxiliary information
        """
        self.current_step += 1
        info = {"current_step": self.current_step}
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
