"""Blend RL actions with high-level mission guidance (CAC-style, simplified)."""

from typing import Optional

import numpy as np


class ActionBlender:
    """Weighted blend of RL low-level action and mission guidance."""

    def __init__(self, combat):
        self._weight = float(getattr(combat, "action_high_level_weight", 0.4))

    def blend(
        self,
        rl_action: np.ndarray,
        guidance_action: Optional[np.ndarray],
    ) -> np.ndarray:
        if guidance_action is None:
            return np.asarray(rl_action, dtype=float)

        rl = np.asarray(rl_action, dtype=float)
        guide = np.asarray(guidance_action, dtype=float)
        weight = np.clip(self._weight, 0.0, 1.0)
        blended = (1.0 - weight) * rl + weight * guide
        blended[0] = np.clip(blended[0], -1.0, 1.0)
        blended[1] = np.clip(blended[1], -1.0, 1.0)
        blended[2] = np.clip(blended[2], -1.0, 1.0)
        blended[3] = np.clip(blended[3], 0.4, 0.9)
        return blended
