"""
指挥决策系统

实现分层指挥决策，包括：
- 战略级决策：任务目标、整体战术意图
- 战术级决策：目标分配、编队调整、时机选择
- 执行级决策：具体动作指令

该模块整合态势感知、任务规划和战术推荐，为长机提供完整的决策支持。
"""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING
import numpy as np

if TYPE_CHECKING:
    from ...core.simulator import AircraftSimulator


class DecisionLevel(IntEnum):
    """决策层级"""
    STRATEGIC = 1   # 战略级：整体任务目标
    TACTICAL = 2    # 战术级：目标分配、编队
    EXECUTION = 3   # 执行级：具体动作


class CommandType(IntEnum):
    """指令类型"""
    ATTACK = 1          # 攻击
    DEFEND = 2          # 防御
    EVADE = 3           # 规避
    SUPPORT = 4         # 支援
    INTERCEPT = 5       # 拦截
    PATROL = 6          # 巡逻
    RTB = 7             # 返航
    BREAK = 8           # 脱离
    FORMATION = 9       # 编队变换
    WEAPONS_FREE = 10   # 武器自由
    WEAPONS_HOLD = 11   # 武器保持


class EngagementRule(IntEnum):
    """交战规则"""
    WEAPONS_FREE = 0    # 自由交战
    WEAPONS_TIGHT = 1   # 限制交战（需IFF确认）
    WEAPONS_HOLD = 2    # 保持不攻击


@dataclass
class Command:
    """指挥指令"""
    cmd_type: CommandType
    payload: Dict[str, Any] = field(default_factory=dict)
    priority: int = 0
    level: DecisionLevel = DecisionLevel.TACTICAL
    target_id: Optional[str] = None
    receiver_id: Optional[str] = None  # None表示广播
    timestamp: float = 0.0
    ttl: float = 30.0  # 有效期（秒）
    requires_ack: bool = False
    
    def is_expired_at(self, current_time: float) -> bool:
        """检查指令在给定时间是否已过期"""
        return current_time - self.timestamp > self.ttl
    
    @property
    def is_expired(self) -> bool:
        """指令是否过期（使用 timestamp 和 ttl 计算）
        
        注意：如果 timestamp 未被正确设置（如为 0），此属性可能不准确。
        建议使用 is_expired_at(current_time) 方法。
        """
        import time as _time
        return _time.time() - self.timestamp > self.ttl if self.timestamp > 0 else False
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'cmd_type': self.cmd_type.name,
            'payload': self.payload,
            'priority': self.priority,
            'level': self.level.name,
            'target_id': self.target_id,
            'receiver_id': self.receiver_id,
            'timestamp': self.timestamp,
        }


@dataclass
class DecisionContext:
    """决策上下文"""
    # 态势信息
    threat_level: int = 0
    top_threat_id: Optional[str] = None
    top_threat_score: float = 0.0
    threat_count: int = 0
    
    # 编队信息
    formation_id: Optional[str] = None
    wingmen_count: int = 0
    wingmen_alive: int = 0
    
    # 资源状态
    missiles_remaining: int = 0
    fuel_norm: float = 1.0
    health_norm: float = 1.0
    
    # 环境信息
    enemy_count: int = 0
    min_enemy_distance: float = float('inf')
    has_missile_warning: bool = False
    
    # 任务信息
    current_phase: str = "patrol"
    mission_priority: int = 0


@dataclass
class DecisionResult:
    """决策结果"""
    commands: List[Command] = field(default_factory=list)
    recommended_action: str = "patrol"
    confidence: float = 0.0
    reasoning: str = ""
    context: Optional[DecisionContext] = None
    
    def add_command(self, cmd: Command):
        """添加指令"""
        self.commands.append(cmd)
    
    def get_commands_for(self, receiver_id: str) -> List[Command]:
        """获取特定接收者的指令"""
        return [c for c in self.commands 
                if c.receiver_id is None or c.receiver_id == receiver_id]


class CommandDecisionSystem:
    """
    指挥决策系统
    
    为编队长机提供完整的决策支持，包括：
    1. 态势评估与威胁判断
    2. 目标分配与任务规划
    3. 战术指令生成
    4. 编队协调
    """

    def __init__(self, config: Optional[object] = None):
        """
        初始化指挥决策系统
        
        Args:
            config: 配置对象
        """
        self.config = config
        
        # 决策参数
        self._decision_interval = float(getattr(config, 'command_decision_interval', 1.0))
        self._min_threat_for_engage = float(getattr(config, 'command_min_threat_engage', 0.3))
        self._critical_threat_level = int(getattr(config, 'command_critical_threat', 4))
        self._low_fuel_threshold = float(getattr(config, 'command_low_fuel_threshold', 0.2))
        self._low_health_threshold = float(getattr(config, 'command_low_health_threshold', 0.3))
        
        # 交战规则
        self._engagement_rule = EngagementRule.WEAPONS_FREE
        
        # 状态跟踪
        self._last_decision_time: float = 0.0
        self._current_context: Optional[DecisionContext] = None
        self._pending_commands: List[Command] = []
        self._assigned_targets: Dict[str, str] = {}  # wingman_id -> target_id
        
        # 战术阶段
        self._current_phase: str = "patrol"
        self._phase_start_time: float = 0.0
        
        # 历史记录
        self._decision_history: List[DecisionResult] = []
        self._max_history = 10

    def reset(self):
        """重置决策系统"""
        self._last_decision_time = 0.0
        self._current_context = None
        self._pending_commands.clear()
        self._assigned_targets.clear()
        self._current_phase = "patrol"
        self._phase_start_time = 0.0
        self._decision_history.clear()

    def set_engagement_rule(self, rule: EngagementRule):
        """设置交战规则"""
        self._engagement_rule = rule

    def decide(self, 
               agent: 'AircraftSimulator', 
               env_state: Optional[Dict[str, Any]] = None,
               all_aircraft: Optional[List['AircraftSimulator']] = None
               ) -> DecisionResult:
        """
        生成指挥决策
        
        Args:
            agent: 决策主体（长机）
            env_state: 环境状态
            all_aircraft: 所有飞机列表
            
        Returns:
            DecisionResult: 决策结果
        """
        result = DecisionResult()
        
        # 检查是否可以决策
        if agent is None or not getattr(agent, 'is_alive', True):
            return result
        
        if not getattr(agent, 'is_formation_leader', False):
            return result
        
        # 构建决策上下文
        context = self._build_context(agent, env_state, all_aircraft)
        self._current_context = context
        result.context = context
        
        # 分层决策
        # 1. 战略级：确定整体意图
        strategic_action = self._strategic_decision(context)
        
        # 2. 战术级：目标分配和编队调整
        tactical_commands = self._tactical_decision(agent, context, strategic_action, all_aircraft)
        
        # 3. 执行级：生成具体指令
        execution_commands = self._execution_decision(agent, context, tactical_commands)
        
        # 合并指令
        result.commands = tactical_commands + execution_commands
        result.recommended_action = strategic_action
        result.confidence = self._calculate_confidence(context)
        result.reasoning = self._generate_reasoning(context, strategic_action)
        
        # 追加到待执行命令列表（使 get_pending_commands() 可用）
        self._pending_commands.extend(result.commands)
        
        # 记录历史
        self._record_decision(result)
        
        return result

    def _build_context(self, 
                       agent: 'AircraftSimulator',
                       env_state: Optional[Dict[str, Any]],
                       all_aircraft: Optional[List['AircraftSimulator']]
                       ) -> DecisionContext:
        """构建决策上下文"""
        context = DecisionContext()
        
        # 从态势感知获取威胁信息
        sa = getattr(agent, 'situation_awareness', None)
        if sa is not None:
            summary = sa.get_threat_summary() if hasattr(sa, 'get_threat_summary') else {}
            context.threat_level = int(summary.get('overall_threat_level', 0))
            context.top_threat_id = summary.get('top_threat_id')
            context.top_threat_score = float(summary.get('top_threat_score', 0.0))
            context.threat_count = int(summary.get('threat_count', 0))
        
        # 编队信息
        formation = getattr(agent, 'formation', None)
        if formation is not None:
            context.formation_id = getattr(formation, 'formation_id', None)
            wingmen = getattr(formation, 'wingmen', [])
            context.wingmen_count = len(wingmen)
            context.wingmen_alive = sum(1 for w in wingmen if getattr(w, 'is_alive', True))
        
        # 资源状态
        context.missiles_remaining = getattr(agent, 'num_left_missiles', 0)
        context.fuel_norm = float(getattr(agent, 'fuel_norm', 1.0))
        context.health_norm = getattr(agent, 'bloods', 100) / getattr(agent, 'max_bloods', 100)
        
        # 环境信息
        if all_aircraft is not None:
            enemies = [a for a in all_aircraft 
                      if a != agent 
                      and getattr(a, 'color', None) != getattr(agent, 'color', None)
                      and getattr(a, 'is_alive', True)]
            context.enemy_count = len(enemies)
            
            if enemies:
                my_pos = agent.get_position()
                distances = [np.linalg.norm(e.get_position() - my_pos) for e in enemies]
                context.min_enemy_distance = float(min(distances))
        
        # 导弹告警
        sensor = getattr(agent, 'sensor_system', None)
        if sensor is not None:
            context.has_missile_warning = getattr(sensor, 'missile_warning', False)
        
        # 任务阶段
        context.current_phase = self._current_phase
        
        return context

    def _strategic_decision(self, context: DecisionContext) -> str:
        """
        战略级决策：确定整体行动意图
        
        Returns:
            str: 推荐行动 (attack/defend/evade/patrol/rtb)
        """
        # 紧急情况优先
        if context.has_missile_warning:
            return "evade"
        
        if context.health_norm < self._low_health_threshold:
            return "rtb"
        
        if context.fuel_norm < self._low_fuel_threshold:
            return "rtb"
        
        # 基于威胁等级决策
        if context.threat_level >= self._critical_threat_level:
            if context.missiles_remaining > 0:
                return "engage"
            else:
                return "defend"
        
        if context.threat_level >= 2:
            if context.top_threat_score >= self._min_threat_for_engage:
                return "engage"
            return "alert"
        
        if context.threat_count > 0:
            return "monitor"
        
        return "patrol"

    def _tactical_decision(self,
                           agent: 'AircraftSimulator',
                           context: DecisionContext,
                           strategic_action: str,
                           all_aircraft: Optional[List['AircraftSimulator']]
                           ) -> List[Command]:
        """
        战术级决策：目标分配和编队调整
        """
        commands = []
        current_time = float(getattr(agent, 'get_sim_time', lambda: 0.0)())
        
        formation = getattr(agent, 'formation', None)
        if formation is None:
            return commands
        
        wingmen = [w for w in getattr(formation, 'wingmen', []) 
                   if getattr(w, 'is_alive', True)]
        
        if strategic_action in ("engage", "attack"):
            # 获取威胁列表
            threats = self._get_threats(agent)
            
            if threats and wingmen:
                # 分配目标
                assignments = self._allocate_targets(wingmen, threats, context)
                
                for wingman_id, target_id in assignments.items():
                    if target_id != self._assigned_targets.get(wingman_id):
                        cmd = Command(
                            cmd_type=CommandType.ATTACK,
                            payload={'target_id': target_id, 'method': 'primary'},
                            level=DecisionLevel.TACTICAL,
                            target_id=target_id,
                            receiver_id=wingman_id,
                            priority=context.threat_level,
                            timestamp=current_time,
                        )
                        commands.append(cmd)
                        self._assigned_targets[wingman_id] = target_id
        
        elif strategic_action == "evade":
            # 发送脱离指令
            cmd = Command(
                cmd_type=CommandType.BREAK,
                payload={'direction': 'free', 'countermeasures': True},
                level=DecisionLevel.TACTICAL,
                priority=10,  # 最高优先级
                timestamp=current_time,
            )
            commands.append(cmd)
        
        elif strategic_action == "defend":
            # 切换到防御编队
            cmd = Command(
                cmd_type=CommandType.FORMATION,
                payload={'formation_type': 'combat_spread', 'spacing': 800},
                level=DecisionLevel.TACTICAL,
                priority=5,
                timestamp=current_time,
            )
            commands.append(cmd)
        
        elif strategic_action == "rtb":
            # 返航指令
            cmd = Command(
                cmd_type=CommandType.RTB,
                payload={'priority': 'high'},
                level=DecisionLevel.TACTICAL,
                priority=8,
                timestamp=current_time,
            )
            commands.append(cmd)
        
        # 更新战术阶段
        if strategic_action != self._current_phase:
            self._current_phase = strategic_action
            self._phase_start_time = current_time
        
        return commands

    def _execution_decision(self,
                            agent: 'AircraftSimulator',
                            context: DecisionContext,
                            tactical_commands: List[Command]
                            ) -> List[Command]:
        """
        执行级决策：生成具体执行指令
        """
        commands = []
        current_time = float(getattr(agent, 'get_sim_time', lambda: 0.0)())
        
        # 根据战术指令生成执行指令
        for tac_cmd in tactical_commands:
            if tac_cmd.cmd_type == CommandType.ATTACK:
                # 添加雷达锁定指令
                cmd = Command(
                    cmd_type=CommandType.ATTACK,
                    payload={
                        'radar_mode': 'STT',
                        'target_id': tac_cmd.target_id,
                    },
                    level=DecisionLevel.EXECUTION,
                    receiver_id=tac_cmd.receiver_id,
                    priority=tac_cmd.priority,
                    timestamp=current_time,
                )
                commands.append(cmd)
        
        # 自动威胁响应
        if context.has_missile_warning:
            cmd = Command(
                cmd_type=CommandType.EVADE,
                payload={'countermeasures': 'auto', 'maneuver': 'break_turn'},
                level=DecisionLevel.EXECUTION,
                priority=10,
                timestamp=current_time,
            )
            commands.append(cmd)
        
        return commands

    def _get_threats(self, agent: 'AircraftSimulator') -> List[Dict[str, Any]]:
        """获取威胁列表"""
        sa = getattr(agent, 'situation_awareness', None)
        if sa is not None:
            return list(getattr(sa, 'threats', []))
        return []

    def _allocate_targets(self,
                          wingmen: List['AircraftSimulator'],
                          threats: List[Dict[str, Any]],
                          context: DecisionContext
                          ) -> Dict[str, str]:
        """
        分配目标给僚机
        
        使用简单的贪心算法，按威胁评分排序后依次分配
        """
        assignments = {}
        
        # 按威胁分数排序
        sorted_threats = sorted(threats, key=lambda t: t.get('score', 0), reverse=True)
        used_targets = set()
        
        for wingman in wingmen:
            wingman_id = getattr(wingman, 'uid', str(id(wingman)))
            best_target = None
            best_score = 0.0
            
            for threat in sorted_threats:
                target_id = threat.get('target_id')
                if target_id is None or target_id in used_targets:
                    continue
                
                target = threat.get('target')
                if target is None or not getattr(target, 'is_alive', True):
                    continue
                
                score = threat.get('score', 0.0)
                if score > best_score:
                    best_target = target_id
                    best_score = score
            
            if best_target is not None:
                assignments[wingman_id] = best_target
                used_targets.add(best_target)
        
        return assignments

    def _calculate_confidence(self, context: DecisionContext) -> float:
        """计算决策置信度"""
        confidence = 0.5
        
        # 信息完整性
        if context.threat_count > 0:
            confidence += 0.1
        
        # 资源充足
        if context.missiles_remaining > 2:
            confidence += 0.1
        if context.fuel_norm > 0.5:
            confidence += 0.1
        
        # 编队完整
        if context.wingmen_alive == context.wingmen_count and context.wingmen_count > 0:
            confidence += 0.1
        
        # 态势明确
        if context.threat_level <= 2 or context.threat_level >= 4:
            confidence += 0.1
        
        return min(1.0, confidence)

    def _generate_reasoning(self, context: DecisionContext, action: str) -> str:
        """生成决策理由"""
        reasons = []
        
        if context.has_missile_warning:
            reasons.append("检测到导弹来袭")
        
        if context.threat_level >= 4:
            reasons.append(f"威胁等级{context.threat_level}(高)")
        elif context.threat_level >= 2:
            reasons.append(f"威胁等级{context.threat_level}(中)")
        
        if context.fuel_norm < self._low_fuel_threshold:
            reasons.append(f"燃油不足({context.fuel_norm*100:.0f}%)")
        
        if context.health_norm < self._low_health_threshold:
            reasons.append(f"损伤严重({context.health_norm*100:.0f}%)")
        
        if context.missiles_remaining == 0:
            reasons.append("弹药耗尽")
        
        if action == "engage" and context.top_threat_score > 0:
            reasons.append(f"最高威胁评分{context.top_threat_score:.2f}")
        
        if not reasons:
            reasons.append("态势正常")
        
        return f"决策：{action}。原因：{'；'.join(reasons)}"

    def _record_decision(self, result: DecisionResult):
        """记录决策历史"""
        self._decision_history.append(result)
        if len(self._decision_history) > self._max_history:
            self._decision_history.pop(0)

    def get_pending_commands(self) -> List[Command]:
        """获取待发送的指令"""
        return self._pending_commands.copy()

    def clear_pending_commands(self):
        """清空待发送指令"""
        self._pending_commands.clear()

    def get_current_context(self) -> Optional[DecisionContext]:
        """获取当前决策上下文"""
        return self._current_context

    def get_assigned_targets(self) -> Dict[str, str]:
        """获取当前目标分配"""
        return self._assigned_targets.copy()

    def clear_target_assignment(self, wingman_id: str):
        """清除僚机的目标分配"""
        if wingman_id in self._assigned_targets:
            del self._assigned_targets[wingman_id]

    def get_decision_history(self) -> List[DecisionResult]:
        """获取决策历史"""
        return self._decision_history.copy()

    def get_state_dict(self) -> Dict[str, Any]:
        """获取状态字典"""
        return {
            'current_phase': self._current_phase,
            'engagement_rule': self._engagement_rule.name,
            'assigned_targets': self._assigned_targets.copy(),
            'pending_commands': len(self._pending_commands),
            'decision_history_count': len(self._decision_history),
        }
