"""MADDPG networks for the simplified avoidance task."""

from __future__ import annotations

import torch
import torch.nn as nn


class MADDPGActor(nn.Module):
    def __init__(self, obs_dim: int, act_dim: int, hidden_sizes=(128, 128)):
        super().__init__()
        layers: list[nn.Module] = []
        previous = int(obs_dim)
        for hidden in hidden_sizes:
            layers.extend([nn.Linear(previous, int(hidden)), nn.ReLU()])
            previous = int(hidden)
        layers.append(nn.Linear(previous, int(act_dim)))
        layers.append(nn.Tanh())
        self.net = nn.Sequential(*layers)

    def forward(self, obs: torch.Tensor) -> torch.Tensor:
        return self.net(obs)


class MADDPGCritic(nn.Module):
    def __init__(self, share_dim: int, n_agents: int, act_dim: int, hidden_sizes=(256, 256)):
        super().__init__()
        input_dim = int(share_dim) + int(n_agents) * int(act_dim)
        layers: list[nn.Module] = []
        previous = input_dim
        for hidden in hidden_sizes:
            layers.extend([nn.Linear(previous, int(hidden)), nn.ReLU()])
            previous = int(hidden)
        layers.append(nn.Linear(previous, 1))
        self.net = nn.Sequential(*layers)

    def forward(self, share_obs: torch.Tensor, actions: torch.Tensor) -> torch.Tensor:
        flattened = actions.reshape(actions.shape[0], -1)
        return self.net(torch.cat([share_obs, flattened], dim=-1))
