export type ClusterPresetMissionType =
  | 'search'
  | 'cluster_avoidance'
  | 'track_strike';
export type ClusterTaskState = 'created' | 'running' | 'paused' | 'completed' | 'failed' | 'cancelled';
export type ClusterTaskPhase =
  | 'idle'
  | 'takeoff'
  | 'patrol'
  | 'detect'
  | 'engage'
  | 'rtb'
  | 'completed';
export type ClusterExecutionMode = 'rule' | 'algorithm' | 'hybrid';
export type ClusterSearchRouteMode = 'lawnmower' | 'parallel' | 'expanding_square';
export type ClusterDecisionMode = 'open_loop' | 'software_closed' | 'human_in_loop';
export type ClusterAvoidancePathAlgorithm =
  | 'weighted_astar'
  | 'dstar_lite'
  | 'tangent_graph'
  | 'kinodynamic_rrt_star'
  | 'mappo'
  | 'maddpg';
export type ClusterStrikeTrackingAlgorithm =
  | 'lead_pursuit'
  | 'proportional_nav'
  | 'pure_pursuit';
export type ClusterOpponentBehavior =
  | 'strike_game'
  | 'maneuver'
  | 'search_pursue'
  | 'pursue'
  | 'hybrid_maneuver'
  | 'straight';

export type ClusterLogStatus = 'accepted' | 'executing' | 'completed' | 'failed' | 'cancelled';

export interface PatrolWaypoint {
  id: string;
  lat: number;
  lon: number;
  role?: 'start' | 'via' | 'end';
}

export interface OperationalBbox {
  min_lat: number;
  min_lon: number;
  max_lat: number;
  max_lon: number;
}

export interface ClusterThreatZoneInput {
  id: string;
  lat: number;
  lon: number;
  radius?: number;
  threat_level?: number;
  coalition?: 'red' | 'blue' | 'neutral';
}

export interface ClusterTaskCreateRequest {
  formation_type: string;
  operational_bbox: OperationalBbox;
  patrol_waypoints: Array<{ lat: number; lon: number }>;
  aircraft_configs?: Record<string, ClusterAircraftConfig>;
  force_config?: ClusterForceConfig;
  formations_plan?: FormationPlanInput[];
  preset_mission_type?: ClusterPresetMissionType;
  execution_mode?: ClusterExecutionMode;
  decision_mode?: ClusterDecisionMode;
  threat_zones?: ClusterThreatZoneInput[];
  auto_avoid_threat_zones?: boolean;
  search_route_mode?: ClusterSearchRouteMode;
  avoidance_path_algorithm?: ClusterAvoidancePathAlgorithm;
  strike_tracking_algorithm?: ClusterStrikeTrackingAlgorithm;
  opponent_behavior?: ClusterOpponentBehavior;
}

export interface FormationPlanInput {
  formation_id: string;
  formation_type: string;
  member_ids: string[];
  leader_id?: string;
  spacing_m?: number;
}

export interface ClusterAircraftInitState {
  ic_long_gc_deg: number;
  ic_lat_geod_deg: number;
  ic_h_sl_ft: number;
  ic_psi_true_deg: number;
  ic_u_fps: number;
}

export interface ClusterAircraftConfig {
  color: 'Red' | 'Blue';
  model: string;
  init_state: ClusterAircraftInitState;
  missile?: number;
  aircraft_type?: string;
  formation_role?: 'leader' | 'wingman' | 'free';
  formation_id?: string;
  datalink_type?: string;
  autonomy_level?: number;
  missile_type?: string;
  missile_loadout?: string[];
  cannon_ammo?: number;
  chaff_count?: number;
  flare_count?: number;
  flare_advanced?: boolean;
  max_fuel_lbs?: number;
  init_fuel_lbs?: number;
  init_fuel_fraction?: number;
  fuel_fraction?: number;
  radar_model?: string;
  irst_model?: string;
  rwr_model?: string;
  maws_model?: string;
  eo_model?: string;
  assigned_task?: string;
}

export interface ClusterForceUnitConfig {
  aircraft_count: number;
  aircraft_type: string;
  leader_callsign: string;
  formation_type: string;
}

export interface ClusterForceConfig {
  blue: ClusterForceUnitConfig;
  red: ClusterForceUnitConfig;
}

export interface ClusterCommandResponse {
  accepted: boolean;
  task_id?: number;
  correlation_id?: string;
  mission_id?: string;
  task_phase?: ClusterTaskPhase;
  task_state?: ClusterTaskState;
  preset_mission_type?: ClusterPresetMissionType;
  execution_mode?: ClusterExecutionMode;
  decision_mode?: ClusterDecisionMode;
  time_scale?: number;
  cluster_time_scale?: number;
  execution_strategy?: Record<string, any>;
  pending_command_id?: string;
  message?: string;
}

export interface ClusterFormationEventSummary {
  type: 'split' | 'merge' | string;
  reason?: string;
  step?: number;
  source?: string | string[];
  created?: string[];
  merged?: string;
}

export interface ClusterAdaptationMetrics {
  formation_locked?: boolean;
  gap_ratio?: number;
  gap_cells?: number;
  formation_splits?: number;
  formation_merges?: number;
  adaptation_events?: number;
  replan_count?: number;
  recent_formation_events?: ClusterFormationEventSummary[];
}

export interface ClusterMissionProgress {
  preset_type?: ClusterPresetMissionType;
  targets_identified?: number;
  targets_required?: number;
  objectives_met?: boolean;
  rtb_progress?: number;
  mission_complete?: boolean;
  adaptation?: ClusterAdaptationMetrics;
  search?: {
    enabled: boolean;
    coverage_ratio?: number;
    coverage_percent?: number;
    covered_cells?: number;
    total_cells?: number;
    target_ratio?: number;
    target_met?: boolean;
    route_mode?: ClusterSearchRouteMode;
    estimated_duration_s?: number;
    eta_remaining_s?: number;
  };
  avoidance?: {
    route_index?: number;
    route_total?: number;
    route_progress?: number;
    algorithm?: ClusterAvoidancePathAlgorithm | string;
    decision_mode?: ClusterDecisionMode | string;
    phase?: string;
    threat_version?: number;
    active_path_version?: number;
    candidate_path_version?: number;
    replan_count?: number;
    initial_planning_time_ms?: number;
    last_planning_time_ms?: number;
    last_replan_time_ms?: number;
    last_planning_status?: string;
    last_replan_trigger?: string;
    last_replan_outcome?: string;
    last_failure_reason?: string;
    pending_command_id?: string | null;
    runtime_replan_allowed?: boolean;
    replan_requires_approval?: boolean;
    active_path_frozen?: boolean;
    threat_exposure_s?: number;
    max_threat_exposure_s?: number;
    exposure_budget_ok?: boolean;
    cross_track_error_m?: number;
    corner_guard_active?: boolean;
    has_candidate_path?: boolean;
    /** Remaining polyline length for the active/rtb route (meters). */
    path_length_m?: number;
    progress_m?: number;
    remaining_m?: number;
    /** Full planned duration of the current route block (seconds). */
    estimated_duration_s?: number;
    /** Remaining ETA for the current route block; updates after threat replan. */
    eta_remaining_s?: number;
  };
  strike?: {
    targets_total?: number;
    targets_alive?: number;
    targets_destroyed?: number;
    targets_required?: number;
    targets_identified?: number;
    restrike_pending?: boolean;
    engage_approved?: boolean;
    assignments_frozen?: boolean;
    bda_complete?: boolean;
    mission_complete?: boolean;
    allocation_method?: string;
    assignments?: Record<string, string>;
    track_assignments?: Record<string, string>;
    frozen_targets?: Record<string, { lat: number; lon: number; alt?: number }>;
    aim_points?: Record<string, { lat: number; lon: number; alt?: number }>;
    engage_range_m?: number;
    in_engage_envelope?: boolean;
    tracking_algorithm?: string;
    opponent_behavior?: string;
    blue_tactical_modes?: Record<string, string>;
    route_mode?: ClusterSearchRouteMode;
    phase?: string;
    estimated_duration_s?: number;
    eta_remaining_s?: number;
  };
  /** Fleet-level remaining ETA for the active mission block. */
  estimated_duration_s?: number;
  eta_remaining_s?: number;
  comm_fusion?: {
    shared_track_count?: number;
    fused_track_count?: number;
    source_count?: number;
  };
}

export type ClusterAvoidancePathViz = {
  algorithm?: string;
  points: Array<{ lat: number; lon: number }>;
  threat_version?: number;
  total_distance_m?: number;
  min_threat_clearance_m?: number | null;
  metadata?: Record<string, unknown>;
};

export type ClusterAvoidanceGroupPathViz = {
  group_id: string;
  leader_id?: string | null;
  member_ids?: string[];
  formation_type?: string | null;
  initial_path?: ClusterAvoidancePathViz | null;
  active_path?: ClusterAvoidancePathViz | null;
  candidate_path?: ClusterAvoidancePathViz | null;
  rtb_path?: ClusterAvoidancePathViz | null;
};

export type ClusterAvoidanceViz = {
  algorithm?: string;
  decision_mode?: string;
  phase?: string;
  threat_version?: number;
  active_path_version?: number;
  candidate_path_version?: number;
  replan_count?: number;
  initial_planning_time_ms?: number;
  last_planning_time_ms?: number;
  last_replan_time_ms?: number;
  last_planning_status?: string;
  last_replan_trigger?: string;
  last_replan_outcome?: string;
  last_failure_reason?: string;
  pending_command_id?: string | null;
  runtime_replan_allowed?: boolean;
  replan_requires_approval?: boolean;
  active_path_frozen?: boolean;
  threat_exposure_s?: number;
  max_threat_exposure_s?: number;
  exposure_budget_ok?: boolean;
  path_tracking?: {
    completion_ratio?: number;
    cross_track_error_m?: number;
    applied_lookahead_m?: number;
    base_lookahead_m?: number;
    corner_guard_active?: boolean;
  };
  initial_path?: ClusterAvoidancePathViz | null;
  active_path?: ClusterAvoidancePathViz | null;
  candidate_path?: ClusterAvoidancePathViz | null;
  rtb_path?: ClusterAvoidancePathViz | null;
  /** One route bundle per sub-formation / singleton when formations are split. */
  group_paths?: ClusterAvoidanceGroupPathViz[];
  group_count?: number;
};

export type CoverageGridCell = {
  row: number;
  col: number;
  covered: boolean;
  bounds: {
    min_lat: number;
    max_lat: number;
    min_lon: number;
    max_lon: number;
  };
};

export type OrchestrationActiveTarget = {
  lat: number;
  lon: number;
  kind?: string;
};

export type AgentOrchestrationRoute = {
  agent_id: string;
  coalition: 'red' | 'blue';
  formation_id?: string | null;
  is_leader?: boolean;
  route_mode?: string;
  planned_route: Array<{ lat: number; lon: number }>;
  route_index?: number;
  active_target?: OrchestrationActiveTarget | null;
  is_gap_assignee?: boolean;
  alive?: boolean;
  assigned_task?: string;
  partition?: { center?: number[]; width_km?: number; height_km?: number };
};

export type ClusterOrchestrationPayload = {
  route_mode?: string;
  partition_mode?: string;
  row_spacing_km?: number;
  row_spacing_meta?: Record<string, unknown>;
  agents?: Record<string, AgentOrchestrationRoute>;
  departure_points?: Record<string, { lat: number; lon: number }>;
  patrol_routes_latlon?: Record<string, Array<{ lat: number; lon: number }>>;
  frozen_targets?: Record<string, OrchestrationActiveTarget>;
  strike_aim_points?: Record<string, OrchestrationActiveTarget>;
};

export interface ClusterMissionProfileInfo {
  preset_type: ClusterPresetMissionType;
  display_name: string;
  mission_type: string;
  default_phases: string[];
  default_formation: string;
  path_planner_mode: string;
  engagement_rule: string;
  allow_engage: boolean;
  requires_threat_zones: boolean;
  description: string;
}

export interface PendingCommandInfo {
  command_id: string;
  task_id: number;
  action: string;
  payload: Record<string, any>;
  status: string;
  created_at: string;
  resolved_at?: string | null;
  resolved_by?: string | null;
  reject_reason?: string | null;
}

export interface ClusterTaskLogItem {
  id: string;
  task_id: number;
  timestamp: string;
  phase: ClusterTaskPhase;
  action: string;
  status: ClusterLogStatus;
  message: string;
  reason?: string | null;
  correlation_id?: string | null;
}

export interface ClusterTemplateIndexItem {
  name: string;
  updated_at: string;
}

export interface ClusterTemplateLoadResponse {
  name: string;
  updated_at: string;
  payload: ClusterTaskCreateRequest;
  yaml_text: string;
}

export interface DetectedTargetInfo {
  target_id: string;
  position: { lat?: number; lon?: number; alt?: number };
  velocity: { vx?: number; vy?: number; speed?: number };
  position_error: { x?: number; y?: number };
  fine_position_error?: { z?: number };
  velocity_error: { vx?: number; vy?: number; vz?: number };
  target_type: string;
  confidence: number;
  recognized: boolean;
}

export interface DetectionInfoResponse {
  task_id: number;
  detection_enabled: boolean;
  recognition_enabled: boolean;
  detection_range_m: number;
  detection_range_km: number;
  detection_capacity: number;
  position_error_spec: { min: number; max: number; unit: string };
  fine_position_error_spec: { min: number; max: number; unit: string };
  velocity_error_spec: { min: number; max: number; unit: string };
  detected_count: number;
  targets: DetectedTargetInfo[];
}

export interface MeshNetworkStatus {
  task_id: number;
  mesh_mode: string;
  active_nodes: number;
  active_links: number;
  avg_latency_ms: number;
  datalink_loss_count: number;
  auto_reposition_enabled: boolean;
}

export interface FormationTypeInfo {
  id: string;
  label: string;
  description: string;
}

export interface RecognitionWindowInfo {
  window_id: string;
  target_id: string;
  target_type: string;
  confidence: number;
  recognized: boolean;
  bda?: boolean;
  position: { lat?: number; lon?: number; alt?: number };
  video_feed_url: string;
  thumbnail_url: string;
  captured_at_step?: number;
}

export interface SubFormationInfo {
  sub_id: string;
  formation_type: string;
  member_ids: string[];
  leader_id?: string | null;
}

export interface SubFormationGroupInput {
  sub_id: string;
  member_ids: string[];
  formation_type: string;
  leader_id?: string;
}

export interface ClusterFormationExtractRequest {
  source_formation_id: string;
  extract_member_ids: string[];
  new_formation_id: string;
  new_formation_type: string;
  new_leader_id: string;
  spacing_m?: number;
}

export interface ClusterFormationMergeRequest {
  formation_ids: string[];
  formation_type: string;
  leader_id: string;
  new_formation_id?: string;
  spacing_m?: number;
}

export interface CoordinateItem {
  id: string;
  model: string;
  lat: number;
  lon: number;
  alt: number;
}
