"""
集群预设任务 Profile。

将「搜索 / 避障 / 对抗打击」三种任务模板与阶段流、子系统开关绑定。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

from ..mission_planning import MissionType

ClusterPresetMissionType = Literal[
    "search",
    "cluster_avoidance",
    "track_strike",
]
ClusterDecisionMode = Literal["open_loop", "software_closed", "human_in_loop"]

_DEFAULT_PHASE_TRANSITIONS: Dict[str, List[str]] = {
    "idle": ["takeoff"],
    "takeoff": ["patrol", "detect", "rtb"],
    "patrol": ["detect", "engage", "rtb"],
    "detect": ["patrol", "engage", "rtb"],
    "engage": ["rtb", "completed"],
    "rtb": ["completed"],
    "completed": [],
}


@dataclass(frozen=True)
class ClusterMissionProfile:
    """预设任务行为模板。"""

    preset_type: ClusterPresetMissionType
    display_name: str
    mission_type: MissionType
    default_phases: List[str]
    allowed_transitions: Dict[str, List[str]]
    default_formation: str = "wedge"
    path_planner_mode: str = "direct"
    engagement_rule: str = "weapons_hold"
    allow_engage: bool = True
    requires_threat_zones: bool = False
    requires_patrol_waypoints: bool = True
    auto_sync_detection: bool = False
    completion_criteria: Dict[str, Any] = field(default_factory=dict)
    description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "preset_type": self.preset_type,
            "display_name": self.display_name,
            "mission_type": self.mission_type.name,
            "default_phases": list(self.default_phases),
            "allowed_transitions": {k: list(v) for k, v in self.allowed_transitions.items()},
            "default_formation": self.default_formation,
            "path_planner_mode": self.path_planner_mode,
            "engagement_rule": self.engagement_rule,
            "allow_engage": self.allow_engage,
            "requires_threat_zones": self.requires_threat_zones,
            "requires_patrol_waypoints": self.requires_patrol_waypoints,
            "auto_sync_detection": self.auto_sync_detection,
            "completion_criteria": dict(self.completion_criteria),
            "description": self.description,
        }

    def can_transition(self, current_phase: str, next_phase: str) -> bool:
        if next_phase == current_phase:
            return True
        allowed = self.allowed_transitions.get(current_phase, _DEFAULT_PHASE_TRANSITIONS.get(current_phase, []))
        return next_phase in allowed


SEARCH_PROFILE = ClusterMissionProfile(
    preset_type="search",
    display_name="搜索",
    mission_type=MissionType.RECON,
    default_phases=["takeoff", "patrol", "detect", "rtb"],
    allowed_transitions={
        "idle": ["takeoff"],
        "takeoff": ["patrol", "detect", "rtb"],
        "patrol": ["detect", "rtb"],
        "detect": ["patrol", "rtb"],
        "rtb": ["completed"],
        "completed": [],
    },
    default_formation="line",
    path_planner_mode="direct",
    engagement_rule="weapons_hold",
    allow_engage=False,
    requires_patrol_waypoints=True,
    auto_sync_detection=True,
    completion_criteria={"coverage_ratio": 0.85, "min_detect_time_sec": 60},
    description="按巡逻点区域搜索目标，发现后上报，不主动交战",
)

AVOIDANCE_PROFILE = ClusterMissionProfile(
    preset_type="cluster_avoidance",
    display_name="追踪避障",
    mission_type=MissionType.PATROL,
    default_phases=["takeoff", "patrol", "rtb"],
    allowed_transitions={
        "idle": ["takeoff"],
        "takeoff": ["patrol", "rtb"],
        "patrol": ["rtb"],
        "rtb": ["completed"],
        "completed": [],
    },
    default_formation="diamond",
    path_planner_mode="threat_avoidance",
    engagement_rule="weapons_hold",
    allow_engage=False,
    requires_threat_zones=True,
    requires_patrol_waypoints=True,
    completion_criteria={
        "all_members_reached": True,
        "max_formation_breakup_m": 3000,
        "threat_exposure_max": 0.3,
    },
    description="编队协同避障穿越威胁区，保持队形到达终点",
)

TRACK_STRIKE_PROFILE = ClusterMissionProfile(
    preset_type="track_strike",
    display_name="对抗打击",
    mission_type=MissionType.INTERCEPT,
    default_phases=["takeoff", "patrol", "detect", "engage", "rtb"],
    allowed_transitions={
        "idle": ["takeoff"],
        "takeoff": ["patrol", "detect", "rtb"],
        "patrol": ["detect", "engage", "rtb"],
        "detect": ["engage", "rtb"],
        "engage": ["rtb", "completed"],
        "rtb": ["completed"],
        "completed": [],
    },
    default_formation="diamond",
    path_planner_mode="optimal_time",
    engagement_rule="weapons_free",
    allow_engage=True,
    requires_patrol_waypoints=True,
    auto_sync_detection=True,
    # Runtime BDA gate is TrackStrikeMissionOrchestrator (destroy_required=all by default).
    completion_criteria={
        "destroy_required": "all",
        "targets_alive_max": 0,
        "or_rtb_on_low_ammo": False,
    },
    description="探测识别后跟踪目标，满足火控条件后实施打击",
)

_PROFILES: Dict[str, ClusterMissionProfile] = {
    "search": SEARCH_PROFILE,
    "cluster_avoidance": AVOIDANCE_PROFILE,
    "track_strike": TRACK_STRIKE_PROFILE,
}


def normalize_preset_mission_type(value: Optional[str]) -> ClusterPresetMissionType:
    normalized = str(value or "search").strip().lower()
    if normalized in _PROFILES:
        return normalized  # type: ignore[return-value]
    return "search"


def normalize_decision_mode(value: Optional[str]) -> ClusterDecisionMode:
    normalized = str(value or "software_closed").strip().lower()
    if normalized in ("open_loop", "software_closed", "human_in_loop"):
        return normalized  # type: ignore[return-value]
    return "software_closed"


def get_mission_profile(preset_type: Optional[str]) -> ClusterMissionProfile:
    return _PROFILES.get(normalize_preset_mission_type(preset_type), SEARCH_PROFILE)


def list_mission_profiles() -> List[Dict[str, Any]]:
    return [profile.to_dict() for profile in _PROFILES.values()]


_PRESET_DEFAULTS: Dict[str, Dict[str, str]] = {
    "search": {
        "formation": "line",
        "execution_mode": "algorithm",
        "decision_mode": "software_closed",
    },
    "cluster_avoidance": {
        "formation": "diamond",
        "execution_mode": "algorithm",
        "decision_mode": "software_closed",
    },
    "track_strike": {
        "formation": "diamond",
        "execution_mode": "hybrid",
        "decision_mode": "human_in_loop",
    },
}


def get_preset_defaults(preset_type: Optional[str]) -> Dict[str, str]:
    """获取预设任务推荐的编队、算法控制与决策模式默认值。"""
    return dict(_PRESET_DEFAULTS.get(normalize_preset_mission_type(preset_type), _PRESET_DEFAULTS["search"]))


def friendly_coalition_for_preset(preset_type: Optional[str]) -> str:
    """搜索 / 避障 / 对抗打击：红方为我方视角。"""
    preset = normalize_preset_mission_type(preset_type)
    if preset in ("search", "cluster_avoidance", "track_strike"):
        return "red"
    return "blue"


def friendly_coalition_label(preset_type: Optional[str]) -> str:
    return "红方" if friendly_coalition_for_preset(preset_type) == "red" else "蓝方"


__all__ = [
    "ClusterPresetMissionType",
    "ClusterDecisionMode",
    "ClusterMissionProfile",
    "SEARCH_PROFILE",
    "AVOIDANCE_PROFILE",
    "TRACK_STRIKE_PROFILE",
    "normalize_preset_mission_type",
    "normalize_decision_mode",
    "get_mission_profile",
    "list_mission_profiles",
    "get_preset_defaults",
    "friendly_coalition_for_preset",
    "friendly_coalition_label",
]
