"""Shared data structures for cluster penetration/avoidance planning."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional, Sequence

import numpy as np


class AvoidanceAlgorithm(str, Enum):
    WEIGHTED_ASTAR = "weighted_astar"
    DSTAR_LITE = "dstar_lite"
    TANGENT_GRAPH = "tangent_graph"
    KINODYNAMIC_RRT_STAR = "kinodynamic_rrt_star"
    MADDPG = "maddpg"
    MAPPO = "mappo"

    @classmethod
    def from_string(cls, value: str) -> "AvoidanceAlgorithm":
        normalized = str(value or "").strip().lower().replace("-", "_")
        aliases = {
            "astar": cls.WEIGHTED_ASTAR,
            "weighted_a_star": cls.WEIGHTED_ASTAR,
            "dstar": cls.DSTAR_LITE,
            "d_star_lite": cls.DSTAR_LITE,
            "tangent": cls.TANGENT_GRAPH,
            "circle_tangent": cls.TANGENT_GRAPH,
            "tangent_graph_planner": cls.TANGENT_GRAPH,
            "rrt_star": cls.KINODYNAMIC_RRT_STAR,
            "dubins_rrt_star": cls.KINODYNAMIC_RRT_STAR,
            "mappo": cls.MAPPO,
            "rl": cls.MAPPO,
            "reinforcement_learning": cls.MAPPO,
        }
        if normalized in aliases:
            return aliases[normalized]
        for member in cls:
            if member.value == normalized:
                return member
        return cls.WEIGHTED_ASTAR


@dataclass(frozen=True)
class CylindricalThreatZone:
    """Horizontal threat footprint with an altitude band.

    Coordinates use the project's local NEU frame: [north, east, up] in metres.
    """

    source_id: str
    center_ne: np.ndarray
    radius_m: float
    min_alt_m: float = -1.0e9
    max_alt_m: float = 1.0e9
    threat_level: float = 1.0
    is_dynamic: bool = False
    velocity_neu_mps: np.ndarray = field(default_factory=lambda: np.zeros(3, dtype=float))

    def __post_init__(self) -> None:
        object.__setattr__(self, "center_ne", np.asarray(self.center_ne, dtype=float)[:2].copy())
        velocity = np.asarray(self.velocity_neu_mps, dtype=float)
        if velocity.size < 3:
            velocity = np.pad(velocity, (0, 3 - velocity.size))
        object.__setattr__(self, "velocity_neu_mps", velocity[:3].copy())
        object.__setattr__(self, "radius_m", max(float(self.radius_m), 0.0))
        object.__setattr__(self, "threat_level", float(np.clip(self.threat_level, 0.0, 1.0)))

    def predicted(self, dt_s: float) -> "CylindricalThreatZone":
        if not self.is_dynamic or abs(float(dt_s)) < 1.0e-9:
            return self
        center = self.center_ne + self.velocity_neu_mps[:2] * float(dt_s)
        return CylindricalThreatZone(
            source_id=self.source_id,
            center_ne=center,
            radius_m=self.radius_m,
            min_alt_m=self.min_alt_m + self.velocity_neu_mps[2] * float(dt_s),
            max_alt_m=self.max_alt_m + self.velocity_neu_mps[2] * float(dt_s),
            threat_level=self.threat_level,
            is_dynamic=self.is_dynamic,
            velocity_neu_mps=self.velocity_neu_mps,
        )

    def contains(self, point_neu: np.ndarray, margin_m: float = 0.0) -> bool:
        point = np.asarray(point_neu, dtype=float)
        if point.size < 3:
            raise ValueError("point_neu must contain north/east/up")
        altitude_ok = self.min_alt_m <= float(point[2]) <= self.max_alt_m
        horizontal = float(np.linalg.norm(point[:2] - self.center_ne))
        return altitude_ok and horizontal <= self.radius_m + max(float(margin_m), 0.0)

    def clearance_m(self, point_neu: np.ndarray, margin_m: float = 0.0) -> float:
        point = np.asarray(point_neu, dtype=float)
        horizontal = float(np.linalg.norm(point[:2] - self.center_ne))
        if not (self.min_alt_m <= float(point[2]) <= self.max_alt_m):
            return float("inf")
        return horizontal - self.radius_m - max(float(margin_m), 0.0)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_id": self.source_id,
            "center": [float(self.center_ne[0]), float(self.center_ne[1])],
            "radius_m": float(self.radius_m),
            "min_alt_m": float(self.min_alt_m),
            "max_alt_m": float(self.max_alt_m),
            "threat_level": float(self.threat_level),
            "is_dynamic": bool(self.is_dynamic),
            "velocity_neu_mps": self.velocity_neu_mps.tolist(),
        }

    @classmethod
    def from_mapping(cls, item: Dict[str, Any], *, default_alt_m: float = 1000.0) -> "CylindricalThreatZone":
        center_raw = item.get("center") or item.get("center_ne") or [0.0, 0.0, default_alt_m]
        center = np.asarray(center_raw, dtype=float)
        center_ne = center[:2]
        radius = float(item.get("radius_m", item.get("radius", 3000.0)))
        half_height = float(item.get("half_height_m", 5000.0))
        center_alt = float(center[2]) if center.size >= 3 else float(default_alt_m)
        min_alt = float(item.get("min_alt_m", center_alt - half_height))
        max_alt = float(item.get("max_alt_m", center_alt + half_height))
        return cls(
            source_id=str(item.get("source_id") or item.get("id") or "threat"),
            center_ne=center_ne,
            radius_m=radius,
            min_alt_m=min_alt,
            max_alt_m=max_alt,
            threat_level=float(item.get("threat_level", 1.0)),
            is_dynamic=bool(item.get("is_dynamic", False)),
            velocity_neu_mps=np.asarray(item.get("velocity_neu_mps", item.get("velocity", [0.0, 0.0, 0.0])), dtype=float),
        )


@dataclass
class AvoidancePlanRequest:
    start_neu: np.ndarray
    goal_neu: np.ndarray
    start_velocity_neu_mps: np.ndarray
    start_heading_rad: float
    threat_zones: Sequence[CylindricalThreatZone]
    threat_version: int = 0
    formation_radius_m: float = 0.0
    safety_margin_m: float = 1000.0
    tracking_error_margin_m: float = 400.0
    grid_resolution_m: float = 1000.0
    max_iterations: int = 12000
    cruise_speed_mps: float = 180.0
    min_turn_radius_m: float = 1200.0
    max_climb_rate_mps: float = 20.0
    max_descent_rate_mps: float = 25.0
    random_seed: int = 0
    planning_padding_m: float = 10000.0
    # Optional NEU axis-aligned workspace (inscribed approximation of operational bbox).
    workspace_min_ne: Optional[np.ndarray] = None
    workspace_max_ne: Optional[np.ndarray] = None
    # Hard map constraint: Web purple box is axis-aligned in lat/lon, not NEU.
    workspace_bbox_lla: Optional[Dict[str, float]] = None
    # Observer for NEU↔LLA: [lon_deg, lat_deg, alt_m]
    geo_origin_lla: Optional[np.ndarray] = None
    # Optional fully-observable state for RL planners; ignored by geometric planners.
    rl_state: Optional[Dict[str, Any]] = None

    def __post_init__(self) -> None:
        self.start_neu = np.asarray(self.start_neu, dtype=float)[:3].copy()
        self.goal_neu = np.asarray(self.goal_neu, dtype=float)[:3].copy()
        velocity = np.asarray(self.start_velocity_neu_mps, dtype=float)
        if velocity.size < 3:
            velocity = np.pad(velocity, (0, 3 - velocity.size))
        self.start_velocity_neu_mps = velocity[:3].copy()
        self.threat_zones = tuple(self.threat_zones)
        self.grid_resolution_m = max(float(self.grid_resolution_m), 100.0)
        self.max_iterations = max(int(self.max_iterations), 100)
        self.cruise_speed_mps = max(float(self.cruise_speed_mps), 1.0)
        self.min_turn_radius_m = max(float(self.min_turn_radius_m), self.grid_resolution_m * 0.5)
        if self.workspace_min_ne is not None:
            self.workspace_min_ne = np.asarray(self.workspace_min_ne, dtype=float)[:2].copy()
        if self.workspace_max_ne is not None:
            self.workspace_max_ne = np.asarray(self.workspace_max_ne, dtype=float)[:2].copy()
        if self.workspace_bbox_lla is not None:
            self.workspace_bbox_lla = {
                "min_lat": float(self.workspace_bbox_lla["min_lat"]),
                "max_lat": float(self.workspace_bbox_lla["max_lat"]),
                "min_lon": float(self.workspace_bbox_lla["min_lon"]),
                "max_lon": float(self.workspace_bbox_lla["max_lon"]),
            }
        if self.geo_origin_lla is not None:
            self.geo_origin_lla = np.asarray(self.geo_origin_lla, dtype=float)[:3].copy()

    @property
    def effective_margin_m(self) -> float:
        return max(
            0.0,
            float(self.formation_radius_m)
            + float(self.safety_margin_m)
            + float(self.tracking_error_margin_m),
        )


@dataclass
class AvoidancePlanResult:
    algorithm: str
    waypoints_neu: List[np.ndarray]
    valid: bool
    reason: str = ""
    total_distance_m: float = 0.0
    estimated_time_s: float = 0.0
    threat_exposure: float = 0.0
    min_threat_clearance_m: float = float("inf")
    threat_version: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.waypoints_neu = [np.asarray(point, dtype=float)[:3].copy() for point in self.waypoints_neu]

    def to_dict(self) -> Dict[str, Any]:
        clearance = self.min_threat_clearance_m
        if not np.isfinite(clearance):
            clearance = None
        return {
            "algorithm": self.algorithm,
            "valid": bool(self.valid),
            "reason": self.reason,
            "waypoints": [point.tolist() for point in self.waypoints_neu],
            "total_distance_m": float(self.total_distance_m),
            "estimated_time_s": float(self.estimated_time_s),
            "threat_exposure": float(self.threat_exposure),
            "min_threat_clearance_m": clearance,
            "threat_version": int(self.threat_version),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def invalid(cls, algorithm: str, reason: str, threat_version: int = 0) -> "AvoidancePlanResult":
        return cls(
            algorithm=algorithm,
            waypoints_neu=[],
            valid=False,
            reason=reason,
            threat_version=threat_version,
        )


def normalize_threats(items: Iterable[Dict[str, Any] | CylindricalThreatZone]) -> List[CylindricalThreatZone]:
    zones: List[CylindricalThreatZone] = []
    for item in items:
        if isinstance(item, CylindricalThreatZone):
            zones.append(item)
        elif isinstance(item, dict):
            zones.append(CylindricalThreatZone.from_mapping(item))
    return zones
