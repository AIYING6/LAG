"""Blue-side actuation — maneuver default, baseline optional via yaml."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

import numpy as np

from ..core.catalog import Catalog as c
from ..core.simulatior import AircraftSimulator
try:
    from .jet_patrol_control import (
        compute_jet_patrol_action,
        jet_patrol_altitude_cmd as _jet_patrol_altitude_cmd,
        jet_patrol_speed_governor as _jet_patrol_speed_governor,
    )
except ImportError:
    def _jet_patrol_altitude_cmd(delta_alt_m: float, vz: float, hdg_cmd: float, **kwargs) -> float:  # type: ignore[misc]
        return float(np.clip(delta_alt_m / 5000.0, -0.12, 0.40))

    def _jet_patrol_speed_governor(cur_speed, throttle, hdg_cmd, *, delta_alt_m):  # type: ignore[misc]
        return throttle, hdg_cmd, 0.0

    def compute_jet_patrol_action(sim, waypoint, **kwargs):  # type: ignore[misc]
        return np.zeros(4, dtype=np.float32)

from ..systems.command.tracking_modes import agent_is_rotary_wing, apply_patrol_flight_safety, jet_elevator_cmd

if TYPE_CHECKING:
    from ..envs.env_base import BaseEnv

_JET_MODELS = frozenset({"f16", "f15", "f/a-18", "fa18", "su27", "su-27"})


def _is_high_speed_fixed_wing(sim: AircraftSimulator) -> bool:
    if agent_is_rotary_wing(sim):
        return False
    model = str(getattr(sim, "model", "")).lower().replace("-", "")
    if model in _JET_MODELS or "f16" in model or "f15" in model:
        return True
    try:
        speed = float(sim.get_property_value(c.velocities_u_mps))
    except (KeyError, TypeError, ValueError):
        speed = 0.0
    return speed > 100.0


def _level_hold_action(sim: AircraftSimulator) -> np.ndarray:
    """Fixed-wing level hold — jet-aware throttle floor."""
    hold_alt = getattr(sim, "_patrol_cruise_alt_m", None)
    if hold_alt is None:
        hold_alt = getattr(sim, "_hold_alt_m", None)
    if hold_alt is None:
        hold_alt = float(sim.get_position()[2])
    delta_alt = float(hold_alt) - float(sim.get_position()[2])
    jet = _is_high_speed_fixed_wing(sim)
    if jet:
        vz = float(sim.get_velocity()[2])
        cur_speed = float(sim.get_property_value(c.velocities_u_mps))
        throttle = float(np.clip(0.50 + delta_alt / 4500.0, 0.46, 0.56))
        throttle, _, alt_bias = _jet_patrol_speed_governor(
            cur_speed, throttle, 0.0, delta_alt_m=delta_alt,
        )
        alt_cmd = jet_elevator_cmd(
            _jet_patrol_altitude_cmd(delta_alt, vz, 0.0, cur_speed=cur_speed, alt_bias=alt_bias),
        )
        return np.array([0.0, alt_cmd, 0.0, throttle], dtype=np.float32)
    else:
        alt_cmd = float(np.clip(-delta_alt / 600.0, -0.28, 0.12))
        throttle = float(np.clip(0.74 + delta_alt / 2500.0, 0.70, 0.86))
    return np.array([0.0, alt_cmd, 0.0, throttle], dtype=np.float32)


class SearchManeuverAgent:
    """Patrol weave — slow UAV profile or F-16 with mission-guidance + level hold."""

    def __init__(self, *, rotary: bool = False) -> None:
        self.rotary = rotary
        self._jet_mode = False
        self.turn_interval = 50
        self.target_heading_list = [0.55, -0.55, 0.35, -0.35]
        self.target_altitude_m = 320.0 if rotary else 900.0
        self.target_velocity_mps = 32.0 if rotary else 42.0
        self.step = 0
        self.init_heading = None
        self._target_set = False
        self._waypoint_idx = 0
        self._waypoint_arrival_m = 900.0
        self._env = None

    def reset(self) -> None:
        self.step = 0
        self.init_heading = None
        self._target_set = False
        self._jet_mode = False
        self._waypoint_idx = 0
        self._env = None

    def get_action(self, sim: AircraftSimulator) -> np.ndarray:
        from .red_actuator import _ground_recovery_action

        recovery = _ground_recovery_action(sim)
        if recovery is not None:
            self.step += 1
            return recovery

        self._configure_from_sim(sim)
        if self._jet_mode and getattr(sim, "mission_waypoint", None) is not None:
            self._advance_blue_waypoint(sim)
            from .jet_patrol_control import compute_jet_patrol_action

            wp = np.asarray(sim.mission_waypoint, dtype=float)
            self.step += 1
            return compute_jet_patrol_action(sim, wp, env=self._env)

        delta_heading, delta_alt, delta_vel = self._delta(sim)
        delta_heading = float((delta_heading + np.pi) % (2.0 * np.pi) - np.pi)
        out = np.zeros(4, dtype=np.float32)
        if self.rotary:
            out[0] = float(np.clip(delta_heading / np.pi, -1.0, 1.0))
            out[1] = 0.0
            out[3] = float(np.clip(0.80 + max(delta_alt, 0.0) / 1800.0 + delta_vel / 100.0, 0.78, 0.90))
        elif self._jet_mode:
            out = _level_hold_action(sim)
            out[0] = float(np.clip(delta_heading / np.pi, -0.25, 0.25))
        else:
            out[0] = float(np.clip(delta_heading / np.pi, -1.0, 1.0))
            out[1] = float(np.clip(-delta_alt / 900.0, -0.22, 0.10))
            out[3] = float(np.clip(0.66 + max(delta_alt, 0.0) / 4000.0 + delta_vel / 120.0, 0.62, 0.82))
        self.step += 1
        return apply_patrol_flight_safety(sim, out)

    def _jet_heading_cmd(self, sim: AircraftSimulator) -> float:
        wp = np.asarray(sim.mission_waypoint, dtype=float)
        pos = np.asarray(sim.get_position(), dtype=float)
        delta_n = float(wp[0] - pos[0])
        delta_e = float(wp[1] - pos[1])
        if abs(delta_n) < 5.0 and abs(delta_e) < 5.0:
            return 0.0
        target_hdg = float(np.arctan2(delta_e, delta_n))
        cur_hdg = float(sim.get_property_value(c.attitude_heading_true_rad))
        delta_hdg = float((target_hdg - cur_hdg + np.pi) % (2.0 * np.pi) - np.pi)
        return float(np.clip(delta_hdg / np.pi, -0.30, 0.30))

    def _advance_blue_waypoint(self, sim: AircraftSimulator) -> None:
        env = self._env
        if env is None:
            return
        from .blue_patrol import blue_patrol_waypoints_neu

        route = blue_patrol_waypoints_neu(env, agent=sim)
        if len(route) < 2:
            return
        wp = np.asarray(sim.mission_waypoint, dtype=float)
        pos = np.asarray(sim.get_position(), dtype=float)
        if float(np.linalg.norm(pos[:2] - wp[:2])) <= self._waypoint_arrival_m:
            self._waypoint_idx = (self._waypoint_idx + 1) % len(route)
            sim.mission_waypoint = np.asarray(route[self._waypoint_idx], dtype=float)

    def _configure_from_sim(self, sim: AircraftSimulator) -> None:
        if self._target_set:
            return
        hold = getattr(sim, "_patrol_cruise_alt_m", None)
        if hold is not None:
            self.target_altitude_m = float(hold)
        else:
            self.target_altitude_m = float(sim.get_property_value(c.position_h_sl_m))

        speed = float(sim.get_property_value(c.velocities_u_mps))
        self._jet_mode = _is_high_speed_fixed_wing(sim)

        if self.rotary:
            self.target_velocity_mps = max(28.0, min(speed, 45.0)) if speed > 5.0 else 32.0
            self.turn_interval = 50
            self.target_heading_list = [0.55, -0.55, 0.35, -0.35]
        elif self._jet_mode:
            self.target_velocity_mps = float(np.clip(speed if speed > 5.0 else 142.0, 130.0, 155.0))
            self.turn_interval = 60
            self.target_heading_list = [0.20, -0.20, 0.35, -0.35]
        else:
            self.target_velocity_mps = max(35.0, min(speed, 55.0)) if speed > 5.0 else 42.0
            self.turn_interval = 50
            self.target_heading_list = [0.55, -0.55, 0.35, -0.35]

        self._target_set = True

    def _delta(self, sim: AircraftSimulator):
        cur_heading = float(sim.get_property_value(c.attitude_heading_true_rad))
        if self.init_heading is None:
            self.init_heading = cur_heading
        dt = 0.2
        step_list = np.arange(1, len(self.target_heading_list) + 1) * self.turn_interval * dt
        idx = len(self.target_heading_list) - 1
        for i, interval in enumerate(step_list):
            if self.step <= interval:
                idx = i
                break
        delta_heading = self.init_heading + self.target_heading_list[idx] - cur_heading
        delta_alt = self.target_altitude_m - float(sim.get_property_value(c.position_h_sl_m))
        delta_vel = self.target_velocity_mps - float(sim.get_property_value(c.velocities_u_mps))
        return delta_heading, delta_alt, delta_vel


class BlueActuator:
    """Per-agent blue control from task-owned agents."""

    def __init__(self, task: Any) -> None:
        self._task = task

    def resolve(self, env: "BaseEnv", agent_id: str, rl_action: np.ndarray) -> np.ndarray:
        agent_impl = getattr(self._task, "_enemy_agents", {}).get(agent_id)
        if agent_impl is not None:
            return agent_impl.get_action(env.agents[agent_id])
        return rl_action
