"""Per-target measurement noise and sensor snapshot enrichment (CAC-aligned, Phase 1)."""

from typing import Any, Dict, List, Optional

import numpy as np

from ...utils.utils import stable_hash_int


def resolve_target(env, target_uid: str):
    if env is None or not target_uid:
        return None
    agents = getattr(env, "agents", {}) or {}
    if target_uid in agents:
        return agents[target_uid]
    tempsims = getattr(env, "_tempsims", {}) or {}
    return tempsims.get(target_uid)


def _rng_for(combat, step_index: int, agent_uid: str, target_uid: str):
    seed = (
        int(getattr(combat, "measurement_noise_seed", 0))
        + int(step_index) * 9973
        + stable_hash_int(agent_uid) % 100000
        + stable_hash_int(target_uid) % 100000
    )
    return np.random.RandomState(seed & 0xFFFFFFFF)


def _sample_symmetric(rng: np.random.RandomState, half_range: float) -> float:
    half = float(abs(half_range))
    if half <= 0.0:
        return 0.0
    return float(rng.uniform(-half, half))


def compute_measurement_errors(combat, rng: np.random.RandomState) -> Dict[str, Dict[str, float]]:
    """Sample errors within combat-configured bounds (指标文档 / CAC cluster_control)."""
    h_half = float(getattr(combat, "position_error_horizontal_m", 1.0))
    v_half = float(getattr(combat, "position_error_vertical_m", 0.5))
    vel_half = float(getattr(combat, "velocity_error_mps", 0.5))

    return {
        "position_error": {
            "north_m": _sample_symmetric(rng, h_half),
            "east_m": _sample_symmetric(rng, h_half),
        },
        "fine_position_error": {
            "up_m": _sample_symmetric(rng, v_half),
        },
        "velocity_error": {
            "north_mps": _sample_symmetric(rng, vel_half),
            "east_mps": _sample_symmetric(rng, vel_half),
            "up_mps": _sample_symmetric(rng, vel_half),
        },
    }


def apply_errors_to_state(
    true_position: np.ndarray,
    true_velocity: np.ndarray,
    errors: Dict[str, Dict[str, float]],
) -> tuple:
    pos = np.asarray(true_position, dtype=float).copy()
    vel = np.asarray(true_velocity, dtype=float).copy()
    pe = errors.get("position_error", {})
    fpe = errors.get("fine_position_error", {})
    ve = errors.get("velocity_error", {})
    pos[0] += float(pe.get("north_m", 0.0))
    pos[1] += float(pe.get("east_m", 0.0))
    pos[2] += float(fpe.get("up_m", 0.0))
    vel[0] += float(ve.get("north_mps", 0.0))
    vel[1] += float(ve.get("east_mps", 0.0))
    vel[2] += float(ve.get("up_mps", 0.0))
    return pos, vel


def zero_errors() -> Dict[str, Dict[str, float]]:
    return {
        "position_error": {"north_m": 0.0, "east_m": 0.0},
        "fine_position_error": {"up_m": 0.0},
        "velocity_error": {"north_mps": 0.0, "east_mps": 0.0, "up_mps": 0.0},
    }


def error_specs(combat) -> Dict[str, Dict[str, float]]:
    h = float(getattr(combat, "position_error_horizontal_m", 1.0))
    v = float(getattr(combat, "position_error_vertical_m", 0.5))
    vel = float(getattr(combat, "velocity_error_mps", 0.5))
    return {
        "position_error_spec": {"min": -h, "max": h, "unit": "m"},
        "fine_position_error_spec": {"min": -v, "max": v, "unit": "m"},
        "velocity_error_spec": {"min": -vel, "max": vel, "unit": "m/s"},
    }


def enrich_sensor_snapshot(
    env,
    agent_uid: str,
    sensor_system,
    combat,
    *,
    step_index: int = 0,
) -> Dict[str, Any]:
    """Extend sensor state with detection capacity, specs, and per-target measurements."""
    state = sensor_system.get_state_dict()
    radar = sensor_system.radar
    max_range = float(radar.config.max_range) if radar is not None else 0.0
    track_capacity = int(getattr(combat, "max_air_tracks", 10))
    if radar is not None:
        track_capacity = min(track_capacity, int(getattr(radar.config, "max_tracks", track_capacity)))

    enable_noise = bool(getattr(combat, "enable_measurement_noise", False))
    specs = error_specs(combat)
    contacts_out: List[Dict[str, Any]] = []

    if radar is not None:
        for contact in radar.get_contacts():
            target = resolve_target(env, contact.target_uid)
            if target is None:
                continue
            true_pos = np.asarray(target.get_position(), dtype=float)
            true_vel = np.asarray(target.get_velocity(), dtype=float)
            if enable_noise:
                rng = _rng_for(combat, step_index, agent_uid, contact.target_uid)
                errors = compute_measurement_errors(combat, rng)
            else:
                errors = zero_errors()
            est_pos, est_vel = apply_errors_to_state(true_pos, true_vel, errors)
            recognition = {
                "recognized": False,
                "target_type": "unknown",
                "recognition_confidence": 0.0,
                "video_feed_id": None,
            }
            if sensor_system.eo is not None and bool(getattr(combat, "recognition_enabled", False)):
                eo_result = sensor_system.get_recognition(contact.target_uid)
                if eo_result is not None:
                    recognition = {
                        "recognized": eo_result.recognized,
                        "target_type": eo_result.target_type,
                        "recognition_confidence": eo_result.confidence,
                        "video_feed_id": eo_result.video_feed_id,
                    }
            contacts_out.append(
                {
                    "target_uid": contact.target_uid,
                    "contact_type": contact.contact_type,
                    "range_m": contact.range_m,
                    "azimuth_deg": contact.azimuth_deg,
                    "elevation_deg": contact.elevation_deg,
                    "true_position": true_pos.tolist(),
                    "true_velocity": true_vel.tolist(),
                    "estimated_position": est_pos.tolist(),
                    "estimated_velocity": est_vel.tolist(),
                    **recognition,
                    **errors,
                }
            )

    active_air = len(sensor_system.get_detected_aircraft_uids())
    state.update(
        {
            "perception_schema_version": 1,
            "detection_range_m": max_range,
            "azimuth_fov_deg": float(radar.config.azimuth_fov) if radar is not None else 0.0,
            "elevation_fov_deg": float(radar.config.elevation_fov) if radar is not None else 0.0,
            "detection_min_range_m": float(getattr(combat, "detection_min_range_m", 10000.0)),
            "track_capacity": track_capacity,
            "active_air_tracks": active_air,
            "enable_measurement_noise": enable_noise,
            "recognition_enabled": bool(getattr(combat, "recognition_enabled", False)),
            "contacts": contacts_out,
            **specs,
        }
    )
    return state
