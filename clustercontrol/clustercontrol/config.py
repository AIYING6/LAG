"""Runtime cluster control settings applied to LAG combat config."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from .types import ClusterDecisionMode, ClusterPreset, FlightMode


@dataclass(frozen=True)
class ClusterControlSettings:
    enable_cluster_control: bool = False
    cluster_preset: Optional[str] = None
    cluster_decision_mode: str = ClusterDecisionMode.SOFTWARE_CLOSED.value
    flight_mode: str = FlightMode.RULE_ONLY.value
    enable_cluster_snapshot: bool = True

    @classmethod
    def from_mapping(cls, data: Any) -> "ClusterControlSettings":
        if data is None:
            return cls()
        if isinstance(data, cls):
            return data
        get = data.get if isinstance(data, dict) else lambda k, d=None: getattr(data, k, d)
        return cls(
            enable_cluster_control=bool(get("enable_cluster_control", False)),
            cluster_preset=get("cluster_preset"),
            cluster_decision_mode=str(get("cluster_decision_mode", ClusterDecisionMode.SOFTWARE_CLOSED.value)),
            flight_mode=str(get("flight_mode", FlightMode.RULE_ONLY.value)),
            enable_cluster_snapshot=bool(get("enable_cluster_snapshot", True)),
        )


def apply_preset_mission_requirements(combat, preset: str) -> None:
    """Enable subsystem flags required by a cluster preset (independent of fleet size)."""
    preset_v = ClusterPreset.from_string(preset)
    if preset_v == ClusterPreset.CLUSTER_AVOIDANCE:
        combat.enable_path_planning = True
        combat.path_planning_mode = "threat_avoidance"
        combat.command_path_planning_linkage = False
        combat.enable_formation_system = True
        combat.enable_mission_guidance = False
        combat.enable_action_blender = False
    elif preset_v == ClusterPreset.TRACK_STRIKE:
        combat.enable_path_planning = True
        combat.path_planning_mode = "direct"
        combat.command_path_planning_linkage = True
        combat.enable_auto_command_execution = True
        combat.command_execute_for_leader = True
        combat.command_execution_interval = 0.2
        # Default bank-limited pursuit; per-agent override selects PN only when chosen.
        combat.command_tracking_mode = "preset_route"


def apply_cluster_settings(
    combat,
    settings: ClusterControlSettings,
    *,
    skip_preset_mission_requirements: bool = False,
) -> None:
    """Mutate LAG CombatConfig in-place (used by SessionRunner and yaml)."""
    combat.enable_cluster_control = settings.enable_cluster_control
    combat.cluster_preset = settings.cluster_preset
    combat.cluster_decision_mode = settings.cluster_decision_mode
    combat.flight_mode = settings.flight_mode
    combat.enable_cluster_snapshot = settings.enable_cluster_snapshot
    mode = ClusterDecisionMode.from_string(settings.cluster_decision_mode)
    combat.formation_locked = mode == ClusterDecisionMode.OPEN_LOOP
    if settings.cluster_preset and not skip_preset_mission_requirements:
        apply_preset_mission_requirements(combat, settings.cluster_preset)


def validate_preset_mode(preset: str, decision_mode: str) -> tuple[str, str]:
    return (
        ClusterPreset.from_string(preset).value,
        ClusterDecisionMode.from_string(decision_mode).value,
    )


SEARCH_SESSION_RUNNER_MSG = (
    "preset=search requires clustercontrol.SessionRunner (LAG_USE_SESSION_RUNNER=1)"
)

AVOIDANCE_SESSION_RUNNER_MSG = (
    "preset=cluster_avoidance requires clustercontrol.SessionRunner "
    "(LAG_USE_SESSION_RUNNER=1)"
)

SESSION_RUNNER_REQUIRED_PRESETS = frozenset({"search", "cluster_avoidance"})


def assert_cluster_preset_uses_session_runner(preset: str) -> None:
    """F-03 search/avoidance must not run on embedded ClusterJSBSimRunner."""
    key = str(preset or "").strip().lower()
    if key == "search":
        raise RuntimeError(SEARCH_SESSION_RUNNER_MSG)
    if key == "cluster_avoidance":
        raise RuntimeError(AVOIDANCE_SESSION_RUNNER_MSG)


def assert_search_uses_session_runner(preset: str) -> None:
    """Backward-compatible alias for assert_cluster_preset_uses_session_runner."""
    assert_cluster_preset_uses_session_runner(preset)
