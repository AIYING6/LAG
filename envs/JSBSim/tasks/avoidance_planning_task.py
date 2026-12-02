"""Lightweight, fully-observable avoidance environment for MAPPO training.

This module intentionally avoids JSBSim.  It models 1 fixed-wing leader plus
11 rotary-wing followers as bounded point masses so a first usable MAPPO
planner can be trained quickly.  The same observation encoder is reused by the
Web-side planner to guarantee train/inference consistency.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

import gymnasium as gym
import numpy as np

NUM_AGENTS = 12
THREAT_SLOTS = 8
ACTION_DIM = 3
OBS_DIM = 50
DISTANCE_SCALE_M = 20_000.0
ALTITUDE_SCALE_M = 8_000.0
SPEED_SCALE_MPS = 300.0

MAX_STEPS = 80
STEP_DT_S = 8.0
GOAL_RADIUS_M = 1_400.0

FIXED_WING_BASE_SPEED_MPS = 180.0
ROTARY_BASE_SPEED_MPS = 155.0
FIXED_WING_TURN_RATE_RPS = 0.03
ROTARY_TURN_RATE_RPS = 0.07
FIXED_WING_CLIMB_RATE_MPS = 18.0
ROTARY_CLIMB_RATE_MPS = 25.0

MIN_ALT_M = 400.0
MAX_ALT_M = 6_500.0
WORKSPACE_NORTH_M = 26_000.0
WORKSPACE_EAST_M = 16_000.0


def build_avoidance_spaces(num_agents: int = NUM_AGENTS):
    obs_space = gym.spaces.Box(low=-10.0, high=10.0, shape=(OBS_DIM,), dtype=np.float32)
    share_obs_space = gym.spaces.Box(
        low=-10.0, high=10.0, shape=(num_agents * OBS_DIM,), dtype=np.float32
    )
    act_space = gym.spaces.Box(low=-1.0, high=1.0, shape=(ACTION_DIM,), dtype=np.float32)
    return obs_space, share_obs_space, act_space


def apply_avoidance_training_args(args: Any) -> Any:
    """Force the exact network settings used by both training and inference."""
    args.hidden_size = "64 64"
    args.act_hidden_size = "64 64"
    args.activation_id = 1
    args.use_feature_normalization = True
    args.gain = 0.01
    args.use_recurrent_policy = True
    args.recurrent_hidden_size = 64
    args.recurrent_hidden_layers = 1
    args.use_prior = False
    args.team_size = 0
    args.shoot_prior_extra_obs_dim = 0
    return args


def build_inference_args() -> SimpleNamespace:
    return apply_avoidance_training_args(
        SimpleNamespace(
            lr=5e-4,
            gamma=0.99,
            hidden_size="64 64",
            act_hidden_size="64 64",
            activation_id=1,
            use_feature_normalization=True,
            gain=0.01,
            use_recurrent_policy=True,
            recurrent_hidden_size=64,
            recurrent_hidden_layers=1,
            use_prior=False,
            team_size=0,
            shoot_prior_extra_obs_dim=0,
        )
    )


def default_avoidance_mappo_model_path() -> Path:
    override = os.environ.get("LAG_AVOIDANCE_MAPPO_MODEL", "").strip()
    if override:
        return Path(override)
    root = Path(__file__).resolve().parents[3]
    return root / "envs" / "JSBSim" / "model" / "avoidance_mappo_actor.pt"


def default_avoidance_maddpg_model_path() -> Path:
    override = os.environ.get("LAG_AVOIDANCE_MADDPG_MODEL", "").strip()
    if override:
        return Path(override)
    root = Path(__file__).resolve().parents[3]
    return root / "envs" / "JSBSim" / "model" / "avoidance_maddpg_actor.pt"


def _as_threat_features(threats: Optional[Sequence[Any]]) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    for item in threats or []:
        if isinstance(item, Mapping):
            center = np.asarray(item.get("center_ne", item.get("center", [0.0, 0.0])), dtype=float)
            radius = float(item.get("radius_m", item.get("radius", 0.0)))
            level = float(item.get("threat_level", 1.0))
            min_alt = float(item.get("min_alt_m", -1.0e9))
            max_alt = float(item.get("max_alt_m", 1.0e9))
        else:
            center = np.asarray(getattr(item, "center_ne", np.zeros(2, dtype=float)), dtype=float)
            radius = float(getattr(item, "radius_m", 0.0))
            level = float(getattr(item, "threat_level", 1.0))
            min_alt = float(getattr(item, "min_alt_m", -1.0e9))
            max_alt = float(getattr(item, "max_alt_m", 1.0e9))
        result.append(
            {
                "center_ne": center[:2].copy(),
                "radius_m": max(radius, 0.0),
                "threat_level": float(np.clip(level, 0.0, 1.0)),
                "min_alt_m": min_alt,
                "max_alt_m": max_alt,
            }
        )
    return result


def encode_avoidance_obs(
    positions: np.ndarray,
    headings: np.ndarray,
    speeds: np.ndarray,
    goal_neu: np.ndarray,
    threats: Optional[Sequence[Any]],
    agent_types: np.ndarray,
    last_actions: np.ndarray,
    step_fraction: float = 0.0,
) -> np.ndarray:
    """Encode a fully-observable state into fixed-size MAPPO observations."""
    pos = np.asarray(positions, dtype=float).reshape(-1, 3)
    num_agents = pos.shape[0]
    heading = np.asarray(headings, dtype=float).reshape(-1)
    speed = np.asarray(speeds, dtype=float).reshape(-1)
    types = np.asarray(agent_types, dtype=float).reshape(-1)
    prev_actions = np.asarray(last_actions, dtype=float).reshape(num_agents, ACTION_DIM)
    goal = np.asarray(goal_neu, dtype=float)[:3]

    obs = np.zeros((num_agents, OBS_DIM), dtype=np.float32)
    centroid = pos.mean(axis=0)

    threat_features = _as_threat_features(threats)
    for idx in range(num_agents):
        own = pos[idx]
        goal_rel = (goal - own) / DISTANCE_SCALE_M
        dist = float(np.linalg.norm(goal[:2] - own[:2])) / DISTANCE_SCALE_M
        obs[idx, 0:3] = np.clip(goal_rel, -10.0, 10.0)
        obs[idx, 3] = float(np.clip(dist, 0.0, 10.0))
        obs[idx, 4] = float(np.sin(heading[idx]))
        obs[idx, 5] = float(np.cos(heading[idx]))
        obs[idx, 6] = float(np.clip(speed[idx] / SPEED_SCALE_MPS, 0.0, 10.0))
        obs[idx, 7] = float(np.clip(own[2] / ALTITUDE_SCALE_M, 0.0, 10.0))

        if threat_features:
            ordered = sorted(
                threat_features,
                key=lambda item: float(
                    np.linalg.norm(item["center_ne"] - own[:2])
                    - item["radius_m"]
                ),
            )[:THREAT_SLOTS]
        else:
            ordered = []
        threat_offset = 8
        for slot, item in enumerate(ordered):
            rel = (item["center_ne"] - own[:2]) / DISTANCE_SCALE_M
            base = threat_offset + slot * 4
            obs[idx, base : base + 2] = np.clip(rel, -10.0, 10.0)
            obs[idx, base + 2] = float(np.clip(item["radius_m"] / DISTANCE_SCALE_M, 0.0, 10.0))
            obs[idx, base + 3] = float(np.clip(item["threat_level"], 0.0, 1.0))

        fleet_offset = threat_offset + THREAT_SLOTS * 4
        centroid_rel = (centroid - own) / DISTANCE_SCALE_M
        obs[idx, fleet_offset : fleet_offset + 2] = np.clip(centroid_rel[:2], -10.0, 10.0)
        obs[idx, fleet_offset + 2] = float(
            np.clip(np.linalg.norm(own[:2] - centroid[:2]) / DISTANCE_SCALE_M, 0.0, 10.0)
        )
        if num_agents > 1:
            others = np.delete(pos, idx, axis=0)
            nearest = float(np.linalg.norm(others[:, :2] - own[:2], axis=1).min())
        else:
            nearest = 0.0
        obs[idx, fleet_offset + 3] = float(np.clip(nearest / DISTANCE_SCALE_M, 0.0, 10.0))
        is_fixed = 1.0 if float(types[idx]) >= 0.5 else 0.0
        obs[idx, fleet_offset + 4] = is_fixed
        obs[idx, fleet_offset + 5] = 1.0 - is_fixed

        action_offset = fleet_offset + 6
        obs[idx, action_offset : action_offset + ACTION_DIM] = np.clip(
            prev_actions[idx], -1.0, 1.0
        )
        obs[idx, OBS_DIM - 1] = float(np.clip(step_fraction, 0.0, 1.0))
    return obs


class AvoidancePlanningEnv(gym.Env):
    """Fast synthetic multi-agent avoidance env used only for MAPPO training."""

    metadata = {"render_modes": []}

    def __init__(self, max_steps: int = MAX_STEPS, seed: int = 0, num_agents: int = NUM_AGENTS):
        super().__init__()
        self.num_agents = int(num_agents)
        self.max_steps = int(max_steps)
        self.observation_space, self.share_observation_space, self.action_space = (
            build_avoidance_spaces(self.num_agents)
        )
        self._rng = np.random.default_rng(seed)
        self.positions = np.zeros((self.num_agents, 3), dtype=float)
        self.headings = np.zeros(self.num_agents, dtype=float)
        self.speeds = np.zeros(self.num_agents, dtype=float)
        self.agent_types = np.zeros(self.num_agents, dtype=float)
        self.agent_types[0] = 1.0
        self.last_actions = np.zeros((self.num_agents, ACTION_DIM), dtype=float)
        self.goal = np.zeros(3, dtype=float)
        self.threats: List[Dict[str, Any]] = []
        self.step_count = 0

    def reset(self, *, seed: Optional[int] = None, options: Optional[Dict[str, Any]] = None):
        if seed is not None:
            self._rng = np.random.default_rng(seed)
        self.step_count = 0
        self.goal = np.asarray(
            [12_000.0, self._rng.uniform(-2_500.0, 2_500.0), self._rng.uniform(2_000.0, 4_000.0)],
            dtype=float,
        )

        self.positions = np.zeros((self.num_agents, 3), dtype=float)
        for idx in range(self.num_agents):
            row = idx // 3
            col = idx % 3
            north = -self._rng.uniform(1_000.0, 3_500.0) - row * 420.0
            east = (col - 1) * 520.0 + self._rng.uniform(-120.0, 120.0)
            alt = 1_200.0 + self._rng.uniform(-160.0, 160.0)
            self.positions[idx] = [north, east, alt]
        self.headings = self._rng.normal(0.0, 0.18, size=self.num_agents)
        self.speeds = np.asarray(
            [
                FIXED_WING_BASE_SPEED_MPS if idx == 0 else ROTARY_BASE_SPEED_MPS
                for idx in range(self.num_agents)
            ],
            dtype=float,
        )
        self.speeds *= self._rng.uniform(0.95, 1.05, size=self.num_agents)
        self.last_actions = np.zeros((self.num_agents, ACTION_DIM), dtype=float)
        self.threats = self._build_threats()
        return self._get_obs()

    def _build_threats(self) -> List[Dict[str, Any]]:
        count = int(self._rng.integers(3, 6))
        threats: List[Dict[str, Any]] = []
        for idx in range(count):
            fraction = 0.18 + 0.62 * (idx + 0.5) / max(count, 1)
            center = self.goal[:2] * fraction
            side = 1.0 if idx % 2 == 0 else -1.0
            center[1] += side * float(self._rng.uniform(1_400.0, 6_200.0))
            threats.append(
                {
                    "center_ne": center,
                    "radius_m": float(self._rng.uniform(1_800.0, 3_600.0)),
                    "threat_level": 1.0,
                    "min_alt_m": -1.0e9,
                    "max_alt_m": 1.0e9,
                }
            )
        return threats

    def _get_obs(self):
        obs = encode_avoidance_obs(
            self.positions,
            self.headings,
            self.speeds,
            self.goal,
            self.threats,
            self.agent_types,
            self.last_actions,
            self.step_count / max(self.max_steps, 1),
        )
        share_obs = obs.reshape(-1)
        return obs.astype(np.float32), share_obs.astype(np.float32)

    def step(self, actions):
        actions = np.asarray(actions, dtype=float).reshape(self.num_agents, ACTION_DIM)
        actions = np.clip(actions, -1.0, 1.0)
        prev_dist = np.linalg.norm(self.goal[:2] - self.positions[:, :2], axis=1)

        for idx in range(self.num_agents):
            is_fixed = self.agent_types[idx] >= 0.5
            turn_rate = FIXED_WING_TURN_RATE_RPS if is_fixed else ROTARY_TURN_RATE_RPS
            climb_rate = FIXED_WING_CLIMB_RATE_MPS if is_fixed else ROTARY_CLIMB_RATE_MPS
            base_speed = FIXED_WING_BASE_SPEED_MPS if is_fixed else ROTARY_BASE_SPEED_MPS

            self.headings[idx] += float(actions[idx, 0]) * turn_rate * STEP_DT_S
            self.positions[idx, 2] += float(actions[idx, 1]) * climb_rate * STEP_DT_S
            self.positions[idx, 2] = float(
                np.clip(self.positions[idx, 2], MIN_ALT_M, MAX_ALT_M)
            )
            self.speeds[idx] = float(
                np.clip(base_speed * (1.0 + 0.55 * float(actions[idx, 2])), 20.0, 280.0)
            )
            dist = self.speeds[idx] * STEP_DT_S
            self.positions[idx, 0] += np.cos(self.headings[idx]) * dist
            self.positions[idx, 1] += np.sin(self.headings[idx]) * dist

        self.last_actions = actions.copy()
        self.step_count += 1

        dist = np.linalg.norm(self.goal[:2] - self.positions[:, :2], axis=1)
        arrived = dist <= GOAL_RADIUS_M
        progress = (prev_dist - dist) / 1_000.0
        goal_heading = np.arctan2(
            self.goal[1] - self.positions[:, 1],
            self.goal[0] - self.positions[:, 0],
        )
        heading_error = np.arctan2(
            np.sin(goal_heading - self.headings),
            np.cos(goal_heading - self.headings),
        )
        alignment = np.cos(heading_error)
        individual = 0.35 * progress + 2.0 * arrived.astype(float) + 0.8 * alignment

        threat_penalty = np.zeros(self.num_agents, dtype=float)
        for idx in range(self.num_agents):
            own = self.positions[idx]
            for threat in self.threats:
                center = np.asarray(threat["center_ne"], dtype=float)
                horizontal = float(np.linalg.norm(center - own[:2]))
                radius = float(threat["radius_m"])
                clearance = horizontal - radius
                if float(threat["min_alt_m"]) <= own[2] <= float(threat["max_alt_m"]):
                    if clearance < 4_000.0:
                        threat_penalty[idx] += 0.6 * (
                            1.0 - float(np.clip(clearance / 4_000.0, 0.0, 1.0))
                        )
                    if horizontal < radius + 900.0:
                        threat_penalty[idx] += 4.0

        out_penalty = np.zeros(self.num_agents, dtype=float)
        for idx in range(self.num_agents):
            own = self.positions[idx]
            if (
                abs(own[0]) > WORKSPACE_NORTH_M
                or abs(own[1]) > WORKSPACE_EAST_M
                or own[2] <= MIN_ALT_M + 1.0
                or own[2] >= MAX_ALT_M - 1.0
            ):
                out_penalty[idx] = 4.0

        spread = float(np.linalg.norm(self.positions[:, :2] - self.positions[:, :2].mean(axis=0), axis=1).mean())
        smoothness = float(np.mean(actions ** 2))
        jitter = float(np.mean((actions - self.last_actions) ** 2))
        team_reward = (
            float(individual.mean())
            - float(threat_penalty.mean())
            - float(out_penalty.mean())
            - 0.04 * spread / 1_000.0
            - 0.10 * smoothness
            - 0.15 * jitter
            - 0.02
        )
        rewards = (team_reward + 0.10 * individual).reshape(-1, 1)
        dones = bool(arrived.all()) or self.step_count >= self.max_steps
        done_array = np.full((self.num_agents, 1), dones, dtype=bool)
        infos = [
            {
                "arrived": bool(arrived[idx]),
                "distance_m": float(dist[idx]),
                "threat_penalty": float(threat_penalty[idx]),
            }
            for idx in range(self.num_agents)
        ]
        obs, share_obs = self._get_obs()
        return obs, share_obs, rewards.astype(np.float32), done_array, infos

    def seed(self, seed: int):
        self._rng = np.random.default_rng(seed)
        return [seed]


def build_rl_state_from_env(
    env: Any,
    threat_zones: Optional[Sequence[Any]],
    goal_neu: np.ndarray,
    max_agents: int = NUM_AGENTS,
) -> Dict[str, Any]:
    """Build the transparent global state consumed by the Web planner."""
    agents_obj = getattr(env, "agents", None)
    if isinstance(agents_obj, Mapping):
        keys = list(agents_obj.keys())[:max_agents]
        agents = [agents_obj[key] for key in keys]
    elif agents_obj is not None:
        agents = list(agents_obj)[:max_agents]
    else:
        agents = []

    positions: List[np.ndarray] = []
    headings: List[float] = []
    speeds: List[float] = []
    types: List[float] = []
    is_rotary_fn = None
    try:
        from envs.JSBSim.systems.command.tracking_modes import agent_is_rotary_wing

        is_rotary_fn = agent_is_rotary_wing
    except Exception:
        is_rotary_fn = None

    for agent in agents:
        try:
            positions.append(np.asarray(agent.get_position(), dtype=float)[:3].copy())
        except Exception:
            positions.append(np.zeros(3, dtype=float))
        try:
            headings.append(float(agent.get_rpy()[2]))
        except Exception:
            headings.append(0.0)
        try:
            velocity = np.asarray(agent.get_velocity(), dtype=float)
            speeds.append(float(np.linalg.norm(velocity[:2])))
        except Exception:
            speeds.append(ROTARY_BASE_SPEED_MPS)
        rotary = bool(is_rotary_fn(agent)) if is_rotary_fn is not None else False
        types.append(0.0 if rotary else 1.0)

    while len(positions) < max_agents:
        positions.append(np.zeros(3, dtype=float))
        headings.append(0.0)
        speeds.append(ROTARY_BASE_SPEED_MPS)
        types.append(0.0)

    return {
        "positions": np.asarray(positions[:max_agents], dtype=float),
        "headings": np.asarray(headings[:max_agents], dtype=float),
        "speeds": np.asarray(speeds[:max_agents], dtype=float),
        "agent_types": np.asarray(types[:max_agents], dtype=float),
        "goal_neu": np.asarray(goal_neu, dtype=float)[:3].copy(),
        "threats": _as_threat_features(threat_zones),
    }
