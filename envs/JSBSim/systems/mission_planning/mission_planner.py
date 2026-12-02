"""
任务规划模块

提供多阶段任务规划功能：
- 任务定义和管理
- 阶段转换逻辑
- 任务优先级处理
- 动态任务调整
"""

from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING
from dataclasses import dataclass, field
from enum import IntEnum
import numpy as np

from .task_allocator import TaskAllocator, AllocationResult, AllocationMethod

if TYPE_CHECKING:
    from ...core.simulator import AircraftSimulator


class MissionPhase(IntEnum):
    """任务阶段"""
    PLANNING = 0        # 规划阶段
    INGRESS = 1         # 进入阶段
    SEARCH = 2          # 搜索阶段
    ENGAGEMENT = 3      # 交战阶段
    EGRESS = 4          # 撤离阶段
    RTB = 5             # 返航阶段
    COMPLETE = 6        # 完成


class MissionType(IntEnum):
    """任务类型"""
    PATROL = 0          # 巡逻
    INTERCEPT = 1       # 拦截
    ESCORT = 2          # 护航
    STRIKE = 3          # 打击
    RECON = 4           # 侦察
    CAP = 5             # 战斗空中巡逻
    SWEEP = 6           # 制空扫荡
    SEAD = 7            # 压制防空


class MissionPriority(IntEnum):
    """任务优先级"""
    LOW = 1
    NORMAL = 2
    HIGH = 3
    URGENT = 4
    CRITICAL = 5


@dataclass
class MissionObjective:
    """任务目标"""
    objective_id: str
    description: str
    target_ids: List[str] = field(default_factory=list)
    target_position: Optional[np.ndarray] = None
    priority: MissionPriority = MissionPriority.NORMAL
    is_completed: bool = False
    completion_criteria: Dict[str, Any] = field(default_factory=dict)
    
    def check_completion(self, context: Dict[str, Any]) -> bool:
        """检查目标是否完成"""
        if self.is_completed:
            return True
        
        # 检查目标是否被摧毁
        if self.target_ids:
            destroyed_count = 0
            for target_id in self.target_ids:
                if context.get(f"target_{target_id}_destroyed", False):
                    destroyed_count += 1
            
            required = self.completion_criteria.get('min_destroyed', len(self.target_ids))
            if destroyed_count >= required:
                self.is_completed = True
                return True
        
        # 检查位置到达
        if self.target_position is not None:
            current_pos = context.get('position')
            if current_pos is not None:
                dist = np.linalg.norm(current_pos - self.target_position)
                radius = self.completion_criteria.get('arrival_radius', 1000.0)
                if dist < radius:
                    self.is_completed = True
                    return True
        
        return False


@dataclass
class MissionPlan:
    """任务计划"""
    mission_id: str
    mission_type: MissionType
    objectives: List[MissionObjective] = field(default_factory=list)
    current_phase: MissionPhase = MissionPhase.PLANNING
    priority: MissionPriority = MissionPriority.NORMAL
    
    # 阶段转换条件
    phase_transitions: Dict[MissionPhase, Dict[str, Any]] = field(default_factory=dict)
    
    # 时间约束
    start_time: float = 0.0
    time_limit: float = 0.0  # 0表示无限制
    elapsed_time: float = 0.0
    
    # 状态
    is_active: bool = True
    is_complete: bool = False
    success: bool = False
    abort_reason: Optional[str] = None
    
    # 资源分配
    assigned_aircraft: List[str] = field(default_factory=list)
    target_assignments: Dict[str, str] = field(default_factory=dict)
    
    # 成功判定阈值（0.0-1.0，表示需要完成的目标比例）
    success_threshold: float = 0.5
    
    def get_current_objective(self) -> Optional[MissionObjective]:
        """获取当前目标"""
        for obj in self.objectives:
            if not obj.is_completed:
                return obj
        return None
    
    def check_phase_transition(self, context: Dict[str, Any]) -> Optional[MissionPhase]:
        """检查是否需要阶段转换"""
        if self.current_phase not in self.phase_transitions:
            return None
        
        conditions = self.phase_transitions[self.current_phase]
        next_phase = conditions.get('next_phase')
        
        if next_phase is None:
            return None
        
        # 检查转换条件
        # 1. 目标完成
        if conditions.get('on_objective_complete', False):
            current_obj = self.get_current_objective()
            if current_obj is None or current_obj.is_completed:
                return MissionPhase(next_phase)
        
        # 2. 距离条件
        if 'distance_threshold' in conditions:
            target_pos = conditions.get('target_position')
            current_pos = context.get('position')
            if target_pos is not None and current_pos is not None:
                dist = np.linalg.norm(current_pos - target_pos)
                if dist < conditions['distance_threshold']:
                    return MissionPhase(next_phase)
        
        # 3. 威胁条件
        if 'threat_level_min' in conditions:
            threat_level = context.get('threat_level', 0)
            if threat_level >= conditions['threat_level_min']:
                return MissionPhase(next_phase)
        
        # 4. 时间条件
        if 'min_phase_time' in conditions:
            phase_time = context.get('phase_time', 0.0)
            if phase_time >= conditions['min_phase_time']:
                return MissionPhase(next_phase)
        
        # 5. 资源条件（低燃油/弹药）
        if conditions.get('on_low_fuel', False):
            fuel_norm = context.get('fuel_norm', 1.0)
            if fuel_norm < conditions.get('fuel_threshold', 0.2):
                return MissionPhase(next_phase)
        
        if conditions.get('on_no_weapons', False):
            missiles = context.get('missiles_remaining', 0)
            if missiles == 0:
                return MissionPhase(next_phase)
        
        return None
    
    def advance_phase(self, new_phase: MissionPhase):
        """推进到新阶段"""
        self.current_phase = new_phase
        
        if new_phase == MissionPhase.COMPLETE:
            self.is_complete = True
            self.success = self._check_mission_success()
    
    def _check_mission_success(self) -> bool:
        """
        检查任务是否成功
        
        基于 success_threshold 参数判定，默认需要完成50%目标
        """
        completed_count = sum(1 for obj in self.objectives if obj.is_completed)
        total_count = len(self.objectives)
        
        if total_count == 0:
            return True
        
        # 使用可配置的成功阈值
        required_count = int(total_count * self.success_threshold + 0.5)  # 四舍五入
        required_count = max(1, required_count)  # 至少需要完成1个目标
        return completed_count >= required_count
    
    def abort(self, reason: str):
        """中止任务"""
        self.is_active = False
        self.is_complete = True
        self.success = False
        self.abort_reason = reason


class MissionPlanner:
    """
    任务规划器
    
    功能：
    1. 管理多个任务计划
    2. 任务优先级排序
    3. 阶段转换控制
    4. 目标分配委托
    5. 动态任务调整
    """

    def __init__(self, 
                 config: Optional[object] = None, 
                 allocator: Optional[TaskAllocator] = None):
        """
        初始化任务规划器
        
        Args:
            config: 配置对象
            allocator: 任务分配器
        """
        self.config = config
        self.allocator = allocator or TaskAllocator(config)
        
        # 任务列表
        self._missions: Dict[str, MissionPlan] = {}
        self._active_mission_id: Optional[str] = None
        
        # 配置参数
        self._max_concurrent_missions = int(getattr(config, 'max_concurrent_missions', 3))
        self._mission_timeout = float(getattr(config, 'mission_timeout', 3600.0))
        self._auto_phase_advance = bool(getattr(config, 'mission_auto_phase_advance', True))
        
        # 状态跟踪
        self._current_time: float = 0.0
        self._phase_start_time: float = 0.0
        
        # 历史记录
        self._completed_missions: List[MissionPlan] = []

    def reset(self):
        """重置规划器"""
        self._missions.clear()
        self._active_mission_id = None
        self._current_time = 0.0
        self._phase_start_time = 0.0
        self._completed_missions.clear()

    def create_mission(self,
                       mission_id: str,
                       mission_type: MissionType,
                       objectives: Optional[List[MissionObjective]] = None,
                       priority: MissionPriority = MissionPriority.NORMAL,
                       phase_transitions: Optional[Dict] = None
                       ) -> MissionPlan:
        """
        创建新任务
        
        Args:
            mission_id: 任务ID
            mission_type: 任务类型
            objectives: 目标列表
            priority: 优先级
            phase_transitions: 阶段转换条件
            
        Returns:
            MissionPlan: 创建的任务计划
        """
        mission = MissionPlan(
            mission_id=mission_id,
            mission_type=mission_type,
            objectives=objectives or [],
            priority=priority,
            phase_transitions=phase_transitions or self._default_phase_transitions(mission_type),
            start_time=self._current_time,
        )
        
        self._missions[mission_id] = mission
        
        # 如果没有活动任务，设置为活动
        if self._active_mission_id is None:
            self._active_mission_id = mission_id
        
        return mission

    def _default_phase_transitions(self, mission_type: MissionType) -> Dict:
        """获取默认阶段转换条件"""
        if mission_type == MissionType.PATROL:
            return {
                MissionPhase.PLANNING: {
                    'next_phase': MissionPhase.SEARCH,
                    'min_phase_time': 1.0,
                },
                MissionPhase.SEARCH: {
                    'next_phase': MissionPhase.ENGAGEMENT,
                    'threat_level_min': 2,
                },
                MissionPhase.ENGAGEMENT: {
                    'next_phase': MissionPhase.SEARCH,
                    'on_no_weapons': True,
                },
            }
        
        elif mission_type == MissionType.INTERCEPT:
            return {
                MissionPhase.PLANNING: {
                    'next_phase': MissionPhase.INGRESS,
                    'min_phase_time': 0.5,
                },
                MissionPhase.INGRESS: {
                    'next_phase': MissionPhase.ENGAGEMENT,
                    'distance_threshold': 30000,
                },
                MissionPhase.ENGAGEMENT: {
                    'next_phase': MissionPhase.EGRESS,
                    'on_objective_complete': True,
                },
                MissionPhase.EGRESS: {
                    'next_phase': MissionPhase.RTB,
                    'on_low_fuel': True,
                    'fuel_threshold': 0.3,
                },
            }
        
        elif mission_type == MissionType.ESCORT:
            return {
                MissionPhase.PLANNING: {
                    'next_phase': MissionPhase.INGRESS,
                    'min_phase_time': 1.0,
                },
                MissionPhase.INGRESS: {
                    'next_phase': MissionPhase.SEARCH,
                    'on_objective_complete': True,
                },
            }
        
        # 默认
        return {
            MissionPhase.PLANNING: {
                'next_phase': MissionPhase.INGRESS,
                'min_phase_time': 1.0,
            },
        }

    def get_active_mission(self) -> Optional[MissionPlan]:
        """获取当前活动任务"""
        if self._active_mission_id is None:
            return None
        return self._missions.get(self._active_mission_id)

    def get_mission(self, mission_id: str) -> Optional[MissionPlan]:
        """按任务ID获取任务计划。"""
        return self._missions.get(mission_id)

    def set_active_mission(self, mission_id: str) -> bool:
        """设置活动任务"""
        if mission_id in self._missions:
            self._active_mission_id = mission_id
            self._phase_start_time = self._current_time
            return True
        return False

    def update(self, 
               dt: float, 
               context: Dict[str, Any],
               all_aircraft: Optional[List['AircraftSimulator']] = None) -> Dict[str, Any]:
        """
        更新任务规划
        
        Args:
            dt: 时间步长
            context: 上下文信息
            all_aircraft: 所有飞机列表
            
        Returns:
            Dict: 更新结果
        """
        self._current_time += dt
        result = {
            'phase_changed': False,
            'objectives_updated': False,
            'assignments': {},
        }
        
        mission = self.get_active_mission()
        if mission is None or not mission.is_active:
            return result
        
        # 更新任务时间
        mission.elapsed_time = self._current_time - mission.start_time
        
        # 检查时间限制
        if mission.time_limit > 0 and mission.elapsed_time > mission.time_limit:
            mission.abort("任务超时")
            return result
        
        # 检查目标完成
        for obj in mission.objectives:
            if not obj.is_completed:
                if obj.check_completion(context):
                    result['objectives_updated'] = True
        
        # 自动阶段转换
        if self._auto_phase_advance:
            phase_context = {
                **context,
                'phase_time': self._current_time - self._phase_start_time,
            }
            new_phase = mission.check_phase_transition(phase_context)
            if new_phase is not None:
                mission.advance_phase(new_phase)
                self._phase_start_time = self._current_time
                result['phase_changed'] = True
        
        # 如果任务完成，归档
        if mission.is_complete:
            self._archive_mission(mission.mission_id)
        
        return result

    def plan(self, 
             formation: Any, 
             threats: List[Dict[str, Any]],
             mission: Optional[MissionPlan] = None
             ) -> Dict[str, str]:
        """
        生成任务计划（分配目标）
        
        兼容旧接口，同时支持任务计划扩展。
        
        Args:
            formation: 编队对象
            threats: 威胁列表
            mission: 任务计划（可选）
            
        Returns:
            Dict[wingman_uid, target_id]: 目标分配
        """
        if formation is None:
            return {}
        
        wingmen = [w for w in getattr(formation, 'wingmen', []) 
                   if getattr(w, 'is_alive', True)]
        
        if not wingmen:
            return {}
        
        # Use the allocator's public field first; keep legacy compatibility.
        saved_method = getattr(self.allocator, 'method', None)
        if saved_method is None and hasattr(self.allocator, '_method'):
            saved_method = getattr(self.allocator, '_method')
        if mission is not None:
            # 根据任务阶段调整分配方法
            if mission.current_phase == MissionPhase.ENGAGEMENT:
                self.allocator.set_method(AllocationMethod.WEIGHTED)
            elif mission.current_phase == MissionPhase.EGRESS:
                # 撤离阶段，不分配新目标
                return mission.target_assignments
        
        # 委托给分配器
        try:
            result = self.allocator.allocate_full(wingmen, threats)
        finally:
            # 恢复原始分配方法，避免状态泄漏到后续阶段
            if saved_method is not None:
                if hasattr(self.allocator, 'set_method'):
                    self.allocator.set_method(saved_method)
                else:
                    if hasattr(self.allocator, 'method'):
                        self.allocator.method = saved_method
                    if hasattr(self.allocator, '_method'):
                        self.allocator._method = saved_method
        
        # 更新任务计划的目标分配
        if mission is not None:
            mission.target_assignments = result.assignments.copy()
        
        return result.assignments

    def plan_with_priority(self,
                           formation: Any,
                           threats: List[Dict[str, Any]],
                           priority_targets: Optional[List[str]] = None
                           ) -> AllocationResult:
        """
        带优先级的任务规划
        
        Args:
            formation: 编队对象
            threats: 威胁列表
            priority_targets: 优先目标ID列表
            
        Returns:
            AllocationResult: 完整分配结果
        """
        if formation is None:
            return AllocationResult()
        
        wingmen = [w for w in getattr(formation, 'wingmen', [])
                   if getattr(w, 'is_alive', True)]
        
        if not wingmen or not threats:
            return AllocationResult()
        
        # 调整威胁优先级
        adjusted_threats = threats.copy()
        if priority_targets:
            for threat in adjusted_threats:
                if threat.get('target_id') in priority_targets:
                    # 提高优先目标的分数
                    threat['score'] = threat.get('score', 0.0) + 0.5
        
        # 按调整后的分数排序
        adjusted_threats.sort(key=lambda t: t.get('score', 0), reverse=True)
        
        return self.allocator.allocate_full(wingmen, adjusted_threats)

    def reassign_on_target_lost(self,
                                 lost_target_ids: set,
                                 formation: Any,
                                 threats: List[Dict[str, Any]]
                                 ) -> Dict[str, str]:
        """
        目标丢失后重新分配
        
        Args:
            lost_target_ids: 丢失的目标ID集合
            formation: 编队对象
            threats: 当前威胁列表
            
        Returns:
            Dict: 新的分配
        """
        if formation is None:
            return {}
        
        wingmen = [w for w in getattr(formation, 'wingmen', [])
                   if getattr(w, 'is_alive', True)]
        
        mission = self.get_active_mission()
        current_assignments = {}
        if mission is not None:
            current_assignments = mission.target_assignments.copy()
        
        return self.allocator.reallocate_on_target_destroyed(
            lost_target_ids, wingmen, threats, current_assignments
        )

    def get_recommended_formation(self, mission: Optional[MissionPlan] = None) -> str:
        """
        根据任务阶段推荐编队类型
        
        Args:
            mission: 任务计划
            
        Returns:
            str: 编队类型名称
        """
        if mission is None:
            mission = self.get_active_mission()
        
        if mission is None:
            return "finger_four"
        
        phase_formations = {
            MissionPhase.PLANNING: "finger_four",
            MissionPhase.INGRESS: "line_astern",
            MissionPhase.SEARCH: "combat_spread",
            MissionPhase.ENGAGEMENT: "combat_spread",
            MissionPhase.EGRESS: "line_astern",
            MissionPhase.RTB: "finger_four",
        }
        
        return phase_formations.get(mission.current_phase, "finger_four")
    
    def get_formation_policy(self, 
                              mission: Optional[MissionPlan] = None,
                              threat_level: int = 0,
                              context: Optional[Dict[str, Any]] = None
                              ) -> Dict[str, Any]:
        """
        获取完整的编队策略（增强版联动接口）
        
        Args:
            mission: 任务计划
            threat_level: 当前威胁等级
            context: 额外上下文
            
        Returns:
            Dict: 编队策略配置
                - formation_type: 推荐队形
                - spacing: 推荐间距
                - should_change: 是否应该变换
                - priority: 变换优先级
                - reason: 原因说明
        """
        if mission is None:
            mission = self.get_active_mission()
        
        if context is None:
            context = {}
        
        result = {
            'formation_type': 'finger_four',
            'spacing': 500.0,
            'should_change': False,
            'priority': 0,
            'reason': '默认队形',
        }
        
        if mission is None:
            return result
        
        # 基于任务阶段的推荐
        phase = mission.current_phase
        phase_config = self._get_phase_formation_config(phase, mission.mission_type)
        
        result['formation_type'] = phase_config['type']
        result['spacing'] = phase_config['spacing']
        result['reason'] = phase_config['reason']
        
        # 威胁等级覆盖
        if threat_level >= 4:
            result['formation_type'] = 'combat_spread'
            result['spacing'] = 800.0
            result['should_change'] = True
            result['priority'] = 8
            result['reason'] = f'高威胁(等级{threat_level})，展开队形'
        elif threat_level >= 3:
            result['formation_type'] = 'spread'
            result['spacing'] = 600.0
            result['should_change'] = True
            result['priority'] = 5
            result['reason'] = f'中等威胁(等级{threat_level})，增大间距'
        
        # 导弹告警优先
        if context.get('has_missile_warning'):
            result['formation_type'] = 'combat_spread'
            result['spacing'] = 1000.0
            result['should_change'] = True
            result['priority'] = 10
            result['reason'] = '导弹告警，最大展开'
        
        # 检查是否需要变换
        current_type = context.get('current_formation_type', '')
        if current_type and current_type != result['formation_type']:
            result['should_change'] = True
            result['priority'] = max(result['priority'], 3)
        
        return result
    
    def _get_phase_formation_config(self, 
                                     phase: MissionPhase, 
                                     mission_type: MissionType
                                     ) -> Dict[str, Any]:
        """获取阶段编队配置"""
        # 任务类型特定配置
        type_configs = {
            MissionType.PATROL: {
                MissionPhase.SEARCH: {'type': 'finger_four', 'spacing': 500, 'reason': '巡逻搜索'},
            },
            MissionType.INTERCEPT: {
                MissionPhase.INGRESS: {'type': 'line_astern', 'spacing': 400, 'reason': '拦截进入'},
                MissionPhase.ENGAGEMENT: {'type': 'combat_spread', 'spacing': 700, 'reason': '拦截交战'},
            },
            MissionType.ESCORT: {
                MissionPhase.SEARCH: {'type': 'wedge', 'spacing': 600, 'reason': '护航展开'},
            },
            MissionType.STRIKE: {
                MissionPhase.INGRESS: {'type': 'trail', 'spacing': 500, 'reason': '打击进入'},
                MissionPhase.ENGAGEMENT: {'type': 'combat_spread', 'spacing': 800, 'reason': '打击展开'},
            },
            MissionType.SWEEP: {
                MissionPhase.SEARCH: {'type': 'combat_spread', 'spacing': 1000, 'reason': '扫荡搜索'},
            },
        }
        
        # 默认阶段配置
        default_config = {
            MissionPhase.PLANNING: {'type': 'finger_four', 'spacing': 500, 'reason': '规划阶段'},
            MissionPhase.INGRESS: {'type': 'line_astern', 'spacing': 400, 'reason': '进入阶段'},
            MissionPhase.SEARCH: {'type': 'combat_spread', 'spacing': 600, 'reason': '搜索阶段'},
            MissionPhase.ENGAGEMENT: {'type': 'combat_spread', 'spacing': 700, 'reason': '交战阶段'},
            MissionPhase.EGRESS: {'type': 'line_astern', 'spacing': 400, 'reason': '撤离阶段'},
            MissionPhase.RTB: {'type': 'finger_four', 'spacing': 500, 'reason': '返航阶段'},
            MissionPhase.COMPLETE: {'type': 'finger_four', 'spacing': 500, 'reason': '任务完成'},
        }
        
        # 优先使用任务类型特定配置
        if mission_type in type_configs:
            type_config = type_configs[mission_type]
            if phase in type_config:
                return type_config[phase]
        
        return default_config.get(phase, {'type': 'finger_four', 'spacing': 500, 'reason': '默认'})

    def _archive_mission(self, mission_id: str):
        """归档已完成任务"""
        if mission_id in self._missions:
            mission = self._missions.pop(mission_id)
            self._completed_missions.append(mission)
            
            # 清理活动任务指针
            if self._active_mission_id == mission_id:
                # 选择下一个最高优先级的任务
                remaining = [m for m in self._missions.values() if m.is_active]
                if remaining:
                    remaining.sort(key=lambda m: m.priority.value, reverse=True)
                    self._active_mission_id = remaining[0].mission_id
                else:
                    self._active_mission_id = None

    def abort_mission(self, mission_id: str, reason: str = "手动中止"):
        """中止任务"""
        if mission_id in self._missions:
            self._missions[mission_id].abort(reason)
            self._archive_mission(mission_id)

    def get_mission_status(self, mission_id: Optional[str] = None) -> Dict[str, Any]:
        """获取任务状态"""
        if mission_id is None:
            mission = self.get_active_mission()
        else:
            mission = self._missions.get(mission_id)
        
        if mission is None:
            return {'active': False}
        
        completed_objectives = sum(1 for obj in mission.objectives if obj.is_completed)
        
        return {
            'mission_id': mission.mission_id,
            'mission_type': mission.mission_type.name,
            'current_phase': mission.current_phase.name,
            'priority': mission.priority.name,
            'is_active': mission.is_active,
            'is_complete': mission.is_complete,
            'success': mission.success,
            'elapsed_time': mission.elapsed_time,
            'objectives_total': len(mission.objectives),
            'objectives_completed': completed_objectives,
            'assigned_aircraft': mission.assigned_aircraft,
            'target_assignments': mission.target_assignments,
        }

    def get_all_missions(self) -> List[MissionPlan]:
        """获取所有任务"""
        return list(self._missions.values())

    def get_completed_missions(self) -> List[MissionPlan]:
        """获取已完成任务"""
        return self._completed_missions.copy()

    def get_state_dict(self) -> Dict[str, Any]:
        """获取状态字典"""
        return {
            'active_mission': self._active_mission_id,
            'mission_count': len(self._missions),
            'completed_count': len(self._completed_missions),
            'current_time': self._current_time,
        }
