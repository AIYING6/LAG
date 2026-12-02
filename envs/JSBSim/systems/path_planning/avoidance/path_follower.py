"""Look-ahead path following with optional rail-track for cluster_avoidance jets."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .geometry import (
    apply_body_offset,
    formation_slot_offset,
    point_at_arc_length,
    polyline_length,
    project_onto_polyline,
    wrap_pi,
)


class ClusterPathFollower:
    def __init__(
        self,
        *,
        lookahead_time_s: float = 6.0,
        min_lookahead_m: float = 700.0,
        max_lookahead_m: float = 3000.0,
        corner_angle_deg: float = 25.0,
        corner_post_m: float = 250.0,
    ) -> None:
        self.lookahead_time_s = max(float(lookahead_time_s), 0.5)
        self.min_lookahead_m = max(float(min_lookahead_m), 50.0)
        self.max_lookahead_m = max(float(max_lookahead_m), self.min_lookahead_m)
        self.corner_angle_deg = max(float(corner_angle_deg), 1.0)
        self.corner_post_m = max(float(corner_post_m), 50.0)
        self._last_targets: Dict[str, np.ndarray] = {}
        self._diagnostics: Dict[str, Any] = {}

    def reset(self) -> None:
        self._last_targets.clear()
        self._diagnostics = {}

    @property
    def diagnostics(self) -> Dict[str, Any]:
        return dict(self._diagnostics)

    def update(
        self,
        env,
        path_points: Sequence[np.ndarray],
        *,
        formation_type: str,
        spacing_m: float,
        member_uids: Optional[Sequence[str]] = None,
    ) -> Dict[str, List[float]]:
        """Guide a planning group along ``path_points``.

        When ``member_uids`` is set, only those agents follow this path and slot
        order is preserved (leader should be first). Otherwise all alive ego
        aircraft are guided (legacy whole-fleet behaviour).
        """
        if member_uids is None:
            candidate_uids = [str(uid) for uid in (getattr(env, "ego_ids", []) or [])]
            preserve_order = False
        else:
            candidate_uids = [str(uid) for uid in member_uids]
            preserve_order = True

        alive = []
        for uid in candidate_uids:
            agent = env.agents.get(uid)
            if agent is None or not getattr(agent, "is_alive", True):
                continue
            # Single-aircraft inject_comm_loss: leave that jet on its own RTB
            # waypoint; do not overwrite with the shared penetration path.
            if getattr(agent, "_comm_loss_rtb", False) or getattr(agent, "_comm_forced_down", False):
                continue
            alive.append((uid, agent))
        if not preserve_order:
            alive.sort(key=lambda item: item[0])
        if not alive or len(path_points) < 2:
            self._diagnostics = {}
            return {}

        leader_uid, leader = alive[0]
        del leader_uid
        leader_pos = np.asarray(leader.get_position(), dtype=float)
        leader_vel = np.asarray(leader.get_velocity(), dtype=float)
        speed = max(float(np.linalg.norm(leader_vel[:2])), 80.0)
        base_lookahead = float(
            np.clip(speed * self.lookahead_time_s, self.min_lookahead_m, self.max_lookahead_m)
        )
        progress, _, projected = project_onto_polyline(leader_pos, path_points)
        path_length = polyline_length(path_points)
        applied_lookahead, corner_info = self._adaptive_lookahead(
            path_points,
            progress=progress,
            base_lookahead_m=base_lookahead,
        )
        center_target, tangent = point_at_arc_length(
            path_points,
            min(progress + applied_lookahead, path_length),
        )
        cross_track = float(np.linalg.norm(leader_pos[:2] - projected[:2]))
        route = [np.asarray(point, dtype=float).copy() for point in path_points]

        targets: Dict[str, List[float]] = {}
        for index, (uid, agent) in enumerate(alive):
            offset = formation_slot_offset(index, formation_type, spacing_m)
            target = apply_body_offset(center_target, tangent, offset)
            agent.mission_waypoint = target.copy()
            # Rail-follow in stabilize_jet_patrol_state; soft N/E cruise fights corners.
            agent._force_polyline_track = True
            prev_route = getattr(agent, "_polyline_route", None)
            route_changed = (
                prev_route is None
                or len(prev_route) != len(route)
                or float(np.linalg.norm(np.asarray(prev_route[-1])[:2] - route[-1][:2])) > 5.0
                or float(np.linalg.norm(np.asarray(prev_route[0])[:2] - route[0][:2])) > 5.0
            )
            agent._polyline_route = route
            agent._polyline_formation_rel = offset.copy()
            agent._polyline_s_leader = None if agent is leader else leader
            if route_changed and agent is leader:
                agent._polyline_s = None
            agent._avoidance_path_target = target.copy()
            self._last_targets[uid] = target.copy()
            targets[uid] = target.tolist()

        self._diagnostics = {
            "cross_track_error_m": cross_track,
            "progress_m": float(progress),
            "path_length_m": float(path_length),
            "completion_ratio": float(progress / path_length) if path_length > 1.0e-6 else 0.0,
            "base_lookahead_m": float(base_lookahead),
            "applied_lookahead_m": float(applied_lookahead),
            "turn_angle_deg": float(corner_info.get("turn_angle_deg", 0.0)),
            "next_turn_deg": float(corner_info.get("turn_angle_deg", 0.0)),
            "distance_to_corner_m": float(corner_info.get("distance_to_corner_m", float("inf"))),
            "corner_guard_active": bool(corner_info.get("corner_guard_active", False)),
            "member_count": len(alive),
        }
        return targets

    def _adaptive_lookahead(
        self,
        path_points: Sequence[np.ndarray],
        *,
        progress: float,
        base_lookahead_m: float,
    ) -> Tuple[float, Dict[str, Any]]:
        """Shrink lookahead near sharp polyline corners to reduce corner-cutting."""
        vertices = self._vertex_arc_lengths(path_points)
        info: Dict[str, Any] = {
            "turn_angle_deg": 0.0,
            "distance_to_corner_m": float("inf"),
            "corner_guard_active": False,
        }
        applied = float(base_lookahead_m)
        if len(vertices) < 3:
            return applied, info

        for index in range(1, len(path_points) - 1):
            vertex_s = vertices[index]
            distance_to_corner = vertex_s - progress
            if distance_to_corner < -1.0:
                continue
            if distance_to_corner > base_lookahead_m:
                break

            turn_deg = self._turn_angle_deg(path_points[index - 1], path_points[index], path_points[index + 1])
            if turn_deg < self.corner_angle_deg:
                continue

            # Larger bends keep the aim point closer to the corner.
            post = self.corner_post_m * float(np.clip(1.0 - (turn_deg - self.corner_angle_deg) / 90.0, 0.25, 1.0))
            clamped = max(distance_to_corner + post, self.min_lookahead_m * 0.35)
            if clamped < applied:
                applied = clamped
                info = {
                    "turn_angle_deg": float(turn_deg),
                    "distance_to_corner_m": float(max(distance_to_corner, 0.0)),
                    "corner_guard_active": True,
                }
        return float(applied), info

    @staticmethod
    def _vertex_arc_lengths(path_points: Sequence[np.ndarray]) -> List[float]:
        lengths = [0.0]
        travelled = 0.0
        for index in range(1, len(path_points)):
            travelled += float(np.linalg.norm(np.asarray(path_points[index]) - np.asarray(path_points[index - 1])))
            lengths.append(travelled)
        return lengths

    @staticmethod
    def _turn_angle_deg(prev_point, vertex, next_point) -> float:
        a = np.asarray(vertex, dtype=float)[:2] - np.asarray(prev_point, dtype=float)[:2]
        b = np.asarray(next_point, dtype=float)[:2] - np.asarray(vertex, dtype=float)[:2]
        na = float(np.linalg.norm(a))
        nb = float(np.linalg.norm(b))
        if na < 1.0e-6 or nb < 1.0e-6:
            return 0.0
        heading_in = float(np.arctan2(a[1], a[0]))
        heading_out = float(np.arctan2(b[1], b[0]))
        return abs(float(np.degrees(wrap_pi(heading_out - heading_in))))

    @property
    def last_targets(self) -> Dict[str, np.ndarray]:
        return {uid: point.copy() for uid, point in self._last_targets.items()}
