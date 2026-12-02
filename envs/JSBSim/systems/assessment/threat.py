"""Single-target threat assessment (CAC ThreatAssessment subset)."""

from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from ...system_configs.combat_config import CombatConfig
from .types import ThreatLevel, threat_level_name


class ThreatAssessment:
    """Score hostile aircraft and missiles relative to one friendly agent."""

    def __init__(self, combat: CombatConfig):
        self.combat = combat
        self.w_distance = float(getattr(combat, "threat_w_distance", 0.25))
        self.w_angle = float(getattr(combat, "threat_w_angle", 0.20))
        self.w_velocity = float(getattr(combat, "threat_w_velocity", 0.15))
        self.w_weapon = float(getattr(combat, "threat_w_weapon", 0.20))
        self.w_situation = float(getattr(combat, "threat_w_situation", 0.20))

        self.critical_distance = float(getattr(combat, "threat_critical_distance_m", 5000.0))
        self.high_distance = float(getattr(combat, "threat_high_distance_m", 15000.0))
        self.medium_distance = float(getattr(combat, "threat_medium_distance_m", 30000.0))
        self.max_distance = float(getattr(combat, "threat_max_distance_m", 50000.0))
        self.min_target_speed = float(getattr(combat, "threat_min_target_speed_mps", 10.0))
        self.max_closing_speed = float(getattr(combat, "threat_max_closing_speed_mps", 500.0))
        self.max_attack_distance = float(getattr(combat, "max_attack_distance", 14000.0))

    def assess(
        self,
        ego,
        target=None,
        target_pos: Optional[np.ndarray] = None,
        target_vel: Optional[np.ndarray] = None,
    ) -> Tuple[ThreatLevel, float, Dict[str, Any]]:
        metrics: Dict[str, Any] = {}

        ego_pos = np.asarray(ego.get_position(), dtype=float)
        ego_vel = np.asarray(ego.get_velocity(), dtype=float)

        if target_pos is None:
            target_pos = target.get_position() if target is not None else ego_pos
        if target_vel is None:
            target_vel = target.get_velocity() if target is not None else np.zeros(3)

        target_pos = np.asarray(target_pos, dtype=float)
        target_vel = np.asarray(target_vel, dtype=float)

        to_ego = ego_pos - target_pos
        distance = float(np.linalg.norm(to_ego))
        metrics["distance"] = distance

        to_ego_unit = to_ego / (distance + 1e-6)

        target_speed = float(np.linalg.norm(target_vel))
        if target_speed > self.min_target_speed:
            target_heading = target_vel / target_speed
            angle_cos = float(np.clip(np.dot(target_heading, to_ego_unit), -1.0, 1.0))
        else:
            angle_cos = 0.0
        metrics["angle_cos"] = angle_cos

        relative_vel = target_vel - ego_vel
        closing_speed = float(max(0.0, np.dot(relative_vel, to_ego_unit)))
        metrics["closing_speed"] = closing_speed

        missiles = int(getattr(target, "num_left_missiles", 0) if target is not None else 0)
        metrics["missiles_left"] = missiles

        ego_energy = 0.5 * float(np.dot(ego_vel, ego_vel)) + 9.8 * float(ego_pos[2])
        tgt_energy = 0.5 * float(np.dot(target_vel, target_vel)) + 9.8 * float(target_pos[2])
        energy_ratio = tgt_energy / (ego_energy + 1e-6)
        metrics["energy_ratio"] = energy_ratio

        distance_score = self._distance_score(distance)
        angle_score = self._angle_score(angle_cos)
        velocity_score = self._velocity_score(closing_speed)
        weapon_score = self._weapon_score(missiles, distance)
        situation_score = self._situation_score(energy_ratio, angle_cos)

        score = (
            self.w_distance * distance_score
            + self.w_angle * angle_score
            + self.w_velocity * velocity_score
            + self.w_weapon * weapon_score
            + self.w_situation * situation_score
        )
        score = float(np.clip(score, 0.0, 1.0))
        level = self._score_to_level(score)

        metrics.update(
            {
                "distance_score": distance_score,
                "angle_score": angle_score,
                "velocity_score": velocity_score,
                "weapon_score": weapon_score,
                "situation_score": situation_score,
            }
        )
        return level, score, metrics

    def assess_missile(self, ego, missile) -> Tuple[ThreatLevel, float, Dict[str, Any]]:
        target_pos = missile.get_position()
        target_vel = missile.get_velocity()
        level, score, metrics = self.assess(ego, target_pos=target_pos, target_vel=target_vel)
        distance = metrics["distance"]
        metrics["is_missile"] = True
        if distance <= self.critical_distance:
            level = ThreatLevel.CRITICAL
            score = max(score, 0.95)
        elif distance <= self.high_distance:
            level = max(level, ThreatLevel.HIGH)
            score = max(score, 0.75)
        return level, score, metrics

    def get_sorted_threats(self, ego, targets: List) -> List[Dict[str, Any]]:
        records: List[Dict[str, Any]] = []
        for target in targets:
            if not getattr(target, "is_alive", True):
                continue
            level, score, metrics = self.assess(ego, target)
            if level == ThreatLevel.NONE and score < 0.05:
                continue
            records.append(
                {
                    "target_id": getattr(target, "uid", None),
                    "level": int(level),
                    "level_name": threat_level_name(level),
                    "score": score,
                    "distance": metrics.get("distance", 0.0),
                    "is_missile": False,
                }
            )
        records.sort(key=lambda item: item["score"], reverse=True)
        return records[:5]

    def summarize_agent_threats(
        self,
        ego,
        enemies: List,
        incoming_missiles: Optional[List] = None,
    ) -> Dict[str, Any]:
        incoming_missiles = incoming_missiles or []
        top_threats = self.get_sorted_threats(ego, enemies)

        max_level = ThreatLevel.NONE
        max_score = 0.0
        nearest_aircraft_uid = None
        nearest_aircraft_range = None

        for record in top_threats:
            level = ThreatLevel(record["level"])
            if level > max_level:
                max_level = level
            max_score = max(max_score, float(record["score"]))
            if nearest_aircraft_uid is None:
                nearest_aircraft_uid = record["target_id"]
                nearest_aircraft_range = record["distance"]

        imminent = False
        for missile in incoming_missiles:
            if not getattr(missile, "is_alive", True):
                continue
            level, score, metrics = self.assess_missile(ego, missile)
            imminent = True
            if level > max_level:
                max_level = level
            max_score = max(max_score, score)
            top_threats.append(
                {
                    "target_id": getattr(missile, "uid", "missile"),
                    "level": int(level),
                    "level_name": threat_level_name(level),
                    "score": score,
                    "distance": metrics.get("distance", 0.0),
                    "is_missile": True,
                }
            )

        top_threats.sort(key=lambda item: item["score"], reverse=True)
        top_threats = top_threats[:5]

        if imminent:
            max_level = ThreatLevel.CRITICAL

        attack_window_open = (
            nearest_aircraft_range is not None
            and nearest_aircraft_range <= self.max_attack_distance
        )

        return {
            "threat_level": threat_level_name(max_level),
            "threat_score": max_score,
            "top_threats": top_threats,
            "imminent_threat": imminent,
            "nearest_enemy_uid": nearest_aircraft_uid,
            "nearest_enemy_range_m": nearest_aircraft_range,
            "attack_window_open": attack_window_open,
        }

    def _distance_score(self, distance: float) -> float:
        if distance <= self.critical_distance:
            return 1.0
        if distance <= self.high_distance:
            span = max(self.high_distance - self.critical_distance, 1e-6)
            return 0.7 + 0.3 * (self.high_distance - distance) / span
        if distance <= self.medium_distance:
            span = max(self.medium_distance - self.high_distance, 1e-6)
            return 0.3 + 0.4 * (self.medium_distance - distance) / span
        if distance <= self.max_distance:
            span = max(self.max_distance - self.medium_distance, 1e-6)
            return max(0.0, 0.3 * (self.max_distance - distance) / span)
        return 0.0

    @staticmethod
    def _angle_score(angle_cos: float) -> float:
        return max(0.0, min(1.0, (angle_cos + 1.0) * 0.5))

    def _velocity_score(self, closing_speed: float) -> float:
        return float(np.clip(closing_speed / self.max_closing_speed, 0.0, 1.0))

    def _weapon_score(self, missiles: int, distance: float) -> float:
        if missiles <= 0:
            return 0.1
        if distance > self.max_attack_distance:
            return 0.2 + min(missiles, 4) * 0.02
        return float(np.clip(0.5 + missiles * 0.1, 0.0, 1.0))

    @staticmethod
    def _situation_score(energy_ratio: float, angle_cos: float) -> float:
        energy_factor = float(np.clip(energy_ratio - 0.5, 0.0, 1.0))
        angle_factor = float(np.clip(angle_cos, 0.0, 1.0))
        return (energy_factor + angle_factor) * 0.5

    @staticmethod
    def _score_to_level(score: float) -> ThreatLevel:
        if score >= 0.8:
            return ThreatLevel.CRITICAL
        if score >= 0.6:
            return ThreatLevel.HIGH
        if score >= 0.4:
            return ThreatLevel.MEDIUM
        if score >= 0.2:
            return ThreatLevel.LOW
        return ThreatLevel.NONE
