"""
集群控制相关 Schema
"""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


ClusterTaskPhase = Literal[
    "idle",
    "takeoff",
    "patrol",
    "detect",
    "engage",
    "rtb",
    "completed",
]
ClusterTaskState = Literal["created", "running", "paused", "completed", "failed", "cancelled"]
ClusterExecutionMode = Literal["rule", "algorithm", "hybrid"]
ClusterPresetMissionType = Literal[
    "search",
    "cluster_avoidance",
    "track_strike",
]
ClusterDecisionMode = Literal["open_loop", "software_closed", "human_in_loop"]
ClusterCommandStatus = Literal["accepted", "executing", "completed", "failed", "cancelled"]
ClusterSearchRouteMode = Literal["lawnmower", "parallel", "expanding_square"]
ClusterAvoidancePathAlgorithm = Literal[
    "weighted_astar",
    "dstar_lite",
    "tangent_graph",
    "kinodynamic_rrt_star",
    "mappo",
    "maddpg",
]
ClusterStrikeTrackingAlgorithm = Literal[
    "lead_pursuit",
    "proportional_nav",
    "pure_pursuit",
]
ClusterOpponentBehavior = Literal[
    "strike_game",
    "maneuver",
    "search_pursue",
    "pursue",
    "hybrid_maneuver",
    "straight",
]


class PatrolWaypointIn(BaseModel):
    lat: float
    lon: float


class OperationalBboxIn(BaseModel):
    min_lat: float
    min_lon: float
    max_lat: float
    max_lon: float


class ClusterAircraftInitStateIn(BaseModel):
    # 经纬度范围校验：经度 [-180, 180]，纬度 [-90, 90]
    ic_long_gc_deg: float = Field(..., ge=-180.0, le=180.0)
    ic_lat_geod_deg: float = Field(..., ge=-90.0, le=90.0)
    ic_h_sl_ft: float
    ic_psi_true_deg: float
    ic_u_fps: float


class ClusterAircraftConfigIn(BaseModel):
    color: Literal["Red", "Blue"]
    model: str = Field(..., min_length=1, max_length=64)
    init_state: ClusterAircraftInitStateIn
    missile: Optional[int] = None
    aircraft_type: Optional[str] = None
    formation_role: Optional[Literal["leader", "wingman", "free"]] = None
    formation_id: Optional[str] = None
    datalink_type: Optional[str] = None
    autonomy_level: Optional[int] = None
    missile_type: Optional[str] = None
    missile_loadout: Optional[List[str]] = None
    cannon_ammo: Optional[int] = None
    chaff_count: Optional[int] = None
    flare_count: Optional[int] = None
    flare_advanced: Optional[bool] = None
    max_fuel_lbs: Optional[float] = None
    init_fuel_lbs: Optional[float] = None
    init_fuel_fraction: Optional[float] = None
    fuel_fraction: Optional[float] = None
    radar_model: Optional[str] = None
    irst_model: Optional[str] = None
    rwr_model: Optional[str] = None
    maws_model: Optional[str] = None
    eo_model: Optional[str] = None
    assigned_task: Optional[str] = None


class ClusterForceUnitIn(BaseModel):
    # 避障允许蓝方(敌方)为 0；其它任务在 API 层仍校验红蓝均 > 0。
    # 单方最大无人机数量上限（系统支持上限 15 架）
    aircraft_count: int = Field(1, ge=0, le=15)
    aircraft_type: str = Field("fighter", min_length=1, max_length=64)
    leader_callsign: str = Field("Leader", min_length=1, max_length=64)
    formation_type: str = Field("line", min_length=1, max_length=32)


class ClusterForceConfigIn(BaseModel):
    blue: ClusterForceUnitIn
    red: ClusterForceUnitIn


class ThreatZoneIn(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    lat: float
    lon: float
    radius: float = Field(100.0, ge=10.0, le=200000.0)
    threat_level: float = Field(0.8, ge=0.0, le=1.0)
    coalition: Literal["red", "blue", "neutral"] = "red"


class FormationPlanIn(BaseModel):
    formation_id: str = Field(..., min_length=1, max_length=32)
    formation_type: str = Field("line", min_length=1, max_length=32)
    member_ids: List[str] = Field(default_factory=list)
    leader_id: Optional[str] = None
    spacing_m: float = Field(50.0, ge=50.0, le=5000.0)


class ClusterTaskCreateRequest(BaseModel):
    formation_type: str = Field(..., min_length=1, max_length=32)
    operational_bbox: OperationalBboxIn
    patrol_waypoints: List[PatrolWaypointIn] = Field(default_factory=list)
    aircraft_configs: Optional[Dict[str, ClusterAircraftConfigIn]] = None
    force_config: Optional[ClusterForceConfigIn] = None
    formations_plan: Optional[List[FormationPlanIn]] = None
    preset_mission_type: ClusterPresetMissionType = Field(
        default="search",
        description="预设任务类型：搜索 / 避障 / 对抗打击",
    )
    execution_mode: Optional[ClusterExecutionMode] = Field(
        default=None,
        description="算法控制模式：规则 / 算法 / 混合",
    )
    decision_mode: ClusterDecisionMode = Field(
        default="software_closed",
        description="决策模式：开环 / 闭环 / 人在回路",
    )
    threat_zones: Optional[List[ThreatZoneIn]] = Field(
        default=None,
        description="威胁区列表，避障任务建议提供",
    )
    auto_avoid_threat_zones: bool = Field(
        default=True,
        description="是否启用威胁区自动规避",
    )
    search_route_mode: ClusterSearchRouteMode = Field(
        default="lawnmower",
        description="搜索任务航迹模式：BCP / PTS / ESS",
    )
    avoidance_path_algorithm: ClusterAvoidancePathAlgorithm = Field(
        default="weighted_astar",
        description="突防路径规划算法：Weighted A* / Tangent Graph / Kinodynamic RRT* / MAPPO / MADDPG",
    )
    strike_tracking_algorithm: ClusterStrikeTrackingAlgorithm = Field(
        default="lead_pursuit",
        description="对抗打击导引算法：LP / PN / PP",
    )
    opponent_behavior: ClusterOpponentBehavior = Field(
        default="strike_game",
        description="敌方行为算法：红蓝博弈 / 机动规避 / 搜索追击 / 最近追击 / 混合机动 / 直飞",
    )


class RuntimeThreatUpdateRequest(BaseModel):
    threat_zones: List[ThreatZoneIn] = Field(default_factory=list)


class RuntimeAvoidanceRouteUpdateRequest(BaseModel):
    """Mid-mission patrol/goal update for closed/human avoidance."""

    patrol_waypoints: List[PatrolWaypointIn] = Field(default_factory=list)
    force_replan: bool = Field(
        default=True,
        description="是否在更新终点后立即按决策模式触发重规划",
    )


class ClusterFormationChangeRequest(BaseModel):
    formation_type: str = Field(..., min_length=1, max_length=32)
    formation_id: Optional[str] = Field(None, min_length=1, max_length=32)


class ClusterEngageRequest(BaseModel):
    command: Literal["track", "encircle", "strike"] = "strike"


class ClusterTimeScaleRequest(BaseModel):
    time_scale: float = Field(..., gt=0.0, le=8.0)


class ClusterCommandResponse(BaseModel):
    accepted: bool = True
    task_id: Optional[int] = None
    correlation_id: Optional[str] = None
    mission_id: Optional[str] = None
    task_phase: Optional[ClusterTaskPhase] = None
    task_state: Optional[ClusterTaskState] = None
    preset_mission_type: Optional[ClusterPresetMissionType] = None
    execution_mode: Optional[ClusterExecutionMode] = None
    decision_mode: Optional[ClusterDecisionMode] = None
    execution_strategy: Optional[Dict[str, Any]] = None
    time_scale: Optional[float] = None
    pending_command_id: Optional[str] = None
    message: Optional[str] = None


class ClusterCommandApproveRequest(BaseModel):
    operator: str = Field("operator", min_length=1, max_length=64)


class ClusterCommandRejectRequest(BaseModel):
    reason: str = Field("", max_length=256)
    operator: str = Field("operator", min_length=1, max_length=64)


class PendingCommandResponse(BaseModel):
    command_id: str
    task_id: int
    action: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    status: str
    created_at: str
    resolved_at: Optional[str] = None
    resolved_by: Optional[str] = None
    reject_reason: Optional[str] = None


class ClusterMissionProfileResponse(BaseModel):
    preset_type: str
    display_name: str
    mission_type: str
    default_phases: List[str] = Field(default_factory=list)
    default_formation: str = "line"
    path_planner_mode: str = "direct"
    engagement_rule: str = "weapons_hold"
    allow_engage: bool = True
    requires_threat_zones: bool = False
    description: str = ""


class ClusterTaskLogResponse(BaseModel):
    id: str
    task_id: int
    timestamp: str
    phase: ClusterTaskPhase
    action: str
    status: ClusterCommandStatus
    message: str
    reason: Optional[str] = None
    correlation_id: Optional[str] = None


class ClusterTemplateIndexResponse(BaseModel):
    name: str
    updated_at: str


class ClusterTemplateSaveRequest(BaseModel):
    payload: ClusterTaskCreateRequest


class ClusterTemplateLoadResponse(BaseModel):
    name: str
    updated_at: str
    payload: ClusterTaskCreateRequest
    yaml_text: str


class ClusterTemplateRenameRequest(BaseModel):
    new_name: str = Field(..., min_length=1, max_length=64)


class SubFormationGroupIn(BaseModel):
    sub_id: str = Field(..., min_length=1, max_length=32)
    member_ids: List[str] = Field(default_factory=list)
    formation_type: str = Field("line", min_length=1, max_length=32)
    leader_id: Optional[str] = None


class ClusterSplitRequest(BaseModel):
    group_plan: List[SubFormationGroupIn] = Field(..., min_length=2)


class ClusterCombineRequest(BaseModel):
    formation_ids: List[str] = Field(..., min_length=2)
    formation_type: str = Field(..., min_length=1, max_length=32)
    leader_id: str = Field(..., min_length=1, max_length=64)
    new_formation_id: Optional[str] = Field(None, min_length=1, max_length=32)
    spacing_m: float = Field(50.0, ge=50.0, le=5000.0)


class ClusterFormationExtractRequest(BaseModel):
    source_formation_id: str = Field(..., min_length=1, max_length=32)
    extract_member_ids: List[str] = Field(..., min_length=1)
    new_formation_id: str = Field(..., min_length=1, max_length=32)
    new_formation_type: str = Field(..., min_length=1, max_length=32)
    new_leader_id: str = Field(..., min_length=1, max_length=64)
    spacing_m: float = Field(50.0, ge=50.0, le=5000.0)


class CoordinateItemIn(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    model: str = Field("fighter", min_length=1, max_length=64)
    lat: float
    lon: float
    alt: float = Field(6000.0, ge=0, le=30000)


class CoordinateImportRequest(BaseModel):
    coordinates: List[CoordinateItemIn] = Field(..., min_length=1)


class DetectedTargetResponse(BaseModel):
    target_id: str
    position: Dict[str, float] = Field(default_factory=dict)
    velocity: Dict[str, float] = Field(default_factory=dict)
    position_error: Dict[str, float] = Field(default_factory=dict)
    fine_position_error: Dict[str, float] = Field(default_factory=dict)
    velocity_error: Dict[str, float] = Field(default_factory=dict)
    target_type: str = "unknown"
    confidence: float = 0.0
    recognized: bool = False


class DetectionInfoResponse(BaseModel):
    task_id: int
    detection_enabled: bool = True
    recognition_enabled: bool = True
    detection_range_m: float = Field(default=10000.0, description="探测距离（米）")
    detection_range_km: float = Field(default=10.0, description="探测距离（公里，兼容字段）")
    detection_capacity: int = Field(default=10, description="同时探测容量（▲≥10）")
    position_error_spec: Dict[str, Any] = Field(default_factory=dict)
    fine_position_error_spec: Dict[str, Any] = Field(default_factory=dict)
    velocity_error_spec: Dict[str, Any] = Field(default_factory=dict)
    detected_count: int = 0
    targets: List[DetectedTargetResponse] = Field(default_factory=list)


class DetectionToggleRequest(BaseModel):
    enabled: bool = True


class RecognitionToggleRequest(BaseModel):
    enabled: bool = True


class InjectCommLossRequest(BaseModel):
    agent_uid: Optional[str] = None


class FormationTypeResponse(BaseModel):
    id: str
    label: str
    description: str = ""


class MeshNetworkStatusResponse(BaseModel):
    task_id: int
    mesh_mode: str = "decentralized"
    active_nodes: int = 0
    active_links: int = 0
    avg_latency_ms: float = 0.0
    datalink_loss_count: int = 0
    auto_reposition_enabled: bool = True


class RecognitionWindowResponse(BaseModel):
    window_id: str
    target_id: str
    target_type: str = "unknown"
    confidence: float = 0.0
    recognized: bool = False
    bda: bool = False
    position: Dict[str, float] = Field(default_factory=dict)
    video_feed_url: str = ""
    thumbnail_url: str = ""
    captured_at_step: Optional[int] = None


class SubFormationResponse(BaseModel):
    sub_id: str
    formation_type: str
    member_ids: List[str] = Field(default_factory=list)
    leader_id: Optional[str] = None
