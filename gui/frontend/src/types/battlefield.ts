
export type Coalition = 'Red' | 'Blue';


export interface AircraftState {
  uid: string;
  timestamp: number;
  
  longitude: number;
  latitude: number;
  altitude: number;
  

  pitch: number;
  heading: number;
  
  velocity_north: number;
  velocity_east: number;
  velocity_down: number;
  speed: number;
  

  coalition: Coalition;
  model: string;
  alive: boolean;
  fuel: number;

  missiles_fired: number;

  current_tactic?: string;
  target_id?: string;
  formation_role?: string;

  radar_locked?: boolean;
  radar_target?: string;
}


export interface Aircraft {
  id: string;
  name?: string;
  position: {
    lon: number;
    lat: number;
    alt: number;
  };
  attitude: {
    heading: number;
    pitch: number;
    roll: number;
  };
  velocity: {
    speed: number;
    vx: number;
    vy: number;
    vz: number;
  };
  coalition: 'red' | 'blue';
  type: string;
  status: 'active' | 'destroyed' | 'returning';

  fuel?: number;
  health?: number;
  weaponStatus?: WeaponStatus;
  sensorStatus?: SensorStatus;
  formationInfo?: FormationInfo;
  tacticalInfo?: TacticalInfo;
  communicationInfo?: CommunicationInfo;

  // Runtime capability and damage state (optional, from simulation websocket)
  aircraft_type?: string;
  is_manned?: boolean;
  is_expendable?: boolean;
  survival_priority?: number;

  current_g?: number;
  g_limit_exceeded?: boolean;
  g_limit_auto_clamp_supported?: boolean;

  mobility_effectiveness?: number;
  sensor_effectiveness?: number;
  comm_effectiveness?: number;
  weapon_effectiveness?: number;

  mobility_damage?: number;
  sensor_damage?: number;
  comm_damage?: number;
  weapon_damage?: number;

  min_autonomy?: number;
  max_autonomy?: number;
  default_autonomy?: number;
  autonomy_level?: number;
  datalink_required?: boolean;
  datalink_active?: boolean;
  datalink_autonomy_degraded?: boolean;
  can_be_leader?: boolean;
  is_formation_leader?: boolean;

  has_radar?: boolean;
  has_irst?: boolean;
  has_rwr?: boolean;

  can_carry_missiles?: boolean;
  max_missiles?: number;
}


export interface MissileState {
  uid: string;
  timestamp: number;
  
  longitude: number;
  latitude: number;
  altitude: number;
  
  parent_aircraft: string;
  target_id?: string;
  speed: number;
  time_to_impact?: number;
  is_active: boolean;
}


export interface Missile {
  id: string;
  position: { 
    lon: number; 
    lat: number; 
    alt: number; 
  };
  velocity: { 
    speed: number;
    vx?: number;
    vy?: number;
    vz?: number;
  };
  target_id?: string;
  guidance?: string;
  coalition: 'red' | 'blue';
  attitude?: {
    heading?: number;
    pitch?: number;
    roll?: number;
  };
  status?: 'active' | 'hit' | 'destroyed' | 'miss';
  type?: string;
  parent_id?: string;
  time_to_impact?: number;
}


export interface TrajectoryPoint {
  timestamp: number;
  longitude: number;
  latitude: number;
  altitude: number;
  heading: number;
  speed: number;
}


export interface RadarDetection {
  detector_id: string;
  target_id: string;
  timestamp: number;
  detection_range: number;
  detection_angle: number;
  signal_strength: number;
  locked: boolean;
}

export type ThreatZoneType = 'missile' | 'aircraft' | 'no_escape_zone' | 'sam' | 'radar';

export interface ThreatZone {
  id: string;
  type: ThreatZoneType;
  center: { lon: number; lat: number };
  radius: number;
  threat_level?: number;
  coalition: 'red' | 'blue';
  /** Situation-derived moving keep-out (for example a blue hunter). */
  is_dynamic?: boolean;
  source_id?: string;
}


export interface ThreatZoneState {
  id: string;
  type: ThreatZoneType;
  center_lon: number;
  center_lat: number;
  radius: number;
  threat_level: number;
  coalition: Coalition;
}


export type LinkType = 'data' | 'voice' | 'radar_share' | 'command';


export interface CommunicationLink {
  from_id: string;
  to_id: string;
  link_type: LinkType;
  signal_quality?: number;
  bandwidth: number;
  latency: number;
}


export type RadarMode =
  | 'search'
  | 'track'
  | 'tws'
  | 'TWS'
  | 'stt'
  | 'acm'
  | 'illuminating'
  | 'standby'
  | 'off';

export interface SensorStatus {
  radar?: {
    mode: RadarMode;
    range: number;
    azimuth: number;
    azimuth_fov?: number;
    elevation_fov?: number;
    beam_width?: number;
    locked_target?: string;
    tracked_target_ids?: string[];
    detected_targets: number;
    model?: string;
  };
  irst?: {
    active: boolean;
    range: number;
    detected_targets: number;
    tracked_target_ids?: string[];
    locked_target?: string;
  };
  rwr?: {
    alerts: Array<{
      direction: number;    
      type: string;          
      priority: 'low' | 'medium' | 'high' | 'critical';
    }>;
  };
  maws?: {
    active: boolean;
    incoming_missiles: number;
    alerts: Array<{
      direction: number;
      time_to_impact?: number;
    }>;
  };
  eo?: {
    active: boolean;
    mode: string;
    model?: string;
    contacts: number;
    locked: boolean;
    locked_target?: string;
    contact_ids?: string[];
    laser_active: boolean;
    visibility: number;
    is_day: boolean;
    current_fov: number;
  };
  fusion?: {
    enabled: boolean;
    track_count: number;
    reliable_count: number;
    track_ids?: string[];
    top_track_id?: string;
    top_track_confidence?: number;
    top_track_quality?: string;
  };
}


export interface MissileMount {
  type: string;         
  guidance: 'IR' | 'SARH' | 'ARH';
  remaining: number;
  total: number;
  status: 'ready' | 'launching' | 'empty';
}


export interface WeaponStatus {
  missiles: MissileMount[];
  total_remaining: number;
  total_capacity: number;
  countermeasures?: {
    chaff: number;
    flare: number;
    total_chaff: number;
    total_flare: number;
  };
  guns?: {
    rounds: number;
    total: number;
  };
}


export type FormationRole = 'leader' | 'wingman' | 'free';


export interface FormationInfo {
  role: FormationRole;
  formation_id?: string;
  formation_type?: string;   
  leader_id?: string;
  quality?: number;           
  position_error?: {
    x: number;
    y: number;
    magnitude: number;
  };
}


export type MissionType = 'ATTACK' | 'DEFEND' | 'ESCORT' | 'PATROL' | 'RECON' | 'SUPPORT' | 'RTB' | 'INTERCEPT';

export interface TacticalInfo {
  current_tactic?: string;
  mission_type?: MissionType;
  mission_phase?: string;
  target_id?: string;
  engagement_status?: 'engaging' | 'disengaging' | 'evading' | 'supporting';
  threat_level?: number;
  threat_count?: number;
  top_threat_id?: string;
  top_threat_distance?: number;
  top_threat_behavior?: string;
  intent_assessment?: string;
  intent_confidence?: number;
  intent_trend?: string;
  intent_stability?: number;
  intent_transition?: boolean;
  previous_intent?: string;
  behavior_tree_node?: string;
  decision_confidence?: number;
  prediction?: {
    trend?: string;
    trend_confidence?: number;
    predicted_events?: number;
    trajectory_count?: number;
    engagement_count?: number;
    is_critical?: boolean;
    avg_advantage?: number;
    current_phase?: string;
    predicted_engagement_time?: number;
    predicted_engagement_range?: number;
    predicted_advantage?: number;
    confidence?: number;
  };
  attack_window?: {
    opportunity_count?: number;
    open_window_count?: number;
    optimal_window_count?: number;
    has_opportunity?: boolean;
    target_id?: string;
    score?: number;
    miss_risk?: number;
  };
  path_planning?: {
    mode?: string;
    threat_zone_count?: number;
    waypoint_count?: number;
    total_distance?: number;
    estimated_time?: number;
    threat_exposure?: number;
    is_valid?: boolean;
    replan_needed?: boolean;
  };
  decision_explanation?: {
    action?: string;
    reason?: string;
    confidence?: number;
    key_factors?: string[];
    intent?: string;
    intent_confidence?: number;
    intent_transition?: boolean;
    previous_intent?: string;
    action_value_delta?: number;
    shapley_samples?: number;
    has_cooperation_evidence?: boolean;
    cooperation_detail?: string;
    top_contributors?: Array<{
      name: string;
      group?: string | null;
      shapley_value: number;
      importance?: number;
    }>;
  };
}

export interface CommunicationInfo {
  datalink_type?: 'standard' | 'enhanced' | 'stealth';
  connected_agents?: string[];
  signal_quality?: number;      
  bandwidth_usage?: number;      
  messages_sent?: number;
  messages_received?: number;
  last_shared_track?: number;   
  datalink_active?: boolean;
  datalink_health?: number;
  shared_tracks?: number;
}

export interface SubsystemCapability {
  supported: boolean;
  enabled: boolean;
  active_units?: number;
  [key: string]: any;
}

export interface BattlefieldCapabilities {
  weapon_system?: SubsystemCapability;
  missile_models?: {
    supported: boolean;
    enabled: boolean;
    models?: Record<string, number>;
  };
  sensor_system?: SubsystemCapability & { fusion_enabled?: boolean };
  communication_datalink?: SubsystemCapability;
  mission_path_formation?: SubsystemCapability & { formation_units?: number };
  situation_awareness?: SubsystemCapability;
  tactics?: SubsystemCapability;
  coordination_explainer?: SubsystemCapability & {
    action_blender_units?: number;
    decision_explainer_units?: number;
    shapley_units?: number;
    conflict_total?: number;
    active_assignments?: number;
  };
  countermeasures?: SubsystemCapability;
  combat_effectiveness?: SubsystemCapability & {
    summary?: Record<string, any>;
    detailed?: Record<string, any>;
  };
  global_coordinator_state?: SubsystemCapability & {
    conflict_stats?: Record<string, any>;
    target_assignment_count?: number;
    state?: Record<string, any>;
  };
  mission_planning_state?: SubsystemCapability & {
    active_mission_count?: number;
    completed_mission_count?: number;
    dominant_phase?: string | null;
    phase_counts?: Record<string, number>;
    task_allocator_methods?: Record<string, number>;
    path_replan_needed_count?: number;
    path_invalid_count?: number;
    formation_state?: Record<string, any>;
    agents?: Array<Record<string, any>>;
  };
  command_decision_state?: SubsystemCapability & {
    pending_commands?: number;
    assigned_target_count?: number;
    decision_history_count?: number;
    dominant_phase?: string | null;
    phase_counts?: Record<string, number>;
    agents?: Array<Record<string, any>>;
  };
  tactics_state?: SubsystemCapability & {
    agents_with_active_tactic?: number;
    avg_last_score?: number;
    best_last_score?: number;
    worst_last_score?: number;
    monitor_success_rate?: number;
    monitor_avg_reward?: number;
    monitor_avg_duration?: number;
    monitor_total_executions?: number;
    monitor_tactic_count?: number;
    discovery_patterns?: number;
    discovery_generated?: number;
    discovery_pending?: number;
    discovery_approved?: number;
    agents?: Array<Record<string, any>>;
  };
  rules?: SubsystemCapability & {
    command_decision?: boolean;
    auto_command_execution?: boolean;
    hard_constraints?: boolean;
  };
  event_counts?: Record<string, number>;
}


export type EventPriority = 'low' | 'medium' | 'high' | 'critical';

export type BattlefieldEventType = 
  | 'missile_launch'
  | 'missile_hit'
  | 'missile_miss'
  | 'aircraft_destroyed'
  | 'aircraft_damaged'
  | 'radar_lock'
  | 'radar_lost'
  | 'radar_track_count_change'
  | 'rwr_alert'
  | 'maws_alert'
  | 'radar_detected_target_ids'
  | 'irst_detected_target_ids'
  | 'eo_locked_target'
  | 'formation_change'
  | 'mission_assigned'
  | 'tactic_change'
  | 'communication'
  | 'countermeasure_deploy'
  | 'fuel_warning'
  | 'fuel_exhausted'
  | 'safe_return'
  | 'episode_start'
  | 'episode_end';


export interface BattlefieldEvent {
  id: string;
  timestamp: number;
  episode?: number;
  type: BattlefieldEventType;
  priority: EventPriority;
  coalition?: 'red' | 'blue';
  source_id?: string;
  target_id?: string;
  message: string;
  data?: Record<string, any>;
}

export type Position3D = [number, number, number];


export interface Aircraft3D {
  id: string;
  position: Position3D;
  attitude: {
    heading: number;
    pitch: number;
    roll: number;
  };
  velocity: {
    speed: number;
    vx: number;
    vy: number;
    vz: number;
  };
  coalition: 'red' | 'blue';
  type: string;
  status: 'active' | 'destroyed' | 'returning';
  name?: string;
}

export interface Aircraft3DRuntime {
  id: string;
  motion: {
    position: Position3D;
    attitude: {
      heading: number;
      pitch: number;
      roll: number;
    };
    velocity: {
      speed: number;
      vx: number;
      vy: number;
      vz: number;
    };
  };
  coalition: 'red' | 'blue';
  type: string;
  status: 'active' | 'destroyed' | 'returning';
  name?: string;
  visualVersion: number;
}


export interface Missile3D {
  id: string;
  position: Position3D;
  velocity: {
    speed: number;
    vx?: number;
    vy?: number;
    vz?: number;
  };
  target_id?: string;
  coalition: 'red' | 'blue';
  attitude?: {
    heading?: number;
    pitch?: number;
  };
}

export interface Missile3DRuntime {
  id: string;
  motion: {
    position: Position3D;
    velocity: {
      speed: number;
      vx?: number;
      vy?: number;
      vz?: number;
    };
    attitude?: {
      heading?: number;
      pitch?: number;
    };
  };
  coalition: 'red' | 'blue';
  target_id?: string;
  visualVersion: number;
}


export interface ThreatZone3D {
  id: string;
  center: Position3D;
  radius: number;
  type: ThreatZoneType;
  coalition: 'red' | 'blue';
}

export interface CommMessage {
  id: string;
  timestamp: number;
  from_aircraft: string;
  to_aircraft: string;
  category: string;
  type: string;
  content: string;
  status: 'pending' | 'processing' | 'success' | 'failed';
  priority: 'low' | 'normal' | 'high' | 'urgent';
  requires_ack: boolean;
  acknowledged: boolean;
  direction?: string;
}

export interface BattlefieldRenderSnapshot {
  aircrafts: Aircraft[];
  missiles: Missile[];
  threatZones: ThreatZone[];
  events: BattlefieldEvent[];
  commLinks: CommunicationLink[];
  commMessages: CommMessage[];
  capabilities: BattlefieldCapabilities;
  simTime: number;
  currentStep: number;
  currentEpisode: number;
  receivedAt: number;
}

export interface BattlefieldRealtimeStore {
  getSnapshot: () => BattlefieldRenderSnapshot;
  subscribe: (listener: () => void) => () => void;
}


export type ViewMode = '2d' | '3d';


export type CameraPreset = 'overview' | 'follow' | 'free';


export interface TimelineDataPoint {
  timestamp: number;
  step: number;
  blueAlive: number;
  redAlive: number;
  blueMissiles: number;
  redMissiles: number;
  avgBlueAlt: number;
  avgRedAlt: number;
  avgBlueSpeed: number;
  avgRedSpeed: number;
}
