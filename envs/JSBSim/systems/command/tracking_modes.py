"""Command tracking modes for mission guidance (indicator: ≥2 closed-loop modes)."""

from __future__ import annotations

from enum import Enum
from typing import Optional

import numpy as np

from ...utils.utils import in_range_rad


class TrackingMode(str, Enum):
    PRESET_ROUTE = "preset_route"
    PROPORTIONAL_NAV = "proportional_nav"
    PERIODIC_LOOP = "periodic_loop"

    @classmethod
    def from_string(cls, name: Optional[str]) -> "TrackingMode":
        if name is None:
            return cls.PRESET_ROUTE
        key = str(name).lower().replace("-", "_")
        for member in cls:
            if member.value == key or member.name.lower() == key:
                return member
        return cls.PRESET_ROUTE


def resolve_tracking_mode(agent, combat) -> TrackingMode:
    override = getattr(agent, "command_tracking_mode", None)
    if override is not None:
        return TrackingMode.from_string(override)
    return TrackingMode.from_string(getattr(combat, "command_tracking_mode", "preset_route"))


def agent_is_rotary_wing(agent) -> bool:
    aircraft_type = str(getattr(agent, "aircraft_type", "") or "").lower()
    if "rotary" in aircraft_type or "helicopter" in aircraft_type:
        return True
    model = str(getattr(agent, "model", "") or "").lower()
    return model in ("ah1s", "uh60", "bell206")


_MIN_FIXED_WING_CRUISE_ALT_M = 500.0


def ensure_patrol_cruise_altitude_m(agent, fallback_alt_m: float = _MIN_FIXED_WING_CRUISE_ALT_M) -> float:
    """Sticky cruise altitude for track/strike — never follow ground-level chase alts."""
    hold = getattr(agent, "_patrol_cruise_alt_m", None)
    if hold is not None and np.isfinite(hold) and float(hold) >= _MIN_FIXED_WING_CRUISE_ALT_M:
        return float(hold)
    try:
        pos_alt = float(np.asarray(agent.get_position(), dtype=float)[2])
    except Exception:
        pos_alt = float(fallback_alt_m)
    try:
        geo = agent.get_geodetic()
        geo_alt = float(geo[2]) if geo is not None and len(geo) > 2 else pos_alt
    except Exception:
        geo_alt = pos_alt
    hold_alt = max(float(fallback_alt_m), pos_alt, geo_alt, _MIN_FIXED_WING_CRUISE_ALT_M)
    agent._patrol_cruise_alt_m = hold_alt
    agent._hold_alt_m = hold_alt
    return hold_alt


def patrol_cruise_altitude_m(agent, waypoint: np.ndarray) -> float:
    """Hold initial patrol altitude; waypoints only steer horizontal track."""
    hold = getattr(agent, "_patrol_cruise_alt_m", None)
    if hold is not None and np.isfinite(hold) and float(hold) >= _MIN_FIXED_WING_CRUISE_ALT_M:
        return float(hold)
    try:
        wp_alt = float(waypoint[2])
    except Exception:
        wp_alt = _MIN_FIXED_WING_CRUISE_ALT_M
    return ensure_patrol_cruise_altitude_m(agent, fallback_alt_m=max(wp_alt, _MIN_FIXED_WING_CRUISE_ALT_M))


def jet_patrol_emergency_floor_m(agent, alt_m: float) -> float:
    """Altitude below which fixed-wing patrol treats flight as an emergency (not cruise band)."""
    hold = getattr(agent, "_patrol_cruise_alt_m", None)
    if hold is None:
        hold = getattr(agent, "_hold_alt_m", None)
    if hold is not None and np.isfinite(hold):
        return max(180.0, float(hold) - 280.0)
    return max(350.0, float(alt_m) * 0.45)


def jet_elevator_cmd(climb_cmd: float) -> float:
    """Map abstract climb (+) / descend (-) to F-16 fcs/elevator-cmd-norm."""
    return float(np.clip(-climb_cmd, -1.0, 1.0))


# Re-exported from jet_patrol_control (lazy import avoids circular dependency).
def _jet_patrol_limits():
    from ...search_mission.jet_patrol_control import JET_PATROL_MAX_MPS, JET_PATROL_TARGET_MPS

    return JET_PATROL_TARGET_MPS, JET_PATROL_MAX_MPS


def enable_rotary_steady_flight(agent) -> None:
    """Enable JSBSim ah1s trim tables for level flight (collective/pitch/yaw)."""
    if not agent_is_rotary_wing(agent):
        return
    from ...core.catalog import Property

    sfd = Property(
        "fcs/automatic/steady-flight-data-enable",
        "ah1s steady-flight trim tables",
        0.0,
        1.0,
    )
    agent.set_property_value(sfd, 1.0)
    agent._rotary_sfd_enabled = True


def _soft_blend_ned_cruise(
    exec_,
    *,
    hold_m: float,
    cruise_mps: float,
    alt_band: tuple[float, float],
    alt_blend: float,
    alt_step_m: float,
    climb_gain: float,
    climb_cap_mps: float,
    max_hs_mps: float,
    pitch_lim_deg: float,
    roll_lim_deg: float,
    rate_lim: float,
) -> None:
    """Shared post-physics soft envelope used by rotary + fixed-wing search patrol."""
    try:
        alt_m = float(exec_.get_property_value("position/h-sl-ft")) * 0.3048
        vn = float(exec_.get_property_value("velocities/v-north-fps"))
        ve = float(exec_.get_property_value("velocities/v-east-fps"))
        vd = float(exec_.get_property_value("velocities/v-down-fps"))
        psi = float(exec_.get_property_value("attitude/psi-rad"))
        theta = float(exec_.get_property_value("attitude/theta-rad"))
        phi = float(exec_.get_property_value("attitude/phi-rad"))
    except Exception:
        return

    err = hold_m - alt_m
    if abs(err) > 5.0:
        new_alt = alt_m + float(np.clip(alt_blend * err, -alt_step_m, alt_step_m))
        new_alt = float(np.clip(new_alt, alt_band[0], alt_band[1]))
        exec_.set_property_value("position/h-sl-ft", new_alt / 0.3048)
        alt_m = new_alt

    climb_mps = float(np.clip(climb_gain * err, -climb_cap_mps, climb_cap_mps))
    target_vd = -climb_mps / 0.3048
    # Clip vertical speed in fps (same band as legacy rotary stabilizer ~±18 fps).
    vd_cap_fps = max(18.0, climb_cap_mps * 3.0 / 0.3048)
    vd = float(np.clip(0.75 * vd + 0.25 * target_vd, -vd_cap_fps, vd_cap_fps))
    if alt_m > alt_band[1] * 0.9:
        vd = max(vd, 2.0 / 0.3048)
    if alt_m < max(alt_band[0] * 1.4, 250.0):
        vd = min(vd, -1.0 / 0.3048)
    exec_.set_property_value("velocities/v-down-fps", vd)

    cruise_fps = cruise_mps / 0.3048
    hs = float(np.hypot(vn, ve))
    if hs < cruise_mps * 0.35 / 0.3048:
        vn = cruise_fps * float(np.cos(psi))
        ve = cruise_fps * float(np.sin(psi))
    elif hs > 1.0:
        scale = float(np.clip(cruise_fps / hs, 0.75, 1.25))
        blend = 0.82 + 0.18 * scale
        vn *= blend
        ve *= blend
    hs = float(np.hypot(vn, ve))
    max_hs = max_hs_mps / 0.3048
    if hs > max_hs:
        s = max_hs / hs
        vn *= s
        ve *= s
    exec_.set_property_value("velocities/v-north-fps", vn)
    exec_.set_property_value("velocities/v-east-fps", ve)

    pitch_lim = np.deg2rad(pitch_lim_deg)
    roll_lim = np.deg2rad(roll_lim_deg)
    if abs(theta) > pitch_lim:
        exec_.set_property_value("attitude/theta-rad", float(np.clip(theta, -pitch_lim, pitch_lim)))
    if abs(phi) > roll_lim:
        exec_.set_property_value("attitude/phi-rad", float(np.clip(phi, -roll_lim, roll_lim)))
    for prop, lim in (
        ("velocities/p-rad_sec", rate_lim),
        ("velocities/q-rad_sec", rate_lim),
        ("velocities/r-rad_sec", rate_lim),
    ):
        try:
            rate = float(exec_.get_property_value(prop))
            exec_.set_property_value(prop, float(np.clip(rate, -lim, lim)))
        except Exception:
            pass


def stabilize_rotary_patrol_state(agent) -> None:
    """Keep search ah1s inside patrol envelope after each physics tick.

    Open-loop SFD trim alone is not a closed altitude-hold autopilot; without a light
    post-step authority the airframe enters a phugoid that either saturates Catalog
    (alt≈26000 m / speed≈1212) or sinks to the deck. Softly blend altitude, speed and
    attitude toward the patrol cruise band.

    When ``_force_polyline_track`` is set (search route rail), skip the soft N/E
    cruise lock and follow the polyline — otherwise rotary wingmen ignore the
    rail flag that PatrolGuidance already attached, and route modes stay invisible.
    """
    if getattr(agent, "_rtb_parked", False):
        apply = getattr(agent, "_apply_parked_state", None)
        if callable(apply):
            apply()
        return
    if not agent_is_rotary_wing(agent) or not getattr(agent, "is_alive", True):
        return
    hold = getattr(agent, "_patrol_cruise_alt_m", None)
    if hold is None or not np.isfinite(hold):
        return
    exec_ = getattr(agent, "jsbsim_exec", None)
    if exec_ is None:
        return

    hold_m = float(hold)
    force_polyline = bool(getattr(agent, "_force_polyline_track", False))
    if force_polyline:
        # Soft N/E cruise fights corner turns on the search rail.
        try:
            alt_m = float(exec_.get_property_value("position/h-sl-ft")) * 0.3048
            err = hold_m - alt_m
            if abs(err) > 5.0:
                new_alt = float(
                    np.clip(
                        alt_m + float(np.clip(0.20 * err, -22.0, 22.0)),
                        max(150.0, hold_m - 250.0),
                        hold_m + 250.0,
                    )
                )
                exec_.set_property_value("position/h-sl-ft", new_alt / 0.3048)
        except Exception:
            pass
        _steer_jet_groundtrack_toward_waypoint(agent, exec_)
    else:
        _soft_blend_ned_cruise(
            exec_,
            hold_m=hold_m,
            cruise_mps=60.0,
            alt_band=(150.0, 1800.0),
            alt_blend=0.22,
            alt_step_m=22.0,
            climb_gain=0.10,
            climb_cap_mps=6.0,
            max_hs_mps=105.0,
            pitch_lim_deg=12.0,
            roll_lim_deg=20.0,
            rate_lim=0.25,
        )

    update = getattr(agent, "_update_properties", None)
    if callable(update):
        try:
            update()
        except Exception:
            pass
    if force_polyline:
        hdg = getattr(agent, "_polyline_heading_rad", None)
        hs = getattr(agent, "_polyline_hs_mps", None)
        if hdg is not None and np.isfinite(hdg):
            try:
                posture = np.asarray(agent.get_rpy(), dtype=float).copy()
                if posture.size >= 3:
                    posture[0] = 0.0
                    posture[2] = float(hdg)
                    agent._posture[:] = posture
            except Exception:
                pass
        if hs is not None and np.isfinite(hs) and hdg is not None and np.isfinite(hdg):
            try:
                agent._velocity[0] = float(np.cos(hdg) * hs)
                agent._velocity[1] = float(np.sin(hdg) * hs)
                agent._velocity[2] = 0.0
            except Exception:
                pass


def stabilize_jet_patrol_state(agent) -> None:
    """Keep F-16 search patrol inside band — open-loop elevator alone phugoids at ~800 m.

    Without a light post-step authority, jets dive/overspeed then climb-runaway into
    Catalog saturation (alt≈26000 m / |v|≈700 → speed≈1212) or NaN crash.
    """
    if getattr(agent, "_rtb_parked", False):
        apply = getattr(agent, "_apply_parked_state", None)
        if callable(apply):
            apply()
        return
    if agent_is_rotary_wing(agent) or not getattr(agent, "is_alive", True):
        return
    model = str(getattr(agent, "model", "")).lower()
    jet = model in {"f16", "f15", "f/a-18", "fa18", "su27", "su-27"} or "f16" in model
    if not jet:
        return
    hold = getattr(agent, "_patrol_cruise_alt_m", None)
    if hold is None or not np.isfinite(hold):
        return
    hold_m = float(hold)
    force_polyline = bool(getattr(agent, "_force_polyline_track", False))
    # Only engage soft cruise for the low search/UAV patrol band; leave
    # high-altitude combat alone.  Search route rails must still run above
    # that band or the flag set by PatrolGuidance is a no-op.
    if hold_m > 2500.0 and not force_polyline:
        return
    exec_ = getattr(agent, "jsbsim_exec", None)
    if exec_ is None:
        return

    from ...search_mission.jet_patrol_control import JET_PATROL_CRUISE_MPS, JET_PATROL_MAX_MPS

    if not force_polyline:
        _soft_blend_ned_cruise(
            exec_,
            hold_m=hold_m,
            cruise_mps=JET_PATROL_CRUISE_MPS,
            alt_band=(max(200.0, hold_m - 350.0), hold_m + 350.0),
            alt_blend=0.18,
            alt_step_m=28.0,
            climb_gain=0.12,
            climb_cap_mps=8.0,
            max_hs_mps=JET_PATROL_MAX_MPS + 8.0,
            pitch_lim_deg=14.0,
            roll_lim_deg=28.0,
            rate_lim=0.35,
        )
    else:
        # Avoidance polyline: keep altitude band only — N/E cruise lock fights corner turns.
        try:
            alt_m = float(exec_.get_property_value("position/h-sl-ft")) * 0.3048
            err = hold_m - alt_m
            if abs(err) > 5.0:
                new_alt = float(np.clip(alt_m + float(np.clip(0.20 * err, -30.0, 30.0)), hold_m - 350.0, hold_m + 350.0))
                exec_.set_property_value("position/h-sl-ft", new_alt / 0.3048)
        except Exception:
            pass
    _steer_jet_groundtrack_toward_waypoint(agent, exec_)

    update = getattr(agent, "_update_properties", None)
    if callable(update):
        try:
            update()
        except Exception:
            pass
    # attitude/* is RO in Catalog/JSBSim; force posture/velocity so map icon matches track.
    if force_polyline:
        hdg = getattr(agent, "_polyline_heading_rad", None)
        hs = getattr(agent, "_polyline_hs_mps", None)
        if hdg is not None and np.isfinite(hdg):
            try:
                posture = np.asarray(agent.get_rpy(), dtype=float).copy()
                if posture.size >= 3:
                    posture[0] = 0.0
                    posture[2] = float(hdg)
                    agent._posture[:] = posture
            except Exception:
                pass
        if hs is not None and np.isfinite(hs) and hdg is not None and np.isfinite(hdg):
            try:
                agent._velocity[0] = float(np.cos(hdg) * hs)
                agent._velocity[1] = float(np.sin(hdg) * hs)
                agent._velocity[2] = 0.0
            except Exception:
                pass


def _polyline_total_length_m(route) -> float:
    total = 0.0
    for i in range(len(route) - 1):
        a = np.asarray(route[i], dtype=float)
        b = np.asarray(route[i + 1], dtype=float)
        total += float(np.linalg.norm(b[:2] - a[:2]))
    return total


def _polyline_point_at_s(route, s_m: float):
    """Return (NEU point, unit tangent NE) at arc length s along route."""
    if not route:
        return None, None
    if len(route) == 1:
        p = np.asarray(route[0], dtype=float).copy()
        return p, np.array([1.0, 0.0], dtype=float)
    remaining = max(0.0, float(s_m))
    last_dir = np.array([1.0, 0.0], dtype=float)
    for i in range(len(route) - 1):
        a = np.asarray(route[i], dtype=float)
        b = np.asarray(route[i + 1], dtype=float)
        ab = b[:2] - a[:2]
        length = float(np.linalg.norm(ab))
        if length < 1e-6:
            continue
        last_dir = ab / length
        if remaining <= length or i == len(route) - 2:
            frac = min(1.0, remaining / length)
            point = a.copy()
            point[0] = a[0] + (b[0] - a[0]) * frac
            point[1] = a[1] + (b[1] - a[1]) * frac
            point[2] = a[2] + (b[2] - a[2]) * frac
            return point, last_dir
        remaining -= length
    end = np.asarray(route[-1], dtype=float).copy()
    return end, last_dir


def _polyline_project_s(route, pos) -> float:
    """Closest-point arc length on the polyline (for rail init)."""
    best_s = 0.0
    best_d = float("inf")
    walked = 0.0
    pxy = np.asarray(pos, dtype=float)[:2]
    for i in range(len(route) - 1):
        a = np.asarray(route[i], dtype=float)
        b = np.asarray(route[i + 1], dtype=float)
        ab = b[:2] - a[:2]
        length = float(np.linalg.norm(ab))
        if length < 1e-6:
            continue
        t = float(np.clip(np.dot(pxy - a[:2], ab) / (length * length), 0.0, 1.0))
        proj = a[:2] + ab * t
        d = float(np.linalg.norm(pxy - proj))
        if d < best_d:
            best_d = d
            best_s = walked + t * length
        walked += length
    return best_s


def _apply_jet_groundtrack_pose(agent, exec_, new_pos, direction, hs: float) -> None:
    from ...utils.utils import NEU2LLA

    lon0 = float(getattr(agent, "lon0", 120.0))
    lat0 = float(getattr(agent, "lat0", 60.0))
    alt0 = float(getattr(agent, "alt0", 0.0))
    hold = getattr(agent, "_patrol_cruise_alt_m", None)
    hold_m = float(hold) if hold is not None and np.isfinite(hold) else float(new_pos[2])
    lon, lat, _alt = NEU2LLA(new_pos[0], new_pos[1], hold_m, lon0, lat0, alt0)

    exec_.set_property_value("position/long-gc-deg", float(lon))
    gc_now = float(exec_.get_property_value("position/lat-gc-deg"))
    geod_now = float(exec_.get_property_value("position/lat-geod-deg"))
    geod_gc_offset = geod_now - gc_now
    exec_.set_property_value("position/lat-gc-deg", float(lat) - geod_gc_offset)
    exec_.set_property_value("position/h-sl-ft", hold_m / 0.3048)
    exec_.set_property_value("velocities/v-north-fps", float(direction[0] * hs / 0.3048))
    exec_.set_property_value("velocities/v-east-fps", float(direction[1] * hs / 0.3048))
    exec_.set_property_value("velocities/v-down-fps", 0.0)
    # JSBSim treats attitude/psi-rad as read-only — cache heading for snapshot/UI.
    hdg = float(np.arctan2(direction[1], direction[0]))
    agent._polyline_heading_rad = hdg
    agent._polyline_hs_mps = float(hs)
    try:
        exec_.set_property_value("attitude/psi-rad", hdg)
        exec_.set_property_value("attitude/phi-rad", 0.0)
    except Exception:
        pass


def polyline_formation_rel_offset(
    *,
    fleet_index: int,
    formation_type: str = "wedge",
    spacing_m: float = 250.0,
) -> np.ndarray:
    """Body-frame offset [forward, right, up] for rail-follow formation spread."""
    from ..path_planning.avoidance.geometry import formation_slot_offset

    return formation_slot_offset(int(fleet_index), formation_type, spacing_m)


def _apply_polyline_formation_offset(rail_pos, direction, rel) -> np.ndarray:
    """Offset a rail point by body-frame [forward, right, up] using route tangent."""
    pos = np.asarray(rail_pos, dtype=float).copy()
    if rel is None:
        return pos
    rel = np.asarray(rel, dtype=float)
    if rel.size < 2:
        return pos
    # Lateral only here; along-track is applied via arc-length in the caller.
    tangent = np.asarray(direction, dtype=float)
    tn = float(np.linalg.norm(tangent[:2]))
    if tn < 1e-6:
        return pos
    t2 = tangent[:2] / tn
    right = np.array([-t2[1], t2[0]], dtype=float)
    pos[0] += right[0] * float(rel[1])
    pos[1] += right[1] * float(rel[1])
    if rel.size >= 3 and pos.size >= 3:
        pos[2] += float(rel[2])
    return pos


def _steer_jet_groundtrack_toward_waypoint(agent, exec_) -> None:
    """Force ground track for cluster_avoidance.

    Prefer arc-length rail follow on ``agent._polyline_route`` so corners cannot be cut.
    Formation members keep body-frame offsets so the pack does not stack on one point.
    Fallback: aim at ``mission_waypoint``.
    ``position/lat-geod-deg`` is read-only; latitude is written via ``lat-gc-deg``.
    """
    from .task_assignment import AssignedTask

    force_polyline = bool(getattr(agent, "_force_polyline_track", False))
    is_comm_loss_rtb = bool(
        getattr(agent, "_comm_loss_rtb", False)
        or getattr(agent, "_comm_forced_down", False)
        or getattr(agent, "assigned_task", None) == AssignedTask.RTB
    )
    # Avoidance jets normally require the rail flag. Comm-loss / RTB must still
    # be allowed to home even if the shared fleet rail was cleared.
    if not force_polyline and not is_comm_loss_rtb:
        return
    if bool(getattr(agent, "_rtb_parked", False) or getattr(agent, "_rtb_home_reached", False)):
        return
    try:
        pos = np.asarray(agent.get_position(), dtype=float)
        vel = np.asarray(agent.get_velocity(), dtype=float)
        hs = float(np.linalg.norm(vel[:2])) if vel.size >= 2 else 0.0
        if hs < 40.0:
            hs = 140.0
        hs = float(np.clip(hs, 90.0, 150.0))
        dt = float(getattr(agent, "dt", 1.0 / 60.0) or (1.0 / 60.0))
        # One physics micro-step may be << agent.dt; keep visible progress.
        step_m = float(np.clip(hs * max(dt, 1.0 / 60.0) * 1.35, 1.5, 12.0))

        route = getattr(agent, "_polyline_route", None)
        if route and len(route) >= 2:
            total = _polyline_total_length_m(route)
            if total < 1.0:
                return
            s = getattr(agent, "_polyline_s", None)
            if s is None or not np.isfinite(s):
                s = _polyline_project_s(route, pos)
            leader = getattr(agent, "_polyline_s_leader", None)
            if leader is not None and leader is not agent and not is_comm_loss_rtb:
                # Keep the pack locked to the leader's arc progress (formation shape).
                leader_s = getattr(leader, "_polyline_s", None)
                if leader_s is not None and np.isfinite(leader_s):
                    s = float(leader_s)
                else:
                    s = min(float(s) + step_m, total)
            else:
                # Search patrol may loop a round-trip rail indefinitely until
                # its sensor finds a target; avoidance rails stop at their goal.
                next_s = float(s) + step_m
                if bool(getattr(agent, "_polyline_loop", False)) and next_s >= total:
                    s = next_s - total
                else:
                    # Always advance along the rail — never idle mid-route.
                    s = min(next_s, total)
            agent._polyline_s = s
            rel = getattr(agent, "_polyline_formation_rel", None)
            along = float(np.asarray(rel, dtype=float)[0]) if rel is not None else 0.0
            s_place = float(np.clip(s + along, 0.0, total))
            rail_pos, direction = _polyline_point_at_s(route, s_place)
            if rail_pos is None or direction is None:
                return
            new_pos = _apply_polyline_formation_offset(rail_pos, direction, rel)
            agent.mission_waypoint = new_pos.copy()
            _apply_jet_groundtrack_pose(agent, exec_, new_pos, direction, hs)
            return

        wp = getattr(agent, "mission_waypoint", None)
        if wp is None:
            return
        target = np.asarray(wp, dtype=float)
        delta = target[:2] - pos[:2]
        dist = float(np.linalg.norm(delta))
        if dist < 60.0:
            return
        direction = delta / dist
        if dist < step_m:
            step_m = dist
        new_pos = pos.copy()
        new_pos[0] += direction[0] * step_m
        new_pos[1] += direction[1] * step_m
        _apply_jet_groundtrack_pose(agent, exec_, new_pos, direction, hs)
    except Exception:
        return


def _rotary_envelope_action(agent, action: np.ndarray) -> np.ndarray:
    """Keep ah1s inside a safe altitude/speed envelope (Catalog clamps at 26000 m / 700 m/s)."""
    out = np.asarray(action, dtype=np.float32).copy()
    pos = np.asarray(agent.get_position(), dtype=float)
    alt_m = float(pos[2]) if pos.size >= 3 and np.isfinite(pos[2]) else 800.0
    vel = np.asarray(agent.get_velocity(), dtype=float)
    horiz_speed = float(np.linalg.norm(vel[:2])) if vel.size >= 2 else 0.0
    vz = float(vel[2]) if vel.size >= 3 else 0.0
    hold = getattr(agent, "_patrol_cruise_alt_m", None)
    hold_alt = float(hold) if hold is not None and np.isfinite(hold) else max(alt_m, 50.0)
    delta_alt = hold_alt - alt_m

    # Soft cruise band around hold altitude (avoid hard collective cuts that overshoot down).
    if alt_m > hold_alt + 280.0 or (delta_alt < -200.0 and vz > 8.0):
        out[3] = float(np.clip(min(out[3], 0.50 - min(0.12, (-delta_alt) / 1200.0)), 0.38, 0.56))
        out[0] = float(np.clip(out[0], -0.12, 0.12))
        out[1] = 0.0
        out[2] = float(np.clip(out[2], -0.10, 0.10))
    elif delta_alt < -60.0:
        out[3] = float(np.clip(min(out[3], 0.64), 0.55, 0.70))
        out[1] = 0.0
    elif delta_alt > 80.0:
        out[3] = float(np.clip(max(out[3], 0.74 + min(0.10, delta_alt / 1400.0)), 0.72, 0.84))
    elif delta_alt > 20.0:
        out[3] = float(np.clip(max(out[3], 0.70), 0.66, 0.80))
    else:
        out[3] = float(np.clip(out[3], 0.62, 0.78))

    # Arrest sink before LowAltitude termination.
    if alt_m < max(350.0, hold_alt * 0.55) or (alt_m < hold_alt - 120.0 and vz < -4.0):
        out[3] = float(np.clip(max(out[3], 0.78), 0.74, 0.86))
        out[1] = 0.0
        out[0] = float(np.clip(out[0], -0.12, 0.12))

    # Hard envelope — prevent Catalog saturation (alt max 26000, |v| max 700 → |speed|≈1212).
    if alt_m > 2200.0 or horiz_speed > 110.0 or vz > 25.0:
        out[0] = float(np.clip(out[0], -0.08, 0.08))
        out[1] = 0.0
        out[2] = 0.0
        out[3] = float(np.clip(min(out[3], 0.42), 0.30, 0.48))
    if alt_m > 3500.0 or horiz_speed > 160.0:
        out[3] = 0.28
        out[0] = 0.0
        out[1] = 0.0
        out[2] = 0.0
    return out


def apply_patrol_flight_safety(agent, action: np.ndarray) -> np.ndarray:
    """Pull out of nose-down spirals before LowAltitude termination."""
    from .task_assignment import AssignedTask

    roll, pitch, yaw = agent.get_rpy()
    if not np.all(np.isfinite([roll, pitch, yaw])):
        return action
    pitch_deg = float(pitch) * 180.0 / np.pi
    vz = float(agent.get_velocity()[2])
    out = np.asarray(action, dtype=np.float32).copy()
    model = str(getattr(agent, "model", "")).lower()
    jet = model in {"f16", "f15", "f/a-18", "fa18", "su27", "su-27"} or "f16" in model
    is_rtb = (
        getattr(agent, "assigned_task", None) == AssignedTask.RTB
        or str(getattr(agent, "assigned_task", "")).lower() in ("rtb", "assignedtask.rtb")
        or str(getattr(agent, "_cluster_phase", "")).lower() in ("rtb", "complete")
    )

    if is_rtb and not agent_is_rotary_wing(agent):
        out[2] = 0.0
        out[0] = float(np.clip(out[0], -0.95, 0.95))
        pos = np.asarray(agent.get_position(), dtype=float)
        alt_m = float(pos[2]) if pos.size >= 3 and np.isfinite(pos[2]) else 9999.0
        wp = getattr(agent, "mission_waypoint", None)
        target_alt = float(wp[2]) if wp is not None and len(wp) >= 3 else alt_m
        hold = getattr(agent, "_patrol_cruise_alt_m", None)
        safe_alt = max(
            450.0,
            float(hold) - 100.0 if hold is not None and np.isfinite(hold) else target_alt - 100.0,
        )
        rtb_low_alt_emergency = alt_m < max(safe_alt, target_alt - 150.0)
        if jet and rtb_low_alt_emergency:
            try:
                from ...core.catalog import Catalog as c

                rtb_speed = float(agent.get_property_value(c.velocities_u_mps))
            except Exception:
                rtb_speed = 0.0
            if alt_m < 250.0 and rtb_speed > 85.0:
                out[1] = jet_elevator_cmd(float(np.clip(0.50 + (250.0 - alt_m) / 400.0, 0.45, 0.62)))
                out[3] = float(np.clip(0.20 - (rtb_speed - 85.0) / 350.0, 0.16, 0.24))
            else:
                out[1] = jet_elevator_cmd(float(np.clip(0.45 + (safe_alt - alt_m) / 1200.0, 0.38, 0.58)))
                out[3] = float(np.clip(max(out[3], 0.88), 0.84, 0.92))
            out[0] = float(np.clip(out[0], -0.06, 0.06))
            return out
        if jet and (pitch_deg < -8.0 or vz < -4.0):
            severity = float(np.clip(max((-pitch_deg - 8.0) / 18.0, (-vz - 4.0) / 10.0), 0.0, 1.0))
            out[1] = jet_elevator_cmd(float(np.clip(0.38 + 0.50 * severity, 0.32, 0.62)))
            if alt_m < safe_alt:
                out[3] = float(np.clip(max(out[3], 0.84), 0.80, 0.92))
            else:
                out[3] = float(np.clip(min(out[3], 0.30), 0.20, out[3]))
            out[0] = float(np.clip(out[0], -0.06, 0.06))
        return out

    if agent_is_rotary_wing(agent):
        enable_rotary_steady_flight(agent)
        if getattr(agent, "_rotary_sfd_enabled", False):
            # Attitude is shaped via fcs/manual/pitch-trim in apply_rotary_collective.
            # Keep elevator neutral so it does not fight SFD + manual trim.
            # Track-strike PN needs a slightly higher bank ceiling than patrol
            # pursuit so the Web algorithm trio stays distinguishable on AH-1S.
            mode_key = str(getattr(agent, "command_tracking_mode", "") or "").lower()
            bank_cap = 0.20 if mode_key == "proportional_nav" else 0.15
            out[0] = float(np.clip(out[0], -bank_cap, bank_cap))
            out[1] = 0.0
            out[2] = float(np.clip(out[2], -0.10, 0.10))
            out[3] = float(np.clip(out[3], 0.55, 0.80))
            return _rotary_envelope_action(agent, out)
        if pitch_deg > -12.0 and vz > -4.0:
            return _rotary_envelope_action(agent, out)
        out[0] = float(np.clip(out[0], -0.12, 0.12))
        out[1] = float(np.clip(min(out[1], -0.22), -0.35, -0.08))
        out[2] = 0.0
        out[3] = float(np.clip(max(out[3], 0.72), 0.68, 0.84))
        return _rotary_envelope_action(agent, out)
    pos = np.asarray(agent.get_position(), dtype=float)
    alt_m = float(pos[2]) if pos.size >= 3 and np.isfinite(pos[2]) else 9999.0
    hold = getattr(agent, "_patrol_cruise_alt_m", None)
    if hold is None:
        hold = getattr(agent, "_hold_alt_m", None)
    hold_alt = float(hold) if hold is not None else alt_m
    alt_deficit = hold_alt - alt_m
    patrol_floor = jet_patrol_emergency_floor_m(agent, alt_m)
    deficit_limit = max(350.0, hold_alt * 0.45)
    try:
        from ...core.catalog import Catalog as c

        speed = float(agent.get_property_value(c.velocities_u_mps))
    except Exception:
        speed = 0.0
    JET_PATROL_TARGET_MPS, JET_PATROL_MAX_MPS = _jet_patrol_limits()
    if jet and not is_rtb and speed > JET_PATROL_TARGET_MPS:
        overspeed = speed - JET_PATROL_TARGET_MPS
        out[3] = float(np.clip(min(out[3], 0.70 - overspeed / 110.0), 0.42, out[3]))
        if speed > JET_PATROL_MAX_MPS:
            out[0] = float(np.clip(out[0], -0.14, 0.14))
    overspeed_patrol = jet and not is_rtb and speed > JET_PATROL_TARGET_MPS
    from ...search_mission.jet_patrol_control import JET_PATROL_ALT_RECOVER_M

    if jet and not is_rtb and abs(alt_deficit) > JET_PATROL_ALT_RECOVER_M:
        out[0] = float(np.clip(out[0], -0.08, 0.08))
        out[2] = 0.0
        if alt_deficit > 0.0:
            severity = float(np.clip(alt_deficit / 220.0, 0.15, 1.0))
            out[1] = jet_elevator_cmd(float(np.clip(0.18 + 0.30 * severity, 0.15, 0.48)))
            if overspeed_patrol:
                out[3] = float(np.clip(min(out[3], 0.40), 0.32, out[3]))
            else:
                out[3] = float(np.clip(max(out[3], 0.58 + 0.08 * severity), 0.54, 0.72))
        else:
            surplus = -alt_deficit
            severity = float(np.clip(surplus / 220.0, 0.15, 1.0))
            out[1] = jet_elevator_cmd(float(np.clip(-0.20 - 0.35 * severity, -0.55, -0.18)))
            out[3] = float(np.clip(min(out[3], 0.36), 0.28, out[3]))
        return out
    if jet and not is_rtb and (pitch_deg > 25.0 or pitch_deg < -25.0):
        out[0] = float(np.clip(out[0], -0.08, 0.08))
        out[2] = 0.0
        if pitch_deg > 0.0:
            out[1] = jet_elevator_cmd(float(np.clip(-0.35 - (pitch_deg - 25.0) / 40.0, -0.55, -0.25)))
        else:
            out[1] = jet_elevator_cmd(float(np.clip(0.25 + (-pitch_deg - 25.0) / 40.0, 0.18, 0.45)))
        out[3] = float(np.clip(min(out[3], 0.38), 0.28, out[3]))
        return out
    if jet and not is_rtb and overspeed_patrol and pitch_deg > 10.0 and alt_deficit < 120.0:
        out[0] = float(np.clip(out[0], -0.10, 0.10))
        out[2] = 0.0
        out[1] = jet_elevator_cmd(float(np.clip(-0.20 - (pitch_deg - 10.0) / 35.0, -0.50, -0.18)))
        out[3] = float(np.clip(min(out[3], 0.40), 0.32, out[3]))
        return out
    if jet and not is_rtb and (
        pitch_deg < -6.0
        or vz < -4.5
        or (alt_deficit > 50.0 and pitch_deg < 3.0 and not overspeed_patrol)
        or (speed > JET_PATROL_TARGET_MPS and pitch_deg < -1.0 and not overspeed_patrol)
    ):
        out[2] = 0.0
        out[0] = 0.0
        severity = float(
            np.clip(
                max(
                    (-pitch_deg - 6.0) / 18.0,
                    (-vz - 4.0) / 10.0,
                    alt_deficit / max(hold_alt, 400.0),
                    (speed - 112.0) / 80.0 if pitch_deg < 0.0 else 0.0,
                ),
                0.0,
                1.0,
            )
        )
        if overspeed_patrol:
            out[1] = jet_elevator_cmd(float(np.clip(0.24 + 0.24 * severity, 0.18, 0.50)))
            out[3] = float(np.clip(min(out[3], 0.44), 0.36, out[3]))
        elif speed < 100.0:
            out[1] = jet_elevator_cmd(float(np.clip(0.12 + 0.10 * severity, 0.10, 0.28)))
            out[3] = float(np.clip(0.78 + 0.08 * severity, 0.74, 0.88))
        else:
            out[1] = jet_elevator_cmd(float(np.clip(0.28 + 0.22 * severity, 0.22, 0.55)))
            out[3] = float(np.clip(0.70 + 0.06 * severity, 0.66, 0.82))
        return out
    if jet and (
        alt_m < patrol_floor
        or alt_deficit > deficit_limit
        or pitch_deg < -12.0
        or vz < -8.0
    ):
        out[2] = 0.0
        out[0] = float(np.clip(out[0], -0.12, 0.12))
        severity = float(
            np.clip(
                max(
                    (patrol_floor + 250.0 - alt_m) / 250.0 if alt_m < patrol_floor else 0.0,
                    alt_deficit / deficit_limit if alt_deficit > 0.0 else 0.0,
                    (-pitch_deg - 12.0) / 25.0 if pitch_deg < -12.0 else 0.0,
                    (-vz - 8.0) / 20.0 if vz < -8.0 else 0.0,
                ),
                0.0,
                1.0,
            )
        )
        if severity >= 0.05:
            if overspeed_patrol:
                out[1] = jet_elevator_cmd(float(np.clip(0.26 + 0.28 * severity, 0.20, 0.55)))
                out[3] = float(np.clip(min(out[3], 0.44), 0.36, out[3]))
            elif speed < 100.0:
                out[1] = jet_elevator_cmd(float(np.clip(0.15 + 0.12 * severity, 0.12, 0.30)))
                out[3] = float(np.clip(max(out[3], 0.78 + 0.06 * severity), 0.74, 0.88))
            else:
                out[1] = jet_elevator_cmd(float(np.clip(0.30 + 0.30 * severity, 0.25, 0.58)))
                if overspeed_patrol:
                    out[3] = float(np.clip(min(out[3], 0.36), 0.26, out[3]))
                else:
                    out[3] = float(np.clip(max(out[3], 0.70 + 0.06 * severity), 0.66, 0.82))
            return out
    if pitch_deg > -8.0 and vz > -4.0:
        return out
    severity = float(np.clip(max((-pitch_deg - 8.0) / 22.0, (-vz - 4.0) / 14.0), 0.0, 1.0))
    out[0] = float(np.clip(out[0], -0.10, 0.10))
    if jet:
        # F-16 JSBSim: negative elevator cmd-norm pulls nose up in this stack.
        out[1] = jet_elevator_cmd(float(np.clip(0.30 + 0.60 * severity, 0.25, 0.95)))
        if overspeed_patrol or (is_rtb and speed > JET_PATROL_TARGET_MPS):
            out[3] = float(np.clip(min(out[3], 0.36 - 0.08 * severity), 0.22, out[3]))
        else:
            out[3] = float(np.clip(max(out[3], 0.82 + 0.08 * severity), 0.82, 0.92))
    else:
        # c172p: negative elevator pulls nose up.
        out[1] = float(np.clip(-0.30 - 0.60 * severity, -0.95, -0.25))
        out[3] = float(np.clip(max(out[3], 0.78 + 0.10 * severity), 0.78, 0.90))
    out[2] = 0.0
    return out


def compute_rtb_guidance_rotary(
    agent,
    waypoint: np.ndarray,
    combat,
) -> Optional[np.ndarray]:
    """RTB for rotary-wing UAV — slower approach, near-hover inside arrival zone."""
    pos = np.asarray(agent.get_position(), dtype=float)
    target = np.asarray(waypoint, dtype=float)
    delta = target - pos
    horizontal = float(np.linalg.norm(delta[:2]))
    hold_radius = float(getattr(combat, "rtb_guidance_hold_radius_m", 320.0))
    if horizontal < hold_radius:
        return np.array([0.0, 0.08, 0.0, 0.72], dtype=np.float32)

    _roll, _pitch, yaw = agent.get_rpy()
    if not np.all(np.isfinite([_roll, _pitch, yaw])):
        return np.array([0.0, 0.0, 0.0, 0.58], dtype=np.float32)
    heading_gain = float(getattr(combat, "rtb_rotary_guidance_heading_gain", 4.5))
    altitude_gain = float(getattr(combat, "rtb_guidance_altitude_gain", 1.0))
    altitude_scale = float(getattr(combat, "rtb_guidance_altitude_scale", 400.0))
    cruise_throttle = float(getattr(combat, "rtb_rotary_guidance_throttle", 0.62))
    decel_start_m = float(getattr(combat, "rtb_guidance_decel_start_m", 4000.0))

    desired_heading = np.arctan2(delta[1], delta[0])
    heading_err = in_range_rad(desired_heading - yaw)
    heading_cmd = np.clip(heading_gain * heading_err / np.pi, -1.0, 1.0)

    if horizontal < decel_start_m:
        throttle = 0.45 + (cruise_throttle - 0.45) * (horizontal / decel_start_m)
    else:
        throttle = cruise_throttle

    alt_cmd = np.clip(altitude_gain * (delta[2] / altitude_scale), -1.0, 1.0)
    return np.array([heading_cmd, alt_cmd, 0.0, float(throttle)], dtype=np.float32)


def active_outbound_missile(agent, target=None):
    """Return the first still-flying missile launched by agent (optionally at target)."""
    for missile in list(getattr(agent, "launch_missiles", None) or []):
        if missile is None or not getattr(missile, "is_alive", False):
            continue
        if target is not None:
            missile_target = getattr(missile, "target_aircraft", None)
            if missile_target is None:
                continue
            target_uid = str(getattr(target, "uid", "") or "")
            missile_uid = str(getattr(missile_target, "uid", "") or "")
            if target_uid and missile_uid and target_uid != missile_uid:
                continue
        return missile
    return None


def compute_post_launch_breakaway_waypoint(agent, target=None) -> np.ndarray:
    """After shot: keep cruise altitude and pull abeam — missile owns terminal chase."""
    pos = np.asarray(agent.get_position(), dtype=float)
    vel = np.asarray(getattr(agent, "get_velocity", lambda: np.zeros(3))(), dtype=float)
    horiz = vel[:2]
    speed = float(np.linalg.norm(horiz))
    if speed > 1e-3:
        forward = horiz / speed
    else:
        forward = np.array([1.0, 0.0], dtype=float)
    # Soft left break ~70° off nose to clear the shot corridor.
    cos_a, sin_a = 0.3420, 0.9397
    break_dir = np.array(
        [forward[0] * cos_a - forward[1] * sin_a, forward[0] * sin_a + forward[1] * cos_a],
        dtype=float,
    )
    waypoint = pos.copy()
    waypoint[0] += float(break_dir[0]) * 6000.0
    waypoint[1] += float(break_dir[1]) * 6000.0
    waypoint[2] = ensure_patrol_cruise_altitude_m(agent, fallback_alt_m=float(pos[2]))
    if target is not None:
        # Prefer heading that does not run straight through the target.
        tpos = np.asarray(target.get_position(), dtype=float)
        to_t = tpos[:2] - pos[:2]
        if float(np.dot(break_dir, to_t)) > 0.0 and float(np.linalg.norm(to_t)) > 1e-3:
            break_dir = -break_dir
            waypoint[0] = float(pos[0]) + float(break_dir[0]) * 6000.0
            waypoint[1] = float(pos[1]) + float(break_dir[1]) * 6000.0
    return np.asarray(waypoint, dtype=float)


def compute_lead_pursuit_waypoint(
    agent,
    target,
    *,
    lead_time_s: float = 8.0,
    min_lead_s: float = 3.0,
) -> np.ndarray:
    """Predict intercept point ahead of a maneuvering target (lead pursuit)."""
    target_pos = np.asarray(target.get_position(), dtype=float)
    target_vel = np.asarray(getattr(target, "get_velocity", lambda: np.zeros(3))(), dtype=float)
    agent_pos = np.asarray(agent.get_position(), dtype=float)
    agent_vel = np.asarray(getattr(agent, "get_velocity", lambda: np.zeros(3))(), dtype=float)

    rel = target_pos - agent_pos
    horiz = float(np.linalg.norm(rel[:2]))
    closing_speed = max(float(np.linalg.norm(agent_vel[:2])), 60.0)
    time_to_go = horiz / closing_speed if horiz > 1e-3 else 0.0
    lead_t = float(np.clip(time_to_go * 0.55, min_lead_s, lead_time_s))
    predicted = target_pos + target_vel * lead_t
    # Horizontal intercept only — never dive to a tumbling / near-ground target alt.
    predicted[2] = ensure_patrol_cruise_altitude_m(agent, fallback_alt_m=float(agent_pos[2]))
    return np.asarray(predicted, dtype=float)


def compute_tracking_guidance(
    agent,
    waypoint: np.ndarray,
    combat,
    *,
    pn_gain: float = 3.0,
) -> Optional[np.ndarray]:
    """Return 4-dim guidance action for the active tracking mode."""
    if agent_is_rotary_wing(agent):
        return compute_tracking_guidance_rotary(agent, waypoint, combat)

    pos = np.asarray(agent.get_position(), dtype=float)
    target = np.asarray(waypoint, dtype=float)
    target = target.copy()
    target[2] = patrol_cruise_altitude_m(agent, target)
    delta = target - pos
    horizontal = float(np.linalg.norm(delta[:2]))
    if horizontal < 1e-3 and abs(delta[2]) < 5.0:
        return None

    mode = resolve_tracking_mode(agent, combat)
    _roll, _pitch, yaw = agent.get_rpy()
    heading_gain = float(getattr(combat, "mission_guidance_heading_gain", 1.2))
    throttle = float(getattr(combat, "mission_guidance_throttle", 0.7))
    delta_alt = float(delta[2])
    vel = np.asarray(agent.get_velocity(), dtype=float)
    vz = float(vel[2]) if vel.size >= 3 else 0.0

    if mode == TrackingMode.PROPORTIONAL_NAV:
        # Soft collision-course PN: null velocity–LOS bearing (not raw sin×gain).
        # Old form `clip(N * sin(err), ±1)` saturated full bank for ~19°+ error → 乱飞.
        los_heading = float(np.arctan2(delta[1], delta[0]))
        speed = float(np.linalg.norm(vel[:2]))
        if speed > 1e-3:
            vel_heading = float(np.arctan2(vel[1], vel[0]))
        else:
            vel_heading = float(yaw)
        bearing_err = in_range_rad(los_heading - vel_heading)
        heading_err = in_range_rad(los_heading - yaw)
        # Blend PN (velocity frame) with soft pursuit so large errors don't thrash.
        pn_term = float(pn_gain) * bearing_err / np.pi
        pursuit_term = float(heading_gain) * heading_err / np.pi
        blend = float(np.clip(abs(bearing_err) / (np.pi / 3.0), 0.0, 1.0))
        raw = (1.0 - 0.45 * blend) * pn_term + (0.45 * blend) * pursuit_term
        heading_cap = 0.55 if abs(heading_err) > 0.45 else 0.40
        heading_cmd = float(np.clip(raw, -heading_cap, heading_cap))
    elif mode == TrackingMode.PERIODIC_LOOP:
        loop_index = int(getattr(agent, "_tracking_loop_index", 0))
        phase = (loop_index % 4) * (np.pi / 2.0)
        radius = max(horizontal * 0.15, 500.0)
        offset = np.array([radius * np.cos(phase), radius * np.sin(phase), 0.0], dtype=float)
        loop_target = target + offset
        loop_delta = loop_target - pos
        desired_heading = np.arctan2(loop_delta[1], loop_delta[0])
        heading_cmd = np.clip(heading_gain * in_range_rad(desired_heading - yaw) / np.pi, -1.0, 1.0)
        agent._tracking_loop_index = loop_index + 1
    else:
        desired_heading = np.arctan2(delta[1], delta[0])
        heading_err = in_range_rad(desired_heading - yaw)
        # Polyline / avoidance corners need more bank than strip-search (±0.35 was too timid).
        heading_cap = 0.75 if abs(heading_err) > 0.45 else 0.45
        heading_cmd = np.clip(heading_gain * heading_err / np.pi, -heading_cap, heading_cap)

    # Abstract climb (+) / descend (-) — same convention as jet_patrol (then elevator flip).
    from ...search_mission.jet_patrol_control import jet_patrol_altitude_cmd

    try:
        from ...core.catalog import Catalog as c

        cur_speed = float(agent.get_property_value(c.velocities_u_mps))
    except Exception:
        cur_speed = float(np.linalg.norm(vel[:2])) if vel.size >= 2 else 0.0

    # Altitude-first: aggressive PN bank sheds height; cap turn while recovering.
    if delta_alt > 120.0:
        heading_cmd = float(np.clip(heading_cmd, -0.10, 0.10))
        throttle = max(throttle, float(np.clip(0.72 + delta_alt / 3500.0, 0.72, 0.88)))
    elif delta_alt > 40.0:
        heading_cmd = float(np.clip(heading_cmd, -0.18, 0.18))
        throttle = max(throttle, 0.72)

    alt_cmd = jet_patrol_altitude_cmd(delta_alt, vz, float(heading_cmd), cur_speed=cur_speed)
    return apply_patrol_flight_safety(
        agent,
        np.array([heading_cmd, jet_elevator_cmd(alt_cmd), 0.0, float(throttle)], dtype=np.float32),
    )


def compute_tracking_guidance_rotary(
    agent,
    waypoint: np.ndarray,
    combat,
) -> Optional[np.ndarray]:
    """Patrol / gap-fill for ah1s — heading + altitude hold (ah1s loses height without collective).

    Track-strike algorithms: ``proportional_nav`` uses a soft LOS/velocity PN
    bank (still capped for AH-1S envelope); ``preset_route`` / others aim at
    the intercept waypoint with a slightly firmer pursuit bank so lead vs pure
    remain visible on the default rotary-heavy fleet.
    """
    pos = np.asarray(agent.get_position(), dtype=float)
    target = np.asarray(waypoint, dtype=float)
    target = target.copy()
    target[2] = patrol_cruise_altitude_m(agent, target)
    delta = target - pos
    horizontal = float(np.linalg.norm(delta[:2]))
    if horizontal < 1e-3 and abs(delta[2]) < 5.0:
        return None

    _roll, _pitch, yaw = agent.get_rpy()
    if not np.all(np.isfinite([_roll, _pitch, yaw])):
        return np.array([0.0, 0.0, 0.0, 0.72], dtype=np.float32)

    mode = resolve_tracking_mode(agent, combat)
    vel = np.asarray(agent.get_velocity(), dtype=float)
    if mode == TrackingMode.PROPORTIONAL_NAV:
        # Soft PN on rotary: null velocity–LOS bearing; keep bank ≤0.22.
        los_heading = float(np.arctan2(delta[1], delta[0]))
        speed = float(np.linalg.norm(vel[:2]))
        vel_heading = float(np.arctan2(vel[1], vel[0])) if speed > 1e-3 else float(yaw)
        bearing_err = in_range_rad(los_heading - vel_heading)
        heading_err = in_range_rad(los_heading - yaw)
        pn_gain = float(getattr(combat, "mission_guidance_pn_gain", 2.4))
        heading_gain = float(getattr(combat, "mission_guidance_heading_gain", 1.2))
        pn_term = pn_gain * bearing_err / np.pi
        pursuit_term = heading_gain * heading_err / np.pi
        blend = float(np.clip(abs(bearing_err) / (np.pi / 3.0), 0.0, 1.0))
        raw = (1.0 - 0.40 * blend) * pn_term + (0.40 * blend) * pursuit_term
        heading_cmd = float(np.clip(raw, -0.22, 0.22))
    else:
        desired_heading = np.arctan2(delta[1], delta[0])
        heading_err = in_range_rad(desired_heading - yaw)
        heading_cmd = 0.0
        if abs(heading_err) > np.deg2rad(6.0):
            # Slightly firmer than patrol (±0.12) so lead intercept cuts show up.
            heading_cmd = float(np.clip(heading_err / np.pi, -0.18, 0.18))

    altitude_gain = float(getattr(combat, "mission_guidance_rotary_altitude_gain", 1.4))
    altitude_scale = float(getattr(combat, "mission_guidance_rotary_altitude_scale", 350.0))
    del altitude_gain, altitude_scale
    delta_alt = float(delta[2])
    pitch_hold = 0.0
    throttle = float(getattr(combat, "mission_guidance_rotary_throttle", 0.72))
    if delta_alt > 40.0:
        throttle = max(throttle, float(np.clip(0.74 + delta_alt / 2800.0, 0.74, 0.84)))
        heading_cmd = float(np.clip(heading_cmd, -0.10, 0.10))
    elif delta_alt > 0.0:
        throttle = max(throttle, 0.72)
    elif delta_alt < -60.0:
        throttle = float(np.clip(min(throttle, 0.62), 0.52, 0.70))
    elif delta_alt < -160.0:
        throttle = float(np.clip(min(throttle, 0.55), 0.45, 0.62))
    return apply_patrol_flight_safety(agent, np.array([heading_cmd, pitch_hold, 0.0, throttle], dtype=np.float32))


def compute_rtb_guidance(
    agent,
    waypoint: np.ndarray,
    combat,
) -> Optional[np.ndarray]:
    """RTB homing — dispatches to rotary or fixed-wing profile."""
    if agent_is_rotary_wing(agent):
        return compute_rtb_guidance_rotary(agent, waypoint, combat)

    pos = np.asarray(agent.get_position(), dtype=float)
    target = np.asarray(waypoint, dtype=float).copy()
    # Keep departure altitude from the RTB waypoint (do not rewrite to cruise band).
    if not np.isfinite(target[2]):
        target[2] = patrol_cruise_altitude_m(agent, target)
    delta = target - pos
    horizontal = float(np.linalg.norm(delta[:2]))
    hold_radius = float(getattr(combat, "rtb_guidance_hold_radius_m", 320.0))
    velocity = np.asarray(agent.get_velocity(), dtype=float)
    horiz_speed = float(np.linalg.norm(velocity[:2]))
    model = str(getattr(agent, "model", "")).lower()
    jet = model in {"f16", "f15", "f/a-18", "fa18", "su27", "su-27"} or "f16" in model or horiz_speed > 100.0
    # Station-keep only inside the sticky-capture neighborhood — not a km-scale loiter.
    close_enough = horizontal < max(200.0, hold_radius)
    slow_enough = horiz_speed < (100.0 if jet else 45.0)

    if horizontal < hold_radius and close_enough and slow_enough:
        hold_alt = float(target[2])
        delta_alt = hold_alt - float(pos[2])
        # Station-keep: steer back to departure if drifting; do not fly straight away.
        _roll, _pitch, yaw = agent.get_rpy()
        desired_heading = np.arctan2(delta[1], delta[0])
        hold_heading_err = in_range_rad(desired_heading - yaw)
        if jet:
            try:
                from ...search_mission.jet_patrol_control import jet_rtb_heading_cmd

                if horizontal > 200.0:
                    heading_cmd = jet_rtb_heading_cmd(agent, target, max_cmd=0.70)
                elif horizontal > 80.0:
                    heading_cmd = jet_rtb_heading_cmd(agent, target, max_cmd=0.40)
                elif horizontal > 40.0:
                    heading_cmd = jet_rtb_heading_cmd(agent, target, max_cmd=0.18)
                else:
                    heading_cmd = 0.0
            except Exception:
                heading_cmd = (
                    float(np.clip(hold_heading_err / np.pi, -0.35, 0.35)) if horizontal > 80.0 else 0.0
                )
            alt_cmd = float(np.clip(delta_alt / 5000.0, -0.35, 0.25))
            throttle = float(np.clip(0.40 + delta_alt / 3500.0, 0.28, 0.55))
        else:
            heading_cmd = (
                float(np.clip(hold_heading_err / np.pi, -0.18, 0.18)) if horizontal > 80.0 else 0.0
            )
            alt_cmd = float(np.clip(-delta_alt / 600.0, -0.28, 0.12))
            throttle = float(np.clip(0.74 + delta_alt / 2500.0, 0.70, 0.86))
        return apply_patrol_flight_safety(
            agent, np.array([heading_cmd, alt_cmd, 0.0, throttle], dtype=np.float32)
        )

    _roll, _pitch, yaw = agent.get_rpy()
    altitude_gain = float(getattr(combat, "rtb_guidance_altitude_gain", 1.0))
    altitude_scale = float(getattr(combat, "rtb_guidance_altitude_scale", 500.0))
    cruise_throttle = float(getattr(combat, "rtb_guidance_throttle", 0.72))
    decel_start_m = float(getattr(combat, "rtb_guidance_decel_start_m", 4000.0))

    desired_heading = np.arctan2(delta[1], delta[0])
    heading_err = in_range_rad(desired_heading - yaw)
    heading_gain = float(getattr(combat, "rtb_guidance_heading_gain", 5.0))
    heading_cmd = float(np.clip(heading_gain * heading_err / np.pi, -1.0, 1.0))

    closing = float(np.dot(velocity[:2], delta[:2]) / max(horizontal, 1e-3))
    unit_to = delta[:2] / max(horizontal, 1e-3)
    rel = pos[:2] - target[:2]
    crosstrack_m = float(abs(rel[0] * unit_to[1] - rel[1] * unit_to[0]))

    if jet:
        if horizontal < 1200.0:
            bank_cap = 0.82
        elif horizontal < 3500.0:
            bank_cap = 0.68
        else:
            bank_cap = 0.52
        heading_cmd = float(np.clip(heading_cmd, -bank_cap, bank_cap))
        if horiz_speed > 90.0 and horizontal < 4500.0:
            if crosstrack_m > 180.0 or (closing < 0.0 and horizontal < 3500.0):
                heading_cmd = float(
                    np.clip(np.sign(heading_err) * max(abs(heading_cmd), min(0.78, bank_cap + 0.12)), -0.85, 0.85)
                )
    elif abs(heading_err) > np.pi / 2 or closing < 0.0:
        heading_cmd = float(np.clip(np.sign(heading_err) * 1.0, -1.0, 1.0))

    if horizontal < decel_start_m:
        if jet:
            throttle = max(0.56, 0.48 + (cruise_throttle - 0.48) * (horizontal / decel_start_m))
            if horizontal < 2800.0:
                throttle = min(throttle, 0.58 + 0.10 * (horizontal / 2800.0))
        else:
            throttle = max(0.55, 0.40 + (cruise_throttle - 0.40) * (horizontal / decel_start_m))
    else:
        throttle = cruise_throttle if not jet else min(cruise_throttle, 0.68)

    alt_err = float(delta[2])
    if alt_err < -50.0:
        alt_cmd = float(np.clip(alt_err / altitude_scale, -0.08, 0.0))
    else:
        alt_cmd = float(np.clip(altitude_gain * (alt_err / altitude_scale), -0.12, 0.12))
    return apply_patrol_flight_safety(
        agent,
        np.array([heading_cmd, alt_cmd, 0.0, float(throttle)], dtype=np.float32),
    )
