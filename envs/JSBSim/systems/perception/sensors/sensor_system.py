from typing import Dict, List, Optional

from ....system_configs.radar_config import RadarConfig
from ...communication.datalink import SharedTrack
from .eo_sensor import EOSensor
from .radar import Radar, RadarMode


class SensorSystem:
    """Per-aircraft sensors: scan radar, EO recognition, and shared team tracks."""

    def __init__(
        self,
        owner,
        radar_config: Optional[RadarConfig] = None,
        *,
        radar_on: bool = True,
        eo_enabled: bool = False,
        eo_identification_range_m: float = 30000.0,
        max_air_tracks: Optional[int] = None,
    ):
        self.owner = owner
        self._radar: Optional[Radar] = None
        self._eo: Optional[EOSensor] = None
        self._shared_tracks: List[SharedTrack] = []
        if radar_config is not None:
            self._radar = Radar(
                radar_config,
                owner,
                max_tracks=max_air_tracks,
            )
            if radar_on:
                self._radar.turn_on()
        if eo_enabled:
            self._eo = EOSensor(owner, identification_range_m=eo_identification_range_m)

    @property
    def radar(self) -> Optional[Radar]:
        return self._radar

    @property
    def eo(self) -> Optional[EOSensor]:
        return self._eo

    @property
    def has_radar(self) -> bool:
        return self._radar is not None

    def radar_on(self) -> None:
        if self._radar is None:
            raise RuntimeError("Radar not equipped")
        self._radar.turn_on()

    def radar_off(self) -> None:
        if self._radar is None:
            raise RuntimeError("Radar not equipped")
        self._radar.turn_off()

    def update(
        self,
        dt: float,
        aircraft_candidates: List,
        missile_candidates: List,
        step_index: int,
    ) -> None:
        if self._radar is None:
            return
        candidates = [
            (target, distance, "aircraft") for target, distance in aircraft_candidates
        ] + [
            (missile, distance, "missile") for missile, distance in missile_candidates
        ]
        self._radar.update(dt, candidates, step_index)

    def update_recognition(self, env, *, recognition_enabled: bool, resolve_target) -> None:
        if self._eo is None or self._radar is None:
            return
        self._eo.update_from_contacts(
            env,
            self._radar.get_contacts(),
            recognition_enabled=recognition_enabled,
            resolve_target=resolve_target,
        )

    def get_recognition(self, target_uid: str):
        if self._eo is None:
            return None
        return self._eo.get_recognition(target_uid)

    def apply_shared_tracks(self, shared_tracks: List[SharedTrack], *, step_index: int = 0) -> None:
        merged: Dict[str, SharedTrack] = {track.target_uid: track for track in self._shared_tracks}
        for track in shared_tracks:
            merged[track.target_uid] = SharedTrack(
                target_uid=track.target_uid,
                contact_type=track.contact_type,
                source_uid=track.source_uid,
                range_m=track.range_m,
                age_s=0.0,
                last_updated_step=step_index,
            )
        self._shared_tracks = list(merged.values())

    def decay_shared_tracks(self, dt: float, ttl_s: float) -> None:
        if dt <= 0.0:
            return
        kept: List[SharedTrack] = []
        for track in self._shared_tracks:
            age_s = track.age_s + dt
            if age_s < ttl_s:
                kept.append(
                    SharedTrack(
                        target_uid=track.target_uid,
                        contact_type=track.contact_type,
                        source_uid=track.source_uid,
                        range_m=track.range_m,
                        age_s=age_s,
                        last_updated_step=track.last_updated_step,
                    )
                )
        self._shared_tracks = kept

    def get_local_contacts(self) -> List[dict]:
        if self._radar is None:
            return []
        return [
            {
                "target_uid": contact.target_uid,
                "contact_type": contact.contact_type,
                "range_m": contact.range_m,
            }
            for contact in self._radar.get_contacts()
        ]

    def get_detected_aircraft_uids(self) -> List[str]:
        if self._radar is None:
            return []
        return [contact.target_uid for contact in self._radar.get_contacts_by_type("aircraft")]

    def get_detected_missile_uids(self) -> List[str]:
        if self._radar is None:
            return []
        return [contact.target_uid for contact in self._radar.get_contacts_by_type("missile")]

    def get_shared_tracks(self) -> List[SharedTrack]:
        return list(self._shared_tracks)

    def get_shared_aircraft_uids(self) -> List[str]:
        return [track.target_uid for track in self._shared_tracks if track.contact_type == "aircraft"]

    def get_shared_missile_uids(self) -> List[str]:
        return [track.target_uid for track in self._shared_tracks if track.contact_type == "missile"]

    def get_detected_target_uids(self) -> List[str]:
        local = self.get_detected_aircraft_uids() + self.get_detected_missile_uids()
        shared = self.get_shared_aircraft_uids() + self.get_shared_missile_uids()
        return sorted(set(local) | set(shared))

    def is_target_detected(self, target) -> bool:
        uid = target.uid if hasattr(target, "uid") else str(target)
        if uid in self.get_detected_aircraft_uids() or uid in self.get_shared_aircraft_uids():
            return True
        if self._radar is not None:
            return self._radar.is_contact_detected(uid)
        return False

    def is_missile_detected(self, missile) -> bool:
        uid = missile.uid if hasattr(missile, "uid") else str(missile)
        if uid in self.get_detected_missile_uids() or uid in self.get_shared_missile_uids():
            return True
        if self._radar is not None:
            return self._radar.is_contact_detected(uid)
        return False

    def get_state_dict(self) -> dict:
        state = {
            "has_radar": self.has_radar,
            "has_eo": self._eo is not None,
            "detected_aircraft_uids": self.get_detected_aircraft_uids(),
            "detected_missile_uids": self.get_detected_missile_uids(),
            "shared_aircraft_uids": self.get_shared_aircraft_uids(),
            "shared_missile_uids": self.get_shared_missile_uids(),
            "detected_uids": self.get_detected_target_uids(),
        }
        if self._radar is not None:
            state["radar"] = self._radar.get_state_dict()
        return state

    def reset(self, *, radar_on: bool = True) -> None:
        self._shared_tracks.clear()
        if self._eo is not None:
            self._eo.reset()
        if self._radar is not None:
            self._radar.reset()
            if radar_on:
                self._radar.turn_on()
