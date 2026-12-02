"""Planner registry for the cluster avoidance mission."""

from __future__ import annotations

from .base import AvoidancePathPlanner
from .dstar_lite import DStarLitePlanner
from .kinodynamic_rrt_star import KinodynamicRRTStarPlanner
from .maddpg_planner import MaddpgAvoidancePlanner
from .mappo_planner import MappoAvoidancePlanner
from .models import AvoidanceAlgorithm
from .tangent_graph import TangentGraphPlanner
from .weighted_astar import WeightedAStarPlanner


def create_avoidance_planner(name: str) -> AvoidancePathPlanner:
    """Build a planner with intentionally distinct path styles for Web demos.

    - Weighted A*: right-side jagged grid polyline (no shortcut smoothing)
    - Tangent Graph: left circular bow (tangents + standoff arc, dense samples)
    - Kinodynamic RRT*: serpentine multi-segment curve (large zigzag)
    - D* Lite: retained for YAML/backward compatibility (not Web primary trio)
    - MAPPO: learned fully-observable policy, falls back to Weighted A*
    """
    algorithm = AvoidanceAlgorithm.from_string(name)
    if algorithm == AvoidanceAlgorithm.DSTAR_LITE:
        return DStarLitePlanner(lateral_preference=1.0, lateral_weight_m=3.2, clearance_bonus_m=1.4)
    if algorithm == AvoidanceAlgorithm.TANGENT_GRAPH:
        return TangentGraphPlanner(
            arc_step_deg=5.0,
            extra_standoff_m=1600.0,
            side_preference=1.0,
            side_bias_per_m=0.55,
        )
    if algorithm == AvoidanceAlgorithm.KINODYNAMIC_RRT_STAR:
        return KinodynamicRRTStarPlanner(goal_bias=0.10, zigzag_amplitude_m=5200.0)
    if algorithm == AvoidanceAlgorithm.MAPPO:
        return MappoAvoidancePlanner()
    if algorithm == AvoidanceAlgorithm.MADDPG:
        return MaddpgAvoidancePlanner()
    return WeightedAStarPlanner(
        heuristic_weight=1.25,
        lateral_preference=-1.0,
        lateral_weight_m=5.5,
        enable_shortcut=False,
    )
