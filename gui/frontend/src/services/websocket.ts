/**
 * WebSocket services for training, battlefield and formation monitoring.
 * Handles auth token refresh, heartbeat and bounded reconnect attempts.
 */

import type {
  WebSocketMessage,
  Aircraft,
  Missile,
  ThreatZone,
} from '@/types/websocket';
import { WS_BASE_URL, buildApiUrl } from '@/lib/backendUrl';

export interface FormationState {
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
}

export interface BattlefieldState {
  step?: number;
  sim_time?: number;
  episode?: number;
  aircrafts: Aircraft[];
  missiles: Missile[];
  threat_zones?: ThreatZone[];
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
    member_count: number;
  }>;
  cluster_detection_status?: {
    radar_active: boolean;
    tracked_count: number;
  };
  cluster_preset_mission_type?: string;
  cluster_decision_mode?: string;
  cluster_mission_progress?: Record<string, unknown>;
  cluster_coverage_grid_cells?: Array<{
    row: number;
    col: number;
    covered: boolean;
    bounds: {
      min_lat: number;
      max_lat: number;
      min_lon: number;
      max_lon: number;
    };
  }>;
  cluster_orchestration?: import('@/types/clusterControl').ClusterOrchestrationPayload;
  cluster_operational_bbox?: {
    min_lat: number;
    max_lat: number;
    min_lon: number;
    max_lon: number;
  };
  cluster_detection_summary?: {
    targets?: Array<{ target_id?: string }>;
    identified_count?: number;
    required_count?: number;
  };
}

interface WebSocketConfig {
  maxReconnectAttempts?: number;
  reconnectDelay?: number;
  heartbeatInterval?: number;
  debug?: boolean;
}

const DEFAULT_CONFIG: Required<WebSocketConfig> = {
  maxReconnectAttempts: 5,
  reconnectDelay: 3000,
  heartbeatInterval: 30000,
  debug: false,
};

abstract class BaseWebSocket {
  protected ws: WebSocket | null = null;
  protected url: string;
  protected config: Required<WebSocketConfig>;
  protected reconnectAttempts = 0;
  protected heartbeatInterval: ReturnType<typeof setInterval> | null = null;
  protected reconnectTimeout: ReturnType<typeof setTimeout> | null = null;
  protected isManualClose = false;

  constructor(url: string, config: WebSocketConfig = {}) {
    this.url = url;
    this.config = { ...DEFAULT_CONFIG, ...config };
  }

  protected log(message: string, ...args: any[]) {
    if (this.config.debug) {
      console.log(`[WebSocket] ${message}`, ...args);
    }
  }

  protected async refreshTokenIfNeeded(): Promise<string | null> {
    const token = this.getStoredToken();
    if (!token) return null;

    try {
      const payload = JSON.parse(atob(token.split('.')[1]));
      const exp = payload.exp;
      const now = Math.floor(Date.now() / 1000);

      if (exp && exp - now < 60) {
        const refreshToken = localStorage.getItem('refresh_token');
        if (refreshToken) {
          try {
            const response = await fetch(buildApiUrl('/api/v1/auth/refresh'), {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ refresh_token: refreshToken }),
            });

            if (response.ok) {
              const data = await response.json();
              if (data.access_token) {
                localStorage.setItem('access_token', data.access_token);
                if (data.refresh_token) {
                  localStorage.setItem('refresh_token', data.refresh_token);
                }
                return data.access_token;
              }
            }
          } catch {
            // Fall back to the current token.
          }
        }
      }
    } catch {
      // Fall back to the current token.
    }

    return token;
  }

  protected getStoredToken(): string | null {
    return localStorage.getItem('access_token') || localStorage.getItem('token');
  }

  protected getTokenUrl(requireToken = false): string | null {
    const token = this.getStoredToken();
    if (token) return `${this.url}?token=${encodeURIComponent(token)}`;
    if (requireToken) return null;
    return this.url;
  }

  protected startHeartbeat() {
    this.stopHeartbeat();
    this.heartbeatInterval = setInterval(() => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ type: 'ping' }));
      }
    }, this.config.heartbeatInterval);
  }

  protected stopHeartbeat() {
    if (this.heartbeatInterval) {
      clearInterval(this.heartbeatInterval);
      this.heartbeatInterval = null;
    }
  }

  protected clearReconnectTimeout() {
    if (this.reconnectTimeout) {
      clearTimeout(this.reconnectTimeout);
      this.reconnectTimeout = null;
    }
  }

  protected isExpectedSocketShutdown(): boolean {
    return this.isManualClose || this.ws === null;
  }

  protected scheduleReconnect(reconnect: () => void) {
    if (this.isManualClose || this.reconnectAttempts >= this.config.maxReconnectAttempts) {
      return;
    }

    this.reconnectAttempts += 1;
    console.log(`Reconnecting... (${this.reconnectAttempts}/${this.config.maxReconnectAttempts})`);

    this.clearReconnectTimeout();
    this.reconnectTimeout = setTimeout(async () => {
      this.reconnectTimeout = null;
      if (this.isManualClose) return;
      await this.refreshTokenIfNeeded();
      if (this.isManualClose) return;
      reconnect();
    }, this.config.reconnectDelay);
  }

  send(data: any) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(typeof data === "string" ? data : JSON.stringify(data));
      return;
    }
    console.error('WebSocket is not connected');
  }

  disconnect() {
    this.isManualClose = true;
    this.clearReconnectTimeout();
    this.stopHeartbeat();
    if (this.ws) {
      const currentWs = this.ws;
      this.ws = null;
      currentWs.close();
    }
  }

  isConnected(): boolean {
    return this.ws !== null && this.ws.readyState === WebSocket.OPEN;
  }

  getReadyState(): number {
    return this.ws?.readyState ?? WebSocket.CLOSED;
  }
}

export class BattlefieldWebSocket extends BaseWebSocket {
  constructor(missionId?: string, config?: WebSocketConfig) {
    const url = missionId
      ? `${WS_BASE_URL}/api/v1/ws/battlefield/${missionId}`
      : `${WS_BASE_URL}/api/v1/ws/battlefield`;
    super(url, config);
  }

  connect(
    onBattlefieldState: (state: BattlefieldState) => void,
    onError?: (error: Event) => void,
    onOpen?: () => void,
  ) {
    this.isManualClose = false;
    this.clearReconnectTimeout();
    const connectUrl = this.getTokenUrl(false);
    if (!connectUrl) {
      return;
    }
    this.ws = new WebSocket(connectUrl);

    this.ws.onopen = () => {
      console.log('Battlefield WebSocket connected');
      this.reconnectAttempts = 0;
      this.startHeartbeat();
      onOpen?.();
    };

    this.ws.onmessage = (event) => {
      try {
        const message: WebSocketMessage = JSON.parse(event.data);

        if (message.type === 'battlefield_state' && message.data) {
          onBattlefieldState(message.data as BattlefieldState);
          return;
        }

        if (message.type === 'simulation_state' && message.data) {
          const simData = message.data;
          onBattlefieldState({
            aircrafts: simData.aircrafts || [],
            missiles: simData.missiles || [],
            threat_zones: simData.threat_zones || [],
            events: [],
          });
          return;
        }

        if (message.type === 'connected') {
          this.log('Connected:', message.message);
        }
      } catch (error) {
        console.error('Failed to parse battlefield WebSocket message:', error);
      }
    };

    this.ws.onerror = (error) => {
      if (this.isExpectedSocketShutdown()) return;
      console.error('Battlefield WebSocket error:', error);
      onError?.(error);
    };

    this.ws.onclose = () => {
      if (!this.isManualClose) {
        console.log('Battlefield WebSocket disconnected');
      }
      this.ws = null;
      this.stopHeartbeat();
      this.scheduleReconnect(() => {
        this.connect(onBattlefieldState, onError, onOpen);
      });
    };
  }
}

export class TrainingWebSocket extends BaseWebSocket {
  private taskId: number | string;

  constructor(taskId: number | string, config?: WebSocketConfig) {
    super(`${WS_BASE_URL}/api/v1/ws/training/${taskId}`, config);
    this.taskId = taskId;
  }

  connect(
    onMessage: (data: WebSocketMessage) => void,
    onError?: (error: Event) => void,
    onOpen?: () => void,
  ) {
    this.isManualClose = false;
    this.clearReconnectTimeout();
    const connectUrl = this.getTokenUrl(true);
    if (!connectUrl) {
      console.warn(`Training WebSocket skipped: missing auth token for task ${this.taskId}`);
      return;
    }
    this.ws = new WebSocket(connectUrl);

    this.ws.onopen = () => {
      console.log(`Training WebSocket connected for task ${this.taskId}`);
      this.reconnectAttempts = 0;
      this.startHeartbeat();
      onOpen?.();
    };

    this.ws.onmessage = (event) => {
      try {
        if (event.data === 'pong' || event.data === 'ping') {
          return;
        }

        const data: WebSocketMessage = JSON.parse(event.data);
        onMessage(data);
      } catch (error) {
        console.error('Failed to parse WebSocket message:', error);
      }
    };

    this.ws.onerror = (error) => {
      if (this.isExpectedSocketShutdown()) return;
      console.error('Training WebSocket error:', error);
      onError?.(error);
    };

    this.ws.onclose = () => {
      if (!this.isManualClose) {
        console.log('Training WebSocket disconnected');
      }
      this.ws = null;
      this.stopHeartbeat();
      this.scheduleReconnect(() => {
        this.connect(onMessage, onError, onOpen);
      });
    };
  }
}

export class FormationMonitorWebSocket extends BaseWebSocket {
  constructor(taskId: number | string, config?: WebSocketConfig) {
    super(`${WS_BASE_URL}/api/v1/ws/training/${taskId}/formation-monitor`, config);
  }

  connect(
    onFormationState: (state: FormationState) => void,
    onError?: (error: Event) => void,
    onOpen?: () => void,
  ) {
    this.isManualClose = false;
    this.clearReconnectTimeout();
    const connectUrl = this.getTokenUrl(true);
    if (!connectUrl) {
      console.warn('Formation monitor WebSocket skipped: missing auth token');
      return;
    }
    this.ws = new WebSocket(connectUrl);

    this.ws.onopen = () => {
      console.log('Formation monitor WebSocket connected');
      this.reconnectAttempts = 0;
      this.startHeartbeat();
      onOpen?.();
    };

    this.ws.onmessage = (event) => {
      try {
        const message: WebSocketMessage = JSON.parse(event.data);

        if (message.type === 'formation_state' && message.data) {
          onFormationState(message.data as FormationState);
          return;
        }

        if (message.type === 'connected') {
          this.log('Formation monitor connected:', message.message);
        }
      } catch (error) {
        console.error('Failed to parse formation monitor message:', error);
      }
    };

    this.ws.onerror = (error) => {
      if (this.isExpectedSocketShutdown()) return;
      console.error('Formation monitor WebSocket error:', error);
      onError?.(error);
    };

    this.ws.onclose = () => {
      if (!this.isManualClose) {
        console.log('Formation monitor WebSocket disconnected');
      }
      this.ws = null;
      this.stopHeartbeat();
      this.scheduleReconnect(() => {
        this.connect(onFormationState, onError, onOpen);
      });
    };
  }
}

export class ClusterLogWebSocket extends BaseWebSocket {
  constructor(taskId: number | string, config?: WebSocketConfig) {
    super(`${WS_BASE_URL}/api/v1/ws/cluster/${taskId}/logs`, config);
  }

  connect(
    onLog: (log: {
      id: string;
      task_id: number;
      timestamp: string;
      phase: string;
      action: string;
      status: string;
      message: string;
      reason?: string | null;
      correlation_id?: string | null;
    }) => void,
    onError?: (error: Event) => void,
    onOpen?: () => void,
  ) {
    this.isManualClose = false;
    this.clearReconnectTimeout();
    const connectUrl = this.getTokenUrl(true);
    if (!connectUrl) {
      console.warn('Cluster log WebSocket skipped: missing auth token');
      return;
    }
    this.ws = new WebSocket(connectUrl);

    this.ws.onopen = () => {
      console.log('Cluster log WebSocket connected');
      this.reconnectAttempts = 0;
      this.startHeartbeat();
      onOpen?.();
    };

    this.ws.onmessage = (event) => {
      try {
        const message: WebSocketMessage = JSON.parse(event.data);
        if (message.type === 'cluster_log' && message.data) {
          onLog(message.data);
          return;
        }
        if (message.type === 'connected') {
          this.log('Cluster log connected:', message.message);
        }
      } catch (error) {
        console.error('Failed to parse cluster log message:', error);
      }
    };

    this.ws.onerror = (error) => {
      if (this.isExpectedSocketShutdown()) return;
      console.error('Cluster log WebSocket error:', error);
      onError?.(error);
    };

    this.ws.onclose = () => {
      if (!this.isManualClose) {
        console.log('Cluster log WebSocket disconnected');
      }
      this.ws = null;
      this.stopHeartbeat();
      this.scheduleReconnect(() => {
        this.connect(onLog, onError, onOpen);
      });
    };
  }
}

export default {
  BattlefieldWebSocket,
  TrainingWebSocket,
  FormationMonitorWebSocket,
  ClusterLogWebSocket,
};
