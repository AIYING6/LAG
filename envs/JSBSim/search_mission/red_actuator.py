"""Red-side actuation — guidance default, baseline optional (P6, non F-03 acceptance)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional, Protocol

import numpy as np

from ..systems.command.tracking_modes import (
    agent_is_rotary_wing,
    apply_patrol_flight_safety,
    compute_tracking_guidance,
    jet_elevator_cmd,
    jet_patrol_emergency_floor_m,
    patrol_cruise_altitude_m,
)
from .jet_patrol_control import (
        compute_jet_patrol_action,
        compute_simple_rtb_action,
        jet_emergency_climb_action,
        jet_patrol_altitude_cmd as _jet_patrol_altitude_cmd,
        jet_patrol_speed_governor as _jet_patrol_speed_governor,
    )

if TYPE_CHECKING:
    from ..core.simulatior import AircraftSimulator
    from ..envs.env_base import BaseEnv


class RedActuatorBackend(Protocol):
    def compute(self, env: "BaseEnv", agent: "AircraftSimulator") -> Optional[np.ndarray]: ...


def _rtb_capture_flags(env: "BaseEnv") -> tuple[bool, bool]:
    """Match orchestrator relaxed/prolonged windows for sticky RTB capture."""
    entered = getattr(env, "_rtb_entered_step", None)
    if entered is None:
        return False, False
    step = getattr(env, "cur_step", None)
    if step is None:
        step = getattr(env, "current_step", None)
    if step is None:
        return False, False
    elapsed = int(step) - int(entered)
    return elapsed >= 30, elapsed >= 90


def _rtb_home_reached(env: "BaseEnv", agent: "AircraftSimulator") -> bool:
    from clustercontrol.mission_lifecycle import agent_rtb_home_reached, rtb_arrived_uids_from_env

    if agent_rtb_home_reached(agent):
        return True
    return str(agent.uid) in rtb_arrived_uids_from_env(env)


def _rtb_parked_action(agent: "AircraftSimulator") -> np.ndarray:
    """Zero controls once parked at birth pose — aircraft has stopped flying."""
    apply = getattr(agent, "_apply_parked_state", None)
    if callable(apply):
        apply()
    return np.zeros(4, dtype=np.float32)


class GuidanceCombatBackend:
    """Color-agnostic mission guidance (patrol / track / attack / RTB).

    ``friendly_ids`` defaults to ``env.ego_ids`` for backward-compatible red use.
    """

    def compute(
        self,
        env: "BaseEnv",
        agent: "AircraftSimulator",
        friendly_ids=None,
    ) -> Optional[np.ndarray]:
        phase = str(getattr(env, "_cluster_phase", "")).lower()
        if friendly_ids is None:
            friendly_ids = getattr(env, "ego_ids", []) or []
        friendly_ids = list(friendly_ids)

        if phase in ("rtb", "complete") and agent.uid in friendly_ids and _is_jet_fixed_wing(agent):
            from .jet_patrol_control import _rtb_safe_alt_m, jet_emergency_climb_action

            alt_m = float(np.asarray(agent.get_position(), dtype=float)[2])
            if alt_m < _rtb_safe_alt_m(agent):
                return jet_emergency_climb_action(agent, min_alt_m=_rtb_safe_alt_m(agent))

        recovery = _ground_recovery_action(agent)
        if recovery is not None:
            return recovery

        if phase == "rtb" and agent.uid in friendly_ids and agent.is_alive:
            if _rtb_home_reached(env, agent):
                return _rtb_parked_action(agent)
            from clustercontrol.mission_lifecycle import (
                agent_rtb_sticky_capture,
                mark_agent_rtb_home,
                rtb_waypoint_for_agent,
            )
            from envs.JSBSim.systems.command.task_assignment import AssignedTask

            coord = getattr(env, "_cluster_coordinator", None)
            dep_pts = getattr(coord, "_departure_points", None) if coord is not None else None
            wp = rtb_waypoint_for_agent(agent, dep_pts, env=env)
            agent.assigned_task = AssignedTask.RTB
            agent.mission_waypoint = wp
            agent.command_tracking_mode = "direct"
            setattr(agent, "_search_sensor_boundary_hold", False)
            relaxed, prolonged = _rtb_capture_flags(env)
            if dep_pts and agent_rtb_sticky_capture(
                env, dep_pts, agent, relaxed=relaxed, prolonged=prolonged
            ):
                mark_agent_rtb_home(agent, dep_pts)
                return _rtb_parked_action(agent)
            if _is_jet_fixed_wing(agent):
                return compute_simple_rtb_action(agent, np.asarray(wp, dtype=float))
            guided = _guidance_action(env, agent)
            if guided is not None:
                return guided

        if phase == "complete" and agent.uid in friendly_ids and agent.is_alive:
            if _rtb_home_reached(env, agent):
                return _rtb_parked_action(agent)
            from clustercontrol.mission_lifecycle import agent_rtb_arrived

            coord = getattr(env, "_cluster_coordinator", None)
            dep_pts = getattr(coord, "_departure_points", None) if coord is not None else None
            if dep_pts and not agent_rtb_arrived(env, dep_pts, agent):
                guided = _guidance_action(env, agent)
                if guided is not None:
                    return guided
            hold = _level_hold_action(agent)
            if hold is not None:
                return hold

        from envs.JSBSim.systems.command.task_assignment import AssignedTask

        if getattr(agent, "assigned_task", None) == AssignedTask.RTB:
            if _is_jet_fixed_wing(agent):
                wp = getattr(agent, "mission_waypoint", None)
                if wp is not None:
                    return compute_simple_rtb_action(agent, np.asarray(wp, dtype=float))
            guided = _guidance_action(env, agent)
            if guided is not None:
                return guided

        if getattr(agent, "assigned_task", None) == AssignedTask.PATROL:
            boundary = _patrol_search_boundary_action(env, agent)
            if boundary is not None:
                return boundary
            if _is_jet_fixed_wing(agent) and getattr(agent, "mission_waypoint", None) is not None:
                jet_patrol = _jet_waypoint_action(env, agent)
                if jet_patrol is not None:
                    return jet_patrol
            patrol = _patrol_hold_with_heading(env, agent)
            if patrol is not None:
                return patrol

        task = getattr(agent, "assigned_task", None)
        # During RTB, never resume formation slot-keeping — home independently.
        if phase in ("rtb", "complete") and task == AssignedTask.FORMATION:
            task = None
        if task == AssignedTask.FORMATION:
            try:
                from clustercontrol.search_patrol import (
                    formation_is_mixed_airframe,
                    independent_patrol_lanes_enabled,
                )
            except ImportError:
                formation_is_mixed_airframe = None  # type: ignore
                independent_patrol_lanes_enabled = None  # type: ignore
            if (
                (formation_is_mixed_airframe is not None and formation_is_mixed_airframe(
                    getattr(agent, "formation", None)
                ))
                or (
                    independent_patrol_lanes_enabled is not None
                    and independent_patrol_lanes_enabled(env)
                )
            ):
                agent.assigned_task = AssignedTask.PATROL
                boundary = _patrol_search_boundary_action(env, agent)
                if boundary is not None:
                    return boundary
                if _is_jet_fixed_wing(agent) and getattr(agent, "mission_waypoint", None) is not None:
                    jet_patrol = _jet_waypoint_action(env, agent)
                    if jet_patrol is not None:
                        return jet_patrol
                patrol = _patrol_hold_with_heading(env, agent)
                if patrol is not None:
                    return patrol
                task = AssignedTask.PATROL

        if task in (AssignedTask.TRACK, AssignedTask.FORMATION, AssignedTask.ATTACK, AssignedTask.EVADE):
            tracked = _tracking_guidance_action(env, agent)
            if tracked is not None:
                return tracked

        guidance = _guidance_action(env, agent)
        if guidance is not None:
            return guidance

        return _level_hold_action(agent)


# Backward-compatible name used by search / track_strike red path.
GuidanceRedBackend = GuidanceCombatBackend


class RedActuator:
    def __init__(self, env: "BaseEnv") -> None:
        self._env = env
        backend_name = str(getattr(env.config, "red_actuator_backend", "guidance")).lower()
        if backend_name == "baseline":
            from .baseline_red_backend import BaselineRedBackend

            self._backend: RedActuatorBackend = BaselineRedBackend(env)
        else:
            self._backend = GuidanceRedBackend()

    def reset(self) -> None:
        reset = getattr(self._backend, "reset", None)
        if callable(reset):
            reset(self._env)

    def resolve(self, agent: "AircraftSimulator", rl_action: np.ndarray) -> np.ndarray:
        env = self._env
        combat = env.system_configs.get_combat()
        flight_mode = str(getattr(combat, "flight_mode", "rule_only")).lower()
        if flight_mode != "rule_only" or not agent.is_alive:
            return env._command_coordinator.blend_agent_action(agent, rl_action)
        out = self._backend.compute(env, agent)
        if out is not None:
            return out
        return env._command_coordinator.blend_agent_action(agent, rl_action)


def _patrol_search_boundary_action(env: "BaseEnv", agent: "AircraftSimulator") -> Optional[np.ndarray]:
    """Decelerate and turn when the forward radar sector would leave search_area."""
    try:
        from clustercontrol.search_sensor_boundary import (
            agent_boresight_heading_deg,
            needs_search_sensor_boundary_brake,
        )
    except ImportError:
        return None
    # 漏位补扫 must reach edge/corner gaps; boundary brake would yank the jet
    # back into the interior before the mop rail arrives.
    if getattr(agent, "_gap_mop_rail_active", False):
        return None
    if not needs_search_sensor_boundary_brake(env, agent):
        return None
    if getattr(agent, "mission_waypoint", None) is None:
        return None

    if not agent_is_rotary_wing(agent):
        jet = _jet_waypoint_action(env, agent)
        if jet is not None:
            clearance = float(getattr(agent, "_search_sensor_clearance_m", 0.0))
            vel = np.asarray(agent.get_velocity(), dtype=float)
            speed = float(np.linalg.norm(vel[:2]))
            boresight = math.radians(agent_boresight_heading_deg(agent))
            forward = np.array([math.cos(boresight), math.sin(boresight)], dtype=float)
            closing = float(np.dot(vel[:2], forward))
            if clearance < 0.0 or (clearance < 250.0 and closing > 8.0):
                jet = np.asarray(jet, dtype=np.float32).copy()
                jet[3] = float(np.clip(min(jet[3], 0.26 if speed > 70.0 else 0.34), 0.22, 0.40))
                if clearance < 0.0:
                    jet[0] = float(np.clip(jet[0], -0.90, 0.90))
            return apply_patrol_flight_safety(agent, jet)

    guidance = env._command_coordinator._guidance.compute_guidance_action(agent)
    if guidance is None:
        return _level_hold_action(agent)
    out = np.asarray(guidance, dtype=np.float32).copy()
    out[0] = float(np.clip(out[0], -0.85, 0.85))
    out[2] = 0.0
    out[3] = float(np.clip(min(out[3], 0.55), 0.40, 0.62))
    return apply_patrol_flight_safety(agent, out)


def _patrol_hold_with_heading(env: "BaseEnv", agent: "AircraftSimulator") -> Optional[np.ndarray]:
    hold = _level_hold_action(agent)
    if hold is None:
        return None
    if getattr(agent, "mission_waypoint", None) is None:
        return apply_patrol_flight_safety(agent, hold)
    guidance = env._command_coordinator._guidance.compute_guidance_action(agent)
    if guidance is None:
        return apply_patrol_flight_safety(agent, hold)
    merged = np.asarray(hold, dtype=np.float32).copy()
    merged[0] = float(np.clip(guidance[0], -0.35, 0.35))
    merged[2] = 0.0
    if agent_is_rotary_wing(agent):
        merged[3] = float(np.clip(max(merged[3], guidance[3]), 0.58, 0.82))
    else:
        alt = float(agent.get_position()[2])
        hold_alt = getattr(agent, "_patrol_cruise_alt_m", None)
        if hold_alt is None:
            hold_alt = getattr(agent, "_hold_alt_m", alt)
        alt_deficit = float(hold_alt) - alt
        if _is_jet_fixed_wing(agent) and alt_deficit > 250.0:
            merged[0] = float(np.clip(merged[0], -0.12, 0.12))
        merged[1] = float(hold[1])
        if _is_jet_fixed_wing(agent) and alt_deficit > 150.0:
            merged[1] = float(np.clip(max(merged[1], min(0.35 + alt_deficit / 6000.0, 0.55)), merged[1], 0.95))
        merged[3] = float(np.clip(max(merged[3], guidance[3]), 0.70, 0.86))
    return apply_patrol_flight_safety(agent, merged)


def _ensure_rtb_task(env: "BaseEnv", agent: "AircraftSimulator") -> None:
    from envs.JSBSim.systems.command.task_assignment import AssignedTask
    from clustercontrol.mission_lifecycle import agent_rtb_sticky_capture, rtb_waypoint_for_agent

    if _rtb_home_reached(env, agent):
        return
    coord = getattr(env, "_cluster_coordinator", None)
    dep_pts = getattr(coord, "_departure_points", None) if coord is not None else None
    if dep_pts and agent_rtb_sticky_capture(env, dep_pts, agent):
        from clustercontrol.mission_lifecycle import mark_agent_rtb_home

        mark_agent_rtb_home(agent, dep_pts)
        return
    agent.assigned_task = AssignedTask.RTB
    agent.mission_waypoint = rtb_waypoint_for_agent(agent, dep_pts, env=env)


def _is_jet_fixed_wing(agent: "AircraftSimulator") -> bool:
    if agent_is_rotary_wing(agent):
        return False
    model = str(getattr(agent, "model", "")).lower()
    return model in {"f16", "f15", "f/a-18", "fa18", "su27", "su-27"} or "f16" in model


# Cluster search patrol — see jet_patrol_control.py


def _jet_patrol_waypoint_action(env: "BaseEnv", agent: "AircraftSimulator") -> np.ndarray:
    """Search patrol — unified altitude/speed/heading control."""
    del env
    wp = np.asarray(agent.mission_waypoint, dtype=float)
    return compute_jet_patrol_action(agent, wp)


def _ground_recovery_action(agent: "AircraftSimulator") -> Optional[np.ndarray]:
    """Emergency climb before baseline low-level control risks ground contact."""
    if not agent.is_alive:
        return None
    pos = np.asarray(agent.get_position(), dtype=float)
    alt_m = float(pos[2]) if pos.size >= 3 and np.isfinite(pos[2]) else 9999.0
    # Underground / blow-up states stay "alive" when LowAltitude termination is off —
    # mark crash so RTB progress drops them from the alive denominator.
    if not np.isfinite(alt_m) or alt_m < 0.0:
        crash = getattr(agent, "crash", None)
        if callable(crash):
            crash()
        return None
    get_vel = getattr(agent, "get_velocity", None)
    if callable(get_vel) and alt_m < 80.0:
        vel = np.asarray(get_vel(), dtype=float)
        if vel.size >= 2 and np.all(np.isfinite(vel[:2])):
            speed_xy = float(np.linalg.norm(vel[:2]))
            if speed_xy > 300.0:
                crash = getattr(agent, "crash", None)
                if callable(crash):
                    crash()
                return None
    get_rpy = getattr(agent, "get_rpy", None)
    if not callable(get_rpy):
        return None
    roll, pitch, yaw = get_rpy()
    if not np.all(np.isfinite([roll, pitch, yaw])):
        return None
    pitch_deg = float(pitch) * 180.0 / np.pi
    vel = getattr(agent, "get_velocity", lambda: np.zeros(3, dtype=float))()
    vz = float(np.asarray(vel, dtype=float)[2]) if np.asarray(vel).size >= 3 else 0.0
    jet = _is_jet_fixed_wing(agent)
    rotary = agent_is_rotary_wing(agent)

    if jet:
        low_alt_limit = jet_patrol_emergency_floor_m(agent, alt_m)
    elif rotary:
        low_alt_limit = 350.0
    else:
        low_alt_limit = 400.0

    from .jet_patrol_control import RTB_MIN_ENROUTE_ALT_M

    if jet and alt_m < max(350.0, low_alt_limit - 80.0):
        return jet_emergency_climb_action(agent, min_alt_m=RTB_MIN_ENROUTE_ALT_M)

    if alt_m >= low_alt_limit and pitch_deg > -6.0 and vz > -4.0:
        return None

    severity = float(
        np.clip(
            max(
                (low_alt_limit - alt_m) / max(low_alt_limit, 1.0),
                (-pitch_deg - 6.0) / 20.0,
                (-vz - 4.0) / 12.0,
            ),
            0.0,
            1.0,
        )
    )
    if severity < 0.08:
        return None

    if rotary:
        pitch_cmd = float(np.clip(-0.18 - 0.10 * severity, -0.30, -0.06))
        throttle = float(np.clip(0.76 + 0.06 * severity, 0.74, 0.86))
        return apply_patrol_flight_safety(
            agent, np.array([0.0, pitch_cmd, 0.0, throttle], dtype=np.float32)
        )
    if jet:
        try:
            from ..core.catalog import Catalog as c

            speed = float(agent.get_property_value(c.velocities_u_mps))
        except Exception:
            speed = 100.0
        if speed < 100.0:
            pitch_cmd = jet_elevator_cmd(float(np.clip(0.12 + 0.10 * severity, 0.10, 0.28)))
            throttle = float(np.clip(0.78 + 0.06 * severity, 0.74, 0.88))
        else:
            pitch_cmd = jet_elevator_cmd(float(np.clip(0.30 + 0.30 * severity, 0.25, 0.58)))
            throttle = float(np.clip(min(0.66 + 0.06 * severity, 0.72), 0.58, 0.72))
        return apply_patrol_flight_safety(
            agent, np.array([0.0, pitch_cmd, 0.0, throttle], dtype=np.float32)
        )
    pitch_cmd = float(np.clip(-0.30 - 0.60 * severity, -0.95, -0.30))
    throttle = float(np.clip(0.82 + 0.08 * severity, 0.80, 0.90))
    return apply_patrol_flight_safety(
        agent, np.array([0.0, pitch_cmd, 0.0, throttle], dtype=np.float32)
    )


def _rtb_jet_action(env: "BaseEnv", agent: "AircraftSimulator") -> Optional[np.ndarray]:
    """Fighter RTB — NEU waypoint steering with jet energy management."""
    return _jet_waypoint_action(env, agent)


def _jet_waypoint_action(env: "BaseEnv", agent: "AircraftSimulator") -> Optional[np.ndarray]:
    """Direct NEU waypoint steering for fighter RTB (avoids c172p guidance mixing)."""
    import math

    from ..core.catalog import Catalog as c
    from ..systems.command.task_assignment import AssignedTask

    if getattr(agent, "assigned_task", None) == AssignedTask.PATROL:
        return _jet_patrol_waypoint_action(env, agent)

    wp = np.asarray(agent.mission_waypoint, dtype=float)
    pos = np.asarray(agent.get_position(), dtype=float)
    hold_alt = getattr(agent, "_patrol_cruise_alt_m", None)
    target_alt = float(hold_alt) if hold_alt is not None else float(wp[2])
    delta_alt_m = target_alt - float(pos[2])
    vel = np.asarray(agent.get_velocity(), dtype=float)
    vz = float(vel[2]) if vel.size >= 3 else 0.0

    delta_n = float(wp[0] - pos[0])
    delta_e = float(wp[1] - pos[1])
    horiz = float(np.hypot(delta_n, delta_e))
    cur_speed = float(agent.get_property_value(c.velocities_u_mps))
    closing = float((delta_n * vel[0] + delta_e * vel[1]) / max(horiz, 1e-3))

    if horiz < 360.0 and cur_speed < 58.0:
        hold_alt_cmd = jet_elevator_cmd(_jet_patrol_altitude_cmd(delta_alt_m, vz, 0.0))
        hold_thr = float(np.clip(0.56 + delta_alt_m / 3500.0, 0.52, 0.68))
        return apply_patrol_flight_safety(
            agent, np.array([0.0, hold_alt_cmd, 0.0, hold_thr], dtype=np.float32)
        )

    if horiz < 80.0:
        hdg_cmd = 0.0
        slow_turn = False
    else:
        target_hdg = math.atan2(delta_e, delta_n)
        cur_hdg = float(agent.get_property_value(c.attitude_heading_true_rad))
        delta_hdg = (target_hdg - cur_hdg + math.pi) % (2.0 * math.pi) - math.pi
        slow_turn = abs(delta_hdg) > math.radians(55) and horiz > 2500.0
        overshoot = closing < 0.0 and horiz < 5000.0
        if overshoot:
            hdg_cmd = float(np.clip(math.copysign(0.85, delta_hdg), -0.85, 0.85))
            slow_turn = True
        elif slow_turn:
            hdg_cmd = float(np.clip(math.copysign(0.88, delta_hdg), -0.88, 0.88))
        elif abs(delta_hdg) > math.pi / 2:
            hdg_cmd = float(np.clip(math.copysign(0.85, delta_hdg), -0.85, 0.85))
        elif horiz < 2800.0:
            bank_floor = 0.68 if horiz < 1400.0 else 0.52
            hdg_cmd = float(
                np.clip(math.copysign(max(abs(delta_hdg / math.pi), bank_floor), delta_hdg), -0.85, 0.85)
            )
        else:
            hdg_cmd = float(np.clip(delta_hdg / math.pi, -0.55, 0.55))

    alt_cmd = _jet_patrol_altitude_cmd(delta_alt_m, vz, hdg_cmd)

    if delta_alt_m > 30.0:
        bank_cap = float(np.clip(0.48 - delta_alt_m / 1000.0, 0.16, 0.48))
        hdg_cmd = float(np.clip(hdg_cmd, -bank_cap, bank_cap))
        alt_cmd = float(np.clip(max(alt_cmd, 0.14 + delta_alt_m / 1800.0), 0.14, 0.55))
    if cur_speed > 110.0 and delta_alt_m > 15.0:
        hdg_cmd *= 0.65
        alt_cmd = float(np.clip(max(alt_cmd, 0.16 + delta_alt_m / 1600.0), alt_cmd, 0.52))

    throttle = float(np.clip(0.66 + delta_alt_m / 4000.0, 0.58, 0.84))
    if slow_turn:
        throttle = min(throttle, 0.42 if delta_alt_m < 20.0 else 0.58)
    if closing < 0.0 and horiz < 3500.0:
        throttle = min(throttle, 0.38)
    if horiz < 8000.0:
        throttle = float(np.clip(0.44 + (horiz / 8000.0) * (throttle - 0.44), 0.44, throttle))
    if horiz < 3500.0:
        throttle = float(np.clip(0.40 + (horiz / 3500.0) * (throttle - 0.40), 0.40, throttle))
    if horiz < 1500.0:
        throttle = float(np.clip(0.36 + (horiz / 1500.0) * (throttle - 0.36), 0.36, 0.52))
    if horiz < 1400.0:
        throttle = min(throttle, 0.32 + 0.12 * (horiz / 1400.0))
    if cur_speed > 95.0 and horiz < 3200.0:
        throttle = min(throttle, 0.40)
    if getattr(agent, "assigned_task", None) != AssignedTask.RTB:
        if delta_alt_m > 200.0 and horiz > 3500.0:
            throttle = float(np.clip(max(throttle, 0.70), 0.66, 0.80))
            hdg_cmd *= 0.55
        elif delta_alt_m > 200.0:
            throttle = float(np.clip(max(throttle, 0.64), 0.60, 0.74))
        elif delta_alt_m > 35.0:
            throttle = float(np.clip(max(throttle, 0.60 + delta_alt_m / 6000.0), 0.58, 0.78))
    if getattr(agent, "assigned_task", None) == AssignedTask.RTB:
        if cur_speed > 140.0:
            throttle = min(throttle, 0.22)
        elif cur_speed > 110.0:
            throttle = min(throttle, 0.30)
        elif cur_speed > 85.0:
            throttle = min(throttle, 0.38)

    return apply_patrol_flight_safety(
        agent, np.array([hdg_cmd, jet_elevator_cmd(alt_cmd), 0.0, throttle], dtype=np.float32)
    )


def _tracking_guidance_action(env: "BaseEnv", agent: "AircraftSimulator") -> Optional[np.ndarray]:
    wp = getattr(agent, "mission_waypoint", None)
    if wp is None:
        return None
    combat = env.system_configs.get_combat()
    from envs.JSBSim.systems.command.task_assignment import AssignedTask
    from envs.JSBSim.systems.command.tracking_modes import active_outbound_missile

    # While a missile is in flight, aircraft must not PN-dive after the target.
    if getattr(agent, "assigned_task", None) == AssignedTask.ATTACK:
        target = getattr(agent, "assigned_target", None)
        if active_outbound_missile(agent, target) is not None:
            agent.command_tracking_mode = "preset_route"
            pn_gain = 1.5
        else:
            pn_gain = 4.0
    else:
        pn_gain = 3.0
    tracked = compute_tracking_guidance(
        agent,
        np.asarray(wp, dtype=float),
        combat,
        pn_gain=pn_gain,
    )
    return tracked


def _guidance_action(env: "BaseEnv", agent: "AircraftSimulator") -> Optional[np.ndarray]:
    from envs.JSBSim.systems.command.task_assignment import AssignedTask

    if getattr(agent, "mission_waypoint", None) is None:
        return None
    guidance = env._command_coordinator._guidance.compute_guidance_action(agent)
    if guidance is None:
        return None
    guidance = np.asarray(guidance, dtype=np.float32)
    if not np.all(np.isfinite(guidance)):
        return None
    task = getattr(agent, "assigned_task", None)
    if task in (AssignedTask.TRACK, AssignedTask.FORMATION, AssignedTask.ATTACK):
        tracked = _tracking_guidance_action(env, agent)
        if tracked is not None:
            return tracked
    if task == AssignedTask.RTB or _is_jet_fixed_wing(agent):
        jet_action = _jet_waypoint_action(env, agent)
        if jet_action is not None:
            return jet_action
        out = guidance.copy()
        out[2] = 0.0
        return apply_patrol_flight_safety(agent, out)
    if agent_is_rotary_wing(agent):
        wp = np.asarray(agent.mission_waypoint, dtype=float)
        target_alt = patrol_cruise_altitude_m(agent, wp)
        delta_alt = float(target_alt) - float(agent.get_position()[2])
        out = guidance.copy()
        if delta_alt > 40.0:
            out[3] = float(np.clip(max(out[3], 0.74 + delta_alt / 2800.0), 0.74, 0.84))
            out[1] = 0.0
        elif delta_alt > 0.0:
            out[3] = float(np.clip(max(out[3], 0.72), 0.68, 0.80))
            out[1] = 0.0
        elif delta_alt < -60.0:
            out[3] = float(np.clip(min(out[3], 0.62), 0.52, 0.70))
            out[1] = 0.0
        return apply_patrol_flight_safety(agent, out)
    wp = np.asarray(agent.mission_waypoint, dtype=float)
    target_alt = patrol_cruise_altitude_m(agent, wp)
    delta_alt = float(target_alt) - float(agent.get_position()[2])
    out = guidance.copy()
    out[2] = 0.0
    if delta_alt > 20.0:
        out[1] = float(np.clip(min(out[1], -0.08 - delta_alt / 3500.0), -0.28, -0.08))
        out[3] = float(np.clip(max(out[3], 0.70 + delta_alt / 5000.0), 0.70, 0.84))
    elif delta_alt < -100.0:
        out[1] = float(np.clip(max(out[1], -delta_alt / 5000.0), 0.0, 0.12))
    return apply_patrol_flight_safety(agent, out)


def _level_hold_action(agent: "AircraftSimulator") -> Optional[np.ndarray]:
    if not agent.is_alive:
        return None
    hold_alt = getattr(agent, "_patrol_cruise_alt_m", None)
    if hold_alt is None:
        hold_alt = getattr(agent, "_hold_alt_m", None)
    if hold_alt is None:
        hold_alt = float(agent.get_position()[2])
        agent._hold_alt_m = hold_alt
    delta_alt = float(hold_alt) - float(agent.get_position()[2])
    throttle = float(np.clip(0.72 + delta_alt / 3000.0, 0.66, 0.82))
    if agent_is_rotary_wing(agent):
        throttle = float(np.clip(0.70 + delta_alt / 3000.0, 0.58, 0.82))
        return apply_patrol_flight_safety(agent, np.array([0.0, 0.0, 0.0, throttle], dtype=np.float32))
    if _is_jet_fixed_wing(agent):
        vz = float(agent.get_velocity()[2])
        alt_cmd = jet_elevator_cmd(_jet_patrol_altitude_cmd(delta_alt, vz, 0.0))
        throttle = float(np.clip(0.68 + delta_alt / 3500.0, 0.62, 0.86))
        return apply_patrol_flight_safety(agent, np.array([0.0, alt_cmd, 0.0, throttle], dtype=np.float32))
    alt_cmd = float(np.clip(-delta_alt / 600.0, -0.28, 0.12))
    throttle = float(np.clip(0.74 + delta_alt / 2500.0, 0.70, 0.86))
    return apply_patrol_flight_safety(agent, np.array([0.0, alt_cmd, 0.0, throttle], dtype=np.float32))
