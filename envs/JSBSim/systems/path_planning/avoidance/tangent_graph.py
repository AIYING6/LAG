"""Circle-tangent graph planner: straight external tangents + hugging arcs."""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .base import AvoidancePathPlanner
from .geometry import (
    endpoint_blocking_zones,
    path_in_workspace,
    point_in_workspace,
    segment_is_safe,
    validate_workspace_endpoints,
)
from .models import AvoidancePlanRequest, AvoidancePlanResult, CylindricalThreatZone

# Keepout = zone.radius + margin. Path radius is larger so arc chords stay outside keepout.
_OUTWARD_EPS_M = 2.0
_ARC_STEP_DEG = 8.0
_MERGE_ANGLE_DEG = 2.5


@dataclass
class _Circle:
    center: np.ndarray
    keepout_radius_m: float
    path_radius_m: float
    zone_index: int


@dataclass
class _Node:
    node_id: int
    kind: str  # start | goal | touch
    position: np.ndarray
    circle_index: Optional[int] = None
    angle_rad: Optional[float] = None


@dataclass
class _Edge:
    target: int
    cost: float
    points: List[np.ndarray] = field(default_factory=list)


class TangentGraphPlanner(AvoidancePathPlanner):
    """Plan via external bitangents and circular arcs around inflated threats."""

    algorithm_name = "tangent_graph"

    def __init__(
        self,
        *,
        arc_step_deg: float = _ARC_STEP_DEG,
        extra_standoff_m: float = 0.0,
        # Positive → prefer left of start→goal (opposite of Weighted A* right bias).
        side_preference: float = 1.0,
        side_bias_per_m: float = 0.35,
    ) -> None:
        self.arc_step_deg = max(float(arc_step_deg), 4.0)
        self.extra_standoff_m = max(float(extra_standoff_m), 0.0)
        self.side_preference = float(side_preference)
        self.side_bias_per_m = max(float(side_bias_per_m), 0.0)

    def plan(self, request: AvoidancePlanRequest) -> AvoidancePlanResult:
        workspace_reason = validate_workspace_endpoints(request)
        if workspace_reason:
            return AvoidancePlanResult.invalid(self.algorithm_name, workspace_reason, request.threat_version)

        start = np.asarray(request.start_neu, dtype=float)[:3].copy()
        goal = np.asarray(request.goal_neu, dtype=float)[:3].copy()
        alt = float(0.5 * (start[2] + goal[2]))
        margin = float(request.effective_margin_m)

        endpoint_zones = endpoint_blocking_zones(request.threat_zones)
        for zone in endpoint_zones:
            if zone.contains(start, margin):
                hard = zone.contains(start, 0.0)
                return AvoidancePlanResult.invalid(
                    self.algorithm_name,
                    f"start_inside_threat:{zone.source_id}:{'hard' if hard else 'margin'}",
                    request.threat_version,
                )
            if zone.contains(goal, margin):
                hard = zone.contains(goal, 0.0)
                return AvoidancePlanResult.invalid(
                    self.algorithm_name,
                    f"goal_inside_threat:{zone.source_id}:{'hard' if hard else 'margin'}",
                    request.threat_version,
                )

        if self._polyline_ok(request, [start, goal]):
            return self._finalize(
                request,
                [start, goal],
                metadata={"iterations": 0, "edge_count": 1, "style": "direct"},
            )

        circles = self._inflated_circles(request, request.threat_zones, margin)
        if not circles:
            return AvoidancePlanResult.invalid(
                self.algorithm_name,
                "no_safe_tangent_path",
                request.threat_version,
            )

        nodes: List[_Node] = [
            _Node(0, "start", start),
            _Node(1, "goal", goal),
        ]
        adjacency: Dict[int, List[_Edge]] = {0: [], 1: []}

        # Touch nodes keyed by (circle_index, angle_bucket).
        touch_index: Dict[Tuple[int, int], int] = {}

        def ensure_touch(circle_index: int, touch_ne: np.ndarray) -> Optional[int]:
            circle = circles[circle_index]
            vec = np.asarray(touch_ne, dtype=float)[:2] - circle.center
            if float(np.linalg.norm(vec)) < 1.0e-6:
                return None
            angle = float(math.atan2(vec[1], vec[0]))
            bucket = int(round(math.degrees(angle) / _MERGE_ANGLE_DEG))
            key = (circle_index, bucket)
            existing = touch_index.get(key)
            if existing is not None:
                return existing
            # Place on path radius (outside keepout so chords/tangents stay safe).
            outward = circle.center + circle.path_radius_m * np.array(
                [math.cos(angle), math.sin(angle)], dtype=float
            )
            pos = np.array([outward[0], outward[1], alt], dtype=float)
            if not point_in_workspace(pos, request):
                return None
            if any(zone.contains(pos, margin) for zone in request.threat_zones):
                return None
            node_id = len(nodes)
            nodes.append(
                _Node(
                    node_id=node_id,
                    kind="touch",
                    position=pos,
                    circle_index=circle_index,
                    angle_rad=angle,
                )
            )
            adjacency[node_id] = []
            touch_index[key] = node_id
            return node_id

        def add_straight(a: int, b: int) -> None:
            if a == b:
                return
            pa = nodes[a].position
            pb = nodes[b].position
            if not self._polyline_ok(request, [pa, pb]):
                return
            pts = [pa.copy(), pb.copy()]
            cost = float(np.linalg.norm(pb[:2] - pa[:2])) + self._side_bias_cost(pts, start, goal)
            adjacency[a].append(_Edge(b, cost, pts))
            adjacency[b].append(_Edge(a, cost, list(reversed([p.copy() for p in pts]))))

        # Point ↔ circle external tangents (to path radius).
        for circle_index, circle in enumerate(circles):
            for point_node, point_xy in ((0, start[:2]), (1, goal[:2])):
                for touch in self._point_circle_tangents(point_xy, circle.center, circle.path_radius_m):
                    touch_id = ensure_touch(circle_index, touch)
                    if touch_id is None:
                        continue
                    add_straight(point_node, touch_id)

        # Circle ↔ circle external tangents.
        for i in range(len(circles)):
            for j in range(i + 1, len(circles)):
                for t1, t2 in self._circle_circle_external(
                    circles[i].center,
                    circles[i].path_radius_m,
                    circles[j].center,
                    circles[j].path_radius_m,
                ):
                    a = ensure_touch(i, t1)
                    b = ensure_touch(j, t2)
                    if a is None or b is None:
                        continue
                    add_straight(a, b)

        # Arc edges between touch points on the same circle.
        by_circle: Dict[int, List[int]] = {}
        for node in nodes:
            if node.kind == "touch" and node.circle_index is not None:
                by_circle.setdefault(node.circle_index, []).append(node.node_id)

        for circle_index, member_ids in by_circle.items():
            if len(member_ids) < 2:
                continue
            circle = circles[circle_index]
            for idx_a in range(len(member_ids)):
                for idx_b in range(idx_a + 1, len(member_ids)):
                    a = member_ids[idx_a]
                    b = member_ids[idx_b]
                    self._add_arc_edges(
                        request,
                        nodes,
                        adjacency,
                        circle,
                        a,
                        b,
                        alt=alt,
                    )

        path_ids, edge_points, iterations = self._dijkstra(adjacency, start_id=0, goal_id=1)
        if not path_ids or not edge_points:
            return AvoidancePlanResult.invalid(
                self.algorithm_name,
                "no_safe_tangent_path",
                request.threat_version,
            )

        return self._finalize(
            request,
            edge_points,
            metadata={
                "iterations": int(iterations),
                "node_count": len(nodes),
                "edge_count": sum(len(edges) for edges in adjacency.values()) // 2,
                "style": "tangent_graph",
                "hop_count": max(len(path_ids) - 1, 0),
            },
        )

    def _add_arc_edges(
        self,
        request: AvoidancePlanRequest,
        nodes: Sequence[_Node],
        adjacency: Dict[int, List[_Edge]],
        circle: _Circle,
        a: int,
        b: int,
        *,
        alt: float,
    ) -> None:
        angle_a = nodes[a].angle_rad
        angle_b = nodes[b].angle_rad
        if angle_a is None or angle_b is None:
            return
        candidates: List[Tuple[float, List[np.ndarray]]] = []
        for ccw in (True, False):
            points = self._sample_arc(
                circle.center,
                circle.path_radius_m,
                angle_a,
                angle_b,
                ccw=ccw,
                alt=alt,
            )
            if len(points) < 2:
                continue
            if not self._polyline_ok(request, points):
                continue
            cost = 0.0
            for i in range(1, len(points)):
                cost += float(np.linalg.norm(points[i][:2] - points[i - 1][:2]))
            candidates.append((cost, points))
        if not candidates:
            return
        # Prefer short arc, then preferred side (large left bow vs A* right triangle).
        scored = [
            (
                cost + self._side_bias_cost(points, nodes[0].position, nodes[1].position),
                cost,
                points,
            )
            for cost, points in candidates
        ]
        _biased, cost, points = min(scored, key=lambda item: item[0])
        biased_cost = cost + self._side_bias_cost(points, nodes[0].position, nodes[1].position)
        adjacency[a].append(_Edge(b, biased_cost, [p.copy() for p in points]))
        adjacency[b].append(_Edge(a, biased_cost, list(reversed([p.copy() for p in points]))))

    def _polyline_ok(self, request: AvoidancePlanRequest, points: Sequence[np.ndarray]) -> bool:
        if len(points) < 2:
            return False
        if not path_in_workspace(points, request):
            return False
        for index in range(1, len(points)):
            if not segment_is_safe(
                points[index - 1],
                points[index],
                request.threat_zones,
                request.effective_margin_m,
            ):
                return False
        return True

    def _inflated_circles(
        self,
        request: AvoidancePlanRequest,
        zones: Sequence[CylindricalThreatZone],
        margin_m: float,
    ) -> List[_Circle]:
        from .geometry import workspace_bounds

        circles: List[_Circle] = []
        half_step = math.radians(self.arc_step_deg) * 0.5
        denom = max(math.cos(half_step), 1.0e-3)
        ws = workspace_bounds(request)
        for index, zone in enumerate(zones):
            keepout = float(zone.radius_m) + max(float(margin_m), 0.0)
            if keepout <= 1.0:
                continue
            standoff = self.extra_standoff_m
            if ws is not None:
                # Clamp so the bow still fits the purple operational box.
                ws_min, ws_max = ws
                half_span = 0.5 * min(
                    float(ws_max[0] - ws_min[0]),
                    float(ws_max[1] - ws_min[1]),
                )
                standoff = min(standoff, max(half_span - keepout - 250.0, 150.0))
            path_radius = keepout / denom + _OUTWARD_EPS_M + standoff
            circles.append(
                _Circle(
                    center=np.asarray(zone.center_ne, dtype=float)[:2].copy(),
                    keepout_radius_m=keepout,
                    path_radius_m=path_radius,
                    zone_index=index,
                )
            )
        return circles

    def _side_bias_cost(
        self,
        points: Sequence[np.ndarray],
        start_neu: np.ndarray,
        goal_neu: np.ndarray,
    ) -> float:
        if self.side_bias_per_m <= 1.0e-9 or abs(self.side_preference) < 1.0e-9 or len(points) < 2:
            return 0.0
        from .geometry import mean_signed_lateral_offset_m

        lateral = mean_signed_lateral_offset_m(points, start_neu, goal_neu)
        # Prefer side_preference sign; penalize the opposite flank.
        if lateral * self.side_preference >= 0.0:
            return 0.0
        return abs(lateral) * self.side_bias_per_m

    @staticmethod
    def _point_circle_tangents(
        point_xy: np.ndarray,
        center_xy: np.ndarray,
        radius_m: float,
    ) -> List[np.ndarray]:
        p = np.asarray(point_xy, dtype=float)[:2]
        c = np.asarray(center_xy, dtype=float)[:2]
        delta = c - p
        dist = float(np.linalg.norm(delta))
        if dist <= radius_m + 1.0e-6:
            return []
        length_sq = dist * dist
        tangent_len = math.sqrt(max(length_sq - radius_m * radius_m, 0.0))
        touches: List[np.ndarray] = []
        for sign in (-1.0, 1.0):
            touch = np.array(
                [
                    p[0] + (tangent_len * tangent_len * delta[0] - sign * radius_m * tangent_len * delta[1])
                    / length_sq,
                    p[1] + (tangent_len * tangent_len * delta[1] + sign * radius_m * tangent_len * delta[0])
                    / length_sq,
                ],
                dtype=float,
            )
            touches.append(touch)
        return touches

    @classmethod
    def _circle_circle_external(
        cls,
        c1: np.ndarray,
        r1: float,
        c2: np.ndarray,
        r2: float,
    ) -> List[Tuple[np.ndarray, np.ndarray]]:
        center1 = np.asarray(c1, dtype=float)[:2]
        center2 = np.asarray(c2, dtype=float)[:2]
        dist = float(np.linalg.norm(center2 - center1))
        if dist < 1.0e-6:
            return []
        # Separate or nested without room for external tangents.
        if dist < abs(r1 - r2) + 1.0e-6:
            return []

        pairs: List[Tuple[np.ndarray, np.ndarray]] = []
        if abs(r1 - r2) < 1.0e-6:
            direction = (center2 - center1) / dist
            normal = np.array([-direction[1], direction[0]], dtype=float)
            for sign in (-1.0, 1.0):
                t1 = center1 + sign * r1 * normal
                t2 = center2 + sign * r2 * normal
                pairs.append((t1, t2))
            return pairs

        # Homothety: tangents from smaller center to circle of radius |r_big - r_small|.
        if r1 >= r2:
            big_c, big_r, small_c, small_r = center1, r1, center2, r2
            swap = False
        else:
            big_c, big_r, small_c, small_r = center2, r2, center1, r1
            swap = True
        reduced = big_r - small_r
        if reduced <= 1.0e-6:
            return pairs
        for touch_reduced in cls._point_circle_tangents(small_c, big_c, reduced):
            normal = touch_reduced - big_c
            norm = float(np.linalg.norm(normal))
            if norm < 1.0e-9:
                continue
            normal = normal / norm
            t_big = big_c + big_r * normal
            t_small = small_c + small_r * normal
            if swap:
                pairs.append((t_small.copy(), t_big.copy()))
            else:
                pairs.append((t_big.copy(), t_small.copy()))
        return pairs

    def _sample_arc(
        self,
        center: np.ndarray,
        radius_m: float,
        angle_a: float,
        angle_b: float,
        *,
        ccw: bool,
        alt: float,
    ) -> List[np.ndarray]:
        start = float(angle_a)
        end = float(angle_b)
        if ccw:
            while end <= start:
                end += 2.0 * math.pi
            span = end - start
        else:
            while end >= start:
                end -= 2.0 * math.pi
            span = start - end
        if span < 1.0e-6 or span > (2.0 * math.pi - 1.0e-6):
            return []
        step = math.radians(self.arc_step_deg)
        count = max(int(math.ceil(span / step)), 1)
        points: List[np.ndarray] = []
        for index in range(count + 1):
            t = index / count
            angle = start + t * (end - start) if ccw else start - t * (start - end)
            points.append(
                np.array(
                    [
                        center[0] + radius_m * math.cos(angle),
                        center[1] + radius_m * math.sin(angle),
                        alt,
                    ],
                    dtype=float,
                )
            )
        return points

    @staticmethod
    def _dijkstra(
        adjacency: Dict[int, List[_Edge]],
        *,
        start_id: int,
        goal_id: int,
    ) -> Tuple[List[int], List[np.ndarray], int]:
        dist: Dict[int, float] = {start_id: 0.0}
        prev: Dict[int, Tuple[int, _Edge]] = {}
        heap: List[Tuple[float, int]] = [(0.0, start_id)]
        iterations = 0
        while heap:
            cost, node = heapq.heappop(heap)
            iterations += 1
            if cost > dist.get(node, float("inf")):
                continue
            if node == goal_id:
                break
            for edge in adjacency.get(node, []):
                next_cost = cost + edge.cost
                if next_cost + 1.0e-9 < dist.get(edge.target, float("inf")):
                    dist[edge.target] = next_cost
                    prev[edge.target] = (node, edge)
                    heapq.heappush(heap, (next_cost, edge.target))

        if goal_id not in prev and start_id != goal_id:
            return [], [], iterations

        # Reconstruct node chain and concatenate edge polylines.
        chain = [goal_id]
        cursor = goal_id
        while cursor != start_id:
            parent, _edge = prev[cursor]
            chain.append(parent)
            cursor = parent
        chain.reverse()

        points: List[np.ndarray] = []
        for index in range(1, len(chain)):
            parent_id, edge = prev[chain[index]]
            if parent_id != chain[index - 1]:
                return [], [], iterations
            segment = edge.points
            if not segment:
                return [], [], iterations
            if not points:
                points.extend(p.copy() for p in segment)
            else:
                points.extend(p.copy() for p in segment[1:])
        return chain, points, iterations
