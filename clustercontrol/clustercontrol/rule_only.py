"""Neutral actions for rule_only cluster acceptance stepping."""

from __future__ import annotations

import numpy as np


def rule_only_actions(env) -> np.ndarray:
    """Hold-level / straight-flight prior for hierarchical combat tasks."""
    space = env.action_space
    if hasattr(space, "nvec"):
        neutral = np.array([(max(1, int(n)) - 1) // 2 for n in space.nvec], dtype=np.int64)
        return np.tile(neutral, (env.num_agents, 1))
    if hasattr(space, "shape") and len(space.shape) == 1:
        return np.zeros((env.num_agents, space.shape[0]), dtype=np.float32)
    return np.zeros((env.num_agents, 4), dtype=np.float32)
