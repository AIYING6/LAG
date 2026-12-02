"""Baseline low-level red flight — hierarchical nav + baseline_model.pt (P6, non F-03)."""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING, Dict, Optional, Tuple

import numpy as np

from ..core.catalog import Catalog as c
from ..systems.command.tracking_modes import agent_is_rotary_wing, patrol_cruise_altitude_m
from .red_actuator import GuidanceRedBackend

if TYPE_CHECKING:
    from ..core.simulatior import AircraftSimulator
    from ..envs.env_base import BaseEnv

logger = logging.getLogger(__name__)

_NORM_DELTA_HEADING = np.array([-np.pi / 6, -np.pi / 12, 0.0, np.pi / 12, np.pi / 6], dtype=np.float32)


class BaselineRedBackend:
    """Mission waypoint → high-level deltas → BaselineActor low-level control."""

    def __init__(self, env: "BaseEnv") -> None:
        self._env = env
        self._fallback = GuidanceRedBackend()
        self._policy = None
        self._rnn_states: Dict[str, np.ndarray] = {}
        self._warned_fallback = False
        path = getattr(env.config, "red_baseline_model_path", None)
        try:
            from ..model.baseline_loader import load_baseline_actor

            self._policy = load_baseline_actor(path)
        except Exception as exc:
            logger.info("BaselineRedBackend unavailable (%s); using guidance fallback", exc)

    @property
    def available(self) -> bool:
        return self._policy is not None

    def reset(self, env: "BaseEnv") -> None:
        self._rnn_states.clear()

    def compute(self, env: "BaseEnv", agent: "AircraftSimulator") -> Optional[np.ndarray]:
        from .red_actuator import _ground_recovery_action

        recovery = _ground_recovery_action(agent)
        if recovery is not None:
            agent._baseline_lowlevel_active = False
            return recovery

        if agent_is_rotary_wing(agent):
            agent._baseline_lowlevel_active = False
            return self._fallback.compute(env, agent)

        phase = str(getattr(env, "_cluster_phase", "")).lower()
        if phase in ("rtb", "complete"):
            agent._baseline_lowlevel_active = False
            return self._fallback.compute(env, agent)

        if self._policy is None:
            if not self._warned_fallback:
                logger.debug("BaselineRedBackend: no policy loaded, using guidance")
                self._warned_fallback = True
            return self._fallback.compute(env, agent)

        if getattr(agent, "mission_waypoint", None) is None:
            return self._fallback.compute(env, agent)

        try:
            agent._baseline_lowlevel_active = True
            return self._baseline_action(env, agent)
        except Exception as exc:
            agent._baseline_lowlevel_active = False
            logger.warning("BaselineRedBackend failed for %s: %s", agent.uid, exc)
            return self._fallback.compute(env, agent)

    def _baseline_action(self, env: "BaseEnv", agent: "AircraftSimulator") -> np.ndarray:
        hl_alt, hl_hdg, hl_vel = _high_level_from_waypoint(env, agent)
        raw_obs = env.task.get_obs(env, agent.uid)
        input_obs = np.zeros((1, 12), dtype=np.float32)
        input_obs[0, 0] = hl_alt
        input_obs[0, 1] = hl_hdg
        input_obs[0, 2] = hl_vel
        input_obs[0, 3:12] = np.asarray(raw_obs[:9], dtype=np.float32)

        uid = str(agent.uid)
        rnn = self._rnn_states.get(uid)
        if rnn is None:
            rnn = np.zeros((1, 1, 128), dtype=np.float32)

        import torch

        with torch.no_grad():
            action, rnn_out = self._policy(input_obs, rnn)
        self._rnn_states[uid] = rnn_out.detach().cpu().numpy()

        act = action.detach().cpu().numpy().reshape(-1)
        norm_act = np.zeros(4, dtype=np.float32)
        norm_act[0] = float(act[0]) / 20.0 - 1.0
        norm_act[1] = float(act[1]) / 20.0 - 1.0
        norm_act[2] = float(act[2]) / 20.0 - 1.0
        norm_act[3] = float(act[3]) / 58.0 + 0.4
        return norm_act


def _high_level_from_waypoint(env: "BaseEnv", agent: "AircraftSimulator") -> Tuple[float, float, float]:
    wp = np.asarray(agent.mission_waypoint, dtype=float)
    pos = np.asarray(agent.get_position(), dtype=float)
    target_alt = patrol_cruise_altitude_m(agent, wp)
    delta_alt_m = float(target_alt - pos[2])
    hl_alt = float(np.clip(delta_alt_m / 5000.0, -0.1, 0.1))
    enm_ids = set(getattr(env, "enm_ids", []) or [])
    if str(agent.uid) in enm_ids and delta_alt_m > 80.0:
        hl_alt = float(np.clip(max(hl_alt, delta_alt_m / 3500.0), 0.04, 0.12))

    delta_n = float(wp[0] - pos[0])
    delta_e = float(wp[1] - pos[1])
    if abs(delta_n) < 1.0 and abs(delta_e) < 1.0:
        hl_hdg = 0.0
    else:
        target_hdg = math.atan2(delta_e, delta_n)
        cur_hdg = float(agent.get_property_value(c.attitude_heading_true_rad))
        delta_hdg = (target_hdg - cur_hdg + math.pi) % (2.0 * math.pi) - math.pi
        hl_hdg = float(_nearest_value(delta_hdg, _NORM_DELTA_HEADING))

    target_speed = 40.0
    cur_speed = float(agent.get_property_value(c.velocities_u_mps))
    model = str(getattr(agent, "model", "")).lower()
    if model in {"f16", "f15", "f/a-18", "fa18", "su27", "su-27"} or cur_speed > 100.0:
        target_speed = max(120.0, min(cur_speed, 220.0))
    hl_vel = float(np.clip((target_speed - cur_speed) / 340.0, -0.05, 0.05))
    return hl_alt, hl_hdg, hl_vel


def _nearest_value(value: float, choices: np.ndarray) -> float:
    idx = int(np.argmin(np.abs(choices - value)))
    return float(choices[idx])
