"""Shared F-16 cluster-search patrol control — altitude, speed, heading."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional

import numpy as np

if TYPE_CHECKING:
    from ..core.simulatior import AircraftSimulator

# Spawn-aligned patrol band (fixed-wing init ~150 m/s).
JET_PATROL_CRUISE_MPS = 150.0
JET_PATROL_TARGET_MPS = 145.0
JET_PATROL_MAX_MPS = 162.0
JET_PATROL_ALT_TIGHT_M = 60.0
JET_PATROL_ALT_RECOVER_M = 120.0


def jet_patrol_hold_alt_m(agent: "AircraftSimulator") -> float:
    hold = getattr(agent, "_patrol_cruise_alt_m", None)
    if hold is None:
        hold = getattr(agent, "_hold_alt_m", None)
    if hold is not None and np.isfinite(hold):
        return float(hold)
    return float(agent.get_position()[2])


def jet_patrol_speed_governor(
    cur_speed: float,
    throttle: float,
    hdg_cmd: float,
    *,
    delta_alt_m: float,
) -> tuple[float, float, float]:
    """Bleed excess kinetic energy; limit bank when fast or low."""
    alt_bias = 0.0
    if cur_speed <= JET_PATROL_TARGET_MPS:
        if delta_alt_m < -40.0:
            hdg_cmd = float(np.clip(hdg_cmd, -0.12, 0.12))
        return throttle, hdg_cmd, alt_bias

    overspeed = cur_speed - JET_PATROL_TARGET_MPS
    throttle = float(np.clip(throttle - overspeed / 55.0, 0.22, throttle))
    scale = float(np.clip(JET_PATROL_TARGET_MPS / max(cur_speed, 1.0), 0.25, 1.0))
    hdg_cmd = float(np.clip(hdg_cmd * scale, -0.16, 0.16))

    if cur_speed > JET_PATROL_MAX_MPS:
        throttle = min(throttle, 0.38)
        hdg_cmd = float(np.clip(hdg_cmd, -0.10, 0.10))
        if delta_alt_m > 60.0:
            alt_bias = float(np.clip(0.08 + (cur_speed - JET_PATROL_MAX_MPS) / 200.0, 0.08, 0.22))

    if delta_alt_m < -50.0 or (delta_alt_m < 0.0 and cur_speed > JET_PATROL_TARGET_MPS):
        hdg_cmd = float(np.clip(hdg_cmd, -0.08, 0.08))
    if delta_alt_m > 80.0:
        hdg_cmd = float(np.clip(hdg_cmd, -0.10, 0.10))

    return throttle, hdg_cmd, alt_bias


def jet_patrol_altitude_cmd(
    delta_alt_m: float,
    vz: float,
    hdg_cmd: float,
    *,
    cur_speed: float = 0.0,
    alt_bias: float = 0.0,
) -> float:
    """Abstract climb (+) / descend (-) command for F-16 patrol."""
    if delta_alt_m < -JET_PATROL_ALT_RECOVER_M:
        return float(np.clip(delta_alt_m / 700.0, -0.45, -0.12))
    if delta_alt_m < -JET_PATROL_ALT_TIGHT_M:
        return float(np.clip(delta_alt_m / 900.0, -0.35, -0.08))

    if abs(delta_alt_m) <= JET_PATROL_ALT_TIGHT_M:
        alt_cmd = float(np.clip(delta_alt_m / 4000.0, -0.08, 0.08))
    elif delta_alt_m > 0.0:
        alt_cmd = float(np.clip(delta_alt_m / 2800.0, 0.04, 0.42))
    else:
        alt_cmd = float(np.clip(delta_alt_m / 3500.0, -0.18, -0.04))

    if vz < -2.0 and delta_alt_m > -30.0:
        alt_cmd = float(
            np.clip(
                max(alt_cmd, min(0.42, (-vz) / 12.0 + max(delta_alt_m, 0.0) / 2500.0)),
                0.06,
                0.42,
            )
        )

    turn = abs(hdg_cmd)
    if turn > 0.12:
        bleed = turn * (0.08 + max(cur_speed - 100.0, 0.0) / 600.0)
        alt_cmd = float(np.clip(max(alt_cmd, bleed), alt_cmd, 0.38))

    if alt_bias > 0.0 and delta_alt_m > 50.0:
        alt_cmd = float(np.clip(max(alt_cmd, alt_bias), alt_cmd, 0.40))

    return alt_cmd


def jet_patrol_heading_cmd(agent: "AircraftSimulator", waypoint: np.ndarray) -> float:
    from ..core.catalog import Catalog as c

    wp = np.asarray(waypoint, dtype=float)
    pos = np.asarray(agent.get_position(), dtype=float)
    delta_n = float(wp[0] - pos[0])
    delta_e = float(wp[1] - pos[1])
    horiz = float(np.hypot(delta_n, delta_e))
    if horiz < 60.0:
        return 0.0
    target_hdg = math.atan2(delta_e, delta_n)
    cur_hdg = float(agent.get_property_value(c.attitude_heading_true_rad))
    delta_hdg = (target_hdg - cur_hdg + math.pi) % (2.0 * math.pi) - math.pi
    return float(np.clip(delta_hdg / math.pi, -0.26, 0.26))


def jet_rtb_heading_cmd(
    agent: "AircraftSimulator",
    waypoint: np.ndarray,
    *,
    max_cmd: float = 0.85,
    deadband_m: float = 40.0,
) -> float:
    """Direct RTB heading — much stronger bank authority than patrol."""
    from ..core.catalog import Catalog as c

    wp = np.asarray(waypoint, dtype=float)
    pos = np.asarray(agent.get_position(), dtype=float)
    delta_n = float(wp[0] - pos[0])
    delta_e = float(wp[1] - pos[1])
    horiz = float(np.hypot(delta_n, delta_e))
    if horiz < deadband_m:
        return 0.0
    target_hdg = math.atan2(delta_e, delta_n)
    cur_hdg = float(agent.get_property_value(c.attitude_heading_true_rad))
    delta_hdg = (target_hdg - cur_hdg + math.pi) % (2.0 * math.pi) - math.pi
    # Near the hold zone, ease bank so sticky capture can latch.
    if horiz < 800.0:
        max_cmd = min(max_cmd, 0.55)
    elif horiz < 2000.0:
        max_cmd = min(max_cmd, 0.70)
    return float(np.clip(delta_hdg / math.pi, -max_cmd, max_cmd))


def compute_jet_patrol_action(
    agent: "AircraftSimulator",
    waypoint: np.ndarray,
    *,
    env: Optional[object] = None,
) -> np.ndarray:
    """Waypoint track with altitude-first energy management."""
    from ..core.catalog import Catalog as c
    from ..systems.command.tracking_modes import apply_patrol_flight_safety, jet_elevator_cmd

    del env  # reserved for boundary hooks
    hold_alt = jet_patrol_hold_alt_m(agent)
    pos = np.asarray(agent.get_position(), dtype=float)
    delta_alt_m = hold_alt - float(pos[2])
    vel = np.asarray(agent.get_velocity(), dtype=float)
    vz = float(vel[2]) if vel.size >= 3 else 0.0
    cur_speed = float(agent.get_property_value(c.velocities_u_mps))

    hdg_cmd = jet_patrol_heading_cmd(agent, waypoint)
    if abs(delta_alt_m) > JET_PATROL_ALT_RECOVER_M:
        hdg_cmd = float(np.clip(hdg_cmd, -0.08, 0.08))
    elif abs(delta_alt_m) > JET_PATROL_ALT_TIGHT_M:
        hdg_cmd = float(np.clip(hdg_cmd, -0.14, 0.14))

    throttle = float(np.clip(0.46 + delta_alt_m / 5500.0, 0.42, 0.52))
    if cur_speed < JET_PATROL_TARGET_MPS - 15.0:
        throttle = float(np.clip(max(throttle, 0.48), 0.44, 0.54))
    if delta_alt_m < -80.0:
        throttle = float(np.clip(min(throttle, 0.38), 0.28, throttle))

    throttle, hdg_cmd, alt_bias = jet_patrol_speed_governor(
        cur_speed, throttle, hdg_cmd, delta_alt_m=delta_alt_m,
    )
    alt_cmd = jet_patrol_altitude_cmd(
        delta_alt_m, vz, hdg_cmd, cur_speed=cur_speed, alt_bias=alt_bias,
    )

    return apply_patrol_flight_safety(
        agent,
        np.array([hdg_cmd, jet_elevator_cmd(alt_cmd), 0.0, throttle], dtype=np.float32),
    )


RTB_MIN_ENROUTE_ALT_M = 450.0
RTB_CLIMB_FIRST_ALT_M = 380.0
RTB_FINAL_APPROACH_M = 600.0
RTB_TERMINAL_DECEL_M = 3500.0
# Hold/capture must match mission_lifecycle arrival (~280 m), not a 1.2 km loiter.
RTB_ARRIVAL_HOLD_M = 320.0
RTB_ARRIVAL_CAPTURE_M = 280.0
RTB_SPEED_CAP_MPS = 155.0
RTB_MAX_OVERSHOOT_M = 60.0


def _rtb_safe_alt_m(agent: "AircraftSimulator") -> float:
    hold = jet_patrol_hold_alt_m(agent)
    return max(RTB_MIN_ENROUTE_ALT_M, hold - 100.0)


def _rtb_needs_energy_recovery(
    agent: "AircraftSimulator",
    *,
    alt_m: float,
    cur_speed: float,
    vz: float,
    pitch_deg: float,
    hold_alt: float,
) -> bool:
    safe_alt = max(RTB_MIN_ENROUTE_ALT_M, hold_alt - 100.0)
    return (
        alt_m < RTB_MIN_ENROUTE_ALT_M
        or (alt_m < safe_alt and cur_speed > 90.0)
        or (alt_m < hold_alt - 180.0 and cur_speed > 80.0)
        or (cur_speed > RTB_SPEED_CAP_MPS and alt_m < hold_alt)
        or (vz < -5.0 and cur_speed > 90.0)
        or pitch_deg < -6.0
    )


def jet_emergency_climb_action(
    agent: "AircraftSimulator",
    *,
    min_alt_m: float = RTB_MIN_ENROUTE_ALT_M,
) -> np.ndarray:
    """Pull up from low altitude — bleed speed on the deck, then climb."""
    from ..core.catalog import Catalog as c
    from ..systems.command.tracking_modes import apply_patrol_flight_safety, jet_elevator_cmd

    pos = np.asarray(agent.get_position(), dtype=float)
    alt_m = float(pos[2]) if pos.size >= 3 else 0.0
    cur_speed = float(agent.get_property_value(c.velocities_u_mps))
    deficit = max(min_alt_m, jet_patrol_hold_alt_m(agent)) - alt_m

    if cur_speed > 95.0 and alt_m < max(min_alt_m, jet_patrol_hold_alt_m(agent) - 50.0):
        throttle = float(np.clip(0.22 - (cur_speed - 95.0) / 280.0, 0.16, 0.26))
        alt_cmd = float(np.clip(0.44 + deficit / 600.0, 0.38, 0.60))
    elif cur_speed > 85.0 and alt_m < 250.0:
        throttle = float(np.clip(0.22 - (cur_speed - 85.0) / 350.0, 0.18, 0.26))
        alt_cmd = float(np.clip(0.48 + deficit / 700.0, 0.42, 0.62))
    else:
        throttle = float(np.clip(0.84 + deficit / 5000.0, 0.80, 0.92))
        alt_cmd = float(np.clip(0.38 + deficit / 1000.0, 0.34, 0.58))

    return apply_patrol_flight_safety(
        agent,
        np.array([0.0, jet_elevator_cmd(alt_cmd), 0.0, throttle], dtype=np.float32),
    )


def _rtb_approach_speed_mps(horiz: float) -> float:
    """Slow down as the aircraft nears the departure point."""
    if horiz <= 600.0:
        return 42.0
    if horiz <= 1200.0:
        return float(np.clip(42.0 + (horiz - 600.0) / 30.0, 42.0, 62.0))
    if horiz <= 5000.0:
        return float(np.clip(62.0 + (horiz - 1200.0) / 80.0, 62.0, 110.0))
    return 110.0


def _rtb_closing_rate_mps(
    delta_n: float, delta_e: float, horiz: float, vel: np.ndarray,
) -> float:
    if horiz < 1.0 or vel.size < 2:
        return 0.0
    return float((delta_n * vel[0] + delta_e * vel[1]) / horiz)


def _rtb_terminal_decel_action(
    agent: "AircraftSimulator",
    *,
    wp: np.ndarray,
    horiz: float,
    alt_m: float,
    hold_alt: float,
    cur_speed: float,
    approach_speed: float,
    closing: float,
) -> np.ndarray:
    """Bleed speed on final approach while still tracking departure XY."""
    from ..systems.command.tracking_modes import apply_patrol_flight_safety, jet_elevator_cmd

    delta_alt_m = max(0.0, min(hold_alt, alt_m + 40.0) - alt_m)
    if alt_m < hold_alt - 30.0:
        delta_alt_m = hold_alt - alt_m
    alt_cmd = float(np.clip(delta_alt_m / 900.0, 0.0, 0.22))
    overspeed = cur_speed - approach_speed
    throttle = float(np.clip(0.18 - overspeed / 160.0, 0.12, 0.22))
    hdg_cmd = jet_rtb_heading_cmd(agent, wp, max_cmd=0.45)
    if closing < 0.0 and horiz < 2500.0:
        hdg_cmd = jet_rtb_heading_cmd(agent, wp, max_cmd=0.65)
        throttle = min(throttle, 0.16)
    return apply_patrol_flight_safety(
        agent,
        np.array([hdg_cmd, jet_elevator_cmd(alt_cmd), 0.0, throttle], dtype=np.float32),
    )


def _rtb_arrival_hold_action(
    agent: "AircraftSimulator",
    *,
    hold_alt: float,
    alt_m: float,
    cur_speed: float,
    vz: float,
    waypoint: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Station-keep over departure — steer back if drifting; never straight flyaway."""
    from ..systems.command.tracking_modes import apply_patrol_flight_safety, jet_elevator_cmd

    hdg_cmd = 0.0
    if waypoint is not None:
        wp = np.asarray(waypoint, dtype=float)
        pos = np.asarray(agent.get_position(), dtype=float)
        horiz = float(np.hypot(float(wp[0] - pos[0]), float(wp[1] - pos[1])))
        if horiz > 350.0:
            hdg_cmd = jet_rtb_heading_cmd(agent, wp, max_cmd=0.70)
        elif horiz > 120.0:
            hdg_cmd = jet_rtb_heading_cmd(agent, wp, max_cmd=0.40)
        elif horiz > 40.0:
            hdg_cmd = jet_rtb_heading_cmd(agent, wp, max_cmd=0.18)

    delta_alt_m = hold_alt - alt_m
    alt_cmd = jet_patrol_altitude_cmd(delta_alt_m, vz, hdg_cmd, cur_speed=cur_speed)
    if cur_speed > 70.0:
        throttle = float(np.clip(0.14 - (cur_speed - 70.0) / 220.0, 0.10, 0.18))
    elif cur_speed < 45.0:
        throttle = float(np.clip(0.46 + delta_alt_m / 5000.0, 0.42, 0.52))
    else:
        throttle = float(np.clip(0.22 + delta_alt_m / 6000.0, 0.18, 0.30))
    return apply_patrol_flight_safety(
        agent,
        np.array([hdg_cmd, jet_elevator_cmd(alt_cmd), 0.0, throttle], dtype=np.float32),
    )


def compute_simple_rtb_action(agent: "AircraftSimulator", waypoint: np.ndarray) -> np.ndarray:
    """Direct homing to departure XY — fly toward home until sticky capture snaps."""
    from ..core.catalog import Catalog as c
    from ..systems.command.tracking_modes import apply_patrol_flight_safety, jet_elevator_cmd

    wp = np.asarray(waypoint, dtype=float)
    pos = np.asarray(agent.get_position(), dtype=float)
    # Prefer exact departure altitude from the RTB waypoint, not cruise rewrite.
    hold_alt = float(wp[2]) if wp.size >= 3 and np.isfinite(wp[2]) else jet_patrol_hold_alt_m(agent)
    agent._patrol_cruise_alt_m = hold_alt
    alt_m = float(pos[2]) if pos.size >= 3 else hold_alt
    delta_n = float(wp[0] - pos[0])
    delta_e = float(wp[1] - pos[1])
    horiz = float(np.hypot(delta_n, delta_e))
    vel = np.asarray(agent.get_velocity(), dtype=float)
    vz = float(vel[2]) if vel.size >= 3 else 0.0
    cur_speed = float(agent.get_property_value(c.velocities_u_mps))

    if alt_m < RTB_MIN_ENROUTE_ALT_M:
        return jet_emergency_climb_action(agent, min_alt_m=RTB_MIN_ENROUTE_ALT_M)

    # Inside capture: keep tracking XY while bleeding speed — do not orbit at 1 km.
    if horiz <= RTB_ARRIVAL_CAPTURE_M:
        if cur_speed > 95.0:
            return _rtb_terminal_decel_action(
                agent,
                wp=wp,
                horiz=horiz,
                alt_m=alt_m,
                hold_alt=hold_alt,
                cur_speed=cur_speed,
                approach_speed=85.0,
                closing=_rtb_closing_rate_mps(delta_n, delta_e, horiz, vel),
            )
        return _rtb_arrival_hold_action(
            agent,
            hold_alt=hold_alt,
            alt_m=alt_m,
            cur_speed=cur_speed,
            vz=vz,
            waypoint=wp,
        )

    hdg_cmd = jet_rtb_heading_cmd(agent, wp)
    delta_alt_m = hold_alt - alt_m
    alt_cmd = jet_patrol_altitude_cmd(delta_alt_m, vz, hdg_cmd, cur_speed=cur_speed)

    # Keep enough energy to reach home; only bleed on short final.
    if horiz > 8000.0:
        throttle = 0.52
    elif horiz > 4000.0:
        throttle = 0.46
    elif horiz > RTB_TERMINAL_DECEL_M:
        throttle = 0.40
    else:
        throttle = 0.32

    if horiz <= RTB_TERMINAL_DECEL_M and cur_speed > 100.0:
        throttle = float(np.clip(0.28 - (cur_speed - 100.0) / 200.0, 0.18, 0.32))
    elif cur_speed > 130.0:
        throttle = min(throttle, 0.36)

    return apply_patrol_flight_safety(
        agent,
        np.array([hdg_cmd, jet_elevator_cmd(alt_cmd), 0.0, throttle], dtype=np.float32),
    )


def compute_jet_rtb_action(agent: "AircraftSimulator", waypoint: np.ndarray) -> np.ndarray:
    """RTB homing — delegates to simple direct track (legacy callers)."""
    return compute_simple_rtb_action(agent, waypoint)


def _compute_jet_rtb_action_legacy(agent: "AircraftSimulator", waypoint: np.ndarray) -> np.ndarray:
    """Legacy RTB homing — altitude-first, then gentle horizontal track to departure."""
    from ..core.catalog import Catalog as c
    from ..systems.command.tracking_modes import apply_patrol_flight_safety, jet_elevator_cmd

    wp = np.asarray(waypoint, dtype=float)
    pos = np.asarray(agent.get_position(), dtype=float)
    hold_alt = jet_patrol_hold_alt_m(agent)
    alt_m = float(pos[2])
    delta_n = float(wp[0] - pos[0])
    delta_e = float(wp[1] - pos[1])
    horiz = float(np.hypot(delta_n, delta_e))
    vel = np.asarray(agent.get_velocity(), dtype=float)
    vz = float(vel[2]) if vel.size >= 3 else 0.0
    cur_speed = float(agent.get_property_value(c.velocities_u_mps))
    approach_speed = _rtb_approach_speed_mps(horiz)
    closing = _rtb_closing_rate_mps(delta_n, delta_e, horiz, vel)
    roll, pitch, yaw = agent.get_rpy()
    pitch_deg = float(pitch) * 57.3 if np.isfinite(pitch) else 0.0
    safe_alt = _rtb_safe_alt_m(agent)

    if _rtb_needs_energy_recovery(
        agent,
        alt_m=alt_m,
        cur_speed=cur_speed,
        vz=vz,
        pitch_deg=pitch_deg,
        hold_alt=hold_alt,
    ):
        return jet_emergency_climb_action(agent, min_alt_m=safe_alt)

    capture_m = max(RTB_ARRIVAL_CAPTURE_M, RTB_ARRIVAL_HOLD_M)
    if horiz <= capture_m:
        if cur_speed > 55.0:
            return _rtb_terminal_decel_action(
                agent,
                wp=wp,
                horiz=horiz,
                alt_m=alt_m,
                hold_alt=hold_alt,
                cur_speed=cur_speed,
                approach_speed=min(approach_speed, 55.0),
                closing=closing,
            )
        return _rtb_arrival_hold_action(
            agent, hold_alt=hold_alt, alt_m=alt_m, cur_speed=cur_speed, vz=vz,
        )

    if horiz <= RTB_ARRIVAL_HOLD_M and cur_speed > 52.0:
        return _rtb_terminal_decel_action(
            agent,
            wp=wp,
            horiz=horiz,
            alt_m=alt_m,
            hold_alt=hold_alt,
            cur_speed=cur_speed,
            approach_speed=approach_speed,
            closing=closing,
        )

    if closing < 0.0 and horiz < 3000.0 and cur_speed > approach_speed:
        return _rtb_terminal_decel_action(
            agent,
            wp=wp,
            horiz=horiz,
            alt_m=alt_m,
            hold_alt=hold_alt,
            cur_speed=cur_speed,
            approach_speed=approach_speed,
            closing=closing,
        )

    if alt_m > hold_alt + RTB_MAX_OVERSHOOT_M:
        delta_alt_m = hold_alt - alt_m
        alt_cmd = float(np.clip(delta_alt_m / 600.0, -0.55, -0.18))
        throttle = float(np.clip(0.26 + delta_alt_m / 5000.0, 0.22, 0.34))
        hdg_cmd = float(np.clip(jet_patrol_heading_cmd(agent, wp), -0.06, 0.06))
        return apply_patrol_flight_safety(
            agent,
            np.array([hdg_cmd, jet_elevator_cmd(alt_cmd), 0.0, throttle], dtype=np.float32),
        )

    if horiz <= RTB_TERMINAL_DECEL_M and cur_speed > approach_speed + 2.0:
        return _rtb_terminal_decel_action(
            agent,
            wp=wp,
            horiz=horiz,
            alt_m=alt_m,
            hold_alt=hold_alt,
            cur_speed=cur_speed,
            approach_speed=approach_speed,
            closing=closing,
        )

    if horiz <= 6000.0 and cur_speed > 110.0:
        return _rtb_terminal_decel_action(
            agent,
            wp=wp,
            horiz=horiz,
            alt_m=alt_m,
            hold_alt=hold_alt,
            cur_speed=cur_speed,
            approach_speed=min(approach_speed, 100.0),
            closing=closing,
        )

    if cur_speed > max(approach_speed + 5.0, RTB_SPEED_CAP_MPS):
        delta_alt_m = max(0.0, safe_alt - alt_m)
        if delta_alt_m > 0.0:
            alt_cmd = float(np.clip(max(delta_alt_m / 1000.0, 0.28), 0.28, 0.52))
        else:
            alt_cmd = float(np.clip(min(0.0, hold_alt - alt_m) / 1200.0, -0.08, 0.0))
        overspeed = cur_speed - min(approach_speed, RTB_SPEED_CAP_MPS)
        throttle = float(np.clip(0.24 - overspeed / 180.0, 0.16, 0.28))
        hdg_cmd = float(np.clip(jet_patrol_heading_cmd(agent, wp), -0.05, 0.05))
        return apply_patrol_flight_safety(
            agent,
            np.array([hdg_cmd, jet_elevator_cmd(alt_cmd), 0.0, throttle], dtype=np.float32),
        )

    if horiz > RTB_FINAL_APPROACH_M:
        target_alt = max(hold_alt, RTB_MIN_ENROUTE_ALT_M)
    else:
        target_alt = hold_alt
    delta_alt_m = target_alt - alt_m

    hdg_cmd = jet_patrol_heading_cmd(agent, wp)
    if cur_speed > approach_speed + 2.0 or alt_m < safe_alt:
        hdg_cmd = float(np.clip(hdg_cmd, -0.05, 0.05))
    elif abs(delta_alt_m) > 100.0:
        hdg_cmd = float(np.clip(hdg_cmd, -0.08, 0.08))
    elif abs(delta_alt_m) > 50.0:
        hdg_cmd = float(np.clip(hdg_cmd, -0.12, 0.12))

    throttle = float(np.clip(0.44 + delta_alt_m / 5000.0, 0.40, 0.52))
    if cur_speed > approach_speed:
        throttle = float(
            np.clip(throttle - (cur_speed - approach_speed) / 50.0, 0.22, throttle)
        )
    elif cur_speed < approach_speed - 10.0:
        throttle = float(np.clip(max(throttle, 0.46), 0.42, 0.54))
    throttle = max(throttle, 0.22 if cur_speed > approach_speed else 0.40)

    alt_bias = 0.0
    if cur_speed > JET_PATROL_TARGET_MPS:
        throttle = min(throttle, 0.40)
        hdg_cmd = float(np.clip(hdg_cmd, -0.06, 0.06))
    alt_cmd = jet_patrol_altitude_cmd(
        delta_alt_m, vz, hdg_cmd, cur_speed=cur_speed, alt_bias=alt_bias,
    )
    if delta_alt_m > 20.0 and cur_speed > 120.0:
        alt_cmd = float(np.clip(max(alt_cmd, 0.14), alt_cmd, 0.45))
    return apply_patrol_flight_safety(
        agent,
        np.array([hdg_cmd, jet_elevator_cmd(alt_cmd), 0.0, throttle], dtype=np.float32),
    )
