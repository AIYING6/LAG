"""Simplified multi-source track fusion (adapted from CAC sensor_fusion.py)."""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Dict, List, Optional

import numpy as np


class TrackQuality(IntEnum):
    TENTATIVE = 1
    CONFIRMED = 2
    RELIABLE = 3


@dataclass
class FusedTrack:
    track_id: str
    target_uid: Optional[str] = None
    contact_type: str = "aircraft"
    position: np.ndarray = field(default_factory=lambda: np.zeros(3))
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(3))
    quality: TrackQuality = TrackQuality.TENTATIVE
    confidence: float = 0.5
    sources: List[str] = field(default_factory=list)
    last_updated: float = 0.0
    is_hostile: bool = True
    classification: str = "UNKNOWN"

    def to_dict(self) -> dict:
        return {
            "track_id": self.track_id,
            "target_uid": self.target_uid,
            "contact_type": self.contact_type,
            "position": self.position.tolist(),
            "velocity": self.velocity.tolist(),
            "quality": self.quality.name,
            "confidence": float(self.confidence),
            "sources": list(self.sources),
            "last_updated": float(self.last_updated),
            "is_hostile": bool(self.is_hostile),
            "classification": self.classification,
        }


@dataclass
class FusionMeasurement:
    target_uid: str
    contact_type: str
    position: np.ndarray
    velocity: np.ndarray
    source: str
    source_platform_id: Optional[str] = None
    classification: str = "UNKNOWN"
    recognized: bool = False


class SensorFusion:
    """Fuse radar contacts and datalink shared tracks into a local picture."""

    def __init__(self, owner=None, *, max_tracks: int = 10, track_timeout: float = 10.0):
        self.owner = owner
        self._max_tracks = int(max_tracks)
        self._track_timeout = float(track_timeout)
        self._position_gate = 2000.0
        self._tracks: Dict[str, FusedTrack] = {}
        self._current_time = 0.0

    def reset(self) -> None:
        self._tracks.clear()
        self._current_time = 0.0

    @property
    def tracks(self) -> List[FusedTrack]:
        return list(self._tracks.values())

    @property
    def reliable_tracks(self) -> List[FusedTrack]:
        return [track for track in self._tracks.values() if track.quality >= TrackQuality.CONFIRMED]

    def update(self, dt: float, measurements: List[FusionMeasurement]) -> None:
        self._current_time += max(float(dt), 0.0)
        self._predict_tracks(dt)
        for measurement in measurements:
            self._ingest_measurement(measurement)
        self._refresh_quality()
        self._enforce_capacity()
        self._cleanup_expired()

    def _predict_tracks(self, dt: float) -> None:
        if dt <= 0.0:
            return
        for track in self._tracks.values():
            track.position = track.position + track.velocity * dt
            track.confidence = max(0.1, track.confidence * 0.995)

    def _ingest_measurement(self, measurement: FusionMeasurement) -> None:
        position = np.asarray(measurement.position, dtype=float)
        velocity = np.asarray(measurement.velocity, dtype=float)
        if not np.all(np.isfinite(position)):
            return

        track = self._find_track(measurement.target_uid, position, velocity)
        if track is None:
            track_id = measurement.target_uid or f"T{len(self._tracks) + 1:04d}"
            track = FusedTrack(
                track_id=track_id,
                target_uid=measurement.target_uid,
                contact_type=measurement.contact_type,
                position=position.copy(),
                velocity=velocity.copy(),
                last_updated=self._current_time,
            )
            self._tracks[track.track_id] = track
        else:
            alpha = 0.65
            track.position = alpha * position + (1.0 - alpha) * track.position
            track.velocity = alpha * velocity + (1.0 - alpha) * track.velocity
            track.last_updated = self._current_time

        if measurement.source not in track.sources:
            track.sources.append(measurement.source)
        track.target_uid = track.target_uid or measurement.target_uid
        track.contact_type = measurement.contact_type
        track.is_hostile = self._is_hostile_target_uid(measurement.target_uid)
        if measurement.recognized:
            track.classification = measurement.classification.upper()
            track.confidence = max(track.confidence, 0.55)

    def _find_track(
        self,
        target_uid: Optional[str],
        position: np.ndarray,
        velocity: np.ndarray,
    ) -> Optional[FusedTrack]:
        if target_uid:
            for track in self._tracks.values():
                if track.target_uid == target_uid:
                    return track

        best_track = None
        best_score = float("inf")
        for track in self._tracks.values():
            pos_dist = float(np.linalg.norm(position - track.position))
            if pos_dist > self._position_gate:
                continue
            score = pos_dist
            if np.linalg.norm(track.velocity) > 1.0:
                vel_dist = float(np.linalg.norm(velocity - track.velocity))
                if vel_dist > 200.0:
                    continue
                score += vel_dist * 0.1
            if score < best_score:
                best_score = score
                best_track = track
        return best_track

    def _refresh_quality(self) -> None:
        for track in self._tracks.values():
            source_count = len(track.sources)
            if source_count >= 2:
                track.quality = TrackQuality.CONFIRMED
                track.confidence = min(0.95, 0.55 + 0.15 * source_count)
            elif "DATALINK" in track.sources:
                track.quality = TrackQuality.TENTATIVE
                track.confidence = 0.45
            else:
                track.quality = TrackQuality.TENTATIVE
                track.confidence = 0.5
            if source_count >= 2 and self._current_time - track.last_updated <= 1.0:
                track.quality = TrackQuality.RELIABLE
                track.confidence = min(0.98, track.confidence + 0.1)

    def _enforce_capacity(self) -> None:
        aircraft = [track for track in self._tracks.values() if track.contact_type == "aircraft"]
        if len(aircraft) <= self._max_tracks:
            return
        keep_ids = {
            track.track_id
            for track in sorted(
                aircraft,
                key=lambda item: float(np.linalg.norm(item.position - self._owner_position())),
            )[: self._max_tracks]
        }
        self._tracks = {
            track_id: track
            for track_id, track in self._tracks.items()
            if track.contact_type != "aircraft" or track_id in keep_ids
        }

    def _cleanup_expired(self) -> None:
        stale = [
            track_id
            for track_id, track in self._tracks.items()
            if self._current_time - track.last_updated > self._track_timeout
        ]
        for track_id in stale:
            del self._tracks[track_id]

    def _owner_position(self) -> np.ndarray:
        if self.owner is None:
            return np.zeros(3, dtype=float)
        return np.asarray(self.owner.get_position(), dtype=float)

    def _is_hostile_target_uid(self, target_uid: Optional[str]) -> bool:
        if target_uid is None or self.owner is None:
            return True
        for enemy in getattr(self.owner, "enemies", []) or []:
            if getattr(enemy, "uid", None) == target_uid:
                return True
        return False
