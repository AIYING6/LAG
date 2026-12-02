"""
集群控制配置模块

定义集群控制任务默认参数，包括：
- 默认编队类型
- 作战范围默认值
- 巡逻点数量约束
- 日志保留策略
"""

from typing import Dict, Any, Optional

from .base_config import BaseConfig, ConfigField

_default_cluster_control_config: Optional["ClusterControlConfig"] = None


class ClusterControlConfig(BaseConfig):
    """集群控制配置。"""

    _field_metadata = {
        "scene_type": ConfigField(
            name="scene_type",
            type=str,
            default="NvM",
            choices=["single", "1v1", "NvM"],
            description="场景类型",
            category="scene",
        ),
        "weapon_type": ConfigField(
            name="weapon_type",
            type=str,
            default="armed",
            choices=["none", "armed"],
            description="武器类型",
            category="combat",
        ),
        "control_structure": ConfigField(
            name="control_structure",
            type=str,
            default="hierarchical",
            choices=["direct", "hierarchical"],
            description="控制结构",
            category="command",
        ),
        "initial_posture": ConfigField(
            name="initial_posture",
            type=str,
            default="opposite",
            choices=["opposite", "pursue", "parallel", "random", "custom"],
            description="初始态势",
            category="scene",
        ),
        "red_count": ConfigField(
            name="red_count",
            type=int,
            default=2,
            min_value=1,
            max_value=64,
            description="红方数量默认值",
            category="aircraft",
        ),
        "blue_count": ConfigField(
            name="blue_count",
            type=int,
            default=3,
            min_value=1,
            max_value=64,
            description="蓝方数量默认值",
            category="aircraft",
        ),
        "enable_sensor_system": ConfigField(
            name="enable_sensor_system",
            type=bool,
            default=True,
            description="是否启用传感器系统",
            category="feature",
        ),
        "enable_situation_awareness": ConfigField(
            name="enable_situation_awareness",
            type=bool,
            default=True,
            description="是否启用态势感知",
            category="feature",
        ),
        "enable_command_decision": ConfigField(
            name="enable_command_decision",
            type=bool,
            default=True,
            description="是否启用指挥决策",
            category="feature",
        ),
        "enable_task_formation_policy": ConfigField(
            name="enable_task_formation_policy",
            type=bool,
            default=True,
            description="是否启用任务驱动队形策略",
            category="feature",
        ),
        "enable_path_planning": ConfigField(
            name="enable_path_planning",
            type=bool,
            default=True,
            description="是否启用路径规划",
            category="feature",
        ),
        "enable_tactics_module": ConfigField(
            name="enable_tactics_module",
            type=bool,
            default=True,
            description="是否启用战术库",
            category="feature",
        ),
        "battle_mode": ConfigField(
            name="battle_mode",
            type=str,
            default="shared",
            choices=["selfplay", "baseline", "shared", "none"],
            description="对战模式",
            category="combat",
        ),
        "enable_advanced_features": ConfigField(
            name="enable_advanced_features",
            type=bool,
            default=True,
            description="是否启用高级功能组",
            category="feature",
        ),
        "default_execution_mode": ConfigField(
            name="default_execution_mode",
            type=str,
            default="hybrid",
            choices=["rule", "algorithm", "hybrid"],
            description="集群任务默认执行模式",
            category="command",
        ),
        "default_formation_type": ConfigField(
            name="default_formation_type",
            type=str,
            default="wedge",
            choices=["line", "wedge", "column", "diamond"],
            description="默认编队类型",
            category="formation",
        ),
        "min_patrol_waypoints": ConfigField(
            name="min_patrol_waypoints",
            type=int,
            default=1,
            min_value=1,
            max_value=20,
            description="最少巡逻点数量",
            category="patrol",
        ),
        "max_patrol_waypoints": ConfigField(
            name="max_patrol_waypoints",
            type=int,
            default=20,
            min_value=1,
            max_value=200,
            description="最大巡逻点数量",
            category="patrol",
        ),
        "default_operational_bbox": ConfigField(
            name="default_operational_bbox",
            type=dict,
            default={
                "min_lat": 30.0,
                "min_lon": 116.0,
                "max_lat": 40.0,
                "max_lon": 122.0,
            },
            description="默认作战矩形范围",
            category="area",
        ),
        "command_ack_timeout_sec": ConfigField(
            name="command_ack_timeout_sec",
            type=float,
            default=1.0,
            min_value=0.1,
            max_value=10.0,
            unit="s",
            description="指令回执超时",
            category="runtime",
        ),
        "log_retention_sec": ConfigField(
            name="log_retention_sec",
            type=int,
            default=7200,
            min_value=60,
            max_value=86400,
            unit="s",
            description="日志保留时间",
            category="logging",
        ),
        "max_log_entries": ConfigField(
            name="max_log_entries",
            type=int,
            default=2000,
            min_value=100,
            max_value=50000,
            description="最大日志条数",
            category="logging",
        ),
        "allow_force_engage": ConfigField(
            name="allow_force_engage",
            type=bool,
            default=False,
            description="是否允许强制打击模式",
            category="engage",
        ),
        "max_cluster_size": ConfigField(
            name="max_cluster_size",
            type=int,
            default=22,
            min_value=2,
            max_value=64,
            description="集群最大无人机数量（真·11v11=22）",
            category="cluster",
        ),
        "supported_aircraft_models": ConfigField(
            name="supported_aircraft_models",
            type=list,
            default=["fighter", "reconnaissance"],
            description="支持的无人机机型列表（至少2种）",
            category="aircraft",
        ),
        "detection_range_m": ConfigField(
            name="detection_range_m",
            type=float,
            default=10000.0,
            min_value=10.0,
            max_value=200000.0,
            unit="m",
            description="探测距离（米，▲≥10km）",
            category="detection",
        ),
        "detection_capacity": ConfigField(
            name="detection_capacity",
            type=int,
            default=10,
            min_value=1,
            max_value=256,
            description="最大同时探测/识别目标数（▲≥10）",
            category="detection",
        ),
        "position_error_range": ConfigField(
            name="position_error_range",
            type=list,
            default=[-1.0, 1.0],
            description="位置误差范围（米）",
            category="detection",
        ),
        "velocity_error_range": ConfigField(
            name="velocity_error_range",
            type=list,
            default=[-0.5, 0.5],
            description="速度误差范围（米/秒）",
            category="detection",
        ),
        "fine_position_error_range": ConfigField(
            name="fine_position_error_range",
            type=list,
            default=[-0.5, 0.5],
            description="精细位置误差范围（米）",
            category="detection",
        ),
        "recognition_window_enabled": ConfigField(
            name="recognition_window_enabled",
            type=bool,
            default=True,
            description="是否启用识别小窗口",
            category="recognition",
        ),
        "recognition_window_max_count": ConfigField(
            name="recognition_window_max_count",
            type=int,
            default=8,
            min_value=1,
            max_value=16,
            description="最大识别小窗口数量",
            category="recognition",
        ),
        "auto_reposition_enabled": ConfigField(
            name="auto_reposition_enabled",
            type=bool,
            default=True,
            description="是否启用自动补位",
            category="formation",
        ),
        "auto_rtb_fuel_threshold": ConfigField(
            name="auto_rtb_fuel_threshold",
            type=float,
            default=0.15,
            min_value=0.05,
            max_value=0.5,
            description="自动返航油量阈值（百分比）",
            category="rtb",
        ),
        "max_sub_formations": ConfigField(
            name="max_sub_formations",
            type=int,
            default=4,
            min_value=2,
            max_value=8,
            description="最大子编队数量（拆分上限）",
            category="formation",
        ),
        "task_allocator_max_assignments": ConfigField(
            name="task_allocator_max_assignments",
            type=int,
            default=4,
            min_value=1,
            max_value=32,
            description="任务分配最大目标数量",
            category="mission",
        ),
        "task_allocator_min_score": ConfigField(
            name="task_allocator_min_score",
            type=float,
            default=0.3,
            min_value=0.0,
            max_value=1.0,
            description="任务分配最小分数阈值",
            category="mission",
        ),
        "task_allocator_allow_shared": ConfigField(
            name="task_allocator_allow_shared",
            type=bool,
            default=True,
            description="是否允许共享目标分配",
            category="mission",
        ),
        "mission_complete_hold_steps": ConfigField(
            name="mission_complete_hold_steps",
            type=int,
            default=3,
            min_value=1,
            max_value=50,
            description="任务完成保持步数",
            category="mission",
        ),
        "attack_complete_distance": ConfigField(
            name="attack_complete_distance",
            type=float,
            default=1500.0,
            min_value=100.0,
            max_value=5000.0,
            description="攻击完成距离阈值（米）",
            category="mission",
        ),
        "defend_safe_distance": ConfigField(
            name="defend_safe_distance",
            type=float,
            default=8000.0,
            min_value=1000.0,
            max_value=50000.0,
            description="防御安全距离阈值（米）",
            category="mission",
        ),
        "escort_complete_distance": ConfigField(
            name="escort_complete_distance",
            type=float,
            default=3000.0,
            min_value=1000.0,
            max_value=50000.0,
            description="护航完成距离阈值（米）",
            category="mission",
        ),
        "command_decision_interval": ConfigField(
            name="command_decision_interval",
            type=float,
            default=1.0,
            min_value=0.1,
            max_value=10.0,
            unit="s",
            description="指挥决策间隔",
            category="command",
        ),
        "command_critical_threat": ConfigField(
            name="command_critical_threat",
            type=int,
            default=4,
            min_value=0,
            max_value=10,
            description="指挥决策的高威胁阈值",
            category="command",
        ),
        "command_low_fuel_threshold": ConfigField(
            name="command_low_fuel_threshold",
            type=float,
            default=0.2,
            min_value=0.05,
            max_value=0.5,
            description="低油量阈值",
            category="command",
        ),
        "command_low_health_threshold": ConfigField(
            name="command_low_health_threshold",
            type=float,
            default=0.3,
            min_value=0.05,
            max_value=0.5,
            description="低血量阈值",
            category="command",
        ),
        "path_replan_interval": ConfigField(
            name="path_replan_interval",
            type=float,
            default=5.0,
            min_value=0.5,
            max_value=60.0,
            unit="s",
            description="路径重规划间隔",
            category="path",
        ),
    }

    def validate_operational_bbox(self, bbox: Dict[str, Any]) -> bool:
        """校验作战范围。"""
        try:
            min_lat = float(bbox["min_lat"])
            min_lon = float(bbox["min_lon"])
            max_lat = float(bbox["max_lat"])
            max_lon = float(bbox["max_lon"])
        except (KeyError, TypeError, ValueError):
            return False
        if min_lat >= max_lat or min_lon >= max_lon:
            return False
        return -90 <= min_lat <= 90 and -90 <= max_lat <= 90 and -180 <= min_lon <= 180 and -180 <= max_lon <= 180


def get_cluster_control_config() -> ClusterControlConfig:
    """获取集群控制配置（LAG 简化：无全局 ConfigManager）。"""
    global _default_cluster_control_config
    if _default_cluster_control_config is None:
        _default_cluster_control_config = ClusterControlConfig()
    return _default_cluster_control_config

