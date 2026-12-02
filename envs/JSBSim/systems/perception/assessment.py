from typing import Dict, List, Optional

import numpy as np

from ...system_configs.combat_config import CombatConfig


class SituationAssessment:
    """Simplified battlefield assessment from radar + shared tracks."""

    THREAT_LEVELS = ("none", "low", "medium", "high", "critical")
    THREAT_SCORES = {
        "none": 0.0,
        "low": 0.2,
        "medium": 0.4,
        "high": 0.7,
        "critical": 1.0,
    }

    def assess(
        self,
        agent,
        sensor_system,
        combat: CombatConfig,
        step_index: int,
    ) -> Dict[str, object]:
        local_aircraft = sensor_system.get_detected_aircraft_uids()
        local_missiles = sensor_system.get_detected_missile_uids()
        shared_aircraft = sensor_system.get_shared_aircraft_uids()
        shared_missiles = sensor_system.get_shared_missile_uids()

        known_aircraft = sorted(set(local_aircraft) | set(shared_aircraft))
        known_missiles = sorted(set(local_missiles) | set(shared_missiles))

        nearest_enemy_uid = None
        nearest_enemy_range_m = None
        attack_window_open = False

        if sensor_system.radar is not None and sensor_system.radar.is_on:
            nearest = self._nearest_aircraft_contact(agent, sensor_system, known_aircraft)
            if nearest is not None:
                nearest_enemy_uid, nearest_enemy_range_m = nearest
                attack_window_open = self._in_attack_window(
                    agent,
                    nearest_enemy_range_m,
                    combat,
                )

        threat_level = self._threat_level(len(known_missiles), nearest_enemy_range_m, combat)

        return {
            "step": step_index,
            "local_aircraft_count": len(local_aircraft),
            "local_missile_count": len(local_missiles),
            "shared_aircraft_count": len(shared_aircraft),
            "shared_missile_count": len(shared_missiles),
            "known_enemy_aircraft": known_aircraft,
            "known_hostile_missiles": known_missiles,
            "nearest_enemy_uid": nearest_enemy_uid,
            "nearest_enemy_range_m": nearest_enemy_range_m,
            "attack_window_open": attack_window_open,
            "threat_level": threat_level,
            "threat_score": self.THREAT_SCORES.get(threat_level, 0.0),
        }

    def _nearest_aircraft_contact(self, agent, sensor_system, aircraft_uids: List[str]):
        radar = sensor_system.radar
        if radar is None:
            return None

        best_uid = None
        best_range = None
        contacts = {contact.target_uid: contact for contact in radar.get_contacts_by_type("aircraft")}
        for uid in aircraft_uids:
            contact = contacts.get(uid)
            if contact is None:
                continue
            if best_range is None or contact.range_m < best_range:
                best_uid = uid
                best_range = contact.range_m
        return best_uid, best_range

    def _in_attack_window(self, agent, distance_m: Optional[float], combat: CombatConfig) -> bool:
        if distance_m is None:
            return False
        return distance_m <= combat.max_attack_distance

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
