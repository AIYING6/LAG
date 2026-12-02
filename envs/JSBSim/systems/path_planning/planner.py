"""Path planning (adapted from CAC mission_planning/path_planner.py, reduced scope)."""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List, Optional, Tuple

import heapq
import numpy as np


class PathPlannerMode(IntEnum):
    DIRECT = 0
    THREAT_AVOIDANCE = 1
    OPTIMAL_TIME = 2
    OPTIMAL_FUEL = 3


@dataclass
class Waypoint:
    position: np.ndarray
    speed: float = 0.0
    altitude: float = 0.0
    radius: float = 500.0
    action: str = "flythrough"

    def __post_init__(self):
        self.position = np.asarray(self.position, dtype=float)
        if self.altitude == 0.0:
            self.altitude = float(self.position[2])


@dataclass
class PlannedPath:
    waypoints: List[Waypoint] = field(default_factory=list)
    total_distance: float = 0.0
    estimated_time: float = 0.0
    threat_exposure: float = 0.0
    is_valid: bool = True
    replan_needed: bool = False

    @property
    def current_waypoint(self) -> Optional[Waypoint]:
        return self.waypoints[0] if self.waypoints else None

    def advance(self) -> None:
        if self.waypoints:
            self.waypoints.pop(0)


@dataclass
class ThreatZone:
    center: np.ndarray
    radius: float
    threat_level: float = 1.0
    source_id: str = ""
    is_dynamic: bool = False
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(3))

    def __post_init__(self):
        self.center = np.asarray(self.center, dtype=float)
        self.velocity = np.asarray(self.velocity, dtype=float)

    def contains(self, point: np.ndarray, margin: float = 0.0) -> bool:
        return float(np.linalg.norm(point - self.center)) < (self.radius + margin)

    def distance_to(self, point: np.ndarray) -> float:
        return float(np.linalg.norm(point - self.center)) - self.radius


class PathPlanner:
    """A* path search with optional threat avoidance (CAC-aligned subset)."""

    def __init__(self, config: Optional[object] = None):
        self.config = config
        self._grid_resolution = float(getattr(config, "path_grid_resolution", 2000.0))
        self._max_iterations = int(getattr(config, "path_max_iterations", 5000))
        self._threat_margin = float(getattr(config, "path_threat_margin", 1000.0))
        self._distance_weight = float(getattr(config, "path_distance_weight", 1.0))
        self._threat_weight = float(getattr(config, "path_threat_weight", 5.0))
        self._altitude_change_weight = float(getattr(config, "path_altitude_weight", 0.5))
        self._heading_change_weight = float(getattr(config, "path_heading_weight", 0.3))
        self._smoothing_iterations = int(getattr(config, "path_smooth_iterations", 3))
        self._smoothing_factor = float(getattr(config, "path_smooth_factor", 0.3))
        self._replan_threat_threshold = float(getattr(config, "path_replan_threat_threshold", 0.7))
        self._waypoint_radius = float(getattr(config, "path_waypoint_radius", 500.0))
        self._mode = PathPlannerMode.THREAT_AVOIDANCE
        self._current_path: Optional[PlannedPath] = None
        self._threat_zones: List[ThreatZone] = []

    @property
    def current_path(self) -> Optional[PlannedPath]:
        return self._current_path

    @property
    def mode(self) -> PathPlannerMode:
        return self._mode

    @mode.setter
    def mode(self, value: PathPlannerMode) -> None:
        self._mode = value

    @classmethod
    def mode_from_string(cls, name: str) -> PathPlannerMode:
        if name is None:
            return PathPlannerMode.THREAT_AVOIDANCE
        key = str(name).lower().replace("-", "_")
        mapping = {
            "direct": PathPlannerMode.DIRECT,
            "threat_avoidance": PathPlannerMode.THREAT_AVOIDANCE,
            "optimal_time": PathPlannerMode.OPTIMAL_TIME,
            "optimal_fuel": PathPlannerMode.OPTIMAL_FUEL,
            "terrain_following": PathPlannerMode.THREAT_AVOIDANCE,
        }
        return mapping.get(key, PathPlannerMode.THREAT_AVOIDANCE)

    def set_threat_zones(self, zones: List[ThreatZone]) -> None:
        self._threat_zones = list(zones)

    def add_threat_zone(self, zone: ThreatZone) -> None:
        self._threat_zones.append(zone)

    def clear_threat_zones(self) -> None:
        self._threat_zones.clear()

    def update_threat_zones_from_situation(
        self,
        env,
        agent_uid: str,
        situation: Optional[Dict[str, Any]],
        default_radius: float = 15000.0,
    ) -> None:
        """Build dynamic threat zones from known hostile missiles and enemies."""
        dynamic: List[ThreatZone] = []
        if situation:
            for missile_id in situation.get("known_hostile_missiles", []) or []:
                missile = env._tempsims.get(missile_id)
                if missile is None or not getattr(missile, "is_alive", True):
                    continue
                dynamic.append(
                    ThreatZone(
                        center=missile.get_position().copy(),
                        radius=default_radius * 0.35,
                        threat_level=0.9,
                        source_id=missile_id,
                        is_dynamic=True,
                        velocity=missile.get_velocity().copy(),
                    )
                )
            nearest_uid = situation.get("nearest_enemy_uid")
            if nearest_uid and nearest_uid in env.agents:
                enemy = env.agents[nearest_uid]
                if enemy.is_alive:
                    dynamic.append(
                        ThreatZone(
                            center=enemy.get_position().copy(),
                            radius=default_radius * 0.5,
                            threat_level=0.6,
                            source_id=nearest_uid,
                            is_dynamic=True,
                            velocity=enemy.get_velocity().copy(),
                        )
                    )
        static = [zone for zone in self._threat_zones if not zone.is_dynamic]
        self._threat_zones = static + dynamic

    def plan(
        self,
        start: np.ndarray,
        goal: np.ndarray,
        current_velocity: Optional[np.ndarray] = None,
        constraints: Optional[Dict[str, Any]] = None,
    ) -> PlannedPath:
        start = np.asarray(start, dtype=float)
        goal = np.asarray(goal, dtype=float)
        if self._mode == PathPlannerMode.DIRECT:
            return self._plan_direct(start, goal)
        if self._mode == PathPlannerMode.OPTIMAL_TIME:
            return self._plan_optimal_time(start, goal, current_velocity, constraints)
        if self._mode == PathPlannerMode.OPTIMAL_FUEL:
            return self._plan_optimal_fuel(start, goal, current_velocity, constraints)
        return self._plan_threat_avoidance(start, goal, current_velocity, constraints)

    def _plan_direct(self, start: np.ndarray, goal: np.ndarray) -> PlannedPath:
        waypoints = [Waypoint(position=goal.copy(), radius=self._waypoint_radius)]
        distance = float(np.linalg.norm(goal - start))
        self._current_path = PlannedPath(
            waypoints=waypoints,
            total_distance=distance,
            estimated_time=distance / 250.0,
            threat_exposure=self._calculate_threat_exposure([start, goal]),
            is_valid=True,
        )
        return self._current_path

    def _plan_optimal_time(
        self,
        start: np.ndarray,
        goal: np.ndarray,
        current_velocity: Optional[np.ndarray],
        constraints: Optional[Dict[str, Any]],
    ) -> PlannedPath:
        max_speed = float((constraints or {}).get("max_speed", 340.0))
        original_threat_weight = self._threat_weight
        original_distance_weight = self._distance_weight
        self._threat_weight = original_threat_weight * 0.3
        self._distance_weight = original_distance_weight * 2.0
        try:
            path_points = self._astar_search(start, goal, current_velocity)
        finally:
            self._threat_weight = original_threat_weight
            self._distance_weight = original_distance_weight
        if path_points is None or len(path_points) < 2:
            return self._plan_direct(start, goal)
        smoothed = self._smooth_path_aggressive(path_points)
        waypoints = self._points_to_waypoints(
            smoothed,
            {"speed": max_speed, "waypoint_radius": max(self._waypoint_radius, 800.0)},
        )
        total_distance = self._calculate_path_distance(smoothed)
        threat_exposure = self._calculate_threat_exposure(smoothed)
        self._current_path = PlannedPath(
            waypoints=waypoints,
            total_distance=total_distance,
            estimated_time=total_distance / max(max_speed, 1.0),
            threat_exposure=threat_exposure,
            is_valid=True,
            replan_needed=False,
        )
        return self._current_path

    def _plan_optimal_fuel(
        self,
        start: np.ndarray,
        goal: np.ndarray,
        current_velocity: Optional[np.ndarray],
        constraints: Optional[Dict[str, Any]],
    ) -> PlannedPath:
        cruise_speed = float((constraints or {}).get("cruise_speed", 220.0))
        cruise_altitude = float((constraints or {}).get("cruise_altitude", 8000.0))
        original_altitude_weight = self._altitude_change_weight
        original_heading_weight = self._heading_change_weight
        original_threat_weight = self._threat_weight
        self._altitude_change_weight = original_altitude_weight * 5.0
        self._heading_change_weight = original_heading_weight * 3.0
        self._threat_weight = original_threat_weight * 0.5
        try:
            path_points = self._plan_fuel_efficient_profile(
                start,
                goal,
                cruise_altitude,
                current_velocity,
            )
        finally:
            self._altitude_change_weight = original_altitude_weight
            self._heading_change_weight = original_heading_weight
            self._threat_weight = original_threat_weight
        if path_points is None or len(path_points) < 2:
            return self._plan_direct(start, goal)
        smoothed = self._smooth_path(path_points)
        waypoints = self._points_to_waypoints(
            smoothed,
            {"speed": cruise_speed, "waypoint_radius": max(self._waypoint_radius, 600.0)},
        )
        total_distance = self._calculate_path_distance(smoothed)
        threat_exposure = self._calculate_threat_exposure(smoothed)
        self._current_path = PlannedPath(
            waypoints=waypoints,
            total_distance=total_distance,
            estimated_time=total_distance / max(cruise_speed, 1.0),
            threat_exposure=threat_exposure,
            is_valid=True,
            replan_needed=False,
        )
        return self._current_path

    def _plan_fuel_efficient_profile(
        self,
        start: np.ndarray,
        goal: np.ndarray,
        cruise_altitude: float,
        current_velocity: Optional[np.ndarray],
    ) -> Optional[List[np.ndarray]]:
        distance = float(np.linalg.norm(goal[:2] - start[:2]))
        climb_angle_rad = np.radians(3.0)
        path_points = [start.copy()]

        if start[2] < cruise_altitude - 500.0:
            climb_distance = (cruise_altitude - start[2]) / np.tan(climb_angle_rad)
            climb_distance = min(climb_distance, distance * 0.3)
            if climb_distance > 1000.0:
                direction = goal[:2] - start[:2]
                dir_norm = float(np.linalg.norm(direction))
                if dir_norm > 1.0:
                    direction = direction / dir_norm
                    climb_point = start.copy()
                    climb_point[:2] = start[:2] + direction * climb_distance
                    climb_point[2] = cruise_altitude
                    path_points.append(climb_point)

        cruise_start = path_points[-1].copy()
        cruise_goal = goal.copy()
        if goal[2] < cruise_altitude - 500.0:
            descent_distance = (cruise_altitude - goal[2]) / np.tan(climb_angle_rad)
            descent_distance = min(descent_distance, distance * 0.3)
            if descent_distance > 1000.0:
                direction = cruise_start[:2] - goal[:2]
                dir_norm = float(np.linalg.norm(direction))
                if dir_norm > 1.0:
                    direction = direction / dir_norm
                    descent_start = goal.copy()
                    descent_start[:2] = goal[:2] + direction * descent_distance
                    descent_start[2] = cruise_altitude
                    cruise_goal = descent_start

        if float(np.linalg.norm(cruise_goal - cruise_start)) > self._grid_resolution:
            cruise_path = self._astar_search(cruise_start, cruise_goal, current_velocity)
            if cruise_path:
                path_points.extend(cruise_path[1:])

        if not np.allclose(cruise_goal, goal, atol=100.0):
            path_points.append(cruise_goal.copy())
        path_points.append(goal.copy())
        return path_points if len(path_points) >= 2 else None

    def _smooth_path_aggressive(self, path: List[np.ndarray]) -> List[np.ndarray]:
        if len(path) <= 2:
            return path
        smoothed = self._smooth_path(path)
        result = [smoothed[0]]
        index = 0
        while index < len(smoothed) - 1:
            best_index = index + 1
            for candidate in range(len(smoothed) - 1, index + 1, -1):
                if self._line_clear(smoothed[index], smoothed[candidate]):
                    best_index = candidate
                    break
            result.append(smoothed[best_index])
            index = best_index
        return result

    def _plan_threat_avoidance(
        self,
        start: np.ndarray,
        goal: np.ndarray,
        current_velocity: Optional[np.ndarray],
        constraints: Optional[Dict[str, Any]],
    ) -> PlannedPath:
        path_points = self._astar_search(start, goal, current_velocity)
        if path_points is None or len(path_points) < 2:
            return self._plan_direct(start, goal)
        smoothed = self._smooth_path(path_points)
        waypoints = self._points_to_waypoints(smoothed, constraints)
        total_distance = self._calculate_path_distance(smoothed)
        threat_exposure = self._calculate_threat_exposure(smoothed)
        avg_speed = float((constraints or {}).get("speed", 250.0))
        self._current_path = PlannedPath(
            waypoints=waypoints,
            total_distance=total_distance,
            estimated_time=total_distance / max(avg_speed, 1.0),
            threat_exposure=threat_exposure,
            is_valid=True,
            replan_needed=False,
        )
        return self._current_path

    def _astar_search(
        self,
        start: np.ndarray,
        goal: np.ndarray,
        current_velocity: Optional[np.ndarray],
    ) -> Optional[List[np.ndarray]]:
        min_bound = np.minimum(start, goal) - self._grid_resolution * 10
        max_bound = np.maximum(start, goal) + self._grid_resolution * 10
        start_grid = self._to_grid(start, min_bound)
        goal_grid = self._to_grid(goal, min_bound)

        if current_velocity is not None and np.linalg.norm(current_velocity[:2]) > 1.0:
            initial_heading = float(np.arctan2(current_velocity[1], current_velocity[0]))
        else:
            initial_heading = None

        open_set: List[Tuple[float, int, Tuple]] = []
        counter = 0
        start_node = (tuple(start_grid), 0.0, initial_heading)
        heapq.heappush(open_set, (0.0, counter, start_node))
        came_from: Dict[Tuple, Tuple] = {}
        g_score: Dict[Tuple, float] = {tuple(start_grid): 0.0}

        directions = [
            np.array([dx, dy, dz])
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for dz in (-1, 0, 1)
            if not (dx == 0 and dy == 0 and dz == 0)
        ]

        iterations = 0
        while open_set and iterations < self._max_iterations:
            iterations += 1
            _, _, current_node = heapq.heappop(open_set)
            current_grid, _, prev_heading = current_node
            current_grid_arr = np.array(current_grid)
            if np.allclose(current_grid_arr, goal_grid, atol=1):
                return self._reconstruct_path(came_from, current_grid, start_grid, min_bound)

            current_pos = self._to_world(current_grid_arr, min_bound)
            for direction in directions:
                neighbor_grid = current_grid_arr + direction
                neighbor_pos = self._to_world(neighbor_grid, min_bound)
                if not self._in_bounds(neighbor_pos, min_bound, max_bound):
                    continue
                if self._in_threat_zone(neighbor_pos):
                    continue
                move_cost = self._calculate_move_cost(current_pos, neighbor_pos, goal, prev_heading)
                tentative_g = g_score.get(current_grid, float("inf")) + move_cost
                neighbor_key = tuple(neighbor_grid)
                if tentative_g < g_score.get(neighbor_key, float("inf")):
                    came_from[neighbor_key] = current_grid
                    g_score[neighbor_key] = tentative_g
                    h = float(np.linalg.norm(neighbor_pos - goal)) * self._distance_weight
                    delta = neighbor_pos[:2] - current_pos[:2]
                    if float(np.linalg.norm(delta)) > 0.1:
                        new_heading = float(np.arctan2(delta[1], delta[0]))
                    else:
                        new_heading = prev_heading
                    counter += 1
                    heapq.heappush(open_set, (tentative_g + h, counter, (neighbor_key, tentative_g, new_heading)))
        return None

    def _to_grid(self, pos: np.ndarray, min_bound: np.ndarray) -> np.ndarray:
        return np.round((pos - min_bound) / self._grid_resolution).astype(int)

    def _to_world(self, grid: np.ndarray, min_bound: np.ndarray) -> np.ndarray:
        return min_bound + grid * self._grid_resolution

    def _in_bounds(self, pos: np.ndarray, min_b: np.ndarray, max_b: np.ndarray) -> bool:
        return bool(np.all(pos >= min_b) and np.all(pos <= max_b))

    def _in_threat_zone(self, pos: np.ndarray) -> bool:
        return any(zone.contains(pos, self._threat_margin) for zone in self._threat_zones)

    def _get_threat_cost(self, pos: np.ndarray) -> float:
        total_cost = 0.0
        for zone in self._threat_zones:
            dist = zone.distance_to(pos)
            if dist < 0:
                total_cost += 1000.0 * zone.threat_level
            elif dist < self._threat_margin * 2:
                factor = 1.0 - (dist / (self._threat_margin * 2))
                total_cost += factor * zone.threat_level * 100.0
        return total_cost * self._threat_weight

    def _calculate_move_cost(
        self,
        from_pos: np.ndarray,
        to_pos: np.ndarray,
        goal: np.ndarray,
        prev_heading: Optional[float],
    ) -> float:
        dist = float(np.linalg.norm(to_pos - from_pos))
        distance_cost = dist * self._distance_weight
        threat_cost = self._get_threat_cost(to_pos)
        altitude_cost = abs(to_pos[2] - from_pos[2]) * self._altitude_change_weight
        heading_cost = 0.0
        if prev_heading is not None:
            delta = to_pos[:2] - from_pos[:2]
            if float(np.linalg.norm(delta)) > 0.1:
                new_heading = float(np.arctan2(delta[1], delta[0]))
                heading_diff = abs(new_heading - prev_heading)
                if heading_diff > np.pi:
                    heading_diff = 2 * np.pi - heading_diff
                heading_cost = heading_diff * self._heading_change_weight * 100.0
        return distance_cost + threat_cost + altitude_cost + heading_cost

    def _reconstruct_path(
        self,
        came_from: Dict,
        current: Tuple,
        start_grid: np.ndarray,
        min_bound: np.ndarray,
    ) -> List[np.ndarray]:
        path = [self._to_world(np.array(current), min_bound)]
        while current in came_from:
            current = came_from[current]
            path.append(self._to_world(np.array(current), min_bound))
        path.reverse()
        return path

    def _smooth_path(self, path: List[np.ndarray]) -> List[np.ndarray]:
        if len(path) <= 2:
            return path
        smoothed = [point.copy() for point in path]
        for _ in range(self._smoothing_iterations):
            new_smoothed = [smoothed[0].copy()]
            for i in range(1, len(smoothed) - 1):
                if self._line_clear(smoothed[i - 1], smoothed[i + 1]):
                    new_pos = (1 - self._smoothing_factor) * smoothed[i] + \
                        self._smoothing_factor * 0.5 * (smoothed[i - 1] + smoothed[i + 1])
                    new_smoothed.append(new_pos)
                else:
                    new_smoothed.append(smoothed[i].copy())
            new_smoothed.append(smoothed[-1].copy())
            smoothed = new_smoothed
        return self._remove_redundant_points(smoothed)

    def _line_clear(self, p1: np.ndarray, p2: np.ndarray, samples: int = 10) -> bool:
        for i in range(samples + 1):
            t = i / samples
            point = (1 - t) * p1 + t * p2
            if self._in_threat_zone(point):
                return False
        return True

    def _remove_redundant_points(self, path: List[np.ndarray], tolerance: float = 0.01) -> List[np.ndarray]:
        if len(path) <= 2:
            return path
        result = [path[0]]
        for i in range(1, len(path) - 1):
            v1 = path[i] - path[i - 1]
            v2 = path[i + 1] - path[i]
            n1 = float(np.linalg.norm(v1))
            n2 = float(np.linalg.norm(v2))
            if n1 < 0.1 or n2 < 0.1:
                continue
            cos_angle = float(np.dot(v1, v2) / (n1 * n2))
            if cos_angle < 1.0 - tolerance:
                result.append(path[i])
        result.append(path[-1])
        return result

    def _points_to_waypoints(
        self,
        points: List[np.ndarray],
        constraints: Optional[Dict[str, Any]],
    ) -> List[Waypoint]:
        speed = float((constraints or {}).get("speed", 0.0))
        radius = float((constraints or {}).get("waypoint_radius", self._waypoint_radius))
        waypoints = []
        for i, point in enumerate(points[1:], 1):
            action = "flythrough" if i < len(points) - 1 else "loiter"
            waypoints.append(
                Waypoint(position=point.copy(), speed=speed, altitude=float(point[2]), radius=radius, action=action)
            )
        return waypoints

    def _calculate_path_distance(self, points: List[np.ndarray]) -> float:
        total = 0.0
        for i in range(1, len(points)):
            total += float(np.linalg.norm(points[i] - points[i - 1]))
        return total

    def _calculate_threat_exposure(self, points: List[np.ndarray]) -> float:
        if not points or not self._threat_zones:
            return 0.0
        total_exposure = 0.0
        total_distance = 0.0
        for i in range(1, len(points)):
            p1, p2 = points[i - 1], points[i]
            segment_dist = float(np.linalg.norm(p2 - p1))
            samples = max(int(segment_dist / 500), 5)
            segment_exposure = 0.0
            for j in range(samples):
                t = j / samples
                point = (1 - t) * p1 + t * p2
                for zone in self._threat_zones:
                    dist = zone.distance_to(point)
                    if dist < 0:
                        segment_exposure += 1.0
                    elif dist < zone.radius:
                        segment_exposure += 1.0 - (dist / zone.radius)
            total_exposure += (segment_exposure / samples) * segment_dist
            total_distance += segment_dist
        if total_distance > 0:
            return min(1.0, total_exposure / total_distance)
        return 0.0

    def check_replan_needed(self, current_pos: np.ndarray) -> bool:
        if self._current_path is None or not self._current_path.waypoints:
            return False
        remaining_points = [current_pos] + [wp.position for wp in self._current_path.waypoints]
        new_exposure = self._calculate_threat_exposure(remaining_points)
        if new_exposure > self._replan_threat_threshold:
            self._current_path.replan_needed = True
            return True
        return False

    def sync_waypoint(self, agent) -> Optional[np.ndarray]:
        """Advance path when within radius; return current mission waypoint."""
        if self._current_path is None or not self._current_path.waypoints:
            return None
        pos = agent.get_position()
        current_wp = self._current_path.current_waypoint
        if current_wp is None:
            return None
        dist = float(np.linalg.norm(current_wp.position - pos))
        if dist < current_wp.radius:
            self._current_path.advance()
            current_wp = self._current_path.current_waypoint
            if current_wp is None:
                return None
        return current_wp.position.copy()

    def reset(self) -> None:
        self._current_path = None

    def get_state_dict(self) -> Dict[str, Any]:
        path_info: Dict[str, Any] = {}
        if self._current_path is not None:
            path_info = {
                "waypoint_count": len(self._current_path.waypoints),
                "total_distance": self._current_path.total_distance,
                "estimated_time": self._current_path.estimated_time,
                "threat_exposure": self._current_path.threat_exposure,
                "is_valid": self._current_path.is_valid,
                "replan_needed": self._current_path.replan_needed,
            }
        return {
            "mode": self._mode.name,
            "threat_zone_count": len(self._threat_zones),
            "path": path_info,
        }
