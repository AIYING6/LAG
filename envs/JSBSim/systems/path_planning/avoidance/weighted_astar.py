"""Weighted A* baseline for static or slowly changing cylindrical threats."""

from __future__ import annotations

import heapq
from typing import Dict, List, Optional, Tuple

import numpy as np

from .base import AvoidancePathPlanner
from .geometry import (
    bounds_are_valid,
    endpoint_blocking_zones,
    escape_point_outside_threats,
    interpolate_altitude,
    intersect_bounds_with_workspace,
    lateral_preference_cost,
    mean_signed_lateral_offset_m,
    path_in_workspace,
    point_in_workspace,
    segment_is_safe,
    shortcut_smooth,
    validate_workspace_endpoints,
    wrap_pi,
)
from .models import AvoidancePlanRequest, AvoidancePlanResult
from dataclasses import replace

GridCell = Tuple[int, int]


class WeightedAStarPlanner(AvoidancePathPlanner):
    algorithm_name = "weighted_astar"

    def __init__(
        self,
        heuristic_weight: float = 1.15,
        *,
        # Negative → prefer right of start→goal (visually distinct from tangent left bow).
        lateral_preference: float = -1.0,
        lateral_weight_m: float = 2.8,
        # Web demos keep grid corners so the polyline does not look like a smooth arc.
        enable_shortcut: bool = True,
    ) -> None:
        self.heuristic_weight = max(float(heuristic_weight), 1.0)
        self.lateral_preference = float(lateral_preference)
        self.lateral_weight_m = max(float(lateral_weight_m), 0.0)
        self.enable_shortcut = bool(enable_shortcut)

    def plan(self, request: AvoidancePlanRequest) -> AvoidancePlanResult:
        workspace_reason = validate_workspace_endpoints(request)
        if workspace_reason:
            return AvoidancePlanResult.invalid(self.algorithm_name, workspace_reason, request.threat_version)
        escaped_start = False
        plan_request = request
        # Escape start from ALL keep-outs (incl. dynamic). Goal hard-fail stays static-only
        # so a moving hunter over the goal does not abort planning.
        start_zones = list(request.threat_zones)
        blocking_start = next(
            (zone for zone in start_zones if zone.contains(request.start_neu, request.effective_margin_m)),
            None,
        )
        if blocking_start is not None:
            escape = escape_point_outside_threats(
                request.start_neu,
                start_zones,
                request.effective_margin_m,
                goal_neu=request.goal_neu,
            )
            if (escape is None or not point_in_workspace(escape, request)) and not bool(
                getattr(blocking_start, "is_dynamic", False)
            ):
                hard = blocking_start.contains(request.start_neu, 0.0)
                return AvoidancePlanResult.invalid(
                    self.algorithm_name,
                    f"start_inside_threat:{blocking_start.source_id}:{'hard' if hard else 'margin'}",
                    request.threat_version,
                )
            if escape is not None and point_in_workspace(escape, request):
                # Do not prepend the in-threat pose: that segment always fails safety
                # checks. Guide from the escape ring; aircraft will leave the cylinder.
                escaped_start = True
                plan_request = replace(request, start_neu=escape.copy())
            elif bool(getattr(blocking_start, "is_dynamic", False)):
                # Cannot escape a dynamic bubble inside the workspace: drop only the
                # dynamic zones covering start so finalize does not path_intersects_threat.
                filtered = [
                    zone
                    for zone in start_zones
                    if not (
                        bool(getattr(zone, "is_dynamic", False))
                        and zone.contains(request.start_neu, request.effective_margin_m)
                    )
                ]
                plan_request = replace(request, threat_zones=filtered)

        blocking_goal = next(
            (
                zone
                for zone in endpoint_blocking_zones(plan_request.threat_zones)
                if zone.contains(plan_request.goal_neu, plan_request.effective_margin_m)
            ),
            None,
        )
        if blocking_goal is not None:
            hard = blocking_goal.contains(plan_request.goal_neu, 0.0)
            return AvoidancePlanResult.invalid(
                self.algorithm_name,
                f"goal_inside_threat:{blocking_goal.source_id}:{'hard' if hard else 'margin'}",
                plan_request.threat_version,
            )
        if segment_is_safe(
            plan_request.start_neu,
            plan_request.goal_neu,
            plan_request.threat_zones,
            plan_request.effective_margin_m,
        ):
            return self._finalize(
                plan_request,
                [plan_request.start_neu, plan_request.goal_neu],
                metadata={"iterations": 0, "escaped_start_threat": escaped_start},
            )

        resolution = plan_request.grid_resolution_m
        min_ne, max_ne = self._bounds(plan_request)
        if not bounds_are_valid(min_ne, max_ne):
            return AvoidancePlanResult.invalid(
                self.algorithm_name,
                "no_safe_path_in_workspace",
                plan_request.threat_version,
            )
        start = self._to_grid(plan_request.start_neu[:2], min_ne, resolution)
        goal = self._to_grid(plan_request.goal_neu[:2], min_ne, resolution)

        open_heap: List[Tuple[float, int, GridCell]] = []
        counter = 0
        g_score: Dict[GridCell, float] = {start: 0.0}
        came_from: Dict[GridCell, GridCell] = {}
        incoming_heading: Dict[GridCell, float] = {start: float(plan_request.start_heading_rad)}
        heapq.heappush(open_heap, (0.0, counter, start))
        closed: set[GridCell] = set()
        iterations = 0

        directions = [
            (-1, -1), (-1, 0), (-1, 1),
            (0, -1),             (0, 1),
            (1, -1),  (1, 0),   (1, 1),
        ]

        while open_heap and iterations < plan_request.max_iterations:
            iterations += 1
            _, _, current = heapq.heappop(open_heap)
            if current in closed:
                continue
            closed.add(current)
            if current == goal:
                points_2d = self._reconstruct(came_from, current, min_ne, resolution)
                points_3d = interpolate_altitude(
                    points_2d, plan_request.start_neu[2], plan_request.goal_neu[2]
                )
                points_3d[0] = plan_request.start_neu.copy()
                points_3d[-1] = plan_request.goal_neu.copy()
                # Skip shortcut smoothing on fast runtime replans (high max_iterations = quality plan).
                use_shortcut = self.enable_shortcut and int(plan_request.max_iterations) > 5000
                if use_shortcut:
                    smoothed = shortcut_smooth(
                        points_3d,
                        plan_request.threat_zones,
                        plan_request.effective_margin_m,
                        request=plan_request,
                    )
                    if not path_in_workspace(smoothed, plan_request):
                        smoothed = points_3d
                else:
                    smoothed = points_3d
                return self._finalize(
                    plan_request,
                    smoothed,
                    metadata={
                        "iterations": iterations,
                        "expanded_nodes": len(closed),
                        "detour_side": "right" if self.lateral_preference < 0 else "left",
                        "style": "grid_polyline",
                        "shortcut": bool(use_shortcut),
                        "escaped_start_threat": escaped_start,
                        "mean_lateral_m": mean_signed_lateral_offset_m(
                            smoothed, plan_request.start_neu, plan_request.goal_neu
                        ),
                    },
                )

            current_world_2d = self._to_world(current, min_ne, resolution)
            current_alt = self._altitude_at(current_world_2d, plan_request)
            current_point = np.array([current_world_2d[0], current_world_2d[1], current_alt], dtype=float)
            previous_heading = incoming_heading.get(current, plan_request.start_heading_rad)

            for dx, dy in directions:
                neighbor = (current[0] + dx, current[1] + dy)
                neighbor_world_2d = self._to_world(neighbor, min_ne, resolution)
                if not self._within(neighbor_world_2d, min_ne, max_ne):
                    continue
                neighbor_alt = self._altitude_at(neighbor_world_2d, plan_request)
                neighbor_point = np.array([neighbor_world_2d[0], neighbor_world_2d[1], neighbor_alt], dtype=float)
                if not point_in_workspace(neighbor_point, plan_request):
                    continue
                if any(
                    zone.contains(neighbor_point, plan_request.effective_margin_m)
                    for zone in plan_request.threat_zones
                ):
                    continue
                if not segment_is_safe(
                    current_point,
                    neighbor_point,
                    plan_request.threat_zones,
                    plan_request.effective_margin_m,
                    sample_spacing_m=max(resolution / 5.0, 100.0),
                ):
                    continue
                if not path_in_workspace(
                    [current_point, neighbor_point],
                    plan_request,
                    sample_spacing_m=max(resolution / 5.0, 100.0),
                ):
                    continue

                move_distance = float(np.linalg.norm(neighbor_point - current_point))
                new_heading = float(np.arctan2(dy, dx))
                heading_change = abs(wrap_pi(new_heading - previous_heading))
                proximity_cost = self._proximity_cost(neighbor_point, plan_request)
                side_cost = lateral_preference_cost(
                    neighbor_point,
                    plan_request,
                    preference=self.lateral_preference,
                    weight_m=self.lateral_weight_m * plan_request.grid_resolution_m,
                )
                tentative = (
                    g_score[current]
                    + move_distance
                    + plan_request.min_turn_radius_m * 0.20 * heading_change
                    + proximity_cost
                    + side_cost
                )
                if tentative >= g_score.get(neighbor, float("inf")):
                    continue
                came_from[neighbor] = current
                incoming_heading[neighbor] = new_heading
                g_score[neighbor] = tentative
                heuristic = float(np.linalg.norm(neighbor_world_2d - plan_request.goal_neu[:2]))
                counter += 1
                heapq.heappush(
                    open_heap,
                    (tentative + self.heuristic_weight * heuristic, counter, neighbor),
                )

        reason = (
            "no_safe_path_in_workspace"
            if plan_request.workspace_min_ne is not None
            else "no_safe_path"
        )
        return AvoidancePlanResult.invalid(self.algorithm_name, reason, plan_request.threat_version)

    def _bounds(self, request: AvoidancePlanRequest) -> tuple[np.ndarray, np.ndarray]:
        points = [request.start_neu[:2], request.goal_neu[:2]]
        for zone in request.threat_zones:
            extent = zone.radius_m + request.effective_margin_m + request.planning_padding_m * 0.25
            points.extend([zone.center_ne - extent, zone.center_ne + extent])
        stacked = np.asarray(points, dtype=float)
        padding = max(request.planning_padding_m, request.grid_resolution_m * 4.0)
        minimum = np.min(stacked, axis=0) - padding
        maximum = np.max(stacked, axis=0) + padding
        return intersect_bounds_with_workspace(minimum, maximum, request)

    @staticmethod
    def _to_grid(point_ne: np.ndarray, minimum_ne: np.ndarray, resolution: float) -> GridCell:
        raw = np.rint((np.asarray(point_ne, dtype=float) - minimum_ne) / resolution).astype(int)
        return int(raw[0]), int(raw[1])

    @staticmethod
    def _to_world(cell: GridCell, minimum_ne: np.ndarray, resolution: float) -> np.ndarray:
        return minimum_ne + np.asarray(cell, dtype=float) * resolution

    @staticmethod
    def _within(point_ne: np.ndarray, minimum_ne: np.ndarray, maximum_ne: np.ndarray) -> bool:
        return bool(np.all(point_ne >= minimum_ne) and np.all(point_ne <= maximum_ne))

    @staticmethod
    def _reconstruct(
        came_from: Dict[GridCell, GridCell],
        current: GridCell,
        minimum_ne: np.ndarray,
        resolution: float,
    ) -> List[np.ndarray]:
        cells = [current]
        while current in came_from:
            current = came_from[current]
            cells.append(current)
        cells.reverse()
        return [WeightedAStarPlanner._to_world(cell, minimum_ne, resolution) for cell in cells]

    @staticmethod
    def _altitude_at(point_ne: np.ndarray, request: AvoidancePlanRequest) -> float:
        total = float(np.linalg.norm(request.goal_neu[:2] - request.start_neu[:2]))
        if total <= 1.0:
            return float(request.goal_neu[2])
        progress = float(np.linalg.norm(point_ne - request.start_neu[:2]) / total)
        progress = float(np.clip(progress, 0.0, 1.0))
        return float((1.0 - progress) * request.start_neu[2] + progress * request.goal_neu[2])

    @staticmethod
    def _proximity_cost(point: np.ndarray, request: AvoidancePlanRequest) -> float:
        cost = 0.0
        influence = max(request.grid_resolution_m * 4.0, 2000.0)
        for zone in request.threat_zones:
            clearance = zone.clearance_m(point, request.effective_margin_m)
            if clearance <= 0.0:
                return 1.0e12
            if clearance < influence:
                cost += zone.threat_level * (influence - clearance) / influence * request.grid_resolution_m * 5.0
        return float(cost)
