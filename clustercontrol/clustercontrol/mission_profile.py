"""Preset mission profiles (search / avoidance / strike)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

from .types import ClusterPreset


@dataclass(frozen=True)
class MissionProfile:
    preset: ClusterPreset
    display_name: str
    primary_metrics: tuple[str, ...]


PROFILES: Dict[ClusterPreset, MissionProfile] = {
    ClusterPreset.SEARCH: MissionProfile(
        preset=ClusterPreset.SEARCH,
        display_name="搜索",
        primary_metrics=("coverage", "plan_progress"),
    ),
    ClusterPreset.CLUSTER_AVOIDANCE: MissionProfile(
        preset=ClusterPreset.CLUSTER_AVOIDANCE,
        display_name="集群追踪",
        primary_metrics=("replan_count", "threat_exposure_s"),
    ),
    ClusterPreset.TRACK_STRIKE: MissionProfile(
        preset=ClusterPreset.TRACK_STRIKE,
        display_name="追踪博弈",
        primary_metrics=("targets_assigned", "bda_score"),
    ),
}


def get_profile(preset: ClusterPreset) -> MissionProfile:
    return PROFILES[preset]
