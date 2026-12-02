"""Simple replay buffer shared by the parameter-shared MADDPG policy."""

from __future__ import annotations

from typing import Tuple

import numpy as np
import torch


class ReplayBuffer:
    def __init__(
        self,
        max_size: int,
        obs_dim: int,
        share_dim: int,
        act_dim: int,
        n_agents: int,
        seed: int = 0,
    ):
        self.max_size = int(max_size)
        self.pos = 0
        self.size = 0
        self.rng = np.random.default_rng(seed)
        self.obs = np.zeros((self.max_size, n_agents, obs_dim), dtype=np.float32)
        self.share_obs = np.zeros((self.max_size, share_dim), dtype=np.float32)
        self.actions = np.zeros((self.max_size, n_agents, act_dim), dtype=np.float32)
        self.rewards = np.zeros((self.max_size,), dtype=np.float32)
        self.next_obs = np.zeros((self.max_size, n_agents, obs_dim), dtype=np.float32)
        self.next_share_obs = np.zeros((self.max_size, share_dim), dtype=np.float32)
        self.dones = np.zeros((self.max_size,), dtype=np.float32)

    def store(self, obs, share_obs, actions, reward, next_obs, next_share_obs, done) -> None:
        idx = self.pos
        self.obs[idx] = obs
        self.share_obs[idx] = share_obs
        self.actions[idx] = actions
        self.rewards[idx] = float(reward)
        self.next_obs[idx] = next_obs
        self.next_share_obs[idx] = next_share_obs
        self.dones[idx] = float(done)
        self.pos = (self.pos + 1) % self.max_size
        self.size = min(self.size + 1, self.max_size)

    def sample(self, batch_size: int) -> Tuple[torch.Tensor, ...]:
        idx = self.rng.integers(0, self.size, size=int(batch_size))
        return tuple(
            torch.as_tensor(array[idx], dtype=torch.float32)
            for array in (
                self.obs,
                self.share_obs,
                self.actions,
                self.rewards,
                self.next_obs,
                self.next_share_obs,
                self.dones,
            )
        )
