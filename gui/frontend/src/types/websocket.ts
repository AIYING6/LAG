/**
 * WebSocket 消息类型定义
 * 统一前后端消息格式，针对CAC项目优化
 */

import type { Aircraft, Missile, ThreatZone, RadarDetection } from './battlefield';
import type { BattlefieldCapabilities, CommunicationLink, BattlefieldEvent } from './battlefield';

// ==================== 基础消息接口 ====================

export interface BaseWebSocketMessage {
  type: string;
  timestamp?: string;
  task_id?: number;
  mission_id?: string;
  username?: string;
  message?: string;
}

// ==================== 连接消息 ====================

export interface ConnectedMessage extends BaseWebSocketMessage {
  type: 'connected';
  scope?: 'global' | 'global_battlefield' | 'training';
}

export interface PongMessage extends BaseWebSocketMessage {
  type: 'pong';
}

// ==================== 训练相关消息 ====================

export interface EpisodeMessage extends BaseWebSocketMessage {
  type: 'episode';
  data: {
    episode_num: number;
    episode_reward: number;
    episode_length: number;
    metrics?: Record<string, any>;
  };
}

export interface StepMessage extends BaseWebSocketMessage {
  type: 'step';
  data: {
    step: number;
    loss?: number;
    value_loss?: number;
    action_loss?: number;
    entropy?: number;
    metrics?: Record<string, any>;
  };
}

// ==================== 仿真状态消息 ====================

export interface SimulationStateMessage extends BaseWebSocketMessage {
  type: 'simulation_state';
  data: {
    step: number;
    aircrafts: Aircraft[];
    missiles: Missile[];
    threat_zones: ThreatZone[];
    radar_detections?: RadarDetection[];
    events?: BattlefieldEvent[];
    comm_links?: CommunicationLink[];
    capabilities?: BattlefieldCapabilities;
    episode?: number;
    sim_time?: number;
  };
}

// ==================== 飞行参数消息 ====================

export interface FlightParamsMessage extends BaseWebSocketMessage {
  type: 'flight_params';
  data: {
    aircraft_id: string;
    altitude: number;
    speed: number;
    heading: number;
    pitch: number;
    roll: number;
    throttle: number;
    g_force: number;
    fuel?: number;
  };
}

// ==================== 战术指标消息 ====================

export interface TacticalMetricsMessage extends BaseWebSocketMessage {
  type: 'tactical_metrics';
  data: {
    attack: number;
    defense: number;
    maneuver: number;
    sensor: number;
    coordination: number;
    formation_quality?: number;
    tactical_advantage?: number;
  };
}

// ==================== 编队状态消息 ====================

export interface FormationStateMessage extends BaseWebSocketMessage {
  type: 'formation_state';
  data: {
    formation_quality: number;
    positions: number[][];
    headings: number[];
    errors: Record<string, { x: number; y: number; magnitude: number }>;
    connection_graph: {
      strategy: string;
      connections: number[][];
    };
    performance_stats: {
      update_time_ms: number;
      control_time_ms: number;
      avoidance_time_ms: number;
    };
    message?: string;
  };
}

// ==================== 战场状态消息 ====================

export interface BattlefieldStateMessage extends BaseWebSocketMessage {
  type: 'battlefield_state';
  data: {
    step?: number;
    sim_time?: number;
    episode?: number;
    aircrafts: Aircraft[];
    missiles: Missile[];
    events: Array<{
      type: string;
      timestamp: string;
      data: any;
    }>;
    cluster_phase?: string;
    cluster_task_state?: string;
    cluster_execution_mode?: string;
    cluster_execution_strategy?: Record<string, any>;
    cluster_time_scale?: number;
    cluster_paused?: boolean;
    cluster_formation_type?: string;
    cluster_patrol_index?: number;
    cluster_patrol_waypoints?: Array<{ lat: number; lon: number }>;
    cluster_formations?: Array<{
      formation_id: string;
      formation_type: string;
      leader_id?: string | null;
      member_ids?: string[];
      member_count?: number;
      spacing_m?: number;
    }>;
    cluster_detection_status?: {
      radar_active: boolean;
      tracked_count: number;
    };
    cluster_aircraft_gantt?: Array<{
      aircraft_id: string;
      role?: 'leader' | 'wingman';
      assignment: string;
      stage: string;
      stage_status: string;
      target_id?: string;
      estimated_duration_s?: number;
      eta_remaining_s?: number;
    }>;
    cluster_strike_assignments?: Record<string, string>;
    cluster_converge_status?: {
      uid: string;
      target?: { lat: number; lon: number; alt?: number };
      until_step?: number;
    };
    cluster_mission_progress?: Record<string, unknown>;
  };
}

// ==================== 批量消息 ====================

export interface BatchMessage extends BaseWebSocketMessage {
  type: 'batch';
  data: Array<
    EpisodeMessage | 
    StepMessage | 
    SimulationStateMessage | 
    FlightParamsMessage | 
    TacticalMetricsMessage
  >;
}

// ==================== 状态和错误消息 ====================

export interface StatusMessage extends BaseWebSocketMessage {
  type: 'status';
  data: {
    status: string;
    message: string;
  };
}

export interface ErrorMessage extends BaseWebSocketMessage {
  type: 'error';
  data: {
    error_message: string;
    error_code?: string;
  };
}

export interface ClusterLogMessage extends BaseWebSocketMessage {
  type: 'cluster_log';
  task_id: number;
  data: {
    id: string;
    task_id: number;
    timestamp: string;
    phase: string;
    action: string;
    status: string;
    message: string;
    reason?: string | null;
    correlation_id?: string | null;
  };
}

// ==================== 联合类型 ====================

export type WebSocketMessage =
  | ConnectedMessage
  | PongMessage
  | BatchMessage
  | EpisodeMessage
  | StepMessage
  | SimulationStateMessage
  | FlightParamsMessage
  | TacticalMetricsMessage
  | FormationStateMessage
  | BattlefieldStateMessage
  | StatusMessage
  | ErrorMessage
  | ClusterLogMessage;

// ==================== 客户端发送的消息类型 ====================
// ==================== 重导出 battlefield 类型 ====================

export type { 
  Aircraft, 
  Missile, 
  ThreatZone, 
  RadarDetection 
} from './battlefield';
