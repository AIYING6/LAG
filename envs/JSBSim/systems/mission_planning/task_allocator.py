"""
任务分配模块

提供多种任务分配算法：
- 贪心算法（按距离）
- 匈牙利算法（最优分配）
- 拍卖算法（分布式）
"""

from typing import Any, Dict, List, Optional, Tuple
from enum import IntEnum
from dataclasses import dataclass, field
import numpy as np


class AllocationMethod(IntEnum):
    """分配算法"""
    GREEDY = 0          # 贪心（按距离）
    HUNGARIAN = 1       # 匈牙利算法（全局最优）
    AUCTION = 2         # 拍卖算法（分布式）
    WEIGHTED = 3        # 加权分配（综合多因素）


@dataclass
class AllocationResult:
    """分配结果"""
    assignments: Dict[str, str] = field(default_factory=dict)  # wingman_uid -> target_id
    costs: Dict[str, float] = field(default_factory=dict)      # wingman_uid -> assignment_cost
    total_cost: float = 0.0
    method_used: AllocationMethod = AllocationMethod.GREEDY
    iterations: int = 0
    
    def get_target_for(self, wingman_uid: str) -> Optional[str]:
        """获取僚机分配的目标"""
        return self.assignments.get(wingman_uid)
    
    def get_wingmen_for(self, target_id: str) -> List[str]:
        """获取分配给目标的僚机"""
        return [w for w, t in self.assignments.items() if t == target_id]


class TaskAllocator:
    """
    任务分配器
    
    支持多种分配算法，可根据场景选择最优算法。
    """

    def __init__(self, config: Optional[object] = None):
        """
        初始化分配器
        
        Args:
            config: 配置对象
        """
        self.config = config
        
        # 基本参数
        self.max_assignments = int(getattr(config, 'task_allocator_max_assignments', 4))
        self.min_score = float(getattr(config, 'task_allocator_min_score', 0.2))
        self.allow_shared = bool(getattr(config, 'task_allocator_allow_shared', False))
        
        # 算法选择
        method_str = getattr(config, 'task_allocator_method', 'HUNGARIAN')
        self.method = AllocationMethod[method_str.upper()] if isinstance(method_str, str) else AllocationMethod.HUNGARIAN
        
        # 代价权重
        self.distance_weight = float(getattr(config, 'task_distance_weight', 0.4))
        self.threat_weight = float(getattr(config, 'task_threat_weight', 0.3))
        self.angle_weight = float(getattr(config, 'task_angle_weight', 0.2))
        self.capability_weight = float(getattr(config, 'task_capability_weight', 0.1))
        
        # 拍卖算法参数
        self.auction_epsilon = float(getattr(config, 'auction_epsilon', 0.1))
        self.auction_max_iterations = int(getattr(config, 'auction_max_iterations', 100))
        
        # 归一化参数
        self._max_distance = float(getattr(config, 'task_max_distance', 50000.0))

    def allocate(self, wingmen: List[Any], threats: List[Dict[str, Any]]) -> Dict[str, str]:
        """
        分配目标给僚机（兼容旧接口）
        
        Args:
            wingmen: 僚机列表
            threats: 威胁列表
            
        Returns:
            Dict[wingman_uid, target_id]
        """
        result = self.allocate_full(wingmen, threats)
        return result.assignments

    def allocate_full(self, wingmen: List[Any], 
                      threats: List[Dict[str, Any]]) -> AllocationResult:
        """
        完整分配，返回详细结果
        
        Args:
            wingmen: 僚机列表
            threats: 威胁列表
            
        Returns:
            AllocationResult: 分配结果
        """
        result = AllocationResult(method_used=self.method)
        
        if not wingmen or not threats:
            return result

        # 过滤可用僚机和威胁
        valid_wingmen = [w for w in wingmen if getattr(w, 'is_alive', True)]
        valid_threats = self._filter_threats(threats)
        
        if not valid_wingmen or not valid_threats:
            return result
        
        # 限制威胁数量
        if self.max_assignments > 0:
            valid_threats = valid_threats[:self.max_assignments]
        
        # 如果允许共享目标，强制使用贪心算法（其他算法是一对一分配）
        effective_method = self.method
        if self.allow_shared and self.method in (AllocationMethod.HUNGARIAN, AllocationMethod.AUCTION):
            effective_method = AllocationMethod.GREEDY
        
        # 根据算法分配
        if effective_method == AllocationMethod.GREEDY:
            result = self._allocate_greedy(valid_wingmen, valid_threats)
        elif effective_method == AllocationMethod.HUNGARIAN:
            result = self._allocate_hungarian(valid_wingmen, valid_threats)
        elif effective_method == AllocationMethod.AUCTION:
            result = self._allocate_auction(valid_wingmen, valid_threats)
        elif effective_method == AllocationMethod.WEIGHTED:
            result = self._allocate_weighted(valid_wingmen, valid_threats)
        else:
            result = self._allocate_greedy(valid_wingmen, valid_threats)
        
        result.method_used = effective_method
        return result

    def _filter_threats(self, threats: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """过滤有效威胁"""
        candidates = []
        for t in threats:
            score = float(t.get('score', 0.0))
            target = t.get('target')
            if score < self.min_score:
                continue
            if target is None or not getattr(target, 'is_alive', True):
                continue
            candidates.append(t)
        return candidates

    def _calculate_cost(self, wingman: Any, threat: Dict[str, Any]) -> float:
        """
        计算分配代价（越小越好）
        
        综合考虑：距离、威胁等级、角度优势、能力匹配
        """
        target = threat.get('target')
        if target is None:
            return float('inf')
        
        try:
            w_pos = wingman.get_position()
            t_pos = target.get_position()
        except Exception:
            return float('inf')
        
        # 1. 距离代价 (归一化到0-1)
        distance = np.linalg.norm(w_pos - t_pos)
        distance_cost = min(1.0, distance / self._max_distance)
        
        # 2. 威胁代价 (高威胁 = 低代价，优先分配)
        threat_score = float(threat.get('score', 0.0))
        threat_cost = 1.0 - threat_score
        
        # 3. 角度优势 (后方攻击 = 低代价)
        try:
            w_vel = wingman.get_velocity()
            to_target = t_pos - w_pos
            dist = np.linalg.norm(to_target)
            if dist > 1 and np.linalg.norm(w_vel) > 1:
                to_target_unit = to_target / dist
                heading = w_vel / np.linalg.norm(w_vel)
                angle_cos = np.dot(heading, to_target_unit)
                angle_cost = (1.0 - angle_cos) / 2.0  # 正前方=0, 正后方=1
            else:
                angle_cost = 0.5
        except Exception:
            angle_cost = 0.5
        
        # 4. 能力匹配 (有导弹且在射程内 = 低代价)
        capability_cost = 0.5
        try:
            missiles_left = getattr(wingman, 'num_left_missiles', 0)
            if missiles_left > 0:
                capability_cost = 0.2
                # 检查射程
                weapon_system = getattr(wingman, 'weapon_system', None)
                if weapon_system is not None:
                    missiles = getattr(weapon_system, '_missiles', [])
                    if missiles:
                        max_range = max(getattr(m, 'max_range', 0) for m in missiles)
                        if distance < max_range:
                            capability_cost = 0.0
        except Exception:
            pass
        
        # 综合代价
        total_cost = (
            self.distance_weight * distance_cost +
            self.threat_weight * threat_cost +
            self.angle_weight * angle_cost +
            self.capability_weight * capability_cost
        )
        
        return total_cost

    def _allocate_greedy(self, wingmen: List[Any], 
                         threats: List[Dict[str, Any]]) -> AllocationResult:
        """贪心分配（按距离最近）"""
        result = AllocationResult(method_used=AllocationMethod.GREEDY)
        used_targets = set()
        
        for wingman in wingmen:
            best = None
            best_cost = float('inf')
            
            for t in threats:
                target_id = t.get('target_id')
                if target_id is None:
                    continue
                if (not self.allow_shared) and target_id in used_targets:
                    continue
                
                cost = self._calculate_cost(wingman, t)
                if cost < best_cost:
                    best = t
                    best_cost = cost
            
            if best is not None:
                target_id = best.get('target_id')
                wingman_uid = getattr(wingman, 'uid', str(id(wingman)))
                result.assignments[wingman_uid] = target_id
                result.costs[wingman_uid] = best_cost
                result.total_cost += best_cost
                used_targets.add(target_id)
        
        return result

    def _allocate_hungarian(self, wingmen: List[Any],
                            threats: List[Dict[str, Any]]) -> AllocationResult:
        """
        匈牙利算法（Kuhn-Munkres）
        
        寻找全局最优分配，最小化总代价。
        """
        result = AllocationResult(method_used=AllocationMethod.HUNGARIAN)
        
        n_wingmen = len(wingmen)
        n_threats = len(threats)
        
        if n_wingmen == 0 or n_threats == 0:
            return result
        
        # 构建代价矩阵
        n = max(n_wingmen, n_threats)
        cost_matrix = np.full((n, n), 1e6)
        
        for i, wingman in enumerate(wingmen):
            for j, threat in enumerate(threats):
                cost_matrix[i, j] = self._calculate_cost(wingman, threat)
        
        # 匈牙利算法
        row_ind, col_ind = self._hungarian_algorithm(cost_matrix)
        
        # 提取有效分配
        for i, j in zip(row_ind, col_ind):
            if i < n_wingmen and 0 <= j < n_threats:
                wingman = wingmen[i]
                threat = threats[j]
                target_id = threat.get('target_id')
                
                if target_id is not None and cost_matrix[i, j] < 1e5:
                    wingman_uid = getattr(wingman, 'uid', str(id(wingman)))
                    result.assignments[wingman_uid] = target_id
                    result.costs[wingman_uid] = cost_matrix[i, j]
                    result.total_cost += cost_matrix[i, j]
        
        return result

    def _hungarian_algorithm(self, cost_matrix: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """
        匈牙利算法实现
        
        返回行索引和列索引的最优匹配。
        """
        n = cost_matrix.shape[0]
        
        # 复制代价矩阵
        C = cost_matrix.copy()
        
        # 步骤1：行归约
        for i in range(n):
            C[i, :] -= C[i, :].min()
        
        # 步骤2：列归约
        for j in range(n):
            C[:, j] -= C[:, j].min()
        
        # 使用增广路径法寻找最优匹配
        row_match = np.full(n, -1, dtype=int)
        col_match = np.full(n, -1, dtype=int)
        
        for _ in range(n * 2):  # 最多迭代2n次
            # 寻找增广路径
            path_found = False
            
            for i in range(n):
                if row_match[i] == -1:
                    # 从未匹配的行开始BFS
                    visited_rows = np.zeros(n, dtype=bool)
                    visited_cols = np.zeros(n, dtype=bool)
                    parent = np.full(n, -1, dtype=int)
                    
                    queue = [i]
                    visited_rows[i] = True
                    
                    while queue:
                        row = queue.pop(0)
                        
                        for col in range(n):
                            if visited_cols[col]:
                                continue
                            if C[row, col] > 1e-9:
                                continue
                            
                            visited_cols[col] = True
                            parent[col] = row
                            
                            if col_match[col] == -1:
                                # 找到增广路径
                                while col != -1:
                                    row = parent[col]
                                    prev_col = row_match[row]
                                    row_match[row] = col
                                    col_match[col] = row
                                    col = prev_col
                                path_found = True
                                break
                            else:
                                next_row = col_match[col]
                                if not visited_rows[next_row]:
                                    visited_rows[next_row] = True
                                    queue.append(next_row)
                        
                        if path_found:
                            break
                    
                    if path_found:
                        break
            
            if not path_found:
                # 没有增广路径，需要调整矩阵
                # 最小顶点覆盖（König 定理）：
                # 从未匹配行出发，交替寻找零元素和匹配，
                # 可达的行不覆盖，可达的列覆盖
                reachable_rows = set()
                reachable_cols = set()
                # 初始集合：未匹配的行
                queue = [i for i in range(n) if row_match[i] == -1]
                for r in queue:
                    reachable_rows.add(r)
                while queue:
                    r = queue.pop(0)
                    for j in range(n):
                        if j not in reachable_cols and C[r, j] < 1e-9:
                            reachable_cols.add(j)
                            # 找匹配该列的行
                            for r2 in range(n):
                                if r2 not in reachable_rows and row_match[r2] == j:
                                    reachable_rows.add(r2)
                                    queue.append(r2)
                # 覆盖行 = 不可达的匹配行，覆盖列 = 可达的列
                covered_rows = np.array([i not in reachable_rows for i in range(n)])
                covered_cols = np.array([j in reachable_cols for j in range(n)])
                
                # 找最小值
                min_val = float('inf')
                for i in range(n):
                    if not covered_rows[i]:
                        for j in range(n):
                            if not covered_cols[j]:
                                min_val = min(min_val, C[i, j])
                
                if min_val >= 1e5:
                    break
                
                # 调整矩阵
                for i in range(n):
                    for j in range(n):
                        if not covered_rows[i] and not covered_cols[j]:
                            C[i, j] -= min_val
                        elif covered_rows[i] and covered_cols[j]:
                            C[i, j] += min_val
            
            # 检查是否完成
            if np.sum(row_match != -1) == n:
                break
        
        row_ind = np.arange(n)
        col_ind = row_match
        
        return row_ind, col_ind

    def _allocate_auction(self, wingmen: List[Any],
                          threats: List[Dict[str, Any]]) -> AllocationResult:
        """
        拍卖算法（分布式优化）
        
        每个僚机竞标目标，逐步收敛到近似最优。
        """
        result = AllocationResult(method_used=AllocationMethod.AUCTION)
        
        n_wingmen = len(wingmen)
        n_threats = len(threats)
        
        if n_wingmen == 0 or n_threats == 0:
            return result
        
        # 初始化价格
        prices = np.zeros(n_threats)
        
        # 计算收益矩阵（负代价）
        benefits = np.zeros((n_wingmen, n_threats))
        for i, wingman in enumerate(wingmen):
            for j, threat in enumerate(threats):
                cost = self._calculate_cost(wingman, threat)
                benefits[i, j] = 1.0 - min(1.0, cost)  # 转换为收益
        
        # 分配状态
        wingman_assignment = np.full(n_wingmen, -1, dtype=int)
        target_assignment = np.full(n_threats, -1, dtype=int)
        
        epsilon = self.auction_epsilon
        
        for iteration in range(self.auction_max_iterations):
            result.iterations = iteration + 1
            
            # 找未分配的僚机
            unassigned = np.where(wingman_assignment == -1)[0]
            if len(unassigned) == 0:
                break
            
            for i in unassigned:
                # 计算净收益
                net_benefits = benefits[i, :] - prices
                
                # 找最佳和次佳目标
                sorted_indices = np.argsort(net_benefits)[::-1]
                best_j = sorted_indices[0]
                best_value = net_benefits[best_j]
                
                if len(sorted_indices) > 1:
                    second_value = net_benefits[sorted_indices[1]]
                else:
                    second_value = 0.0
                
                # 竞标增量
                bid_increment = best_value - second_value + epsilon
                
                # 更新价格
                prices[best_j] += bid_increment
                
                # 如果目标已被分配，释放原僚机
                if target_assignment[best_j] != -1:
                    old_wingman = target_assignment[best_j]
                    wingman_assignment[old_wingman] = -1
                
                # 分配
                wingman_assignment[i] = best_j
                target_assignment[best_j] = i
        
        # 生成结果
        for i, j in enumerate(wingman_assignment):
            if j >= 0 and j < n_threats:
                wingman = wingmen[i]
                threat = threats[j]
                target_id = threat.get('target_id')
                
                if target_id is not None:
                    wingman_uid = getattr(wingman, 'uid', str(id(wingman)))
                    cost = self._calculate_cost(wingman, threat)
                    result.assignments[wingman_uid] = target_id
                    result.costs[wingman_uid] = cost
                    result.total_cost += cost
        
        return result

    def _allocate_weighted(self, wingmen: List[Any],
                           threats: List[Dict[str, Any]]) -> AllocationResult:
        """加权分配（优先高威胁目标）"""
        result = AllocationResult(method_used=AllocationMethod.WEIGHTED)
        
        # 按威胁分数排序
        sorted_threats = sorted(threats, key=lambda t: t.get('score', 0), reverse=True)
        used_wingmen = set()
        
        for threat in sorted_threats:
            target_id = threat.get('target_id')
            if target_id is None:
                continue
            
            # 找最佳僚机
            best_wingman = None
            best_cost = float('inf')
            
            for wingman in wingmen:
                wingman_uid = getattr(wingman, 'uid', str(id(wingman)))
                if wingman_uid in used_wingmen:
                    continue
                
                cost = self._calculate_cost(wingman, threat)
                if cost < best_cost:
                    best_wingman = wingman
                    best_cost = cost
            
            if best_wingman is not None:
                wingman_uid = getattr(best_wingman, 'uid', str(id(best_wingman)))
                result.assignments[wingman_uid] = target_id
                result.costs[wingman_uid] = best_cost
                result.total_cost += best_cost
                used_wingmen.add(wingman_uid)
        
        return result

    def set_method(self, method: AllocationMethod):
        """设置分配算法"""
        self.method = method

    def reallocate_on_target_destroyed(self, 
                                        destroyed_target_ids: set,
                                        wingmen: List[Any],
                                        threats: List[Dict[str, Any]],
                                        current_assignments: Optional[Dict[str, str]] = None
                                        ) -> Dict[str, str]:
        """
        目标被摧毁后重新分配
        
        Args:
            destroyed_target_ids: 已被摧毁的目标ID集合
            wingmen: 僚机列表
            threats: 威胁列表
            current_assignments: 当前分配（用于保留未变更的分配）
            
        Returns:
            Dict[wingman_uid, target_id]: 新的分配
        """
        # 过滤已销毁目标
        valid_threats = [t for t in threats if t.get('target_id') not in destroyed_target_ids]
        
        # 确定需要重新分配的僚机
        wingmen_to_reassign = []
        preserved_assignments = {}
        
        if current_assignments:
            for wingman in wingmen:
                wingman_uid = getattr(wingman, 'uid', str(id(wingman)))
                current_target = current_assignments.get(wingman_uid)
                if current_target in destroyed_target_ids or current_target is None:
                    # 需要重新分配
                    wingmen_to_reassign.append(wingman)
                else:
                    # 保留当前分配
                    preserved_assignments[wingman_uid] = current_target
        else:
            wingmen_to_reassign = wingmen
        
        # 从有效威胁中移除已分配的目标（避免重复分配）
        assigned_target_ids = set(preserved_assignments.values())
        remaining_threats = [t for t in valid_threats if t.get('target_id') not in assigned_target_ids]
        
        # 重新分配
        if wingmen_to_reassign and remaining_threats:
            new_assignments = self.allocate(wingmen_to_reassign, remaining_threats)
            preserved_assignments.update(new_assignments)
        
        return preserved_assignments

    def get_state_dict(self) -> Dict[str, Any]:
        """获取状态字典"""
        return {
            'method': self.method.name,
            'max_assignments': self.max_assignments,
            'min_score': self.min_score,
            'allow_shared': self.allow_shared,
        }
