"""Minimal EO target recognition (adapted from CAC eo_sensor.py)."""

from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np

TARGET_TYPE_UNKNOWN = "unknown"
TARGET_TYPE_FIGHTER = "fighter"
TARGET_TYPE_MISSILE = "missile"
TARGET_TYPE_HELICOPTER = "helicopter"


@dataclass
class EORecognition:
    target_uid: str
    recognized: bool
    target_type: str
    confidence: float
    video_feed_id: Optional[str] = None


class EOSensor:
    """Classify radar contacts within identification range."""

    def __init__(self, owner, *, identification_range_m: float = 30000.0):
        self.owner = owner
        self.identification_range_m = float(identification_range_m)
        self._recognitions: Dict[str, EORecognition] = {}

    def reset(self) -> None:
        self._recognitions.clear()

    def get_recognition(self, target_uid: str) -> Optional[EORecognition]:
        return self._recognitions.get(target_uid)

    def get_recognitions(self) -> Dict[str, EORecognition]:
        return dict(self._recognitions)

    def update_from_contacts(
        self,
        env,
        contacts,
        *,
        recognition_enabled: bool,
        resolve_target,
    ) -> None:
        self._recognitions.clear()
        if not recognition_enabled:
            return

        owner_pos = np.asarray(self.owner.get_position(), dtype=float)
        for contact in contacts:
            target = resolve_target(env, contact.target_uid)
            if target is None:
                continue
            distance = float(np.linalg.norm(np.asarray(target.get_position(), dtype=float) - owner_pos))
            recognition = self._classify(contact.target_uid, contact.contact_type, target, distance)
            self._recognitions[contact.target_uid] = recognition

    def _classify(self, target_uid: str, contact_type: str, target, distance: float) -> EORecognition:
        if distance > self.identification_range_m:
            return EORecognition(
                target_uid=target_uid,
                recognized=False,
                target_type=TARGET_TYPE_UNKNOWN,
                confidence=0.0,
                video_feed_id=None,
            )

        if contact_type == "missile":
            target_type = TARGET_TYPE_MISSILE
        else:
            aircraft_type = str(getattr(target, "aircraft_type", "") or "").lower()
            if "rotary" in aircraft_type or "helicopter" in aircraft_type:
                target_type = TARGET_TYPE_HELICOPTER
            else:
                target_type = TARGET_TYPE_FIGHTER

        confidence = float(np.clip(1.0 - distance / self.identification_range_m, 0.2, 0.98))
        return EORecognition(
            target_uid=target_uid,
            recognized=True,
            target_type=target_type,
            confidence=confidence,
            video_feed_id=target_uid,
        )
