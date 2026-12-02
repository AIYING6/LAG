"""Helpers to feed sensor fusion from radar contacts and datalink tracks."""

from typing import List

import numpy as np

from ...utils.utils import stable_hash_int
from ..communication.datalink import SharedTrack
from .fusion import FusionMeasurement
from .measurement import apply_errors_to_state, compute_measurement_errors, resolve_target


def _recognition_fields(sensor_system, target_uid: str) -> dict:
    recognition = sensor_system.get_recognition(target_uid) if sensor_system.eo is not None else None
    if recognition is None or not recognition.recognized:
        return {"classification": "UNKNOWN", "recognized": False}
    return {
        "classification": recognition.target_type.upper(),
        "recognized": True,
    }


def _recognition_from_source(sensor_systems: dict, source_uid: str, target_uid: str) -> dict:
    if not source_uid or not sensor_systems:
        return {"classification": "UNKNOWN", "recognized": False}
    source_ss = sensor_systems.get(str(source_uid))
    if source_ss is None:
        return {"classification": "UNKNOWN", "recognized": False}
    return _recognition_fields(source_ss, target_uid)


def _team_sensor_systems(env) -> dict:
    coordinator = getattr(env, "_perception_coordinator", None)
    if coordinator is None:
        return {}
    systems = getattr(coordinator, "_sensor_systems", None)
    return systems if isinstance(systems, dict) else {}


def build_fusion_measurements(
    env,
    agent_uid: str,
    sensor_system,
    combat,
    *,
    step_index: int = 0,
) -> List[FusionMeasurement]:
    measurements: List[FusionMeasurement] = []
    enable_noise = bool(getattr(combat, "enable_measurement_noise", False))
    seed_base = int(getattr(combat, "measurement_noise_seed", 0))
    team_sensor_systems = _team_sensor_systems(env)

    if sensor_system.radar is not None:
        for contact in sensor_system.radar.get_contacts():
            target = resolve_target(env, contact.target_uid)
            if target is None:
                continue
            true_pos = np.asarray(target.get_position(), dtype=float)
            true_vel = np.asarray(target.get_velocity(), dtype=float)
            if enable_noise:
                rng = np.random.RandomState(
                    (
                        seed_base
                        + step_index * 9973
                        + stable_hash_int(agent_uid)
                        + stable_hash_int(contact.target_uid)
                    )
                    & 0xFFFFFFFF
                )
                est_pos, est_vel = apply_errors_to_state(
                    true_pos, true_vel, compute_measurement_errors(combat, rng)
                )
            else:
                est_pos, est_vel = true_pos, true_vel
            measurements.append(
                FusionMeasurement(
                    target_uid=contact.target_uid,
                    contact_type=contact.contact_type,
                    position=est_pos,
                    velocity=est_vel,
                    source="RADAR",
                    **_recognition_fields(sensor_system, contact.target_uid),
                )
            )

    for shared in sensor_system.get_shared_tracks():
        if not isinstance(shared, SharedTrack):
            continue
        target = resolve_target(env, shared.target_uid)
        if target is None:
            continue
        true_pos = np.asarray(target.get_position(), dtype=float)
        true_vel = np.asarray(target.get_velocity(), dtype=float)
        if enable_noise:
            rng = np.random.RandomState(
                (
                    seed_base
                    + step_index * 7919
                    + stable_hash_int(agent_uid)
                    + stable_hash_int(shared.target_uid)
                )
                & 0xFFFFFFFF
            )
            est_pos, est_vel = apply_errors_to_state(
                true_pos, true_vel, compute_measurement_errors(combat, rng)
            )
        else:
            est_pos, est_vel = true_pos, true_vel
        rec = _recognition_from_source(team_sensor_systems, shared.source_uid, shared.target_uid)
        if not rec.get("recognized"):
            rec = _recognition_fields(sensor_system, shared.target_uid)
        measurements.append(
            FusionMeasurement(
                target_uid=shared.target_uid,
                contact_type=shared.contact_type,
                position=est_pos,
                velocity=est_vel,
                source="DATALINK",
                source_platform_id=shared.source_uid,
                classification=str(rec.get("classification", "UNKNOWN")),
                recognized=bool(rec.get("recognized", False)),
            )
        )
    return measurements
