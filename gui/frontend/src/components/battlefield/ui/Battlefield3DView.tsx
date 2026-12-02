import { memo, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import ThreeScene from '../scene/ThreeScene';
import Aircraft3D from '../entities/Aircraft3D';
import Missile3D from '../entities/Missile3D';
import ThreatZone3D from '../effects/ThreatZone3D';
import Trail3D from '../effects/Trail3D';
import CommunicationLinks3D from '../effects/CommunicationLinks3D';
import { ExplosionManager3D } from '../effects/Explosion3D';
import SceneOverlay3D from '../effects/SceneOverlay3D';
import RecognitionPipRenderer, {
  type RecognitionPipPose,
} from '../effects/RecognitionPipRenderer';
import {
  resolveRadarVisualization,
} from '../utils/radarVisualization';
import {
  buildFormationLinkColorMap,
  filterCommLinksByFormation,
  getAircraftFormationId,
  resolveFormationLinkColor,
} from '../utils/commLinkUtils';
import { useBattlefield3D } from '@/hooks/useBattlefield3D';
import {
  convertRadarRange2DToScene3D,
  geoTo3D,
  scaleAltitudeForScene,
  scaleDistanceForScene,
  scaleRangeForScene3D,
  VISUAL_DISTANCE_SCALE,
} from '@/utils/coordinateConverter';
import type {
  Aircraft3D as Aircraft3DSnapshot,
  Aircraft3DRuntime,
  BattlefieldRealtimeStore,
  CameraPreset,
  Missile3D as Missile3DSnapshot,
  Missile3DRuntime,
  Position3D,
} from '@/types/battlefield';
import type { RecognitionWindowInfo } from '@/types/clusterControl';

interface PatrolWaypoint {
  id: string;
  lat: number;
  lon: number;
}

interface OperationalBbox {
  minLat: number;
  minLon: number;
  maxLat: number;
  maxLon: number;
}

interface Battlefield3DViewProps {
  realtimeStore: BattlefieldRealtimeStore;
  selectedEntity: string | null;
  onEntitySelect: (id: string | null) => void;
  showRadar?: boolean;
  showThreatZones?: boolean;
  showLabels?: boolean;
  showFriendly?: boolean;
  showEnemy?: boolean;
  showVelocity?: boolean;
  showTrails?: boolean;
  showMissileTrails?: boolean;
  showCommunicationLinks?: boolean;
  showAltitudeLines?: boolean;
  showExplosions?: boolean;
  showGroundGrid?: boolean;
  sceneCenter?: [number, number];
  cameraPreset?: CameraPreset;
  onCameraPresetChange?: (preset: CameraPreset) => void;
  patrolWaypoints?: PatrolWaypoint[];
  showPatrolWaypoints?: boolean;
  patrolRouteLive?: boolean;
  patrolActiveIndex?: number;
  bbox?: OperationalBbox | null;
  showBboxBorder?: boolean;
  resetKey?: number;
  radarOverlayCoalition?: 'blue' | 'red' | 'all';
  /** 与 2D 视图相同的视觉距离缩放，用于雷达距离换算 */
  visualDistanceScale?: number;
  /** 识别窗口：从主 3D 场景追拍回读到小窗 canvas */
  recognitionWindows?: RecognitionWindowInfo[];
  /** 仅用于识别 PiP（画布隐藏，供 2D 模式生成实时 3D 小窗） */
  pipOnly?: boolean;
  /** Optional cap for how many points to keep for each tail trail. */
  trailPointsCap?: number;
}

const MAX_TRAIL_LENGTH = 100;
const MAX_EXPLOSIONS = 48;
const ENTITY_RENDER_INTERVAL_MS = 0;
const EXPLOSION_EVENT_TYPES = new Set(['missile_hit', 'aircraft_destroyed', 'aircraft_damaged']);

function hasMovedEnough(
  lastPoint: Position3D | undefined,
  nextPoint: Position3D,
  minDistanceSq: number,
): boolean {
  if (!lastPoint) return true;
  const dx = lastPoint[0] - nextPoint[0];
  const dy = lastPoint[1] - nextPoint[1];
  const dz = lastPoint[2] - nextPoint[2];
  return dx * dx + dy * dy + dz * dz >= minDistanceSq;
}

function LoadingFallback() {
  return (
    <mesh>
      <boxGeometry args={[10, 10, 10]} />
      <meshBasicMaterial color="#888888" wireframe />
    </mesh>
  );
}

function createAircraftRuntime(aircraft: Aircraft3DSnapshot): Aircraft3DRuntime {
  return {
    id: aircraft.id,
    motion: {
      position: [...aircraft.position] as Position3D,
      attitude: {
        heading: aircraft.attitude.heading,
        pitch: aircraft.attitude.pitch,
        roll: aircraft.attitude.roll,
      },
      velocity: {
        speed: aircraft.velocity.speed,
        vx: aircraft.velocity.vx,
        vy: aircraft.velocity.vy,
        vz: aircraft.velocity.vz,
      },
    },
    coalition: aircraft.coalition,
    type: aircraft.type,
    status: aircraft.status,
    name: aircraft.name,
    visualVersion: 0,
  };
}

function syncAircraftRuntime(runtime: Aircraft3DRuntime, aircraft: Aircraft3DSnapshot) {
  runtime.motion.position[0] = aircraft.position[0];
  runtime.motion.position[1] = aircraft.position[1];
  runtime.motion.position[2] = aircraft.position[2];
  runtime.motion.attitude.heading = aircraft.attitude.heading;
  runtime.motion.attitude.pitch = aircraft.attitude.pitch;
  runtime.motion.attitude.roll = aircraft.attitude.roll;
  runtime.motion.velocity.speed = aircraft.velocity.speed;
  runtime.motion.velocity.vx = aircraft.velocity.vx;
  runtime.motion.velocity.vy = aircraft.velocity.vy;
  runtime.motion.velocity.vz = aircraft.velocity.vz;

  if (
    runtime.coalition !== aircraft.coalition ||
    runtime.type !== aircraft.type ||
    runtime.status !== aircraft.status ||
    runtime.name !== aircraft.name
  ) {
    runtime.coalition = aircraft.coalition;
    runtime.type = aircraft.type;
    runtime.status = aircraft.status;
    runtime.name = aircraft.name;
    runtime.visualVersion += 1;
  }
}

function createMissileRuntime(missile: Missile3DSnapshot): Missile3DRuntime {
  return {
    id: missile.id,
    motion: {
      position: [...missile.position] as Position3D,
      velocity: {
        speed: missile.velocity.speed,
        vx: missile.velocity.vx,
        vy: missile.velocity.vy,
        vz: missile.velocity.vz,
      },
      attitude: missile.attitude
        ? {
          heading: missile.attitude.heading,
          pitch: missile.attitude.pitch,
        }
        : undefined,
    },
    coalition: missile.coalition,
    target_id: missile.target_id,
    visualVersion: 0,
  };
}

function syncMissileRuntime(runtime: Missile3DRuntime, missile: Missile3DSnapshot) {
  runtime.motion.position[0] = missile.position[0];
  runtime.motion.position[1] = missile.position[1];
  runtime.motion.position[2] = missile.position[2];
  runtime.motion.velocity.speed = missile.velocity.speed;
  runtime.motion.velocity.vx = missile.velocity.vx;
  runtime.motion.velocity.vy = missile.velocity.vy;
  runtime.motion.velocity.vz = missile.velocity.vz;

  if (missile.attitude) {
    if (!runtime.motion.attitude) {
      runtime.motion.attitude = {};
    }
    runtime.motion.attitude.heading = missile.attitude.heading;
    runtime.motion.attitude.pitch = missile.attitude.pitch;
  } else {
    runtime.motion.attitude = undefined;
  }

  if (runtime.coalition !== missile.coalition || runtime.target_id !== missile.target_id) {
    runtime.coalition = missile.coalition;
    runtime.target_id = missile.target_id;
    runtime.visualVersion += 1;
  }
}

function Battlefield3DView({
  realtimeStore,
  selectedEntity,
  onEntitySelect,
  showRadar = true,
  showThreatZones = true,
  showLabels = true,
  showFriendly = true,
  showEnemy = true,
  showVelocity = false,
  showTrails = true,
  showMissileTrails = true,
  showCommunicationLinks = true,
  showAltitudeLines = false,
  showExplosions = true,
  showGroundGrid = true,
  sceneCenter,
  cameraPreset = 'overview',
  onCameraPresetChange,
  patrolWaypoints = [],
  showPatrolWaypoints = false,
  patrolRouteLive = false,
  patrolActiveIndex,
  bbox = null,
  showBboxBorder = true,
  resetKey = 0,
  radarOverlayCoalition = 'all',
  visualDistanceScale = VISUAL_DISTANCE_SCALE,
  recognitionWindows = [],
  pipOnly = false,
  trailPointsCap,
}: Battlefield3DViewProps) {
  const radarVisualScale = useMemo(
    () => (Number.isFinite(visualDistanceScale) && visualDistanceScale > 0
      ? visualDistanceScale
      : VISUAL_DISTANCE_SCALE),
    [visualDistanceScale],
  );

  const { center, aircrafts3D, missiles3D, threatZones3D, bounds, sourceSnapshot } = useBattlefield3D({
    realtimeStore,
    sceneCenter,
    renderIntervalMs: ENTITY_RENDER_INTERVAL_MS,
  });

  const [persistentAircrafts, setPersistentAircrafts] = useState<Aircraft3DRuntime[]>([]);
  const [persistentMissiles, setPersistentMissiles] = useState<Missile3DRuntime[]>([]);
  const aircraftRuntimeMapRef = useRef<Map<string, Aircraft3DRuntime>>(new Map());
  const missileRuntimeMapRef = useRef<Map<string, Missile3DRuntime>>(new Map());
  const radarRangeById = useMemo(() => {
    const map = new Map<string, ReturnType<typeof resolveRadarVisualization>>();
    sourceSnapshot.aircrafts.forEach((aircraft) => {
      if (radarOverlayCoalition === 'blue' && aircraft.coalition !== 'blue') return;
      if (radarOverlayCoalition === 'red' && aircraft.coalition !== 'red') return;
      const params = resolveRadarVisualization(aircraft, radarVisualScale, sourceSnapshot.aircrafts);
      if (params) map.set(aircraft.id, params);
    });
    return map;
  }, [radarVisualScale, sourceSnapshot.aircrafts, radarOverlayCoalition]);

  const trailsRef = useRef<Map<string, Position3D[]>>(new Map());
  const missileTrailsRef = useRef<Map<string, Position3D[]>>(new Map());
  const processedExplosionEventIdsRef = useRef<Set<string>>(new Set());

  const initialCameraPosition = useMemo<[number, number, number]>(
    () => [0, scaleAltitudeForScene(2600), scaleDistanceForScene(6200)],
    [],
  );

  useEffect(() => {
    const map = aircraftRuntimeMapRef.current;
    const nextIds = new Set<string>();
    const nextList: Aircraft3DRuntime[] = [];

    aircrafts3D.forEach((aircraft) => {
      nextIds.add(aircraft.id);
      const existing = map.get(aircraft.id);
      if (existing) {
        syncAircraftRuntime(existing, aircraft);
        nextList.push(existing);
        return;
      }

      const created = createAircraftRuntime(aircraft);
      map.set(aircraft.id, created);
      nextList.push(created);
    });

    map.forEach((_, id) => {
      if (nextIds.has(id)) return;
      map.delete(id);
      trailsRef.current.delete(id);
    });

    setPersistentAircrafts((prev) => (
      prev.length === nextList.length && prev.every((item, index) => item === nextList[index])
        ? prev
        : nextList
    ));
  }, [aircrafts3D]);

  useEffect(() => {
    const map = missileRuntimeMapRef.current;
    const nextIds = new Set<string>();
    const nextList: Missile3DRuntime[] = [];

    missiles3D.forEach((missile) => {
      nextIds.add(missile.id);
      const existing = map.get(missile.id);
      if (existing) {
        syncMissileRuntime(existing, missile);
        nextList.push(existing);
        return;
      }

      const created = createMissileRuntime(missile);
      map.set(missile.id, created);
      nextList.push(created);
    });

    map.forEach((_, id) => {
      if (nextIds.has(id)) return;
      map.delete(id);
      missileTrailsRef.current.delete(id);
    });

    setPersistentMissiles((prev) => (
      prev.length === nextList.length && prev.every((item, index) => item === nextList[index])
        ? prev
        : nextList
    ));
  }, [missiles3D]);

  const filteredAircrafts = useMemo(
    () =>
      persistentAircrafts.filter((aircraft) => {
        // 爆炸后不再渲染被击落机体（残骸标记一并隐藏）
        if (aircraft.status === 'destroyed') return false;
        if (aircraft.coalition === 'blue' && !showFriendly) return false;
        if (aircraft.coalition === 'red' && !showEnemy) return false;
        return true;
      }),
    [persistentAircrafts, showFriendly, showEnemy],
  );

  const filteredMissiles = useMemo(
    () =>
      persistentMissiles.filter((missile) => {
        if (missile.coalition === 'blue' && !showFriendly) return false;
        if (missile.coalition === 'red' && !showEnemy) return false;
        return true;
      }),
    [persistentMissiles, showFriendly, showEnemy],
  );

  const commLinks3D = useMemo(() => {
    if (sourceSnapshot.commLinks.length === 0) return [];
    const posMap = new Map<string, Position3D>();
    filteredAircrafts.forEach((aircraft) => posMap.set(aircraft.id, aircraft.motion.position));

    const formationByAircraftId = new Map(
      sourceSnapshot.aircrafts.map((aircraft) => [aircraft.id, getAircraftFormationId(aircraft)]),
    );
    const formationFilteredLinks = filterCommLinksByFormation(
      sourceSnapshot.commLinks,
      sourceSnapshot.aircrafts,
    );
    const visibleLinks = formationFilteredLinks.filter(
      (link) => posMap.has(link.from_id) && posMap.has(link.to_id),
    );
    const colorByFormationId = buildFormationLinkColorMap(
      visibleLinks.map((link) => formationByAircraftId.get(link.from_id)),
    );

    return visibleLinks.map((link) => {
      const formationId = formationByAircraftId.get(link.from_id)
        ?? formationByAircraftId.get(link.to_id)
        ?? null;
      return {
        fromId: link.from_id,
        toId: link.to_id,
        fromPosition: posMap.get(link.from_id)!,
        toPosition: posMap.get(link.to_id)!,
        linkType: (link.link_type || 'data') as 'data' | 'voice' | 'radar_share' | 'command',
        quality: link.signal_quality ?? 1,
        color: resolveFormationLinkColor(formationId, colorByFormationId),
      };
    });
  }, [filteredAircrafts, sourceSnapshot.aircrafts, sourceSnapshot.commLinks]);

  const renderComplexity = filteredAircrafts.length + filteredMissiles.length;
  const qualityLevel = useMemo<'high' | 'medium' | 'low'>(() => {
    if (renderComplexity > 48 || filteredMissiles.length > 24) return 'low';
    if (renderComplexity > 20 || filteredMissiles.length > 10) return 'medium';
    return 'high';
  }, [filteredMissiles.length, renderComplexity]);

  const computedTrailLimit = qualityLevel === 'low' ? 40 : qualityLevel === 'medium' ? 64 : MAX_TRAIL_LENGTH;
  const trailLimit =
    Number.isFinite(trailPointsCap) && (trailPointsCap ?? 0) > 0 ? Math.min(computedTrailLimit, trailPointsCap) : computedTrailLimit;
  const trailPointMinDistanceSq = useMemo(() => {
    const baseMeters = qualityLevel === 'low' ? 12 : qualityLevel === 'medium' ? 8 : 4;
    const scaled = scaleDistanceForScene(baseMeters);
    return scaled * scaled;
  }, [qualityLevel]);
  const effectiveShowLabels =
    showLabels &&
    (qualityLevel === 'high' ? renderComplexity <= 40 : qualityLevel === 'medium' ? renderComplexity <= 16 : renderComplexity <= 6);
  const effectiveShowRadar =
    showRadar &&
    filteredAircrafts.length <= (qualityLevel === 'high' ? 24 : qualityLevel === 'medium' ? 16 : 12);
  const effectiveShowThreatZones =
    showThreatZones &&
    (qualityLevel !== 'low' || threatZones3D.length <= 16);
  const effectiveShowTrails =
    showTrails &&
    renderComplexity <= (qualityLevel === 'high' ? 120 : qualityLevel === 'medium' ? 80 : 40);
  const effectiveShowMissileTrails =
    showMissileTrails &&
    filteredMissiles.length <= (qualityLevel === 'high' ? 100 : qualityLevel === 'medium' ? 48 : 16);
  const effectiveShowCommLinks =
    showCommunicationLinks &&
    commLinks3D.length > 0 &&
    commLinks3D.length <= (qualityLevel === 'high' ? 200 : qualityLevel === 'medium' ? 80 : 24);
  const useLiteEffects = qualityLevel === 'low';
  const useSimplifiedModels = qualityLevel === 'low' && renderComplexity > 32;
  const labelFontSize = qualityLevel === 'high' ? (renderComplexity > 12 ? 56 : 72) : 48;

  useEffect(() => {
    if (!effectiveShowTrails) {
      trailsRef.current.clear();
    }
    if (!effectiveShowMissileTrails) {
      missileTrailsRef.current.clear();
    }
    if (!effectiveShowTrails && !effectiveShowMissileTrails) return;

    if (effectiveShowTrails) {
      const activeAircraftIds = new Set(aircrafts3D.filter((aircraft) => aircraft.status !== 'destroyed').map((aircraft) => aircraft.id));
      trailsRef.current.forEach((_, id) => {
        if (!activeAircraftIds.has(id)) trailsRef.current.delete(id);
      });

      aircrafts3D.forEach((aircraft) => {
        if (aircraft.status === 'destroyed') return;
        const prevTrail = trailsRef.current.get(aircraft.id) || [];
        const lastPoint = prevTrail[prevTrail.length - 1];
        if (hasMovedEnough(lastPoint, aircraft.position, trailPointMinDistanceSq)) {
          const nextTrail = [...prevTrail, [...aircraft.position] as Position3D].slice(-trailLimit);
          trailsRef.current.set(aircraft.id, nextTrail);
        }
      });
    }

    if (effectiveShowMissileTrails) {
      const activeMissileIds = new Set(missiles3D.map((missile) => missile.id));
      missileTrailsRef.current.forEach((_, id) => {
        if (!activeMissileIds.has(id)) missileTrailsRef.current.delete(id);
      });

      missiles3D.forEach((missile) => {
        const prevTrail = missileTrailsRef.current.get(missile.id) || [];
        const lastPoint = prevTrail[prevTrail.length - 1];
        if (hasMovedEnough(lastPoint, missile.position, trailPointMinDistanceSq)) {
          const nextTrail = [...prevTrail, [...missile.position] as Position3D].slice(-trailLimit);
          missileTrailsRef.current.set(missile.id, nextTrail);
        }
      });
    }
  }, [
    aircrafts3D,
    missiles3D,
    trailLimit,
    trailPointMinDistanceSq,
    effectiveShowTrails,
    effectiveShowMissileTrails,
  ]);

  const [explosions, setExplosions] = useState<Array<{ id: string; position: Position3D; timestamp: number }>>([]);

  useEffect(() => {
    if (sourceSnapshot.events.length === 0) return;

    const processed = processedExplosionEventIdsRef.current;
    const newExplosionEvents = sourceSnapshot.events.filter(
      (event) => EXPLOSION_EVENT_TYPES.has(event.type) && !processed.has(event.id),
    );
    if (newExplosionEvents.length === 0) return;

    const posMap = new Map<string, Position3D>();
    aircrafts3D.forEach((aircraft) => posMap.set(aircraft.id, aircraft.position));
    missiles3D.forEach((missile) => posMap.set(missile.id, missile.position));

    const now = Date.now();
    const newExplosions = newExplosionEvents
      .map((event) => {
        processed.add(event.id);
        const targetId = event.target_id || event.source_id || '';
        const eventPosition = event.data?.position;
        const eventGeoPosition =
          event.data?.geo_position ||
          event.data?.position_geo ||
          event.data?.target_position ||
          event.data?.source_position ||
          event.data;
        const pos = posMap.get(targetId)
          || (Array.isArray(eventPosition) && eventPosition.length >= 3
            ? [Number(eventPosition[0]) || 0, Number(eventPosition[1]) || 0, Number(eventPosition[2]) || 0] as Position3D
            : null)
          || (
            eventGeoPosition &&
            Number.isFinite(Number(eventGeoPosition.lon ?? eventGeoPosition.longitude)) &&
            Number.isFinite(Number(eventGeoPosition.lat ?? eventGeoPosition.latitude)) &&
            Number.isFinite(Number(eventGeoPosition.alt ?? eventGeoPosition.altitude ?? 0))
              ? geoTo3D(
                Number(eventGeoPosition.lon ?? eventGeoPosition.longitude),
                Number(eventGeoPosition.lat ?? eventGeoPosition.latitude),
                Number(eventGeoPosition.alt ?? eventGeoPosition.altitude ?? 0),
                center,
              )
              : null
          )
          || null;
        if (!pos) return null;
        return {
          id: `explosion-${event.id}-${targetId}`,
          position: pos,
          timestamp: now,
        };
      })
      .filter((explosion): explosion is { id: string; position: Position3D; timestamp: number } => explosion !== null);

    if (newExplosions.length > 0) {
      setExplosions((prev) => [...prev, ...newExplosions].slice(-MAX_EXPLOSIONS));
    }

    if (processed.size > 2000) {
      const recentEventIds = new Set(sourceSnapshot.events.slice(-1000).map((event) => event.id));
      processed.forEach((id) => {
        if (!recentEventIds.has(id)) processed.delete(id);
      });
    }
  }, [aircrafts3D, missiles3D, center, sourceSnapshot.events]);

  const selectedAircraftRuntime = selectedEntity ? aircraftRuntimeMapRef.current.get(selectedEntity) ?? null : null;
  const selectedMissileRuntime = !selectedAircraftRuntime && selectedEntity
    ? missileRuntimeMapRef.current.get(selectedEntity) ?? null
    : null;
  const targetEntityPosition: [number, number, number] | null = selectedAircraftRuntime
    ? [
      selectedAircraftRuntime.motion.position[0],
      selectedAircraftRuntime.motion.position[1],
      selectedAircraftRuntime.motion.position[2],
    ]
    : selectedMissileRuntime
      ? [
        selectedMissileRuntime.motion.position[0],
        selectedMissileRuntime.motion.position[1],
        selectedMissileRuntime.motion.position[2],
      ]
      : null;
  const targetEntityHeading = selectedAircraftRuntime?.motion.attitude.heading
    ?? selectedMissileRuntime?.motion.attitude?.heading
    ?? 0;

  const frameBounds = useMemo(() => {
    const points: Position3D[] = [];
    [...aircrafts3D, ...missiles3D].forEach((entity) => points.push(entity.position));

    if (showPatrolWaypoints) {
      patrolWaypoints.forEach((waypoint) => {
        try {
          points.push(geoTo3D(waypoint.lon, waypoint.lat, 80, center));
        } catch {
          // ignore invalid waypoint
        }
      });
    }

    if (points.length === 0) return bounds;

    let minX = Number.POSITIVE_INFINITY;
    let maxX = Number.NEGATIVE_INFINITY;
    let minY = Number.POSITIVE_INFINITY;
    let maxY = Number.NEGATIVE_INFINITY;
    let minZ = Number.POSITIVE_INFINITY;
    let maxZ = Number.NEGATIVE_INFINITY;

    points.forEach(([x, y, z]) => {
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
      if (z < minZ) minZ = z;
      if (z > maxZ) maxZ = z;
    });

    return { minX, maxX, minY, maxY, minZ, maxZ };
  }, [aircrafts3D, missiles3D, bounds, center, patrolWaypoints, showPatrolWaypoints]);

  const cameraPresetOptions: Array<{ id: CameraPreset; label: string }> = [
    { id: 'overview', label: '总览' },
    { id: 'follow', label: '跟随' },
    { id: 'free', label: '自由' },
  ];

  const resolveRecognitionPose = useMemo(() => {
    return (targetId: string): RecognitionPipPose | null => {
      const aircraft = aircraftRuntimeMapRef.current.get(targetId);
      if (!aircraft || aircraft.status === 'destroyed') return null;
      return {
        position: [
          aircraft.motion.position[0],
          aircraft.motion.position[1],
          aircraft.motion.position[2],
        ],
        heading: aircraft.motion.attitude.heading,
      };
    };
  }, [persistentAircrafts]);

  const pipEnabled = recognitionWindows.length > 0;
  // 与主 3D 同档画质：2D 后台 PiP 不再降级，避免小窗锯齿明显偏大
  const sceneQualityLevel = qualityLevel;

  return (
    <div className="relative h-full w-full">
      {!pipOnly && onCameraPresetChange && (
        <div className="absolute bottom-4 right-4 z-[570] rounded-xl border border-slate-600/60 bg-slate-800/90 p-1 shadow-lg backdrop-blur-md">
          <div className="flex items-center gap-1">
            {cameraPresetOptions.map((option) => {
              const active = cameraPreset === option.id;
              return (
                <button
                  key={option.id}
                  type="button"
                  onClick={() => onCameraPresetChange(option.id)}
                  disabled={option.id === 'follow' && !targetEntityPosition}
                  className={`rounded-lg px-2.5 py-1.5 text-[11px] font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                    active
                      ? 'bg-blue-500/20 text-blue-300 ring-1 ring-blue-500/40'
                      : 'text-slate-300 hover:bg-slate-700 hover:text-gray-200'
                  }`}
                  title={`相机：${option.label}`}
                >
                  {option.label}
                </button>
              );
            })}
          </div>
        </div>
      )}

      <ThreeScene
        cameraPosition={initialCameraPosition}
        cameraPreset={cameraPreset}
        enableCameraControls={!pipOnly}
        showGroundGrid={showGroundGrid}
        showSky={sceneQualityLevel !== 'low'}
        qualityLevel={sceneQualityLevel}
        enablePostProcessing={!pipOnly && sceneQualityLevel !== 'low'}
        targetEntityPosition={pipOnly ? null : targetEntityPosition}
        targetEntityHeading={targetEntityHeading}
        frameBounds={pipOnly ? null : frameBounds}
        frameResetKey={resetKey}
      >
        <Suspense fallback={<LoadingFallback />}>
          {filteredAircrafts.map((aircraft) => {
            const radarCfg = effectiveShowRadar && aircraft.status === 'active'
              ? radarRangeById.get(aircraft.id)
              : null;
            const radarOverlay = radarCfg
              ? {
                ...radarCfg,
                rangeScene: convertRadarRange2DToScene3D(radarCfg.range, radarVisualScale),
              }
              : null;

            return (
            <Aircraft3D
              key={aircraft.id}
              runtime={aircraft}
              visualVersion={aircraft.visualVersion}
              selected={!pipOnly && selectedEntity === aircraft.id}
              showLabels={!pipOnly && effectiveShowLabels}
              labelFontSize={labelFontSize}
              showVelocity={!pipOnly && showVelocity}
              enableEffects={!useLiteEffects}
              showAltitudeLine={!pipOnly && showAltitudeLines}
              simplified={useSimplifiedModels}
              radarOverlay={pipOnly ? null : radarOverlay}
              onClick={() => onEntitySelect(aircraft.id)}
            />
            );
          })}

          {filteredMissiles.map((missile) => (
            <Missile3D
              key={missile.id}
              runtime={missile}
              visualVersion={missile.visualVersion}
              enableEffects={!useLiteEffects}
              simplified={useSimplifiedModels}
              onClick={() => onEntitySelect(missile.id)}
            />
          ))}

          {!pipOnly && (showPatrolWaypoints || bbox) && (
            <SceneOverlay3D
              center={center}
              patrolWaypoints={patrolWaypoints}
              showPatrolWaypoints={showPatrolWaypoints}
              patrolRouteLive={patrolRouteLive}
              patrolActiveIndex={patrolActiveIndex}
              bbox={bbox}
              showBboxBorder={showBboxBorder}
            />
          )}

          {!pipOnly &&
            effectiveShowThreatZones &&
            threatZones3D.map((zone) => (
              <ThreatZone3D
                key={zone.id}
                center={zone.center}
                radius={zone.radius}
                type={zone.type}
                coalition={zone.coalition}
              />
            ))}

          {!pipOnly &&
            effectiveShowTrails &&
            filteredAircrafts.map((aircraft) => {
              const trail = trailsRef.current.get(aircraft.id);
              if (!trail || trail.length < 2) return null;
              return (
                <Trail3D
                  key={`trail-${aircraft.id}`}
                  points={trail}
                  color={aircraft.coalition === 'blue' ? '#4a90e2' : '#e24a4a'}
                  opacity={0.6}
                  dashed
                />
              );
            })}

          {!pipOnly &&
            effectiveShowMissileTrails &&
            filteredMissiles.map((missile) => {
              const trail = missileTrailsRef.current.get(missile.id);
              if (!trail || trail.length < 2) return null;
              return (
                <Trail3D
                  key={`missile-trail-${missile.id}`}
                  points={trail}
                  color={missile.coalition === 'blue' ? '#60a5fa' : '#f87171'}
                  opacity={0.8}
                />
              );
            })}

          {!pipOnly && effectiveShowCommLinks && <CommunicationLinks3D links={commLinks3D} visible />}

          {!pipOnly && showExplosions && <ExplosionManager3D explosions={explosions} duration={2400} />}

          <RecognitionPipRenderer
            windows={recognitionWindows}
            sceneCenter={center}
            resolvePose={resolveRecognitionPose}
            enabled={pipEnabled}
          />
        </Suspense>
      </ThreeScene>
    </div>
  );
}

export default memo(Battlefield3DView);
