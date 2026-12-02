"""MADDPG inference planner for cluster avoidance.

Reuses the MAPPO planner rollout and safety shield, but loads a deterministic
MADDPG actor (centralized critic is only needed during training).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from envs.JSBSim.tasks.avoidance_planning_task import (
    ACTION_DIM,
    OBS_DIM,
    default_avoidance_maddpg_model_path,
)

from .mappo_planner import MappoAvoidancePlanner
from .weighted_astar import WeightedAStarPlanner


class MaddpgAvoidancePlanner(MappoAvoidancePlanner):
    algorithm_name = "maddpg"

    def __init__(self, model_path: Optional[os.PathLike | str] = None) -> None:
        override = str(model_path or os.environ.get("LAG_AVOIDANCE_MADDPG_MODEL", "")).strip()
        self.model_path = Path(override) if override else default_avoidance_maddpg_model_path()
        self._actor = None
        self._torch = None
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

            from algorithms.maddpg import MADDPGActor

            if not self.model_path.is_file():
                raise FileNotFoundError(f"Missing MADDPG actor checkpoint: {self.model_path}")

            actor = MADDPGActor(OBS_DIM, ACTION_DIM)
            actor.load_state_dict(
                torch.load(str(self.model_path), map_location="cpu", weights_only=True)
            )
            actor.eval()
            self._actor = actor
            self._torch = torch
            return self._actor
        except Exception as exc:  # pragma: no cover - defensive Web fallback
            self._load_error = f"{type(exc).__name__}: {exc}"
            raise

    def _reset_rnn(self) -> None:
        return

    def _act(self, obs):
        actor = self._load_actor()
        torch = self._torch
        with torch.no_grad():
            actions = actor(torch.as_tensor(obs, dtype=torch.float32))
        return actions.detach().cpu().numpy().astype(float)

    def plan(self, request):
        try:
            points = self._rollout(request)
            result = self._finalize(
                request,
                points,
                metadata={
                    "policy": "maddpg",
                    "model_path": str(self.model_path),
                    "deterministic": True,
                },
            )
            if result.valid:
                return result
            reason = f"maddpg_unsafe:{result.reason}"
        except Exception as exc:
            reason = f"maddpg_inference_failed:{type(exc).__name__}:{exc}"

        result = self._fallback.plan(request)
        metadata = dict(result.metadata or {})
        metadata.update(
            {
                "maddpg_fallback_reason": reason,
                "maddpg_load_error": self._load_error,
                "requested_algorithm": "maddpg",
            }
        )
        result.algorithm = self.algorithm_name
        result.metadata = metadata
        return result
