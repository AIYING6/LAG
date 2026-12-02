from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass
class AgentCombatRecord:
    uid: str
    team: str
    missiles_fired: int = 0
    missiles_hit: int = 0
    first_shot_hit: bool = False
    kills: int = 0
    times_hit: int = 0
    sa_score: float = 0.0
    detection_count: int = 0
    survival_steps: int = 0

    @property
    def hit_rate(self) -> float:
        if self.missiles_fired == 0:
            return 0.0
        return self.missiles_hit / self.missiles_fired

    def to_dict(self) -> Dict[str, Any]:
        return {
            "uid": self.uid,
            "team": self.team,
            "missiles_fired": self.missiles_fired,
            "missiles_hit": self.missiles_hit,
            "hit_rate": self.hit_rate,
            "kills": self.kills,
            "first_shot_hit": self.first_shot_hit,
            "sa_score": self.sa_score,
            "detection_count": self.detection_count,
            "times_hit": self.times_hit,
            "survival_steps": self.survival_steps,
        }


@dataclass
class TeamCombatStats:
    team: str
    total_agents: int = 0
    surviving_agents: int = 0
    kills: int = 0
    losses: int = 0
    missiles_fired: int = 0
    missiles_hit: int = 0
    first_shot_kills: int = 0
    avg_sa_score: float = 0.0

    @property
    def exchange_ratio(self) -> float:
        if self.losses == 0:
            return float("inf") if self.kills > 0 else 1.0
        return self.kills / self.losses

    @property
    def survival_rate(self) -> float:
        if self.total_agents == 0:
            return 0.0
        return self.surviving_agents / self.total_agents

    @property
    def missile_efficiency(self) -> float:
        if self.missiles_fired == 0:
            return 0.0
        return self.missiles_hit / self.missiles_fired

    @property
    def first_shot_kill_rate(self) -> float:
        return 0.0

    def to_dict(self) -> Dict[str, Any]:
        exchange = self.exchange_ratio
        return {
            "team": self.team,
            "total_agents": self.total_agents,
            "surviving_agents": self.surviving_agents,
            "survival_rate": self.survival_rate,
            "kills": self.kills,
            "losses": self.losses,
            "exchange_ratio": None if exchange == float("inf") else exchange,
            "missiles_fired": self.missiles_fired,
            "missiles_hit": self.missiles_hit,
            "missile_efficiency": self.missile_efficiency,
            "first_shot_kills": self.first_shot_kills,
            "avg_sa_score": self.avg_sa_score,
        }
