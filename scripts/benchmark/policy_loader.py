"""Load trained PPO/MAPPO checkpoints for benchmark rollouts."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import numpy as np
import torch

from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv


def _t2n(tensor) -> np.ndarray:
    return tensor.detach().cpu().numpy()


def infer_algorithm(env, algorithm: str = "auto") -> str:
    if algorithm != "auto":
        return algorithm
    return "mappo" if isinstance(env, MultipleCombatEnv) else "ppo"


class NeuralPolicyAdapter:
    """Single-env inference wrapper around a trained actor."""

    def __init__(
        self,
        env,
        model_dir: Path,
        *,
        algorithm: str = "auto",
        use_prior: bool = False,
        device: str = "cpu",
        hidden_size: Optional[str] = None,
        act_hidden_size: Optional[str] = None,
        recurrent_hidden_size: Optional[int] = None,
        recurrent_hidden_layers: Optional[int] = None,
        data_chunk_length: Optional[int] = None,
        actor_checkpoint: Optional[str] = None,
        num_agents: Optional[int] = None,
    ):
        from config import get_config

        self.env = env
        self.model_dir = Path(model_dir)
        self.device = torch.device(device)
        self.algorithm = infer_algorithm(env, algorithm)
        self.num_agents = int(num_agents if num_agents is not None else env.num_agents)
        self._actor_checkpoint = actor_checkpoint

        parser = get_config()
        self.args = parser.parse_args([])
        self.args.use_prior = bool(use_prior)
        if hidden_size is not None:
            self.args.hidden_size = hidden_size
        if act_hidden_size is not None:
            self.args.act_hidden_size = act_hidden_size
        if recurrent_hidden_size is not None:
            self.args.recurrent_hidden_size = recurrent_hidden_size
        if recurrent_hidden_layers is not None:
            self.args.recurrent_hidden_layers = recurrent_hidden_layers
        if data_chunk_length is not None:
            self.args.data_chunk_length = data_chunk_length

        if self.algorithm == "mappo":
            from algorithms.mappo.ppo_policy import PPOPolicy as Policy

            self.policy = Policy(
                self.args,
                env.observation_space,
                env.share_observation_space,
                env.action_space,
                device=self.device,
            )
        elif self.algorithm == "ppo":
            from algorithms.ppo.ppo_policy import PPOPolicy as Policy

            self.policy = Policy(
                self.args,
                env.observation_space,
                env.action_space,
                device=self.device,
            )
        else:
            raise ValueError(f"Unsupported algorithm: {self.algorithm}")

        actor_path = self._resolve_actor_path(actor_checkpoint)
        state_dict = torch.load(str(actor_path), map_location=self.device, weights_only=True)
        self.policy.actor.load_state_dict(state_dict)
        self.policy.prep_rollout()
        self.reset_episode()

    def _resolve_actor_path(self, actor_checkpoint: Optional[str] = None) -> Path:
        if actor_checkpoint:
            name = actor_checkpoint.strip()
            if name.isdigit():
                name = f"actor_{name}.pt"
            elif not name.endswith(".pt"):
                name = f"{name}.pt"
            candidate = self.model_dir / name
            if candidate.exists():
                return candidate
            raise FileNotFoundError(f"Checkpoint not found: {candidate}")

        for name in ("actor_latest.pt", "actor_0.pt"):
            candidate = self.model_dir / name
            if candidate.exists():
                return candidate
        matches = sorted(self.model_dir.glob("actor_*.pt"))
        if matches:
            return matches[-1]
        raise FileNotFoundError(f"No actor checkpoint under {self.model_dir}")

    def reset_episode(self) -> None:
        self.rnn_states = np.zeros(
            (
                1,
                self.num_agents,
                self.args.recurrent_hidden_layers,
                self.args.recurrent_hidden_size,
            ),
            dtype=np.float32,
        )
        self.masks = np.ones((1, self.num_agents, 1), dtype=np.float32)

    @torch.no_grad()
    def act(self, obs: np.ndarray) -> np.ndarray:
        batch_obs = np.asarray(obs, dtype=np.float32)
        if batch_obs.ndim == 2:
            flat_obs = batch_obs
        else:
            flat_obs = np.reshape(batch_obs, (self.num_agents, -1))

        actions, rnn_states = self.policy.act(
            flat_obs,
            np.concatenate(self.rnn_states),
            np.concatenate(self.masks),
            deterministic=True,
        )
        actions_np = _t2n(actions)
        self.rnn_states = np.array(np.split(_t2n(rnn_states), 1))
        return actions_np.reshape(self.num_agents, -1)


class SelfplayNeuralPolicyAdapter:
    """MAPPO self-play rollout: ego and opponent each control half the agents."""

    def __init__(
        self,
        env,
        model_dir: Path,
        *,
        opponent_checkpoint: Optional[str] = None,
        **policy_kwargs: Any,
    ):
        self.env = env
        self.num_ego = env.num_agents // 2
        if self.num_ego * 2 != env.num_agents:
            raise ValueError(
                f"Self-play expects an even agent count, got {env.num_agents}",
            )

        ego_kwargs = dict(policy_kwargs)
        self.ego = NeuralPolicyAdapter(
            env,
            model_dir,
            num_agents=self.num_ego,
            **ego_kwargs,
        )

        opp_kwargs = dict(policy_kwargs)
        if opponent_checkpoint is not None:
            opp_kwargs["actor_checkpoint"] = opponent_checkpoint
        self.opponent = NeuralPolicyAdapter(
            env,
            model_dir,
            num_agents=self.num_ego,
            **opp_kwargs,
        )

    @property
    def model_dir(self) -> Path:
        return self.ego.model_dir

    def reset_episode(self) -> None:
        self.ego.reset_episode()
        self.opponent.reset_episode()

    def act(self, obs: np.ndarray) -> np.ndarray:
        obs = np.asarray(obs, dtype=np.float32)
        ego_actions = self.ego.act(obs[: self.num_ego])
        opp_actions = self.opponent.act(obs[self.num_ego :])
        return np.concatenate([ego_actions, opp_actions], axis=0)

    def describe_checkpoints(self) -> str:
        ego_path = self.ego._resolve_actor_path(self.ego._actor_checkpoint)
        opp_path = self.opponent._resolve_actor_path(self.opponent._actor_checkpoint)
        return f"ego={ego_path.name} opponent={opp_path.name}"
