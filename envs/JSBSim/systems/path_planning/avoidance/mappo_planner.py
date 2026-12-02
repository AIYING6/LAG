"""MAPPO inference planner for cluster avoidance.

The trained policy generates bounded kinematic actions; this wrapper decodes
them into NEU waypoints and reuses the existing safety validation in
``AvoidancePathPlanner._finalize()``.  Any model/loading/inference failure
falls back to Weighted A* so the Web task never breaks.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from envs.JSBSim.tasks.avoidance_planning_task import (
    ACTION_DIM,
    NUM_AGENTS,
    OBS_DIM,
    build_inference_args,
    default_avoidance_mappo_model_path,
    encode_avoidance_obs,
)

from .base import AvoidancePathPlanner
from .geometry import segment_is_safe
from .models import AvoidancePlanRequest, AvoidancePlanResult
from .weighted_astar import WeightedAStarPlanner


class MappoAvoidancePlanner(AvoidancePathPlanner):
    algorithm_name = "mappo"

    def __init__(self, model_path: Optional[os.PathLike | str] = None) -> None:
        override = str(model_path or os.environ.get("LAG_AVOIDANCE_MAPPO_MODEL", "")).strip()
        self.model_path = Path(override) if override else default_avoidance_mappo_model_path()
        self._actor: Any = None
        self._torch: Any = None
        self._rnn_states: Any = None
        self._load_error = ""
        self._fallback = WeightedAStarPlanner(
            heuristic_weight=1.25,
            lateral_preference=-1.0,
            lateral_weight_m=5.5,
            enable_shortcut=False,
        )

    def _load_actor(self):
        if self._actor is not None:
            return self._actor
        try:
            import torch

            from algorithms.mappo.ppo_actor import PPOActor

            if not self.model_path.is_file():
                raise FileNotFoundError(f"Missing MAPPO actor checkpoint: {self.model_path}")

            obs_space, _, act_space = self._spaces()
            state_dict = torch.load(str(self.model_path), map_location="cpu", weights_only=True)
            actor = PPOActor(
                build_inference_args(), obs_space, act_space, device=torch.device("cpu")
            )
            actor.load_state_dict(state_dict)
            actor.eval()
            self._actor = actor
            self._torch = torch
            return self._actor
        except Exception as exc:  # pragma: no cover - defensive Web fallback
            self._load_error = f"{type(exc).__name__}: {exc}"
            raise

    @staticmethod
    def _spaces():
        from envs.JSBSim.tasks.avoidance_planning_task import build_avoidance_spaces

        return build_avoidance_spaces(NUM_AGENTS)

    @staticmethod
    def _state_from_request(request: AvoidancePlanRequest) -> Dict[str, Any]:
        state = getattr(request, "rl_state", None)
        if isinstance(state, dict) and state.get("positions") is not None:
            positions = np.asarray(state["positions"], dtype=float).reshape(-1, 3)
            if positions.shape[0] < NUM_AGENTS:
                pad = np.tile(positions[-1:] if len(positions) else request.start_neu, (NUM_AGENTS - len(positions), 1))
                positions = np.concatenate([positions, pad], axis=0)
            headings = np.asarray(state.get("headings", np.zeros(NUM_AGENTS)), dtype=float).reshape(-1)
            speeds = np.asarray(state.get("speeds", np.full(NUM_AGENTS, request.cruise_speed_mps)), dtype=float).reshape(-1)
            types = np.asarray(state.get("agent_types", np.zeros(NUM_AGENTS)), dtype=float).reshape(-1)
            threats = state.get("threats", request.threat_zones)
            goal = np.asarray(state.get("goal_neu", request.goal_neu), dtype=float)[:3]
        else:
            positions = np.tile(np.asarray(request.start_neu, dtype=float)[:3], (NUM_AGENTS, 1))
            headings = np.full(NUM_AGENTS, float(request.start_heading_rad))
            speeds = np.full(NUM_AGENTS, float(request.cruise_speed_mps))
            types = np.zeros(NUM_AGENTS, dtype=float)
            types[0] = 1.0
            threats = request.threat_zones
            goal = np.asarray(request.goal_neu, dtype=float)[:3]

        def _pad(values: np.ndarray, fill: float) -> np.ndarray:
            values = np.asarray(values, dtype=float).reshape(-1)
            if values.size >= NUM_AGENTS:
                return values[:NUM_AGENTS]
            return np.concatenate([values, np.full(NUM_AGENTS - values.size, fill)])

        return {
            "positions": positions[:NUM_AGENTS].copy(),
            "headings": _pad(headings, float(request.start_heading_rad)),
            "speeds": _pad(speeds, float(request.cruise_speed_mps)),
            "agent_types": _pad(types, 0.0),
            "threats": threats,
            "goal": goal,
        }

    def _reset_rnn(self) -> None:
        args = build_inference_args()
        self._rnn_states = np.zeros(
            (NUM_AGENTS, int(args.recurrent_hidden_layers), int(args.recurrent_hidden_size)),
            dtype=np.float32,
        )

    def _act(self, obs: np.ndarray) -> np.ndarray:
        actor = self._load_actor()
        torch = self._torch
        if self._rnn_states is None:
            self._reset_rnn()
        masks = np.ones((obs.shape[0], 1), dtype=np.float32)
        with torch.no_grad():
            actions, _, self._rnn_states = actor(
                torch.as_tensor(obs, dtype=torch.float32),
                torch.as_tensor(self._rnn_states, dtype=torch.float32),
                torch.as_tensor(masks, dtype=torch.float32),
                deterministic=True,
            )
        return actions.detach().cpu().numpy().astype(float)

    def _rollout(self, request: AvoidancePlanRequest) -> List[np.ndarray]:
        state = self._state_from_request(request)
        positions = state["positions"].copy()
        headings = state["headings"].copy()
        speeds = state["speeds"].copy()
        types = state["agent_types"].copy()
        goal = state["goal"]
        threats = state["threats"]

        current = np.asarray(request.start_neu, dtype=float)[:3].copy()
        heading = float(request.start_heading_rad)
        speed = float(request.cruise_speed_mps)
        climb_rate = max(5.0, min(float(request.max_climb_rate_mps), float(request.max_descent_rate_mps)))
        turn_limit = max(float(request.min_turn_radius_m), 500.0)
        segments = 10
        waypoints: List[np.ndarray] = [current.copy()]
        goal_xy = goal[:2]
        remaining = float(np.linalg.norm(goal_xy - current[:2]))
        segment_length = max(3_000.0, remaining / max(segments - 1, 1))

        for step in range(segments):
            remaining = float(np.linalg.norm(goal_xy - current[:2]))
            if remaining <= float(getattr(request, "goal_radius_m", 1_400.0) or 1_400.0):
                break
            local_positions = positions.copy()
            local_positions[0] = current
            local_headings = headings.copy()
            local_headings[0] = heading
            local_speeds = speeds.copy()
            local_speeds[0] = speed
            last_actions = np.zeros((NUM_AGENTS, ACTION_DIM), dtype=float)
            obs = encode_avoidance_obs(
                local_positions,
                local_headings,
                local_speeds,
                goal,
                threats,
                types,
                last_actions,
                (step + 1) / segments,
            )
            action = self._act(obs)[0]
            action = np.clip(action, -1.0, 1.0)
            segment_length = max(2_500.0, min(remaining, segment_length))
            max_turn = float(np.clip(0.5 * segment_length / turn_limit, 0.04, 0.42))
            desired_heading = heading + float(action[0]) * max_turn
            speed = float(np.clip(speed * (1.0 + 0.55 * float(action[2])), 20.0, 280.0))
            next_alt = float(
                np.clip(
                    current[2] + float(action[1]) * climb_rate * max(segment_length / speed, 8.0),
                    400.0,
                    6_500.0,
                )
            )

            margin = float(request.effective_margin_m)
            zones = list(request.threat_zones)

            def point_for(candidate_heading: float) -> np.ndarray:
                return np.asarray(
                    [
                        current[0] + np.cos(candidate_heading) * segment_length,
                        current[1] + np.sin(candidate_heading) * segment_length,
                        next_alt,
                    ],
                    dtype=float,
                )

            if remaining <= segment_length * 1.2 and segment_is_safe(
                current, goal, zones, margin, sample_spacing_m=300.0
            ):
                waypoints.append(goal.copy())
                break

            candidate_heading = desired_heading
            candidate = point_for(candidate_heading)
            if zones and not segment_is_safe(
                current, candidate, zones, margin, sample_spacing_m=300.0
            ):
                for offset in (0.25, -0.25, 0.5, -0.5, 0.8, -0.8, 1.1, -1.1, 1.5, -1.5, 2.0, -2.0, 2.6, -2.6, 3.14):
                    trial_heading = desired_heading + offset
                    trial_point = point_for(trial_heading)
                    if segment_is_safe(current, trial_point, zones, margin, sample_spacing_m=300.0):
                        candidate_heading, candidate = trial_heading, trial_point
                        break

            heading = candidate_heading
            current = candidate
            waypoints.append(current.copy())

        return waypoints

    def plan(self, request: AvoidancePlanRequest) -> AvoidancePlanResult:
        self._reset_rnn()
        try:
            points = self._rollout(request)
            result = self._finalize(
                request,
                points,
                metadata={
                    "policy": "mappo",
                    "model_path": str(self.model_path),
                    "deterministic": True,
                },
            )
            if result.valid:
                return result
            reason = f"mappo_unsafe:{result.reason}"
        except Exception as exc:
            reason = f"mappo_inference_failed:{type(exc).__name__}:{exc}"

        result = self._fallback.plan(request)
        metadata = dict(result.metadata or {})
        metadata.update(
            {
                "mappo_fallback_reason": reason,
                "mappo_load_error": self._load_error,
                "requested_algorithm": "mappo",
            }
        )
        result.algorithm = self.algorithm_name
        result.metadata = metadata
        return result
