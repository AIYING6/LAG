

import { startTransition, useState, useEffect, useRef, useMemo, useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';
import { TrainingWebSocket, BattlefieldWebSocket } from '@/services/websocket';
import type { WebSocketMessage } from '@/types/websocket';
import type {
  Aircraft, Missile, ThreatZone, ViewMode, CameraPreset,
  BattlefieldEvent, TimelineDataPoint, CommunicationLink, BattlefieldCapabilities,
  BattlefieldRealtimeStore, BattlefieldRenderSnapshot, CommMessage,
} from '@/types/battlefield';
import {
  generateDemoAircrafts, generateDemoMissiles, generateDemoThreatZones,
  generateDemoEvents, resetDemoScript, DEMO_CENTER,
} from '@/components/battlefield/utils/demoData';



export interface DisplayOptions {
  /** 雷达扇区 */
  showRadar: boolean;
  /** 威胁区 */
  showThreatZones: boolean;
  /** 通信链路 */
  showCommunicationLinks: boolean;
  /** 实体标签 */
  showLabels: boolean;
  /** 速度矢量（3D） */
  showVelocity: boolean;
  /** 我方实体 */
  showFriendly: boolean;
  /** 敌方实体 */
  showEnemy: boolean;
  /** 高度线（3D） */
  showAltitudeLines: boolean;
  /** 飞机轨迹线 */
  showTrails: boolean;
  /** 导弹轨迹线（3D） */
  showMissileTrails: boolean;
  /** 探测误差 Δ 数字标注 */
  showDetectionErrors: boolean;
  /** 探测误差灰色虚线尾迹 */
  showDetectionErrorTrails: boolean;
  /** 作战范围框 */
  showBboxBorder: boolean;
  /** 搜索覆盖格 */
  showCoverageGrid: boolean;
  /** 搜索区域高亮 */
  showSearchAreaHighlight: boolean;
  /** 巡逻/参考航线 */
  showPatrolRoutes: boolean;
  /** 突防/绕障航路 */
  showAvoidancePaths: boolean;
  /** 搜索/打击编排航线 */
  showOrchestrationRoutes: boolean;
  /** 爆炸特效 */
  showExplosions: boolean;
  /** 地图上已绘制的态势符号显示 */
  showPlotOverlay: boolean;
  /** 识别视频窗 */
  showRecognitionWindows: boolean;
  /** 3D 地面网格 */
  showGroundGrid: boolean;
}

const DEFAULT_DISPLAY: DisplayOptions = {
  showRadar: true,
  showThreatZones: true,
  showCommunicationLinks: true,
  showLabels: true,
  showVelocity: false,
  showFriendly: true,
  showEnemy: true,
  showAltitudeLines: false,
  showTrails: true,
  showMissileTrails: true,
  showDetectionErrors: false,
  showDetectionErrorTrails: true,
  showBboxBorder: false,
  showCoverageGrid: true,
  showSearchAreaHighlight: false,
  showPatrolRoutes: true,
  showAvoidancePaths: true,
  showOrchestrationRoutes: false,
  showExplosions: true,
  showPlotOverlay: true,
  showRecognitionWindows: true,
  showGroundGrid: true,
};



export interface TrainingProgress {
  episode: number;
  reward: number;
  episodeLength: number;
  step: number;
  loss: number | null;
}

const DEFAULT_PROGRESS: TrainingProgress = {
  episode: 0, reward: 0, episodeLength: 0, step: 0, loss: null,
};

const MAX_EVENTS = 600;
const MAX_TIMELINE_POINTS = 200;
const SIM_RENDER_INTERVAL_MS = 33;
const FIXED_VISUAL_DISTANCE_SCALE_2D = 8;
const SIM_UI_INTERVAL_2D_MS = 66;
const SIM_UI_INTERVAL_3D_MS = 33;

const EMPTY_RENDER_SNAPSHOT: BattlefieldRenderSnapshot = {
  aircrafts: [],
  missiles: [],
  threatZones: [],
  events: [],
  commLinks: [],
  commMessages: [],
  capabilities: {},
  simTime: 0,
  currentStep: 0,
  currentEpisode: 0,
  receivedAt: 0,
};

function appendCapped<T>(prev: T[], incoming: T[], maxItems: number): T[] {
  if (!Array.isArray(incoming) || incoming.length === 0) return prev;
  const merged = [...prev, ...incoming];
  if (merged.length <= maxItems) return merged;
  return merged.slice(merged.length - maxItems);
}

function attachEpisodeToEvents(events: BattlefieldEvent[], episode: number): BattlefieldEvent[] {
  if (!Array.isArray(events) || events.length === 0) return [];
  return events.map((event) => ({
    ...event,
    episode: event.episode ?? episode,
  }));
}

function calcCenterFromEntities(aircraftList: Aircraft[], missileList: Missile[]): [number, number] | null {
  const points: Array<{ lat: number; lon: number }> = [];

  aircraftList.forEach((aircraft) => {
    const lat = aircraft.position?.lat;
    const lon = aircraft.position?.lon;
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
    points.push({ lat: lat as number, lon: lon as number });
  });

  missileList.forEach((missile) => {
    const lat = missile.position?.lat;
    const lon = missile.position?.lon;
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
    points.push({ lat: lat as number, lon: lon as number });
  });

  if (points.length === 0) return null;
  const avgLat = points.reduce((sum, p) => sum + p.lat, 0) / points.length;
  const avgLon = points.reduce((sum, p) => sum + p.lon, 0) / points.length;
  return [avgLat, avgLon];
}



export interface BattlefieldState {

  taskIdFromUrl: string | null;
  isDemoMode: boolean;


  viewMode: ViewMode;
  setViewMode: (v: ViewMode) => void;
  showInfoPanel: boolean;
  setShowInfoPanel: (v: boolean | ((p: boolean) => boolean)) => void;
  showSidebars: boolean;
  setShowSidebars: (v: boolean | ((p: boolean) => boolean)) => void;
  showTimeline: boolean;
  setShowTimeline: (v: boolean | ((p: boolean) => boolean)) => void;
  timelineExpanded: boolean;
  setTimelineExpanded: (v: boolean) => void;
  cameraPreset: CameraPreset;
  setCameraPreset: (v: CameraPreset) => void;


  isPlaying: boolean;
  simulationSpeed: number;
  simTime: number;
  currentStep: number;
  currentEpisode: number;
  handlePlayPause: () => void;
  handleReset: () => void;
  handleSpeedChange: (speed: number) => void;


  wsConnected: boolean;
  effectiveWsConnected: boolean;


  trainingProgress: TrainingProgress;
  realtimeStore: BattlefieldRealtimeStore;


  aircrafts: Aircraft[];
  missiles: Missile[];
  threatZones: ThreatZone[];
  events: BattlefieldEvent[];
  commLinks: CommunicationLink[];
  commMessages: CommMessage[];
  capabilities: BattlefieldCapabilities;
  timelineData: TimelineDataPoint[];
  selectedEntity: string | null;
  setSelectedEntity: (v: string | null) => void;


  display: DisplayOptions;
  setDisplay: (patch: Partial<DisplayOptions>) => void;
  setAllLayers: (visible: boolean) => void;
  visualDistanceScale2D: number;


  mapResizeKey: number;
  bumpMapResize: () => void;
  mapCenter: [number, number] | undefined;


  handleSelectTask: (taskId: number) => void;
  handleDemoMode: () => void;
  toggleFullscreen: () => void;
  handleEventClick: (event: BattlefieldEvent) => void;
}

// ==================== Hook ====================

export function useBattlefieldState(): BattlefieldState {
  const [searchParams, setSearchParams] = useSearchParams();
  const taskIdFromUrl = searchParams.get('taskId');
  const parsedTaskId = useMemo(() => {
    if (!taskIdFromUrl) return null;
    const value = Number.parseInt(taskIdFromUrl, 10);
    if (!Number.isFinite(value) || value <= 0) return null;
    return value;
  }, [taskIdFromUrl]);


  const [viewMode, setViewMode] = useState<ViewMode>('2d');
  const [showInfoPanel, setShowInfoPanel] = useState(false);
  const [showSidebars, setShowSidebars] = useState(false);
  const [showTimeline, setShowTimeline] = useState(false);
  const [timelineExpanded, setTimelineExpanded] = useState(false);
  const [cameraPreset, setCameraPreset] = useState<CameraPreset>('overview');


  const [isDemoMode, setIsDemoMode] = useState(false);


  const [isPlaying, setIsPlaying] = useState(false);
  const [simulationSpeed, setSimulationSpeed] = useState(1);
  const [simTime, setSimTime] = useState(0);
  const [currentStep, setCurrentStep] = useState(0);
  const [currentEpisode, setCurrentEpisode] = useState(0);

  const [wsConnected, setWsConnected] = useState(false);
  const wsRef = useRef<TrainingWebSocket | BattlefieldWebSocket | null>(null);
  const latestPendingSimStateRef = useRef<any | null>(null);
  const simFlushFrameRef = useRef<number | null>(null);
  const lastSimFlushAtRef = useRef(0);
  const realtimeSnapshotRef = useRef<BattlefieldRenderSnapshot>(EMPTY_RENDER_SNAPSHOT);
  const realtimeListenersRef = useRef<Set<() => void>>(new Set());
  const pendingUiSnapshotRef = useRef<BattlefieldRenderSnapshot | null>(null);
  const uiFlushFrameRef = useRef<number | null>(null);
  const lastUiFlushAtRef = useRef(0);


  const [trainingProgress, setTrainingProgress] = useState<TrainingProgress>(DEFAULT_PROGRESS);


  const [aircrafts, setAircrafts] = useState<Aircraft[]>([]);
  const [missiles, setMissiles] = useState<Missile[]>([]);
  const [threatZones, setThreatZones] = useState<ThreatZone[]>([]);
  const [events, setEvents] = useState<BattlefieldEvent[]>([]);
  const [commLinks, setCommLinks] = useState<CommunicationLink[]>([]);
  const [commMessages, setCommMessages] = useState<CommMessage[]>([]);
  const [capabilities, setCapabilities] = useState<BattlefieldCapabilities>({});
  const [timelineData, setTimelineData] = useState<TimelineDataPoint[]>([]);
  const [selectedEntity, setSelectedEntity] = useState<string | null>(null);


  const [display, setDisplayRaw] = useState<DisplayOptions>(DEFAULT_DISPLAY);
  const setDisplay = useCallback((patch: Partial<DisplayOptions>) => {
    setDisplayRaw(prev => ({ ...prev, ...patch }));
  }, []);
  const setAllLayers = useCallback((visible: boolean) => {
    setDisplayRaw((prev) => ({
      ...prev,
      showRadar: visible,
      showThreatZones: visible,
      showCommunicationLinks: visible,
      showLabels: true,
      showVelocity: false,
      showFriendly: true,
      showEnemy: true,
      showAltitudeLines: false,
      showTrails: visible,
      showMissileTrails: visible,
      showDetectionErrors: false,
      showDetectionErrorTrails: visible,
      showBboxBorder: visible,
      showCoverageGrid: visible,
      showSearchAreaHighlight: false,
      showPatrolRoutes: visible,
      showAvoidancePaths: visible,
      showOrchestrationRoutes: false,
      showExplosions: visible,
      showPlotOverlay: visible,
      showRecognitionWindows: visible,
      showGroundGrid: true,
    }));
  }, []);

  
  const visualDistanceScale2D = FIXED_VISUAL_DISTANCE_SCALE_2D;


  const [mapResizeKey, setMapResizeKey] = useState(0);
  const bumpMapResize = useCallback(() => {
    setMapResizeKey((prev) => prev + 1);
  }, []);
  const [lockedMapCenter, setLockedMapCenter] = useState<[number, number] | undefined>(undefined);
  const mapCenterLockRef = useRef<[number, number] | null>(null);
  const mapCenter = useMemo<[number, number] | undefined>(
    () => isDemoMode ? DEMO_CENTER : lockedMapCenter,
    [isDemoMode, lockedMapCenter]
  );

  const uiRenderIntervalMs = viewMode === '3d' ? SIM_UI_INTERVAL_3D_MS : SIM_UI_INTERVAL_2D_MS;

  const realtimeStore = useMemo<BattlefieldRealtimeStore>(() => ({
    getSnapshot: () => realtimeSnapshotRef.current,
    subscribe: (listener: () => void) => {
      realtimeListenersRef.current.add(listener);
      return () => {
        realtimeListenersRef.current.delete(listener);
      };
    },
  }), []);

  const publishRealtimeSnapshot = useCallback((snapshot: BattlefieldRenderSnapshot) => {
    realtimeSnapshotRef.current = snapshot;
    realtimeListenersRef.current.forEach((listener) => {
      listener();
    });
  }, []);

  const lockMapCenterIfNeeded = useCallback((nextAircrafts: Aircraft[], nextMissiles: Missile[]) => {
    if (isDemoMode || mapCenterLockRef.current) return;
    const center = calcCenterFromEntities(nextAircrafts, nextMissiles);
    if (!center) return;
    mapCenterLockRef.current = center;
    setLockedMapCenter(center);
  }, [isDemoMode]);

  const commitUiSnapshot = useCallback((snapshot: BattlefieldRenderSnapshot) => {
    startTransition(() => {
      setAircrafts(snapshot.aircrafts);
      setMissiles(snapshot.missiles);
      setThreatZones(snapshot.threatZones);
      setEvents(snapshot.events);
      setCommLinks(snapshot.commLinks);
      setCommMessages(snapshot.commMessages);
      setCapabilities(snapshot.capabilities);
      setCurrentStep(snapshot.currentStep);
      setCurrentEpisode(snapshot.currentEpisode);
      setSimTime(snapshot.simTime);
    });
  }, []);

  const flushUiSnapshot = useCallback(() => {
    uiFlushFrameRef.current = null;
    const pending = pendingUiSnapshotRef.current;
    if (!pending) return;

    const now = performance.now();
    if (lastUiFlushAtRef.current > 0 && now - lastUiFlushAtRef.current < uiRenderIntervalMs) {
      uiFlushFrameRef.current = window.requestAnimationFrame(() => {
        flushUiSnapshot();
      });
      return;
    }

    pendingUiSnapshotRef.current = null;
    lastUiFlushAtRef.current = now;
    commitUiSnapshot(pending);

    if (pendingUiSnapshotRef.current) {
      uiFlushFrameRef.current = window.requestAnimationFrame(() => {
        flushUiSnapshot();
      });
    }
  }, [commitUiSnapshot, uiRenderIntervalMs]);

  const scheduleUiSnapshot = useCallback((snapshot: BattlefieldRenderSnapshot) => {
    pendingUiSnapshotRef.current = snapshot;
    if (uiFlushFrameRef.current !== null) return;
    uiFlushFrameRef.current = window.requestAnimationFrame(() => {
      flushUiSnapshot();
    });
  }, [flushUiSnapshot]);

  const buildSnapshotFromSimState = useCallback((d: any): BattlefieldRenderSnapshot => {
    const prev = realtimeSnapshotRef.current;
    const nextAircrafts = Array.isArray(d.aircrafts) ? d.aircrafts : Object.values(d.aircrafts || {});
    const nextMissiles = Array.isArray(d.missiles) ? d.missiles : Object.values(d.missiles || {});
    const nextEpisode = d.episode ?? prev.currentEpisode;

    return {
      aircrafts: nextAircrafts as Aircraft[],
      missiles: nextMissiles as Missile[],
      threatZones: Array.isArray(d.threat_zones) ? d.threat_zones : [],
      events: d.events
        ? appendCapped(prev.events, attachEpisodeToEvents(d.events, nextEpisode || 0), MAX_EVENTS)
        : prev.events,
      commLinks: d.comm_links ?? prev.commLinks,
      commMessages: d.comm_messages ?? prev.commMessages ?? [],
      capabilities: d.capabilities ?? prev.capabilities,
      simTime: d.sim_time ?? prev.simTime,
      currentStep: d.step ?? prev.currentStep,
      currentEpisode: nextEpisode ?? 0,
      receivedAt: performance.now(),
    };
  }, []);

  const handleReset = useCallback(() => {
    setIsPlaying(false);
    setSimTime(0);
    setCurrentStep(0);
    setCurrentEpisode(0);
    setTrainingProgress(DEFAULT_PROGRESS);
    setSelectedEntity(null);
    setAircrafts([]);
    setMissiles([]);
    setThreatZones([]);
    setEvents([]);
    setCommLinks([]);
    setCapabilities({});
    setTimelineData([]);
    setLockedMapCenter(undefined);
    mapCenterLockRef.current = null;
    latestPendingSimStateRef.current = null;
    pendingUiSnapshotRef.current = null;
    if (simFlushFrameRef.current !== null) {
      cancelAnimationFrame(simFlushFrameRef.current);
      simFlushFrameRef.current = null;
    }
    if (uiFlushFrameRef.current !== null) {
      cancelAnimationFrame(uiFlushFrameRef.current);
      uiFlushFrameRef.current = null;
    }
    lastSimFlushAtRef.current = 0;
    lastUiFlushAtRef.current = 0;
    publishRealtimeSnapshot(EMPTY_RENDER_SNAPSHOT);
    resetDemoScript();
  }, [publishRealtimeSnapshot]);

  const handlePlayPause = useCallback(() => setIsPlaying(p => !p), []);
  const handleSpeedChange = useCallback((speed: number) => setSimulationSpeed(speed), []);
  const toggleFullscreen = useCallback(() => setShowSidebars(s => !s), []);

  const handleSelectTask = useCallback((taskId: number) => {
    const nextTaskId = taskId.toString();
    if (!isDemoMode && taskIdFromUrl === nextTaskId) {
      return;
    }
    setIsDemoMode(false);
    setSearchParams({ taskId: nextTaskId });
    handleReset();
  }, [setSearchParams, handleReset, isDemoMode, taskIdFromUrl]);

  const handleDemoMode = useCallback(() => {
    setIsDemoMode(true);
    setWsConnected(false);
    setSearchParams({});
    handleReset();
    setIsPlaying(true);
    setCurrentEpisode(1);
    publishRealtimeSnapshot({ ...EMPTY_RENDER_SNAPSHOT, currentEpisode: 1 });
  }, [setSearchParams, handleReset, publishRealtimeSnapshot]);

  const handleEventClick = useCallback((event: BattlefieldEvent) => {
    const preferTarget =
      event.type === 'missile_hit' ||
      event.type === 'aircraft_destroyed' ||
      event.type === 'aircraft_damaged' ||
      event.type === 'radar_lock';
    setSelectedEntity(preferTarget ? (event.target_id || event.source_id || null) : (event.source_id || event.target_id || null));
  }, []);

  useEffect(() => {
    if (isDemoMode) return;
    setLockedMapCenter(undefined);
    mapCenterLockRef.current = null;
  }, [taskIdFromUrl, isDemoMode]);

  // ==================== 演示模式 ====================

  useEffect(() => {
    if (!isDemoMode || !isPlaying) return;
    const interval = setInterval(() => {
      const prev = realtimeSnapshotRef.current;
      const t = prev.simTime + 0.1 * simulationSpeed;
      const demoAircrafts = generateDemoAircrafts(t);
      const demoMissiles = generateDemoMissiles(t);
      const episode = prev.currentEpisode || 1;
      const newEvents = attachEpisodeToEvents(generateDemoEvents(t), episode);
      const nextSnapshot: BattlefieldRenderSnapshot = {
        aircrafts: demoAircrafts,
        missiles: demoMissiles,
        threatZones: generateDemoThreatZones(),
        events: newEvents.length > 0 ? appendCapped(prev.events, newEvents, MAX_EVENTS) : prev.events,
        commLinks: prev.commLinks,
        commMessages: prev.commMessages,
        capabilities: prev.capabilities,
        simTime: t,
        currentStep: Math.floor(t * 10),
        currentEpisode: episode,
        receivedAt: performance.now(),
      };

      publishRealtimeSnapshot(nextSnapshot);
      scheduleUiSnapshot(nextSnapshot);

      if (Math.floor(t * 10) % 10 === 0) {
        const blue = demoAircrafts.filter(x => x.coalition === 'blue' && x.status === 'active');
        const red = demoAircrafts.filter(x => x.coalition === 'red' && x.status === 'active');
        setTimelineData(p => [...p, {
          timestamp: t, step: Math.floor(t * 10),
          blueAlive: blue.length, redAlive: red.length,
          blueMissiles: demoMissiles.filter(x => x.coalition === 'blue').length,
          redMissiles: demoMissiles.filter(x => x.coalition === 'red').length,
          avgBlueAlt: blue.length ? blue.reduce((s, x) => s + x.position.alt, 0) / blue.length : 0,
          avgRedAlt: red.length ? red.reduce((s, x) => s + x.position.alt, 0) / red.length : 0,
          avgBlueSpeed: blue.length ? blue.reduce((s, x) => s + x.velocity.speed, 0) / blue.length : 0,
          avgRedSpeed: red.length ? red.reduce((s, x) => s + x.velocity.speed, 0) / red.length : 0,
        }].slice(-MAX_TIMELINE_POINTS));
      }
    }, 100);
    return () => clearInterval(interval);
  }, [isDemoMode, isPlaying, publishRealtimeSnapshot, scheduleUiSnapshot, simulationSpeed]);

  // ==================== WebSocket ====================

  const updateFromSimState = useCallback((d: any) => {
    const nextSnapshot = buildSnapshotFromSimState(d);
    lockMapCenterIfNeeded(nextSnapshot.aircrafts, nextSnapshot.missiles);
    publishRealtimeSnapshot(nextSnapshot);
    scheduleUiSnapshot(nextSnapshot);
  }, [buildSnapshotFromSimState, lockMapCenterIfNeeded, publishRealtimeSnapshot, scheduleUiSnapshot]);

  const flushLatestSimState = useCallback(() => {
    simFlushFrameRef.current = null;
    const pending = latestPendingSimStateRef.current;
    if (!pending) return;

    const now = performance.now();
    if (lastSimFlushAtRef.current > 0 && now - lastSimFlushAtRef.current < SIM_RENDER_INTERVAL_MS) {
      simFlushFrameRef.current = window.requestAnimationFrame(() => {
        flushLatestSimState();
      });
      return;
    }

    latestPendingSimStateRef.current = null;
    lastSimFlushAtRef.current = now;
    updateFromSimState(pending);

    if (latestPendingSimStateRef.current) {
      simFlushFrameRef.current = window.requestAnimationFrame(() => {
        flushLatestSimState();
      });
    }
  }, [updateFromSimState]);

  const scheduleSimStateFlush = useCallback(() => {
    if (simFlushFrameRef.current !== null) return;
    simFlushFrameRef.current = window.requestAnimationFrame(() => {
      flushLatestSimState();
    });
  }, [flushLatestSimState]);

  const enqueueSimState = useCallback((d: any) => {
    if (!d) return;
    latestPendingSimStateRef.current = d;
    scheduleSimStateFlush();
  }, [scheduleSimStateFlush]);

  useEffect(() => {
    if (isDemoMode || parsedTaskId === null) {
      setWsConnected(false);
      return;
    }
    const ws = new TrainingWebSocket(parsedTaskId);
    wsRef.current = ws;
    ws.connect(
      (data: WebSocketMessage) => {
        // 仿真状态
        if (data.type === 'batch' && Array.isArray(data.data)) {
          const sims = data.data.filter((i: any) => i.type === 'simulation_state');
          sims.forEach((sim: any) => {
            if (sim?.data) enqueueSimState(sim.data);
          });
          
          data.data.forEach((item: any) => {
            if (item.type === 'episode' && item.data) {
              setTrainingProgress(p => ({ ...p, episode: item.data.episode_num, reward: item.data.episode_reward, episodeLength: item.data.episode_length }));
            } else if (item.type === 'step' && item.data) {
              setTrainingProgress(p => ({ ...p, step: item.data.step, loss: item.data.loss ?? p.loss }));
            }
          });
        } else if (data.type === 'simulation_state' && data.data) {
          enqueueSimState(data.data);
        } else if (data.type === 'episode' && data.data) {
          const d = data.data as any;
          setTrainingProgress(p => ({ ...p, episode: d.episode_num, reward: d.episode_reward, episodeLength: d.episode_length }));
        } else if (data.type === 'step' && data.data) {
          const d = data.data as any;
          setTrainingProgress(p => ({ ...p, step: d.step, loss: d.loss ?? p.loss }));
        }
      },
      () => setWsConnected(false),
      () => setWsConnected(true),
    );
    const check = setInterval(() => setWsConnected(ws.isConnected()), 1000);
    return () => {
      clearInterval(check);
      ws.disconnect();
      setWsConnected(false);
      latestPendingSimStateRef.current = null;
      if (simFlushFrameRef.current !== null) {
        cancelAnimationFrame(simFlushFrameRef.current);
        simFlushFrameRef.current = null;
      }
      pendingUiSnapshotRef.current = null;
      if (uiFlushFrameRef.current !== null) {
        cancelAnimationFrame(uiFlushFrameRef.current);
        uiFlushFrameRef.current = null;
      }
    };
  }, [parsedTaskId, isDemoMode, enqueueSimState]);

  

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement) return;
      switch (e.key) {
        case '1': setViewMode('2d'); break;
        case '2': setViewMode('3d'); break;
        case 'f': case 'F': setShowSidebars(s => !s); break;
        case 't': case 'T': setShowTimeline(s => !s); break;
        case 'i': case 'I': setShowInfoPanel(s => !s); break;
        case 'Escape': setSelectedEntity(null); break;
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);



  useEffect(() => {
    setMapResizeKey(p => p + 1);
  }, [showInfoPanel, showSidebars]);

  useEffect(() => {
    const t1 = window.setTimeout(() => setMapResizeKey((p) => p + 1), 200);
    const t2 = window.setTimeout(() => setMapResizeKey((p) => p + 1), 600);
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, []);



  return {
    taskIdFromUrl, isDemoMode,
    viewMode, setViewMode,
    showInfoPanel, setShowInfoPanel, showSidebars, setShowSidebars,
    showTimeline, setShowTimeline, timelineExpanded, setTimelineExpanded,
    cameraPreset, setCameraPreset,
    isPlaying, simulationSpeed, simTime, currentStep, currentEpisode,
    handlePlayPause, handleReset, handleSpeedChange,
    wsConnected, effectiveWsConnected: isDemoMode ? true : wsConnected,
    trainingProgress, realtimeStore,
    aircrafts, missiles, threatZones, events, commLinks, commMessages, capabilities, timelineData,
    selectedEntity, setSelectedEntity,
    display, setDisplay, setAllLayers,
    visualDistanceScale2D,
    mapResizeKey, bumpMapResize, mapCenter,
    handleSelectTask, handleDemoMode, toggleFullscreen, handleEventClick,
  };
}
