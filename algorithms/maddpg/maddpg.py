"""Parameter-shared MADDPG with a centralized critic."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Optional

import numpy as np
import torch
import torch.nn.functional as F

from .buffer import ReplayBuffer
from .networks import MADDPGActor, MADDPGCritic


class MADDPG:
    def __init__(
        self,
        obs_dim: int,
        share_dim: int,
        act_dim: int,
        n_agents: int,
        *,
        actor_lr: float = 1e-5,
        critic_lr: float = 3e-4,
        gamma: float = 0.99,
        tau: float = 0.01,
        buffer_size: int = 20_000,
        seed: int = 0,
    ):
        self.obs_dim = int(obs_dim)
        self.share_dim = int(share_dim)
        self.act_dim = int(act_dim)
        self.n_agents = int(n_agents)
        self.gamma = float(gamma)
        self.tau = float(tau)

        self.actor = MADDPGActor(self.obs_dim, self.act_dim)
        self.actor_target = copy.deepcopy(self.actor)
        self.critic = MADDPGCritic(self.share_dim, self.n_agents, self.act_dim)
        self.critic_target = copy.deepcopy(self.critic)

        self.actor_optimizer = torch.optim.Adam(self.actor.parameters(), lr=actor_lr)
        self.critic_optimizer = torch.optim.Adam(self.critic.parameters(), lr=critic_lr)
        self.buffer = ReplayBuffer(
            buffer_size, self.obs_dim, self.share_dim, self.act_dim, self.n_agents, seed=seed
        )

    def select_action(self, obs: np.ndarray, noise_scale: float = 0.0) -> np.ndarray:
        self.actor.eval()
        with torch.no_grad():
            action = self.actor(torch.as_tensor(obs, dtype=torch.float32)).cpu().numpy()
        self.actor.train()
        if noise_scale > 0.0:
            noise = np.random.normal(0.0, noise_scale, size=action.shape).astype(np.float32)
            action = np.clip(action + noise, -1.0, 1.0)
        return action.astype(np.float32)

    def store_transition(self, obs, share_obs, actions, reward, next_obs, next_share_obs, done) -> None:
        self.buffer.store(obs, share_obs, actions, reward, next_obs, next_share_obs, done)

    def learn(self, batch_size: int = 128) -> dict:
        if self.buffer.size < batch_size:
            return {}
        obs, share, actions, rewards, next_obs, next_share, dones = self.buffer.sample(batch_size)

        with torch.no_grad():
            next_actions = self.actor_target(next_obs)
            target_q = self.critic_target(next_share, next_actions).squeeze(-1)
            target_q = rewards + self.gamma * (1.0 - dones) * target_q

        current_q = self.critic(share, actions).squeeze(-1)
        critic_loss = F.mse_loss(current_q, target_q)
        self.critic_optimizer.zero_grad()
        critic_loss.backward()
        self.critic_optimizer.step()

        actor_actions = self.actor(obs)
        actor_loss = -self.critic(share, actor_actions).mean()
        self.actor_optimizer.zero_grad()
        actor_loss.backward()
        self.actor_optimizer.step()

        with torch.no_grad():
            for target_param, param in zip(self.actor_target.parameters(), self.actor.parameters()):
                target_param.data.copy_(self.tau * param.data + (1.0 - self.tau) * target_param.data)
            for target_param, param in zip(self.critic_target.parameters(), self.critic.parameters()):
                target_param.data.copy_(self.tau * param.data + (1.0 - self.tau) * target_param.data)

        return {
            "critic_loss": float(critic_loss.item()),
            "actor_loss": float(actor_loss.item()),
            "mean_q": float(current_q.mean().item()),
        }

    def save(self, output_dir) -> None:
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        torch.save(self.actor.state_dict(), str(output / "actor_latest.pt"))
        torch.save(self.critic.state_dict(), str(output / "critic_latest.pt"))

    def load(self, model_dir, *, load_critic: bool = True) -> None:
        model_path = Path(model_dir)
        self.actor.load_state_dict(
            torch.load(str(model_path / "actor_latest.pt"), map_location="cpu", weights_only=True)
        )
        self.actor_target.load_state_dict(self.actor.state_dict())
        if load_critic and (model_path / "critic_latest.pt").is_file():
            self.critic.load_state_dict(
                torch.load(str(model_path / "critic_latest.pt"), map_location="cpu", weights_only=True)
            )
            self.critic_target.load_state_dict(self.critic.state_dict())
