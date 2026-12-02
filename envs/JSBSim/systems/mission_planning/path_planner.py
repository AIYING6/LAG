"""
路径规划模块

提供基于威胁规避的路径规划算法。
支持:
- A* 路径搜索
- 威胁区域规避
- 动态路径更新
- 航点平滑
"""

from typing import List, Optional, Dict, Any, Tuple, TYPE_CHECKING
from dataclasses import dataclass, field
from enum import IntEnum
import numpy as np
import heapq

if TYPE_CHECKING:
    from ...core.simulator import AircraftSimulator


class PathPlannerMode(IntEnum):
    """路径规划模式"""
    DIRECT = 0          # 直飞（无规划）
    THREAT_AVOIDANCE = 1  # 威胁规避
    TERRAIN_FOLLOWING = 2  # 地形跟随（预留）
    OPTIMAL_TIME = 3      # 最短时间
    OPTIMAL_FUEL = 4      # 最省油（预留）


@dataclass
class Waypoint:
    """航点"""
    position: np.ndarray       # 世界坐标 [x, y, z]
    speed: float = 0.0         # 期望速度 (m/s)，0表示不限制
    altitude: float = 0.0      # 期望高度 (m)，0表示使用position中的z
    radius: float = 500.0      # 到达半径 (m)
    action: str = "flythrough"  # 到达动作: flythrough/orbit/loiter
    
    def __post_init__(self):
        self.position = np.asarray(self.position, dtype=float)
        if self.altitude == 0.0:
            self.altitude = self.position[2]


@dataclass
class PlannedPath:
    """规划的路径"""
    waypoints: List[Waypoint] = field(default_factory=list)
    total_distance: float = 0.0
    estimated_time: float = 0.0
    threat_exposure: float = 0.0    # 威胁暴露度 (0-1)
    is_valid: bool = True
    replan_needed: bool = False
    
    def __len__(self):
        return len(self.waypoints)
    
    @property
    def current_waypoint(self) -> Optional[Waypoint]:
        """当前航点"""
        return self.waypoints[0] if self.waypoints else None
    
    def advance(self):
        """前进到下一航点"""
        if self.waypoints:
            self.waypoints.pop(0)


@dataclass 
class ThreatZone:
    """威胁区域"""
    center: np.ndarray          # 中心位置
    radius: float               # 半径 (m)
    threat_level: float = 1.0   # 威胁等级 (0-1)
    source_id: str = ""         # 威胁源ID
    is_dynamic: bool = False    # 是否动态威胁
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(3))
    
    def __post_init__(self):
        self.center = np.asarray(self.center, dtype=float)
        self.velocity = np.asarray(self.velocity, dtype=float)
    
    def get_position_at(self, dt: float) -> np.ndarray:
        """获取未来某时刻的位置"""
        if self.is_dynamic:
            return self.center + self.velocity * dt
        return self.center
    
    def contains(self, point: np.ndarray, margin: float = 0.0) -> bool:
        """检查点是否在威胁区域内"""
        dist = np.linalg.norm(point - self.center)
        return dist < (self.radius + margin)
    
    def distance_to(self, point: np.ndarray) -> float:
        """到威胁边界的距离（负数表示在内部）"""
        dist = np.linalg.norm(point - self.center)
        return dist - self.radius


class PathPlanner:
    """
    路径规划器
    
    功能：
    1. A* 网格搜索生成路径
    2. 威胁区域规避
    3. 路径平滑
    4. 动态重规划
    """
    
    def __init__(self, config: Optional[object] = None):
        """
        初始化路径规划器
        
        Args:
            config: 配置对象
        """
        self.config = config
        
        # 规划参数
        self._grid_resolution: float = getattr(config, 'path_grid_resolution', 2000.0)  # 网格分辨率(m)
        self._max_iterations: int = getattr(config, 'path_max_iterations', 5000)
        self._threat_margin: float = getattr(config, 'path_threat_margin', 1000.0)      # 威胁规避余量(m)
        self._altitude_layers: int = getattr(config, 'path_altitude_layers', 3)         # 高度层数
        self._altitude_step: float = getattr(config, 'path_altitude_step', 1000.0)      # 高度步长(m)
        
        # 代价权重
        self._distance_weight: float = getattr(config, 'path_distance_weight', 1.0)
        self._threat_weight: float = getattr(config, 'path_threat_weight', 5.0)
        self._altitude_change_weight: float = getattr(config, 'path_altitude_weight', 0.5)
        self._heading_change_weight: float = getattr(config, 'path_heading_weight', 0.3)
        
        # 平滑参数
        self._smoothing_iterations: int = getattr(config, 'path_smooth_iterations', 3)
        self._smoothing_factor: float = getattr(config, 'path_smooth_factor', 0.3)
        
        # 重规划阈值
        self._replan_threat_threshold: float = getattr(config, 'path_replan_threat_threshold', 0.7)
        self._replan_distance_threshold: float = getattr(config, 'path_replan_distance_threshold', 5000.0)
        
        # 当前规划
        self._current_path: Optional[PlannedPath] = None
        self._threat_zones: List[ThreatZone] = []
        
        # 规划模式
        self._mode: PathPlannerMode = PathPlannerMode.THREAT_AVOIDANCE
    
    @property
    def current_path(self) -> Optional[PlannedPath]:
        """当前路径"""
        return self._current_path
    
    @property
    def mode(self) -> PathPlannerMode:
        """规划模式"""
        return self._mode
    
    @mode.setter
    def mode(self, value: PathPlannerMode):
        self._mode = value
    
    def set_threat_zones(self, zones: List[ThreatZone]):
        """设置威胁区域"""
        self._threat_zones = zones
    
    def add_threat_zone(self, zone: ThreatZone):
        """添加威胁区域"""
        self._threat_zones.append(zone)
    
    def clear_threat_zones(self):
        """清空威胁区域"""
        self._threat_zones.clear()
    
    def update_threat_zones_from_situation(self, 
                                           situation_manager,
                                           default_radius: float = 15000.0):
        """
        从态势感知更新威胁区域
        
        Args:
            situation_manager: SituationAwarenessManager
            default_radius: 默认威胁半径
        """
        self._threat_zones.clear()
        
        if situation_manager is None:
            return
        
        for threat in getattr(situation_manager, 'threats', []):
            target = threat.get('target')
            if target is None:
                continue
            
            score = float(threat.get('score', 0.0))
            if score < 0.2:
                continue
            
            position = target.get_position() if hasattr(target, 'get_position') else None
            velocity = target.get_velocity() if hasattr(target, 'get_velocity') else np.zeros(3)
            
            if position is None:
                continue
            
            # 根据威胁等级调整半径
            radius = default_radius * (0.5 + score)
            
            zone = ThreatZone(
                center=position,
                radius=radius,
                threat_level=score,
                source_id=threat.get('target_id', ''),
                is_dynamic=True,
                velocity=velocity
            )
            self._threat_zones.append(zone)
    
    def plan(self, 
             start: np.ndarray,
             goal: np.ndarray,
             current_velocity: Optional[np.ndarray] = None,
             constraints: Optional[Dict] = None) -> PlannedPath:
        """
        规划路径
        
        Args:
            start: 起点位置
            goal: 目标位置
            current_velocity: 当前速度（用于初始航向）
            constraints: 约束条件
            
        Returns:
            PlannedPath: 规划的路径
        """
        start = np.asarray(start, dtype=float)
        goal = np.asarray(goal, dtype=float)
        
        # 根据模式选择规划算法
        if self._mode == PathPlannerMode.DIRECT:
            return self._plan_direct(start, goal)
        elif self._mode == PathPlannerMode.TERRAIN_FOLLOWING:
            return self._plan_terrain_following(start, goal, current_velocity, constraints)
        elif self._mode == PathPlannerMode.OPTIMAL_TIME:
            return self._plan_optimal_time(start, goal, current_velocity, constraints)
        elif self._mode == PathPlannerMode.OPTIMAL_FUEL:
            return self._plan_optimal_fuel(start, goal, current_velocity, constraints)
        
        # 默认：威胁规避模式
        return self._plan_threat_avoidance(start, goal, current_velocity, constraints)
    
    def _plan_threat_avoidance(self, start: np.ndarray, goal: np.ndarray,
                                current_velocity: Optional[np.ndarray] = None,
                                constraints: Optional[Dict] = None) -> PlannedPath:
        """
        威胁规避路径规划（默认模式）
        """
        # A* 搜索
        path_points = self._astar_search(start, goal, current_velocity)
        
        if path_points is None or len(path_points) < 2:
            # 搜索失败，返回直飞路径
            return self._plan_direct(start, goal)
        
        # 路径平滑
        smoothed = self._smooth_path(path_points)
        
        # 转换为航点
        waypoints = self._points_to_waypoints(smoothed, constraints)
        
        # 计算路径统计
        total_distance = self._calculate_path_distance(smoothed)
        threat_exposure = self._calculate_threat_exposure(smoothed)
        
        avg_speed = constraints.get('speed', 250.0) if constraints else 250.0
        estimated_time = total_distance / max(avg_speed, 1.0)
        
        self._current_path = PlannedPath(
            waypoints=waypoints,
            total_distance=total_distance,
            estimated_time=estimated_time,
            threat_exposure=threat_exposure,
            is_valid=True,
            replan_needed=False
        )
        
        return self._current_path
    
    def _plan_direct(self, start: np.ndarray, goal: np.ndarray) -> PlannedPath:
        """直飞路径"""
        waypoints = [
            Waypoint(position=goal.copy(), radius=500.0)
        ]
        distance = float(np.linalg.norm(goal - start))
        
        return PlannedPath(
            waypoints=waypoints,
            total_distance=distance,
            estimated_time=distance / 250.0,
            threat_exposure=self._calculate_threat_exposure([start, goal]),
            is_valid=True
        )

    def _plan_terrain_following(self, start: np.ndarray, goal: np.ndarray,
                                 current_velocity: Optional[np.ndarray] = None,
                                 constraints: Optional[Dict] = None) -> PlannedPath:
        """
        地形跟随路径规划
        
        特点:
        - 使用低高度飞行以利用地形遮蔽
        - 限制高度变化
        - 在威胁规避基础上增加高度约束
        - 保持一定 AGL (Above Ground Level)
        """
        # 获取地形跟随高度参数
        terrain_altitude = float(getattr(self.config, 'terrain_following_altitude', 500.0))
        max_altitude = float(getattr(self.config, 'terrain_max_altitude', 2000.0))
        
        # 临时保存原始权重
        original_altitude_weight = self._altitude_change_weight
        
        # 增加高度变化代价，鼓励低高度飞行
        self._altitude_change_weight = original_altitude_weight * 3.0
        
        # 调整目标高度到地形跟随高度
        terrain_goal = goal.copy()
        terrain_goal[2] = min(goal[2], max_altitude)
        
        # 调整起点高度（如果需要）
        terrain_start = start.copy()
        if terrain_start[2] > max_altitude:
            # 添加下降航点
            descent_point = terrain_start.copy()
            descent_point[2] = terrain_altitude
        
        # 使用 A* 搜索，限制高度层
        path_points = self._astar_search_terrain(start, terrain_goal, current_velocity, 
                                                   terrain_altitude, max_altitude)
        
        # 恢复原始权重
        self._altitude_change_weight = original_altitude_weight
        
        if path_points is None or len(path_points) < 2:
            return self._plan_direct(start, goal)
        
        # 路径平滑
        smoothed = self._smooth_path(path_points)
        
        # 转换为航点
        waypoints = self._points_to_waypoints(smoothed, constraints)
        
        # 计算路径统计
        total_distance = self._calculate_path_distance(smoothed)
        threat_exposure = self._calculate_threat_exposure(smoothed)
        
        avg_speed = constraints.get('speed', 200.0) if constraints else 200.0  # 低空速度较慢
        estimated_time = total_distance / max(avg_speed, 1.0)
        
        self._current_path = PlannedPath(
            waypoints=waypoints,
            total_distance=total_distance,
            estimated_time=estimated_time,
            threat_exposure=threat_exposure,
            is_valid=True,
            replan_needed=False
        )
        
        return self._current_path

    def _astar_search_terrain(self, start: np.ndarray, goal: np.ndarray,
                               current_velocity: Optional[np.ndarray] = None,
                               target_altitude: float = 500.0,
                               max_altitude: float = 2000.0) -> Optional[List[np.ndarray]]:
        """
        地形跟随 A* 搜索
        
        限制高度层，鼓励低空飞行。
        """
        # 计算搜索边界
        min_bound = np.minimum(start, goal) - self._grid_resolution * 10
        min_bound[2] = max(min_bound[2], 100.0)  # 最低高度限制
        max_bound = np.maximum(start, goal) + self._grid_resolution * 10
        max_bound[2] = min(max_bound[2], max_altitude)  # 最高高度限制
        
        # 使用标准 A* 搜索，但高度层受限
        start_grid = self._to_grid(start, min_bound)
        goal_grid = self._to_grid(goal, min_bound)
        
        # 初始航向
        if current_velocity is not None:
            speed = np.linalg.norm(current_velocity[:2])
            if speed > 1:
                initial_heading = np.arctan2(current_velocity[1], current_velocity[0])
            else:
                initial_heading = None
        else:
            initial_heading = None
        
        # A* 数据结构（添加计数器作为 tie-breaker，避免节点元组比较 TypeError）
        astar_counter = 0
        open_set = []
        start_node = (tuple(start_grid), 0.0, initial_heading)
        heapq.heappush(open_set, (0.0, astar_counter, start_node))
        
        came_from: Dict[Tuple, Tuple] = {}
        g_score: Dict[Tuple, float] = {tuple(start_grid): 0.0}
        
        # 邻居方向（8向水平 + 2向垂直，限制垂直移动）
        directions = []
        for dx in [-1, 0, 1]:
            for dy in [-1, 0, 1]:
                for dz in [-1, 0, 1]:
                    if dx == 0 and dy == 0 and dz == 0:
                        continue
                    # 限制垂直移动：优先水平
                    if dz != 0 and (dx != 0 or dy != 0):
                        continue  # 不同时水平和垂直移动
                    directions.append(np.array([dx, dy, dz]))
        
        iterations = 0
        max_iterations = self._max_iterations
        
        while open_set and iterations < max_iterations:
            iterations += 1
            
            _, _, current_node = heapq.heappop(open_set)
            current_grid, _, prev_heading = current_node
            current_grid = np.array(current_grid)
            
            # 到达目标
            if np.allclose(current_grid, goal_grid, atol=1):
                return self._reconstruct_path(came_from, tuple(current_grid), start_grid, min_bound)
            
            current_pos = self._to_world(current_grid, min_bound)
            
            for direction in directions:
                neighbor_grid = current_grid + direction
                neighbor_pos = self._to_world(neighbor_grid, min_bound)
                
                # 边界检查
                if not self._in_bounds(neighbor_pos, min_bound, max_bound):
                    continue
                
                # 高度限制检查
                if neighbor_pos[2] < 100.0 or neighbor_pos[2] > max_altitude:
                    continue
                
                # 威胁区域检查
                if self._in_threat_zone(neighbor_pos):
                    continue
                
                # 计算代价（增加高于目标高度的惩罚）
                move_cost = self._calculate_move_cost(
                    current_pos, neighbor_pos, goal, prev_heading
                )
                
                # 高度偏离惩罚
                altitude_deviation = abs(neighbor_pos[2] - target_altitude)
                altitude_penalty = (altitude_deviation / 1000.0) * 50.0
                move_cost += altitude_penalty
                
                tentative_g = g_score.get(tuple(current_grid), float('inf')) + move_cost
                
                neighbor_key = tuple(neighbor_grid)
                if tentative_g < g_score.get(neighbor_key, float('inf')):
                    came_from[neighbor_key] = tuple(current_grid)
                    g_score[neighbor_key] = tentative_g
                    
                    h = np.linalg.norm(neighbor_pos - goal) * self._distance_weight
                    f = tentative_g + h
                    
                    delta = neighbor_pos[:2] - current_pos[:2]
                    if np.linalg.norm(delta) > 0.1:
                        new_heading = np.arctan2(delta[1], delta[0])
                    else:
                        new_heading = prev_heading
                    
                    new_node = (neighbor_key, tentative_g, new_heading)
                    astar_counter += 1
                    heapq.heappush(open_set, (f, astar_counter, new_node))
        
        return None

    def _plan_optimal_time(self, start: np.ndarray, goal: np.ndarray,
                            current_velocity: Optional[np.ndarray] = None,
                            constraints: Optional[Dict] = None) -> PlannedPath:
        """
        最短时间路径规划
        
        特点:
        - 最小化飞行时间
        - 考虑速度约束
        - 权衡威胁暴露与时间
        - 可能选择更直接的路线
        """
        max_speed = constraints.get('max_speed', 340.0) if constraints else 340.0  # 接近音速
        
        # 临时调整权重：减少威胁权重，增加距离权重
        original_threat_weight = self._threat_weight
        original_distance_weight = self._distance_weight
        
        self._threat_weight = original_threat_weight * 0.3  # 降低威胁规避优先级
        self._distance_weight = original_distance_weight * 2.0  # 增加距离优先级
        
        # 使用标准 A* 搜索
        path_points = self._astar_search(start, goal, current_velocity)
        
        # 恢复权重
        self._threat_weight = original_threat_weight
        self._distance_weight = original_distance_weight
        
        if path_points is None or len(path_points) < 2:
            return self._plan_direct(start, goal)
        
        # 激进平滑（减少航点）
        smoothed = self._smooth_path_aggressive(path_points)
        
        # 转换为航点（使用高速）
        waypoints = self._points_to_waypoints(smoothed, {'speed': max_speed, 'waypoint_radius': 800.0})
        
        # 计算路径统计
        total_distance = self._calculate_path_distance(smoothed)
        threat_exposure = self._calculate_threat_exposure(smoothed)
        estimated_time = total_distance / max(max_speed, 1.0)
        
        self._current_path = PlannedPath(
            waypoints=waypoints,
            total_distance=total_distance,
            estimated_time=estimated_time,
            threat_exposure=threat_exposure,
            is_valid=True,
            replan_needed=False
        )
        
        return self._current_path

    def _smooth_path_aggressive(self, path: List[np.ndarray]) -> List[np.ndarray]:
        """
        激进路径平滑
        
        尽可能减少航点数量，适用于最短时间模式。
        """
        if len(path) <= 2:
            return path
        
        # 首先进行标准平滑
        smoothed = self._smooth_path(path)
        
        # 然后尝试直线连接，跳过中间点
        result = [smoothed[0]]
        i = 0
        
        while i < len(smoothed) - 1:
            # 尝试跳过尽可能多的点
            best_j = i + 1
            for j in range(len(smoothed) - 1, i + 1, -1):
                if self._line_clear(smoothed[i], smoothed[j]):
                    best_j = j
                    break
            
            result.append(smoothed[best_j])
            i = best_j
        
        return result

    def _plan_optimal_fuel(self, start: np.ndarray, goal: np.ndarray,
                            current_velocity: Optional[np.ndarray] = None,
                            constraints: Optional[Dict] = None) -> PlannedPath:
        """
        最省油路径规划
        
        特点:
        - 优先使用巡航高度和巡航速度
        - 最小化高度变化
        - 避免剧烈机动
        - 优化爬升/下降剖面
        """
        cruise_speed = constraints.get('cruise_speed', 220.0) if constraints else 220.0
        cruise_altitude = constraints.get('cruise_altitude', 8000.0) if constraints else 8000.0
        
        # 临时调整权重：增加高度和航向变化代价
        original_altitude_weight = self._altitude_change_weight
        original_heading_weight = self._heading_change_weight
        original_threat_weight = self._threat_weight
        
        self._altitude_change_weight = original_altitude_weight * 5.0  # 大幅增加高度变化代价
        self._heading_change_weight = original_heading_weight * 3.0   # 增加航向变化代价
        self._threat_weight = original_threat_weight * 0.5           # 降低威胁规避优先级
        
        # 计算最优高度剖面
        path_points = self._plan_fuel_efficient_profile(start, goal, cruise_altitude, current_velocity)
        
        # 恢复权重
        self._altitude_change_weight = original_altitude_weight
        self._heading_change_weight = original_heading_weight
        self._threat_weight = original_threat_weight
        
        if path_points is None or len(path_points) < 2:
            return self._plan_direct(start, goal)
        
        # 温和平滑
        smoothed = self._smooth_path(path_points)
        
        # 转换为航点（使用巡航速度）
        waypoints = self._points_to_waypoints(smoothed, {'speed': cruise_speed, 'waypoint_radius': 600.0})
        
        # 计算路径统计
        total_distance = self._calculate_path_distance(smoothed)
        threat_exposure = self._calculate_threat_exposure(smoothed)
        estimated_time = total_distance / max(cruise_speed, 1.0)
        
        self._current_path = PlannedPath(
            waypoints=waypoints,
            total_distance=total_distance,
            estimated_time=estimated_time,
            threat_exposure=threat_exposure,
            is_valid=True,
            replan_needed=False
        )
        
        return self._current_path

    def _plan_fuel_efficient_profile(self, start: np.ndarray, goal: np.ndarray,
                                       cruise_altitude: float,
                                       current_velocity: Optional[np.ndarray] = None
                                       ) -> Optional[List[np.ndarray]]:
        """
        规划燃油效率最优的飞行剖面
        
        包括:
        - 爬升到巡航高度
        - 巡航阶段
        - 下降到目标高度
        """
        distance = np.linalg.norm(goal[:2] - start[:2])
        
        # 计算爬升/下降角度（典型值约3度）
        climb_angle_rad = np.radians(3.0)
        climb_rate = 1000.0 / 60.0  # 1000 ft/min ≈ 5 m/s
        
        path_points = [start.copy()]
        
        # 爬升阶段
        if start[2] < cruise_altitude - 500:
            climb_distance = (cruise_altitude - start[2]) / np.tan(climb_angle_rad)
            climb_distance = min(climb_distance, distance * 0.3)  # 最多用30%距离爬升
            
            if climb_distance > 1000:
                direction = (goal[:2] - start[:2])
                dir_norm = np.linalg.norm(direction)
                if dir_norm > 1:
                    direction = direction / dir_norm
                    climb_point = start.copy()
                    climb_point[:2] = start[:2] + direction * climb_distance
                    climb_point[2] = cruise_altitude
                    path_points.append(climb_point)
        
        # 巡航阶段：使用 A* 搜索避开威胁
        cruise_start = path_points[-1].copy()
        cruise_goal = goal.copy()
        
        # 下降阶段计算
        if goal[2] < cruise_altitude - 500:
            descent_distance = (cruise_altitude - goal[2]) / np.tan(climb_angle_rad)
            descent_distance = min(descent_distance, distance * 0.3)
            
            if descent_distance > 1000:
                direction = (cruise_start[:2] - goal[:2])
                dir_norm = np.linalg.norm(direction)
                if dir_norm > 1:
                    direction = direction / dir_norm
                    descent_start = goal.copy()
                    descent_start[:2] = goal[:2] + direction * descent_distance
                    descent_start[2] = cruise_altitude
                    cruise_goal = descent_start
        
        # 巡航阶段 A* 搜索
        if np.linalg.norm(cruise_goal - cruise_start) > self._grid_resolution:
            cruise_path = self._astar_search(cruise_start, cruise_goal, current_velocity)
            if cruise_path:
                path_points.extend(cruise_path[1:])  # 跳过起点
        
        # 添加下降点和目标
        if not np.allclose(cruise_goal, goal, atol=100):
            path_points.append(cruise_goal)
        path_points.append(goal.copy())
        
        return path_points if len(path_points) >= 2 else None
    
    def _astar_search(self, 
                      start: np.ndarray, 
                      goal: np.ndarray,
                      current_velocity: Optional[np.ndarray] = None) -> Optional[List[np.ndarray]]:
        """
        A* 搜索算法
        
        使用3D网格进行搜索，考虑威胁区域代价。
        """
        # 计算搜索边界
        min_bound = np.minimum(start, goal) - self._grid_resolution * 10
        max_bound = np.maximum(start, goal) + self._grid_resolution * 10
        
        # 起点和终点的网格坐标
        start_grid = self._to_grid(start, min_bound)
        goal_grid = self._to_grid(goal, min_bound)
        
        # 初始航向
        if current_velocity is not None:
            speed = np.linalg.norm(current_velocity[:2])
            if speed > 1:
                initial_heading = np.arctan2(current_velocity[1], current_velocity[0])
            else:
                initial_heading = None
        else:
            initial_heading = None
        
        # A* 数据结构（添加计数器作为 tie-breaker，避免节点元组比较 TypeError）
        astar_counter = 0
        open_set = []
        start_node = (tuple(start_grid), 0.0, initial_heading)
        heapq.heappush(open_set, (0.0, astar_counter, start_node))
        
        came_from: Dict[Tuple, Tuple] = {}
        g_score: Dict[Tuple, float] = {tuple(start_grid): 0.0}
        
        # 邻居方向（26向 - 3D）
        directions = []
        for dx in [-1, 0, 1]:
            for dy in [-1, 0, 1]:
                for dz in [-1, 0, 1]:
                    if dx == 0 and dy == 0 and dz == 0:
                        continue
                    directions.append(np.array([dx, dy, dz]))
        
        iterations = 0
        
        while open_set and iterations < self._max_iterations:
            iterations += 1
            
            _, _, current_node = heapq.heappop(open_set)
            current_grid, _, prev_heading = current_node
            current_grid = np.array(current_grid)
            
            # 到达目标
            if np.allclose(current_grid, goal_grid, atol=1):
                return self._reconstruct_path(came_from, tuple(current_grid), start_grid, min_bound)
            
            current_pos = self._to_world(current_grid, min_bound)
            
            for direction in directions:
                neighbor_grid = current_grid + direction
                neighbor_pos = self._to_world(neighbor_grid, min_bound)
                
                # 边界检查
                if not self._in_bounds(neighbor_pos, min_bound, max_bound):
                    continue
                
                # 威胁区域检查
                if self._in_threat_zone(neighbor_pos):
                    continue
                
                # 计算代价
                move_cost = self._calculate_move_cost(
                    current_pos, neighbor_pos, goal, prev_heading
                )
                
                tentative_g = g_score.get(tuple(current_grid), float('inf')) + move_cost
                
                neighbor_key = tuple(neighbor_grid)
                if tentative_g < g_score.get(neighbor_key, float('inf')):
                    came_from[neighbor_key] = tuple(current_grid)
                    g_score[neighbor_key] = tentative_g
                    
                    # 启发式（欧氏距离）
                    h = np.linalg.norm(neighbor_pos - goal) * self._distance_weight
                    f = tentative_g + h
                    
                    # 计算新航向
                    delta = neighbor_pos[:2] - current_pos[:2]
                    if np.linalg.norm(delta) > 0.1:
                        new_heading = np.arctan2(delta[1], delta[0])
                    else:
                        new_heading = prev_heading
                    
                    new_node = (neighbor_key, tentative_g, new_heading)
                    astar_counter += 1
                    heapq.heappush(open_set, (f, astar_counter, new_node))
        
        # 搜索失败
        return None
    
    def _to_grid(self, pos: np.ndarray, min_bound: np.ndarray) -> np.ndarray:
        """世界坐标转网格坐标"""
        return np.round((pos - min_bound) / self._grid_resolution).astype(int)
    
    def _to_world(self, grid: np.ndarray, min_bound: np.ndarray) -> np.ndarray:
        """网格坐标转世界坐标"""
        return min_bound + grid * self._grid_resolution
    
    def _in_bounds(self, pos: np.ndarray, min_b: np.ndarray, max_b: np.ndarray) -> bool:
        """边界检查"""
        return np.all(pos >= min_b) and np.all(pos <= max_b)
    
    def _in_threat_zone(self, pos: np.ndarray) -> bool:
        """检查是否在威胁区域内"""
        for zone in self._threat_zones:
            if zone.contains(pos, self._threat_margin):
                return True
        return False
    
    def _get_threat_cost(self, pos: np.ndarray) -> float:
        """获取位置的威胁代价"""
        total_cost = 0.0
        
        for zone in self._threat_zones:
            dist = zone.distance_to(pos)
            if dist < 0:
                # 在威胁区内，高代价
                total_cost += 1000.0 * zone.threat_level
            elif dist < self._threat_margin * 2:
                # 接近威胁区，衰减代价
                factor = 1.0 - (dist / (self._threat_margin * 2))
                total_cost += factor * zone.threat_level * 100.0
        
        return total_cost * self._threat_weight
    
    def _calculate_move_cost(self, 
                             from_pos: np.ndarray, 
                             to_pos: np.ndarray,
                             goal: np.ndarray,
                             prev_heading: Optional[float]) -> float:
        """计算移动代价"""
        # 距离代价
        dist = np.linalg.norm(to_pos - from_pos)
        distance_cost = dist * self._distance_weight
        
        # 威胁代价
        threat_cost = self._get_threat_cost(to_pos)
        
        # 高度变化代价
        altitude_cost = abs(to_pos[2] - from_pos[2]) * self._altitude_change_weight
        
        # 航向变化代价
        heading_cost = 0.0
        if prev_heading is not None:
            delta = to_pos[:2] - from_pos[:2]
            if np.linalg.norm(delta) > 0.1:
                new_heading = np.arctan2(delta[1], delta[0])
                heading_diff = abs(new_heading - prev_heading)
                if heading_diff > np.pi:
                    heading_diff = 2 * np.pi - heading_diff
                heading_cost = heading_diff * self._heading_change_weight * 100
        
        return distance_cost + threat_cost + altitude_cost + heading_cost
    
    def _reconstruct_path(self, 
                          came_from: Dict, 
                          current: Tuple,
                          start_grid: np.ndarray,
                          min_bound: np.ndarray) -> List[np.ndarray]:
        """重建路径"""
        path = [self._to_world(np.array(current), min_bound)]
        
        while current in came_from:
            current = came_from[current]
            path.append(self._to_world(np.array(current), min_bound))
        
        path.reverse()
        return path
    
    def _smooth_path(self, path: List[np.ndarray]) -> List[np.ndarray]:
        """路径平滑"""
        if len(path) <= 2:
            return path
        
        smoothed = [p.copy() for p in path]
        
        for _ in range(self._smoothing_iterations):
            new_smoothed = [smoothed[0].copy()]
            
            for i in range(1, len(smoothed) - 1):
                # 检查直线是否穿过威胁区
                if self._line_clear(smoothed[i-1], smoothed[i+1]):
                    # 可以平滑
                    new_pos = (1 - self._smoothing_factor) * smoothed[i] + \
                              self._smoothing_factor * 0.5 * (smoothed[i-1] + smoothed[i+1])
                    new_smoothed.append(new_pos)
                else:
                    new_smoothed.append(smoothed[i].copy())
            
            new_smoothed.append(smoothed[-1].copy())
            smoothed = new_smoothed
        
        # 移除冗余点
        return self._remove_redundant_points(smoothed)
    
    def _line_clear(self, p1: np.ndarray, p2: np.ndarray, samples: int = 10) -> bool:
        """检查两点间直线是否避开威胁区"""
        for i in range(samples + 1):
            t = i / samples
            point = (1 - t) * p1 + t * p2
            if self._in_threat_zone(point):
                return False
        return True
    
    def _remove_redundant_points(self, path: List[np.ndarray], 
                                  tolerance: float = 0.01) -> List[np.ndarray]:
        """移除共线的冗余点"""
        if len(path) <= 2:
            return path
        
        result = [path[0]]
        
        for i in range(1, len(path) - 1):
            v1 = path[i] - path[i-1]
            v2 = path[i+1] - path[i]
            
            n1 = np.linalg.norm(v1)
            n2 = np.linalg.norm(v2)
            
            if n1 < 0.1 or n2 < 0.1:
                continue
            
            cos_angle = np.dot(v1, v2) / (n1 * n2)
            
            if cos_angle < 1.0 - tolerance:
                result.append(path[i])
        
        result.append(path[-1])
        return result
    
    def _points_to_waypoints(self, 
                              points: List[np.ndarray],
                              constraints: Optional[Dict] = None) -> List[Waypoint]:
        """将路径点转换为航点"""
        waypoints = []
        
        speed = constraints.get('speed', 0.0) if constraints else 0.0
        radius = constraints.get('waypoint_radius', 500.0) if constraints else 500.0
        
        for i, point in enumerate(points[1:], 1):  # 跳过起点
            action = "flythrough" if i < len(points) - 1 else "loiter"
            
            wp = Waypoint(
                position=point.copy(),
                speed=speed,
                altitude=point[2],
                radius=radius,
                action=action
            )
            waypoints.append(wp)
        
        return waypoints
    
    def _calculate_path_distance(self, points: List[np.ndarray]) -> float:
        """计算路径总长度"""
        total = 0.0
        for i in range(1, len(points)):
            total += np.linalg.norm(points[i] - points[i-1])
        return total
    
    def _calculate_threat_exposure(self, points: List[np.ndarray]) -> float:
        """计算路径威胁暴露度"""
        if not points or not self._threat_zones:
            return 0.0
        
        total_exposure = 0.0
        total_distance = 0.0
        
        for i in range(1, len(points)):
            p1, p2 = points[i-1], points[i]
            segment_dist = np.linalg.norm(p2 - p1)
            
            # 采样检查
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
    
    def check_replan_needed(self, 
                            current_pos: np.ndarray,
                            situation_manager=None) -> bool:
        """
        检查是否需要重新规划
        
        Args:
            current_pos: 当前位置
            situation_manager: 态势感知管理器
            
        Returns:
            bool: 是否需要重规划
        """
        if self._current_path is None or not self._current_path.waypoints:
            return False
        
        # 更新威胁区域
        if situation_manager is not None:
            self.update_threat_zones_from_situation(situation_manager)
        
        # 检查当前路径是否穿过新的威胁区
        remaining_points = [current_pos] + [wp.position for wp in self._current_path.waypoints]
        new_exposure = self._calculate_threat_exposure(remaining_points)
        
        if new_exposure > self._replan_threat_threshold:
            self._current_path.replan_needed = True
            return True
        
        return False
    
    def get_guidance_command(self, 
                              aircraft: 'AircraftSimulator',
                              dt: float) -> Optional[Dict[str, float]]:
        """
        获取导航指令
        
        Args:
            aircraft: 飞机对象
            dt: 时间步长
            
        Returns:
            Dict: 包含heading_cmd, altitude_cmd, speed_cmd的指令
        """
        if self._current_path is None or not self._current_path.waypoints:
            return None
        
        current_wp = self._current_path.current_waypoint
        if current_wp is None:
            return None
        
        pos = aircraft.get_position()
        vel = aircraft.get_velocity()
        
        # 检查是否到达当前航点
        dist_to_wp = np.linalg.norm(current_wp.position - pos)
        if dist_to_wp < current_wp.radius:
            self._current_path.advance()
            if not self._current_path.waypoints:
                return None
            current_wp = self._current_path.current_waypoint
        
        # 计算航向指令
        delta = current_wp.position - pos
        desired_heading = np.arctan2(delta[1], delta[0])
        
        current_heading = np.arctan2(vel[1], vel[0]) if np.linalg.norm(vel[:2]) > 1 else 0.0
        heading_error = desired_heading - current_heading
        
        # 归一化到 [-pi, pi]
        while heading_error > np.pi:
            heading_error -= 2 * np.pi
        while heading_error < -np.pi:
            heading_error += 2 * np.pi
        
        heading_cmd = np.clip(heading_error / np.pi, -1.0, 1.0)
        
        # 高度指令
        alt_error = current_wp.altitude - pos[2]
        altitude_cmd = np.clip(alt_error / 1000.0, -1.0, 1.0)
        
        # 速度指令
        if current_wp.speed > 0:
            current_speed = np.linalg.norm(vel)
            speed_error = current_wp.speed - current_speed
            speed_cmd = np.clip(speed_error / 100.0, -1.0, 1.0)
        else:
            speed_cmd = 0.0
        
        return {
            'heading_cmd': heading_cmd,
            'altitude_cmd': altitude_cmd,
            'speed_cmd': speed_cmd,
            'distance_to_waypoint': dist_to_wp,
            'waypoints_remaining': len(self._current_path.waypoints)
        }
    
    def reset(self):
        """重置规划器"""
        self._current_path = None
        self._threat_zones.clear()
    
    def get_state_dict(self) -> Dict[str, Any]:
        """获取状态字典"""
        path_info = {}
        if self._current_path is not None:
            path_info = {
                'waypoint_count': len(self._current_path.waypoints),
                'total_distance': self._current_path.total_distance,
                'estimated_time': self._current_path.estimated_time,
                'threat_exposure': self._current_path.threat_exposure,
                'is_valid': self._current_path.is_valid,
                'replan_needed': self._current_path.replan_needed,
            }
        
        return {
            'mode': self._mode.name,
            'threat_zone_count': len(self._threat_zones),
            'path': path_info,
        }
