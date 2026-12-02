"""
指挥决策系统

实现分层指挥决策，包括：
- 战略级决策：任务目标、整体战术意图
- 战术级决策：目标分配、编队调整、时机选择
- 执行级决策：具体动作指令
"""

from .decision_system import (
    CommandDecisionSystem,
    Command,
    DecisionLevel,
    CommandType,
    EngagementRule,
    DecisionContext,
    DecisionResult,
)

__all__ = [
    "CommandDecisionSystem",
    "Command",
    "DecisionLevel",
    "CommandType",
    "EngagementRule",
    "DecisionContext",
    "DecisionResult",
]
