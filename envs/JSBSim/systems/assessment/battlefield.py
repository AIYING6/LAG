"""Team-level battlefield assessment (CAC BattlefieldAssessment subset)."""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from ...system_configs.combat_config import CombatConfig
from .threat import ThreatAssessment
from .types import ThreatLevel, threat_level_name


class BattlefieldAdvantage(IntEnum):
    OVERWHELMING_DISADVANTAGE = -2
    DISADVANTAGE = -1
    NEUTRAL = 0
    ADVANTAGE = 1
    OVERWHELMING_ADVANTAGE = 2


ALTITUDE_ADVANTAGE_SCALE_M = 3000.0
FORMATION_MIN_SPREAD_M = 500.0
FORMATION_MAX_SPREAD_M = 2000.0
FORMATION_SPREAD_DECAY_M = 5000.0

OVERWHELMING_ADVANTAGE_THRESHOLD = 0.5
ADVANTAGE_THRESHOLD = 0.2
DISADVANTAGE_THRESHOLD = -0.2
OVERWHELMING_DISADVANTAGE_THRESHOLD = -0.5
PURSUIT_RATIO = 1.5
TREND_THRESHOLD = 0.1


@dataclass
class ForceComparison:
    friendly_count: int = 0
    enemy_count: int = 0
    friendly_missiles: int = 0
    enemy_missiles: int = 0
    friendly_avg_fuel: float = 1.0
    enemy_avg_fuel: float = 1.0
    friendly_avg_health: float = 1.0
    enemy_avg_health: float = 1.0

    @property
    def numerical_ratio(self) -> float:
        return self.friendly_count / max(1, self.enemy_count)

    @property
    def firepower_ratio(self) -> float:
        return self.friendly_missiles / max(1, self.enemy_missiles)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "friendly_count": self.friendly_count,
            "enemy_count": self.enemy_count,
            "friendly_missiles": self.friendly_missiles,
            "enemy_missiles": self.enemy_missiles,
            "numerical_ratio": self.numerical_ratio,
            "firepower_ratio": self.firepower_ratio,
            "friendly_avg_fuel": self.friendly_avg_fuel,
            "enemy_avg_fuel": self.enemy_avg_fuel,
            "friendly_avg_health": self.friendly_avg_health,
            "enemy_avg_health": self.enemy_avg_health,
        }


@dataclass
class TacticalPosition:
    altitude_advantage: float = 0.0
    energy_advantage: float = 0.0
    angle_advantage: float = 0.0
    formation_quality: float = 0.5
    closure_rate: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "altitude_advantage": self.altitude_advantage,
            "energy_advantage": self.energy_advantage,
            "angle_advantage": self.angle_advantage,
            "formation_quality": self.formation_quality,
            "closure_rate": self.closure_rate,
        }


@dataclass
class BattlefieldAssessmentResult:
    overall_advantage: BattlefieldAdvantage = BattlefieldAdvantage.NEUTRAL
    overall_score: float = 0.0
    force_comparison: ForceComparison = field(default_factory=ForceComparison)
    tactical_position: TacticalPosition = field(default_factory=TacticalPosition)
    overall_threat_level: ThreatLevel = ThreatLevel.NONE
    top_threats: List[Dict[str, Any]] = field(default_factory=list)
    imminent_threat: bool = False
    trend: str = "stable"
    recommended_phase: str = "patrol"
    metrics: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "advantage": self.overall_advantage.name,
            "overall_score": self.overall_score,
            "threat_level": threat_level_name(self.overall_threat_level),
            "trend": self.trend,
            "recommended_phase": self.recommended_phase,
            "imminent_threat": self.imminent_threat,
            "force": self.force_comparison.to_dict(),
            "position": self.tactical_position.to_dict(),
            "top_threats": list(self.top_threats),
            "metrics": dict(self.metrics),
        }


class BattlefieldAssessment:
    """Aggregate force, position, and threat into a team-level battlefield score."""

    def __init__(self, combat: CombatConfig, threat_assessor: Optional[ThreatAssessment] = None):
        self.combat = combat
        self.threat_assessor = threat_assessor or ThreatAssessment(combat)
        self.history_length = int(getattr(combat, "battlefield_history", 20))
        self.force_weight = float(getattr(combat, "bf_force_weight", 0.35))
        self.position_weight = float(getattr(combat, "bf_position_weight", 0.30))
        self.threat_weight = float(getattr(combat, "bf_threat_weight", 0.25))
        self.resource_weight = float(getattr(combat, "bf_resource_weight", 0.10))
        self.assessment_history: List[BattlefieldAssessmentResult] = []

    def reset(self) -> None:
        self.assessment_history.clear()

    def assess(
        self,
        ego_team: List,
        enemy_team: List,
        missiles: Optional[List] = None,
    ) -> BattlefieldAssessmentResult:
        result = BattlefieldAssessmentResult()
        result.force_comparison = self._compare_forces(ego_team, enemy_team)
        result.tactical_position = self._assess_tactical_position(ego_team, enemy_team)
        level, threats, imminent = self._assess_threats(ego_team, enemy_team, missiles or [])
        result.overall_threat_level = level
        result.top_threats = threats
        result.imminent_threat = imminent
        result.overall_score = self._calculate_overall_score(result)
        result.overall_advantage = self._score_to_advantage(result.overall_score)
        result.trend = self._analyze_trend(result.overall_score)
        result.recommended_phase = self._recommend_phase(result)
        result.metrics = self._generate_metrics(result)

        self.assessment_history.append(result)
        if len(self.assessment_history) > self.history_length:
            self.assessment_history.pop(0)
        return result

    def _compare_forces(self, ego_team: List, enemy_team: List) -> ForceComparison:
        comp = ForceComparison()
        ego_alive = [agent for agent in ego_team if getattr(agent, "is_alive", True)]
        enemy_alive = [agent for agent in enemy_team if getattr(agent, "is_alive", True)]

        comp.friendly_count = len(ego_alive)
        comp.enemy_count = len(enemy_alive)
        comp.friendly_missiles = int(sum(getattr(agent, "num_left_missiles", 0) for agent in ego_alive))
        comp.enemy_missiles = int(sum(getattr(agent, "num_left_missiles", 0) for agent in enemy_alive))

        if ego_alive:
            fuels = [float(getattr(agent, "fuel_norm", 1.0)) for agent in ego_alive]
            comp.friendly_avg_fuel = float(np.mean(fuels))
            comp.friendly_avg_health = float(
                np.mean(
                    [
                        float(getattr(agent, "bloods", 100.0))
                        / max(float(getattr(agent, "max_bloods", 100.0) or 100.0), 1.0)
                        for agent in ego_alive
                    ]
                )
            )

        if enemy_alive:
            fuels = [float(getattr(agent, "fuel_norm", 1.0)) for agent in enemy_alive]
            comp.enemy_avg_fuel = float(np.mean(fuels))
            comp.enemy_avg_health = float(
                np.mean(
                    [
                        float(getattr(agent, "bloods", 100.0))
                        / max(float(getattr(agent, "max_bloods", 100.0) or 100.0), 1.0)
                        for agent in enemy_alive
                    ]
                )
            )
        return comp

    def _assess_tactical_position(self, ego_team: List, enemy_team: List) -> TacticalPosition:
        pos = TacticalPosition()
        ego_alive = [agent for agent in ego_team if getattr(agent, "is_alive", True)]
        enemy_alive = [agent for agent in enemy_team if getattr(agent, "is_alive", True)]
        if not ego_alive or not enemy_alive:
            return pos

        ego_avg_alt = float(np.mean([agent.get_position()[2] for agent in ego_alive]))
        enemy_avg_alt = float(np.mean([agent.get_position()[2] for agent in enemy_alive]))
        pos.altitude_advantage = float(
            np.clip((ego_avg_alt - enemy_avg_alt) / ALTITUDE_ADVANTAGE_SCALE_M, -1.0, 1.0)
        )

        def specific_energy(agent) -> float:
            velocity = agent.get_velocity()
            altitude = agent.get_position()[2]
            speed = float(np.linalg.norm(velocity))
            return 0.5 * speed * speed / 9.8 + float(altitude)

        ego_se = float(np.mean([specific_energy(agent) for agent in ego_alive]))
        enemy_se = float(np.mean([specific_energy(agent) for agent in enemy_alive]))
        pos.energy_advantage = float(
            np.clip((ego_se - enemy_se) / ALTITUDE_ADVANTAGE_SCALE_M, -1.0, 1.0)
        )

        angle_scores: List[float] = []
        closure_rates: List[float] = []
        for ego in ego_alive:
            ego_pos = ego.get_position()
            ego_vel = ego.get_velocity()
            ego_speed = float(np.linalg.norm(ego_vel))
            for enemy in enemy_alive:
                enemy_pos = enemy.get_position()
                enemy_vel = enemy.get_velocity()
                to_enemy = enemy_pos - ego_pos
                distance = float(np.linalg.norm(to_enemy))
                if distance < 1.0:
                    continue
                to_enemy_unit = to_enemy / distance
                if ego_speed > 1.0:
                    angle_scores.append(float(np.dot(ego_vel / ego_speed, to_enemy_unit)))
                rel_vel = ego_vel - enemy_vel
                closure_rates.append(float(-np.dot(rel_vel, to_enemy_unit)))

        if angle_scores:
            pos.angle_advantage = float(np.mean(angle_scores))
        if closure_rates:
            pos.closure_rate = float(np.clip(np.mean(closure_rates) / 300.0, -1.0, 1.0))

        if len(ego_alive) > 1:
            positions = np.array([agent.get_position() for agent in ego_alive])
            center = np.mean(positions, axis=0)
            avg_spread = float(np.mean(np.linalg.norm(positions - center, axis=1)))
            if FORMATION_MIN_SPREAD_M <= avg_spread <= FORMATION_MAX_SPREAD_M:
                pos.formation_quality = 0.8
            elif avg_spread < FORMATION_MIN_SPREAD_M:
                pos.formation_quality = 0.5
            else:
                decay = (avg_spread - FORMATION_MAX_SPREAD_M) / FORMATION_SPREAD_DECAY_M
                pos.formation_quality = max(0.2, 1.0 - decay)
        return pos

    def _assess_threats(
        self,
        ego_team: List,
        enemy_team: List,
        missiles: List,
    ) -> Tuple[ThreatLevel, List[Dict[str, Any]], bool]:
        threats: List[Dict[str, Any]] = []
        max_level = ThreatLevel.NONE
        imminent = False
        ego_alive = [agent for agent in ego_team if getattr(agent, "is_alive", True)]
        enemy_alive = [agent for agent in enemy_team if getattr(agent, "is_alive", True)]

        for ego in ego_alive:
            for record in self.threat_assessor.get_sorted_threats(ego, enemy_alive):
                level = ThreatLevel(record["level"])
                threats.append({**record, "threat_for": ego.uid})
                if level > max_level:
                    max_level = level

        for missile in missiles:
            if not getattr(missile, "is_alive", True):
                continue
            target = getattr(missile, "target_aircraft", None)
            if target not in ego_alive:
                continue
            imminent = True
            level, score, metrics = self.threat_assessor.assess_missile(target, missile)
            if level > max_level:
                max_level = level
            threats.append(
                {
                    "target_id": getattr(missile, "uid", "missile"),
                    "threat_for": getattr(target, "uid", None),
                    "level": int(level),
                    "level_name": threat_level_name(level),
                    "score": score,
                    "distance": metrics.get("distance", 0.0),
                    "is_missile": True,
                }
            )

        threats.sort(key=lambda item: item.get("score", 0.0), reverse=True)
        return max_level, threats[:5], imminent

    def _calculate_overall_score(self, result: BattlefieldAssessmentResult) -> float:
        force = result.force_comparison
        position = result.tactical_position

        force_score = (
            0.4 * float(np.clip(force.numerical_ratio - 1.0, -1.0, 1.0))
            + 0.3 * float(np.clip(force.firepower_ratio - 1.0, -1.0, 1.0))
            + 0.15 * (force.friendly_avg_health - force.enemy_avg_health)
            + 0.15 * (force.friendly_avg_fuel - force.enemy_avg_fuel)
        )
        position_score = (
            0.35 * position.altitude_advantage
            + 0.35 * position.energy_advantage
            + 0.20 * position.angle_advantage
            + 0.10 * (position.formation_quality - 0.5) * 2.0
        )
        threat_score = -float(result.overall_threat_level) / 4.0
        if result.imminent_threat:
            threat_score -= 0.3
        resource_score = (
            0.5 * (force.friendly_avg_fuel - 0.5) * 2.0
            + 0.5 * (force.friendly_avg_health - 0.5) * 2.0
        )
        overall = (
            self.force_weight * force_score
            + self.position_weight * position_score
            + self.threat_weight * threat_score
            + self.resource_weight * resource_score
        )
        return float(np.clip(overall, -1.0, 1.0))

    def _score_to_advantage(self, score: float) -> BattlefieldAdvantage:
        if score >= OVERWHELMING_ADVANTAGE_THRESHOLD:
            return BattlefieldAdvantage.OVERWHELMING_ADVANTAGE
        if score >= ADVANTAGE_THRESHOLD:
            return BattlefieldAdvantage.ADVANTAGE
        if score >= DISADVANTAGE_THRESHOLD:
            return BattlefieldAdvantage.NEUTRAL
        if score >= OVERWHELMING_DISADVANTAGE_THRESHOLD:
            return BattlefieldAdvantage.DISADVANTAGE
        return BattlefieldAdvantage.OVERWHELMING_DISADVANTAGE

    def _analyze_trend(self, current_score: float) -> str:
        if len(self.assessment_history) < 3:
            return "stable"
        recent_scores = [item.overall_score for item in self.assessment_history[-5:]]
        avg_recent = float(np.mean(recent_scores))
        if current_score > avg_recent + TREND_THRESHOLD:
            return "improving"
        if current_score < avg_recent - TREND_THRESHOLD:
            return "deteriorating"
        return "stable"

    def _recommend_phase(self, result: BattlefieldAssessmentResult) -> str:
        if result.imminent_threat:
            return "defensive"
        if result.overall_advantage >= BattlefieldAdvantage.ADVANTAGE:
            if result.force_comparison.numerical_ratio > PURSUIT_RATIO:
                return "pursuit"
            return "engagement"
        if result.overall_advantage == BattlefieldAdvantage.NEUTRAL:
            return "approach"
        if result.overall_advantage == BattlefieldAdvantage.DISADVANTAGE:
            return "defensive"
        return "withdrawal"

    def _generate_metrics(self, result: BattlefieldAssessmentResult) -> Dict[str, float]:
        force = result.force_comparison
        position = result.tactical_position
        return {
            "numerical_ratio": force.numerical_ratio,
            "firepower_ratio": force.firepower_ratio,
            "health_advantage": force.friendly_avg_health - force.enemy_avg_health,
            "fuel_advantage": force.friendly_avg_fuel - force.enemy_avg_fuel,
            "altitude_advantage": position.altitude_advantage,
            "energy_advantage": position.energy_advantage,
            "angle_advantage": position.angle_advantage,
            "formation_quality": position.formation_quality,
            "closure_rate": position.closure_rate,
            "overall_score": result.overall_score,
            "threat_level": float(result.overall_threat_level),
        }
