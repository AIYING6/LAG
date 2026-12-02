"""Unified tactical picture builder from fused tracks."""

from typing import Dict, List, Optional

import numpy as np

from ....system_configs.combat_config import CombatConfig
from ..fusion import FusedTrack, SensorFusion


class SituationPictureBuilder:
    """Build unified_picture and backward-compatible situation summaries."""

    THREAT_LEVELS = ("none", "low", "medium", "high", "critical")
    THREAT_SCORES = {
        "none": 0.0,
        "low": 0.2,
        "medium": 0.4,
        "high": 0.7,
        "critical": 1.0,
    }

    def build(
        self,
        agent,
        sensor_system,
        fusion: Optional[SensorFusion],
        combat: CombatConfig,
        step_index: int,
    ) -> Dict[str, object]:
        fused_tracks = fusion.tracks if fusion is not None else []
        agent_pos = np.asarray(agent.get_position(), dtype=float)

        aircraft_tracks = [track for track in fused_tracks if track.contact_type == "aircraft"]
        missile_tracks = [track for track in fused_tracks if track.contact_type == "missile"]

        nearest_uid = None
        nearest_range = None
        if aircraft_tracks:
            nearest = min(
                aircraft_tracks,
                key=lambda track: float(np.linalg.norm(track.position - agent_pos)),
            )
            nearest_uid = nearest.target_uid or nearest.track_id
            nearest_range = float(np.linalg.norm(nearest.position - agent_pos))

        attack_window_open = (
            nearest_range is not None and nearest_range <= float(combat.max_attack_distance)
        )
        threat_level = self._threat_level(len(missile_tracks), nearest_range, combat)

        local_aircraft = sensor_system.get_detected_aircraft_uids()
        local_missiles = sensor_system.get_detected_missile_uids()
        shared_aircraft = sensor_system.get_shared_aircraft_uids()
        shared_missiles = sensor_system.get_shared_missile_uids()

        known_aircraft = sorted(
            {track.target_uid for track in aircraft_tracks if track.target_uid}
            | set(local_aircraft)
            | set(shared_aircraft)
        )
        known_missiles = sorted(
            {track.target_uid for track in missile_tracks if track.target_uid}
            | set(local_missiles)
            | set(shared_missiles)
        )

        situation = {
            "step": step_index,
            "local_aircraft_count": len(local_aircraft),
            "local_missile_count": len(local_missiles),
            "shared_aircraft_count": len(shared_aircraft),
            "shared_missile_count": len(shared_missiles),
            "known_enemy_aircraft": known_aircraft,
            "known_hostile_missiles": known_missiles,
            "nearest_enemy_uid": nearest_uid,
            "nearest_enemy_range_m": nearest_range,
            "attack_window_open": attack_window_open,
            "threat_level": threat_level,
            "threat_score": self.THREAT_SCORES.get(threat_level, 0.0),
        }

        unified = {
            "step": step_index,
            "schema_version": 1,
            "tracks": [track.to_dict() for track in fused_tracks],
            "track_count": len(fused_tracks),
            "reliable_track_count": len(fusion.reliable_tracks) if fusion is not None else 0,
            "threat_summary": {
                "threat_level": threat_level,
                "aircraft_count": len(aircraft_tracks),
                "missile_count": len(missile_tracks),
                "attack_window_open": attack_window_open,
            },
            "nearest_threat": {
                "target_uid": nearest_uid,
                "range_m": nearest_range,
            },
            "situation": situation,
        }
        return {"unified_picture": unified, "situation": situation}

    def _threat_level(
        self,
        missile_count: int,
        nearest_enemy_range_m: Optional[float],
        combat: CombatConfig,
    ) -> str:
        if missile_count > 0:
            return "critical"
        if nearest_enemy_range_m is not None and nearest_enemy_range_m <= combat.max_attack_distance * 0.5:
            return "high"
        if nearest_enemy_range_m is not None and nearest_enemy_range_m <= combat.max_attack_distance:
            return "medium"
        if nearest_enemy_range_m is not None:
            return "low"
        return "none"
