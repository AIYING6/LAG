from dataclasses import dataclass
from enum import IntEnum
from typing import Dict, List, Literal, Optional, Tuple

import numpy as np

from ....system_configs.radar_config import RadarConfig

ContactType = Literal["aircraft", "missile"]


class RadarMode(IntEnum):
    """Simplified radar: OFF or scanning (ON)."""

    OFF = 0
    ON = 1


@dataclass
class RadarTrack:
    target_uid: str
    contact_type: ContactType
    last_update_step: int = 0


@dataclass
class RadarContact:
    target_uid: str
    contact_type: ContactType
    range_m: float
    azimuth_deg: float
    elevation_deg: float


def compute_target_angles(owner, target) -> Tuple[float, float, float]:
    offset = target.get_position() - owner.get_position()
    distance = float(np.linalg.norm(offset))
    if distance < 1e-8:
        return 0.0, 0.0, distance

    # Prefer body heading so FOV matches RadarScanOverlay2D (attitude), not ground track.
    forward = None
    try:
        yaw = float(owner.get_rpy()[2])
        forward = np.array([np.cos(yaw), np.sin(yaw), 0.0], dtype=float)
    except Exception:
        forward = None
    if forward is None or float(np.linalg.norm(forward)) < 1e-8:
        forward = owner.get_velocity().astype(float)
        forward_norm = float(np.linalg.norm(forward))
        if forward_norm < 1e-3:
            forward = np.array([1.0, 0.0, 0.0], dtype=float)
            forward_norm = 1.0
        forward = forward / forward_norm
    else:
        forward = forward / float(np.linalg.norm(forward))

    up = np.array([0.0, 0.0, 1.0], dtype=float)
    right = np.cross(forward, up)
    right_norm = float(np.linalg.norm(right))
    if right_norm < 1e-8:
        right = np.array([0.0, 1.0, 0.0], dtype=float)
    else:
        right = right / right_norm
    up_body = np.cross(right, forward)

    los = offset / distance
    azimuth = float(np.rad2deg(np.arctan2(np.dot(los, right), np.dot(los, forward))))
    elevation = float(np.rad2deg(np.arcsin(np.clip(np.dot(los, up_body), -1.0, 1.0))))
    return azimuth, elevation, distance


class Radar:
    """Scan radar with ON/OFF. Detects hostile aircraft and missiles in the scan beam."""

    def __init__(
        self,
        config: RadarConfig,
        owner,
        *,
        min_range_m: Optional[float] = None,
        max_tracks: Optional[int] = None,
    ):
        self.config = config
        self.owner = owner
        self._min_range_m = float(
            min_range_m if min_range_m is not None else config.min_range
        )
        self._max_tracks = int(
            max_tracks if max_tracks is not None else getattr(config, "max_tracks", 10)
        )
        self._mode = RadarMode.OFF
        self._scan_azimuth = 0.0
        self._scan_direction = 1
        self._tracks: Dict[str, RadarTrack] = {}
        self._contacts: Dict[str, RadarContact] = {}

    @property
    def mode(self) -> RadarMode:
        return self._mode

    @property
    def is_on(self) -> bool:
        return self._mode == RadarMode.ON

    def turn_on(self) -> None:
        self._mode = RadarMode.ON

    def turn_off(self) -> None:
        self._mode = RadarMode.OFF
        self._contacts.clear()
        self._tracks.clear()

    def power_on(self) -> None:
        self.turn_on()

    def power_off(self) -> None:
        self.turn_off()

    def update(
        self,
        dt: float,
        candidates: List[Tuple[object, float, ContactType]],
        step_index: int,
    ) -> None:
        if not self.is_on:
            self._contacts.clear()
            return

        detected: Dict[str, RadarContact] = {}

        for target, distance, contact_type in candidates:
            if not getattr(target, "is_alive", True):
                continue
            azimuth, elevation, range_m = compute_target_angles(self.owner, target)
            if not self._in_fov(azimuth, elevation, range_m):
                continue
            # Search ISR radars (sector_detect): full FOV fan = detect, matching map overlay.
            if not bool(getattr(self.config, "sector_detect", False)) and not self._beam_covers(azimuth):
                continue

            detected[target.uid] = RadarContact(
                target_uid=target.uid,
                contact_type=contact_type,
                range_m=range_m,
                azimuth_deg=azimuth,
                elevation_deg=elevation,
            )
            self._tracks[target.uid] = RadarTrack(
                target_uid=target.uid,
                contact_type=contact_type,
                last_update_step=step_index,
            )

        detected = self._apply_air_track_capacity(detected)
        self._contacts = detected
        self._decay_stale_tracks(step_index)
        self._advance_scan(dt)

    def is_contact_detected(self, target_uid: str) -> bool:
        if target_uid in self._contacts:
            return True
        return target_uid in self._tracks

    def is_target_detected(self, target) -> bool:
        uid = target.uid if hasattr(target, "uid") else str(target)
        return self.is_contact_detected(uid)

    def get_contacts(self) -> List[RadarContact]:
        return list(self._contacts.values())

    def get_contacts_by_type(self, contact_type: ContactType) -> List[RadarContact]:
        return [contact for contact in self._contacts.values() if contact.contact_type == contact_type]

    def get_tracked_uids(self, contact_type: ContactType = None) -> List[str]:
        if contact_type is None:
            return list(self._tracks.keys())
        return [uid for uid, track in self._tracks.items() if track.contact_type == contact_type]

    def get_state_dict(self) -> dict:
        return {
            "mode": self._mode.name,
            "is_on": self.is_on,
            "scan_azimuth_deg": self._scan_azimuth,
            "max_tracks": self._max_tracks,
            "contacts": [
                {
                    "target_uid": contact.target_uid,
                    "contact_type": contact.contact_type,
                    "range_m": contact.range_m,
                    "azimuth_deg": contact.azimuth_deg,
                    "elevation_deg": contact.elevation_deg,
                }
                for contact in self._contacts.values()
            ],
            "tracked_uids": self.get_tracked_uids(),
        }

    def reset(self) -> None:
        self._mode = RadarMode.OFF
        self._scan_azimuth = 0.0
        self._scan_direction = 1
        self._tracks.clear()
        self._contacts.clear()

    def _advance_scan(self, dt: float) -> None:
        half_fov = self.config.azimuth_fov / 2.0
        self._scan_azimuth += self.config.scan_rate * dt * self._scan_direction
        if abs(self._scan_azimuth) > half_fov:
            self._scan_azimuth = float(np.clip(self._scan_azimuth, -half_fov, half_fov))
            self._scan_direction *= -1

    def _in_fov(self, azimuth: float, elevation: float, distance: float) -> bool:
        if distance < self._min_range_m or distance > self.config.max_range:
            return False
        if abs(azimuth) > self.config.azimuth_fov / 2.0:
            return False
        # Search ISR (sector_detect): 2D sector = detect, matching map FOV overlay.
        # Do not gate identify/track on elevation when the UI paints the full fan.
        if bool(getattr(self.config, "sector_detect", False)):
            return True
        if abs(elevation) > self.config.elevation_fov / 2.0:
            return False
        return True

    def _beam_covers(self, azimuth: float) -> bool:
        return abs(azimuth - self._scan_azimuth) <= self.config.beam_width / 2.0

    def _apply_air_track_capacity(self, detected: Dict[str, RadarContact]) -> Dict[str, RadarContact]:
        max_tracks = self._max_tracks
        aircraft = [c for c in detected.values() if c.contact_type == "aircraft"]
        if len(aircraft) <= max_tracks:
            return detected
        keep_uids = {
            c.target_uid
            for c in sorted(aircraft, key=lambda item: item.range_m)[:max_tracks]
        }
        return {
            uid: contact
            for uid, contact in detected.items()
            if contact.contact_type != "aircraft" or uid in keep_uids
        }

    def _decay_stale_tracks(self, step_index: int) -> None:
        stale = [
            uid for uid, track in self._tracks.items()
            if step_index - track.last_update_step > self.config.track_timeout_steps
        ]
        for uid in stale:
            del self._tracks[uid]
