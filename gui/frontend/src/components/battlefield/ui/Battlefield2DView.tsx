import { Fragment, memo, useCallback, useEffect, useMemo, useState, useRef } from 'react';
import { Polygon, Polyline, CircleMarker, useMap, useMapEvents } from 'react-leaflet';
import type { Aircraft, BattlefieldEvent, Missile, ThreatZone, CommunicationLink } from '@/types/battlefield';
import { useThrottledValue } from '@/hooks/useThrottledValue';
import StaticMap2D, { type AMapBaseLayer } from '../map/StaticMap2D';
import PlotDrawLayer from '../map/PlotDrawLayer';
import EntityMarkersLayer from '../map/EntityMarkersLayer';
import ExplosionLayer2D, { eventsToMapExplosions, type MapExplosion } from '../map/ExplosionLayer2D';
import AutoFitBounds from '../map/AutoFitBounds';
import TrailLayer from '../map/TrailLayer';
import AvoidancePathLayers2D from '../map/AvoidancePathLayers2D';
import type { ClusterAvoidanceViz } from '@/types/clusterControl';
import ThreatZoneHeatmap2D from '../map/ThreatZoneHeatmap2D';
import SearchCoverageGrid2D, { type CoverageGridCell } from '../map/SearchCoverageGrid2D';
import SearchOrchestrationRoutes2D from '../map/SearchOrchestrationRoutes2D';
import type { ClusterOrchestrationPayload } from '@/types/clusterControl';
import RadarScanOverlay2D, { buildRadarOverlayItems } from '../map/RadarScanOverlay2D';
import DetectionErrorOverlay2D from '../map/DetectionErrorOverlay2D';
import DetectionErrorTrailLayer2D from '../map/DetectionErrorTrailLayer2D';
import type { DetectedTargetInfo } from '@/types/clusterControl';
import { resolveCoalitionRadarRangeMeters } from '../utils/radarVisualization';
import { RADAR_COLORS } from '../effects/threatZoneVisuals';
import { isRenderableMissile } from '../utils/entityFilters';
import {
  buildFormationLinkColorMap,
  filterCommLinksByFormation,
  getAircraftFormationId,
  resolveFormationLinkColor,
} from '../utils/commLinkUtils';
import { VISUAL_DISTANCE_SCALE, EARTH_RADIUS, haversineMeters } from '@/utils/coordinateConverter';
import {
  isValidOperationalBbox,
  operationalBboxCenter,
  scaleOperationalBboxFromCenter,
  scalePointFromOperationalCenter,
} from '@/utils/operationalBboxUtils';

/** 作战区域显示放大（固定值；仿真坐标不变，仅视觉） */
const TACTICAL_AREA_DISPLAY_MAGNIFY = 4;

interface Battlefield2DViewProps {
  aircrafts?: Aircraft[];
  missiles?: Missile[];
  threatZones?: ThreatZone[];
  selectedEntity: string | null;
  onEntitySelect: (id: string | null) => void;
  showRadar?: boolean;
  showThreatZones?: boolean;
  showTrails?: boolean;
  showCommunicationLinks?: boolean;
  showLabels?: boolean;
  showFriendly?: boolean;
  showEnemy?: boolean;
  commLinks?: CommunicationLink[];
  center?: [number, number];
  zoom?: number;
  wsConnected?: boolean;
  isPlaying?: boolean;
  simulationSpeed?: number;
  resizeTrigger?: number;
  taskId?: number | null;
  resetKey?: number;
  visualDistanceScale?: number;
  patrolWaypoints?: Array<{ id: string; lat: number; lon: number; role?: 'start' | 'via' | 'end' }>;
  showPatrolWaypoints?: boolean;
  /** When false, keep start/end markers but hide the cyan reference polyline. */
  showPatrolPolyline?: boolean;
  /** 任务进行中显示参考航线（起飞后仍可见） */
  patrolRouteLive?: boolean;
  /** 当前正在飞向的航点索引（来自仿真 WS） */
  patrolActiveIndex?: number;
  onMapClick?: (point: { lat: number; lon: number }) => void;
  showPlotOverlay?: boolean;
  /** 标绘工具面板开关（与符号显隐分离） */
  plotToolsOpen?: boolean;
  onTogglePlotOverlay?: () => void;
  /** 关闭标绘工具面板 */
  onClosePlotTools?: () => void;
  bboxPickingEnabled?: boolean;
  onBboxSelect?: (bbox: { minLat: number; minLon: number; maxLat: number; maxLon: number }) => void;
  bbox?: { minLat: number; minLon: number; maxLat: number; maxLon: number } | null;
  bboxFocusKey?: number;
  fleetFocusKey?: number;
  fitCoalition?: 'red' | 'blue';
  restrictPanToBbox?: boolean;
  /** 是否在地图上绘制作战范围外框 */
  showBboxBorder?: boolean;
  /** 搜索任务：覆盖格未就绪时用半透明填充标示搜索区域 */
  bboxSearchAreaHighlight?: boolean;
  destroyedEntityRemovalDelay?: number;
  coverageGridCells?: CoverageGridCell[];
  showCoverageGrid?: boolean;
  /** Per-aircraft planned routes from clustercontrol (search orchestration). */
  clusterOrchestration?: ClusterOrchestrationPayload | null;
  showOrchestrationRoutes?: boolean;
  /** Avoidance 3×3 demo paths (initial / active / candidate). */
  avoidancePathViz?: ClusterAvoidanceViz | null;
  showAvoidancePaths?: boolean;
  trailColorMode?: 'coalition' | 'neutral';
  /** Optional cap for how many points to keep for each tail trail. */
  trailPointsCap?: number;
  /** 集群模式下仅显示蓝方雷达扇形，避免红方重复叠加红色威胁圈 */
  radarOverlayCoalition?: 'blue' | 'red' | 'all';
  /** 战场事件（命中/击毁时触发 2D 爆炸） */
  events?: BattlefieldEvent[];
  /** 集群探测误差标注（指标 5 Gate C） */
  detectionTargets?: DetectedTargetInfo[];
  showDetectionErrors?: boolean;
  /** 灰色虚线误差尾迹（与真实尾迹同形、略偏移） */
  showDetectionErrorTrails?: boolean;
  /** 爆炸特效 */
  showExplosions?: boolean;
}

type LatLngTuple = [number, number];

const DEFAULT_RADAR_FOV_DEG = 75;
const RADAR_DUPLICATE_DISTANCE_METERS = 2000;
const RADAR_RANGE_MATCH_RATIO = 0.2;
const MAP_LAYER_STORAGE_KEY = 'battlefield-2d-amap-base-layer';

const MAP_LAYER_OPTIONS: Array<{ id: AMapBaseLayer; label: string }> = [
  { id: 'vector', label: '标准' },
  { id: 'arcgis', label: 'ArcGIS' },
  { id: 'offline', label: '离线' },
];

function normalizeBearing(deg: number): number {
  return ((deg % 360) + 360) % 360;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function toRadians(deg: number): number {
  return (deg * Math.PI) / 180;
}

function toDegrees(rad: number): number {
  return (rad * 180) / Math.PI;
}

function hasValidLatLon(lat: number, lon: number): boolean {
  return Number.isFinite(lat) && Number.isFinite(lon) && !(lat === 0 && lon === 0);
}

function distanceMeters(from: LatLngTuple, to: LatLngTuple): number {
  const [lat1, lon1] = from;
  const [lat2, lon2] = to;
  return haversineMeters({ lat: lat1, lon: lon1 }, { lat: lat2, lon: lon2 });
}

function initialBearingDeg(from: LatLngTuple, to: LatLngTuple): number {
  const [lat1, lon1] = from;
  const [lat2, lon2] = to;
  const phi1 = toRadians(lat1);
  const phi2 = toRadians(lat2);
  const lambda1 = toRadians(lon1);
  const lambda2 = toRadians(lon2);
  const y = Math.sin(lambda2 - lambda1) * Math.cos(phi2);
  const x =
    Math.cos(phi1) * Math.sin(phi2) -
    Math.sin(phi1) * Math.cos(phi2) * Math.cos(lambda2 - lambda1);
  return normalizeBearing(toDegrees(Math.atan2(y, x)));
}

function projectDestination(center: LatLngTuple, bearingDeg: number, distanceMeters: number): LatLngTuple {
  const [lat, lon] = center;
  const angularDistance = distanceMeters / EARTH_RADIUS;
  const bearing = (bearingDeg * Math.PI) / 180;
  const lat1 = (lat * Math.PI) / 180;
  const lon1 = (lon * Math.PI) / 180;

  const sinLat1 = Math.sin(lat1);
  const cosLat1 = Math.cos(lat1);
  const sinAd = Math.sin(angularDistance);
  const cosAd = Math.cos(angularDistance);

  const lat2 = Math.asin(sinLat1 * cosAd + cosLat1 * sinAd * Math.cos(bearing));
  const lon2 = lon1 + Math.atan2(
    Math.sin(bearing) * sinAd * cosLat1,
    cosAd - sinLat1 * Math.sin(lat2),
  );

  return [lat2 * (180 / Math.PI), ((lon2 * (180 / Math.PI) + 540) % 360) - 180];
}

function scalePointAroundOrigin(origin: LatLngTuple, point: LatLngTuple, scale: number): LatLngTuple {
  if (scale === 1) return point;
  const dist = distanceMeters(origin, point);
  if (!Number.isFinite(dist) || dist < 1e-6) return point;
  const bearing = initialBearingDeg(origin, point);
  return projectDestination(origin, bearing, dist * scale);
}

function buildSectorPolygon(
  center: LatLngTuple,
  rangeMeters: number,
  centerBearingDeg: number,
  fovDeg: number,
  segments = 48,
): LatLngTuple[] {
  const safeFov = clamp(fovDeg, 1, 360);
  const stepCount = Math.max(10, Math.round(segments * (safeFov / 120)));
  const start = centerBearingDeg - safeFov / 2;
  const points: LatLngTuple[] = [center];

  for (let i = 0; i <= stepCount; i += 1) {
    const bearing = normalizeBearing(start + (safeFov * i) / stepCount);
    points.push(projectDestination(center, bearing, rangeMeters));
  }
  points.push(center);
  return points;
}

function buildAxisLine(
  center: LatLngTuple,
  rangeMeters: number,
  bearingDeg: number,
): LatLngTuple[] {
  return [center, projectDestination(center, bearingDeg, rangeMeters)];
}

function MapClickCapture({
  onMapClick,
}: {
  onMapClick?: (point: { lat: number; lon: number }) => void;
}) {
  useMapEvents({
    click(event) {
      if (!onMapClick) return;
      onMapClick({ lat: event.latlng.lat, lon: event.latlng.lng });
    },
  });
  return null;
}

function MapStateCapture({ onMapStateChange }: { onMapStateChange: (state: { center: [number, number]; zoom: number }) => void }) {
  const map = useMap();
  const prevRef = useRef<{ center: [number, number]; zoom: number } | null>(null);

  useEffect(() => {
    const updateState = () => {
      const center = map.getCenter();
      const zoom = map.getZoom();
      const state = { center: [center.lat, center.lng] as [number, number], zoom };
      if (!prevRef.current || prevRef.current.center[0] !== state.center[0] || prevRef.current.center[1] !== state.center[1] || prevRef.current.zoom !== state.zoom) {
        prevRef.current = state;
        onMapStateChange(state);
      }
    };

    map.on('moveend', updateState);
    map.on('zoomend', updateState);

    updateState();

    return () => {
      map.off('moveend', updateState);
      map.off('zoomend', updateState);
    };
  }, [map, onMapStateChange]);

  return null;
}

function Battlefield2DView(props: Battlefield2DViewProps) {
  const {
    aircrafts = [],
    missiles = [],
    threatZones = [],
    selectedEntity,
    onEntitySelect,
    showRadar = true,
    showThreatZones = true,
    showTrails = true,
    showCommunicationLinks = true,
    showLabels = true,
    showFriendly = true,
    showEnemy = true,
    commLinks = [],
    center,
    zoom = 8,
    wsConnected = false,
    resizeTrigger,
    visualDistanceScale = VISUAL_DISTANCE_SCALE,
    patrolWaypoints = [],
    showPatrolWaypoints = false,
    showPatrolPolyline = true,
    patrolRouteLive = false,
    patrolActiveIndex,
    onMapClick,
    showPlotOverlay = true,
    plotToolsOpen = false,
    onTogglePlotOverlay,
    onClosePlotTools,
    bboxPickingEnabled = false,
    onBboxSelect,
    bbox,
    bboxFocusKey = 0,
    fleetFocusKey = 0,
    fitCoalition,
    restrictPanToBbox = false,
    showBboxBorder = true,
    bboxSearchAreaHighlight = false,
    resetKey = 0,
    destroyedEntityRemovalDelay = 2000,
    coverageGridCells = [],
    showCoverageGrid = false,
    clusterOrchestration = null,
    showOrchestrationRoutes = false,
    avoidancePathViz = null,
    showAvoidancePaths = false,
    trailColorMode = 'coalition',
    trailPointsCap,
    radarOverlayCoalition = 'all',
    events = [],
    detectionTargets = [],
    showDetectionErrors = false,
    showDetectionErrorTrails = true,
    showExplosions = true,
  } = props;

  const processedExplosionEventIdsRef = useRef<Set<string>>(new Set());
  const [mapExplosions, setMapExplosions] = useState<MapExplosion[]>([]);

  const [baseLayer, setBaseLayer] = useState<AMapBaseLayer>(() => {
    try {
      const saved = localStorage.getItem(MAP_LAYER_STORAGE_KEY);
      if (saved === 'vector' || saved === 'arcgis' || saved === 'offline') {
        return saved;
      }
    } catch {
      // ignore
    }
    return 'offline';
  });
  const [hasMountedPlotLayer, setHasMountedPlotLayer] = useState(plotToolsOpen || showPlotOverlay);

  useEffect(() => {
    if (plotToolsOpen || showPlotOverlay) {
      setHasMountedPlotLayer(true);
    }
  }, [plotToolsOpen, showPlotOverlay]);

  useEffect(() => {
    try {
      localStorage.setItem(MAP_LAYER_STORAGE_KEY, baseLayer);
    } catch {
      // ignore
    }
  }, [baseLayer]);

  const renderableMissiles = useMemo(
    () => missiles.filter((missile) => isRenderableMissile(missile)),
    [missiles],
  );

  const baseVisualScale =
    Number.isFinite(visualDistanceScale) && visualDistanceScale > 0
      ? visualDistanceScale
      : 1;
  const effectiveVisualScale = baseVisualScale * TACTICAL_AREA_DISPLAY_MAGNIFY;

  const tacticalDisplayAnchor = useMemo<[number, number] | undefined>(() => {
    if (center) return center;
    if (isValidOperationalBbox(bbox)) return operationalBboxCenter(bbox);
    return undefined;
  }, [center, bbox]);

  /** 显示坐标 → 父层期望的坐标（去掉固定 magnify，保留 base visualDistanceScale） */
  const unmagnifyPoint = useCallback(
    (lat: number, lon: number) => {
      if (TACTICAL_AREA_DISPLAY_MAGNIFY === 1 || !tacticalDisplayAnchor) return { lat, lon };
      return scalePointFromOperationalCenter(
        lat,
        lon,
        tacticalDisplayAnchor,
        1 / TACTICAL_AREA_DISPLAY_MAGNIFY,
      );
    },
    [tacticalDisplayAnchor],
  );

  const handleMapClickDisplay = useCallback(
    (point: { lat: number; lon: number }) => {
      if (!onMapClick) return;
      onMapClick(unmagnifyPoint(point.lat, point.lon));
    },
    [onMapClick, unmagnifyPoint],
  );

  const handleBboxSelectDisplay = useCallback(
    (picked: { minLat: number; minLon: number; maxLat: number; maxLon: number }) => {
      if (!onBboxSelect) return;
      if (TACTICAL_AREA_DISPLAY_MAGNIFY === 1) {
        onBboxSelect(picked);
        return;
      }
      onBboxSelect(scaleOperationalBboxFromCenter(picked, 1 / TACTICAL_AREA_DISPLAY_MAGNIFY));
    },
    [onBboxSelect],
  );

  const displayBbox = useMemo(() => {
    if (!bbox || !isValidOperationalBbox(bbox) || effectiveVisualScale === 1) return bbox;
    return scaleOperationalBboxFromCenter(bbox, effectiveVisualScale);
  }, [bbox, effectiveVisualScale]);

  const visualPatrolWaypoints = useMemo(() => {
    if (effectiveVisualScale === 1 || patrolWaypoints.length === 0) return patrolWaypoints;
    const anchor = tacticalDisplayAnchor ?? operationalBboxCenter(
      isValidOperationalBbox(bbox) ? bbox : { minLat: 0, minLon: 0, maxLat: 0, maxLon: 0 },
    );
    return patrolWaypoints.map((point) => {
      const scaled = scalePointFromOperationalCenter(point.lat, point.lon, anchor, effectiveVisualScale);
      return { ...point, lat: scaled.lat, lon: scaled.lon };
    });
  }, [patrolWaypoints, effectiveVisualScale, tacticalDisplayAnchor, bbox]);

  const visualClusterOrchestration = useMemo((): ClusterOrchestrationPayload | null | undefined => {
    if (!clusterOrchestration || effectiveVisualScale === 1) return clusterOrchestration;
    const anchor = tacticalDisplayAnchor ?? operationalBboxCenter(
      isValidOperationalBbox(bbox) ? bbox : { minLat: 0, minLon: 0, maxLat: 0, maxLon: 0 },
    );
    const scalePoint = (lat: number, lon: number) => {
      const scaled = scalePointFromOperationalCenter(lat, lon, anchor, effectiveVisualScale);
      return { lat: scaled.lat, lon: scaled.lon };
    };
    const agents = clusterOrchestration.agents
      ? Object.fromEntries(
        Object.entries(clusterOrchestration.agents).map(([id, agent]) => {
          const partition = agent.partition;
          let scaledPartition = partition;
          if (partition?.center && partition.center.length >= 2) {
            const pt = scalePoint(Number(partition.center[1]), Number(partition.center[0]));
            scaledPartition = {
              ...partition,
              center: [pt.lon, pt.lat],
              width_km: Number(partition.width_km ?? 0) * effectiveVisualScale,
              height_km: Number(partition.height_km ?? 0) * effectiveVisualScale,
            };
          }
          return [id, {
            ...agent,
            partition: scaledPartition,
            planned_route: (agent.planned_route ?? []).map((wp) => ({
              ...wp,
              ...scalePoint(wp.lat, wp.lon),
            })),
            active_target: agent.active_target
              ? { ...agent.active_target, ...scalePoint(agent.active_target.lat, agent.active_target.lon) }
              : agent.active_target,
          }];
        }),
      )
      : undefined;
    const departurePoints = clusterOrchestration.departure_points
      ? Object.fromEntries(
        Object.entries(clusterOrchestration.departure_points).map(([uid, pt]) => {
          const scaled = scalePoint(pt.lat, pt.lon);
          return [uid, scaled];
        }),
      )
      : undefined;
    return {
      ...clusterOrchestration,
      agents,
      departure_points: departurePoints,
    };
  }, [clusterOrchestration, effectiveVisualScale, tacticalDisplayAnchor, bbox]);
  const entityCount = aircrafts.length + renderableMissiles.length;
  const overlayThrottleMs =
    entityCount > 180 ? 220 : entityCount > 100 ? 170 : 130;
  const markerThrottleMs =
    entityCount > 180 ? 180 : entityCount > 100 ? 120 : entityCount > 60 ? 80 : 40;
  const computedTrailMaxLength =
    entityCount > 180 ? 32 : entityCount > 100 ? 48 : entityCount > 60 ? 64 : 100;
  const trailMaxLength =
    Number.isFinite(trailPointsCap) && (trailPointsCap ?? 0) > 0
      ? Math.min(computedTrailMaxLength, trailPointsCap as number)
      : computedTrailMaxLength;
  const throttledThreatZones = useThrottledValue(threatZones, overlayThrottleMs);
  const throttledCommLinks = useThrottledValue(commLinks, overlayThrottleMs);

  const autoCenter = useMemo<[number, number] | undefined>(() => {
    if (center) return center;
    if (aircrafts.length === 0) return undefined;
    const validAircrafts = aircrafts.filter(
      (aircraft) => aircraft.position && aircraft.position.lat !== 0 && aircraft.position.lon !== 0,
    );
    if (validAircrafts.length === 0) return undefined;
    const avgLat = validAircrafts.reduce((sum, aircraft) => sum + aircraft.position.lat, 0) / validAircrafts.length;
    const avgLon = validAircrafts.reduce((sum, aircraft) => sum + aircraft.position.lon, 0) / validAircrafts.length;
    return [avgLat, avgLon];
  }, [center, aircrafts]);

  const visualAnchor = useMemo<[number, number] | undefined>(() => {
    if (center) return center;
    if (autoCenter) return autoCenter;
    const missileAnchor = renderableMissiles.find((m) => hasValidLatLon(m.position?.lat ?? NaN, m.position?.lon ?? NaN));
    if (missileAnchor?.position) return [missileAnchor.position.lat, missileAnchor.position.lon];
    const threatAnchor = throttledThreatZones.find((z) => hasValidLatLon(z.center?.lat ?? NaN, z.center?.lon ?? NaN));
    if (threatAnchor?.center) return [threatAnchor.center.lat, threatAnchor.center.lon];
    return undefined;
  }, [center, autoCenter, renderableMissiles, throttledThreatZones]);

  const scaleOrigin = tacticalDisplayAnchor ?? visualAnchor;

  const visualCoverageGridCells = useMemo(() => {
    if (effectiveVisualScale === 1 || coverageGridCells.length === 0) return coverageGridCells;
    const origin: LatLngTuple = scaleOrigin ?? operationalBboxCenter(
      isValidOperationalBbox(bbox) ? bbox : { minLat: 0, minLon: 0, maxLat: 0, maxLon: 0 },
    );
    return coverageGridCells.map((cell) => {
      const b = cell.bounds;
      const corners: LatLngTuple[] = (
        [
          [b.min_lat, b.min_lon],
          [b.min_lat, b.max_lon],
          [b.max_lat, b.max_lon],
          [b.max_lat, b.min_lon],
        ] as LatLngTuple[]
      ).map((point) => scalePointAroundOrigin(origin, point, effectiveVisualScale));
      const lats = corners.map((point) => point[0]);
      const lons = corners.map((point) => point[1]);
      return {
        ...cell,
        bounds: {
          min_lat: Math.min(...lats),
          max_lat: Math.max(...lats),
          min_lon: Math.min(...lons),
          max_lon: Math.max(...lons),
        },
      };
    });
  }, [coverageGridCells, effectiveVisualScale, scaleOrigin, bbox]);

  const clusterSceneCenter = useMemo<[number, number] | undefined>(() => {
    const points: LatLngTuple[] = [];

    patrolWaypoints.forEach((waypoint) => {
      if (hasValidLatLon(waypoint.lat, waypoint.lon)) {
        points.push([waypoint.lat, waypoint.lon]);
      }
    });

    throttledThreatZones.forEach((zone) => {
      const lat = zone.center?.lat;
      const lon = zone.center?.lon;
      if (hasValidLatLon(lat, lon)) points.push([lat, lon]);
    });

    if (bbox) {
      points.push([bbox.minLat, bbox.minLon], [bbox.maxLat, bbox.maxLon]);
    }

    if (points.length === 0) return undefined;
    const avgLat = points.reduce((sum, point) => sum + point[0], 0) / points.length;
    const avgLon = points.reduce((sum, point) => sum + point[1], 0) / points.length;
    return [avgLat, avgLon];
  }, [patrolWaypoints, throttledThreatZones, bbox]);

  const mapCenter = useMemo<[number, number] | undefined>(() => {
    if (center) return center;
    if (autoCenter) return autoCenter;
    if (clusterSceneCenter) return clusterSceneCenter;
    return visualAnchor;
  }, [center, autoCenter, clusterSceneCenter, visualAnchor]);

  const mapZoom = useMemo(() => {
    if (aircrafts.length > 0 || renderableMissiles.length > 0) return zoom;
    if (patrolWaypoints.length > 0 || throttledThreatZones.length > 0 || bbox) return Math.max(zoom, 9);
    return zoom;
  }, [aircrafts.length, renderableMissiles.length, patrolWaypoints.length, throttledThreatZones.length, bbox, zoom]);

  const visualAircrafts = useMemo<Aircraft[]>(() => {
    if (effectiveVisualScale === 1 || !scaleOrigin) return aircrafts;
    return aircrafts.map((aircraft) => {
      const lat = aircraft.position?.lat;
      const lon = aircraft.position?.lon;
      if (!hasValidLatLon(lat, lon)) return aircraft;
      const [scaledLat, scaledLon] = scalePointAroundOrigin(scaleOrigin, [lat, lon], effectiveVisualScale);
      return {
        ...aircraft,
        position: {
          ...aircraft.position,
          lat: scaledLat,
          lon: scaledLon,
        },
      };
    });
  }, [aircrafts, scaleOrigin, effectiveVisualScale]);

  const visualMissiles = useMemo<Missile[]>(() => {
    if (effectiveVisualScale === 1 || !scaleOrigin) return renderableMissiles;
    return renderableMissiles.map((missile) => {
      const lat = missile.position?.lat;
      const lon = missile.position?.lon;
      if (!hasValidLatLon(lat, lon)) return missile;
      const [scaledLat, scaledLon] = scalePointAroundOrigin(scaleOrigin, [lat, lon], effectiveVisualScale);
      return {
        ...missile,
        position: {
          ...missile.position,
          lat: scaledLat,
          lon: scaledLon,
        },
      };
    });
  }, [renderableMissiles, scaleOrigin, effectiveVisualScale]);

  /** Stick error cards to the same scaled coords as aircraft markers (cluster scale ≠ 1). */
  const visualDetectionTargets = useMemo<DetectedTargetInfo[]>(() => {
    if (!detectionTargets.length) return detectionTargets;
    const aircraftById = new Map(
      visualAircrafts.map((aircraft) => [aircraft.id, aircraft] as const),
    );
    return detectionTargets.map((target) => {
      const matched = aircraftById.get(target.target_id);
      if (matched && hasValidLatLon(matched.position.lat, matched.position.lon)) {
        return {
          ...target,
          position: {
            ...target.position,
            lat: matched.position.lat,
            lon: matched.position.lon,
            alt: matched.position.alt ?? target.position.alt,
          },
        };
      }
      const lat = target.position?.lat;
      const lon = target.position?.lon;
      if (
        typeof lat !== 'number'
        || typeof lon !== 'number'
        || !hasValidLatLon(lat, lon)
        || effectiveVisualScale === 1
        || !scaleOrigin
      ) {
        return target;
      }
      const [scaledLat, scaledLon] = scalePointAroundOrigin(
        scaleOrigin,
        [Number(lat), Number(lon)],
        effectiveVisualScale,
      );
      return {
        ...target,
        position: {
          ...target.position,
          lat: scaledLat,
          lon: scaledLon,
        },
      };
    });
  }, [detectionTargets, visualAircrafts, scaleOrigin, effectiveVisualScale]);

  const visualThreatZones = useMemo<ThreatZone[]>(() => {
    if (effectiveVisualScale === 1 || !scaleOrigin) return throttledThreatZones;
    return throttledThreatZones.map((zone) => {
      const lat = zone.center?.lat;
      const lon = zone.center?.lon;
      // Compress radius with the same tactical scale as centers / purple bbox.
      // Leaving radius unscaled made circles look 4× larger than the box and
      // made in-bounds detours appear to leave the operational area.
      const displayRadius = Number(zone.radius) * effectiveVisualScale;
      if (!hasValidLatLon(lat, lon)) {
        return {
          ...zone,
          radius: displayRadius,
        };
      }
      const scaled = scalePointFromOperationalCenter(
        lat,
        lon,
        scaleOrigin,
        effectiveVisualScale,
      );
      return {
        ...zone,
        center: {
          ...zone.center,
          lat: scaled.lat,
          lon: scaled.lon,
        },
        radius: displayRadius,
      };
    });
  }, [throttledThreatZones, scaleOrigin, effectiveVisualScale]);

  const visualAvoidancePathViz = useMemo(() => {
    if (!avoidancePathViz) return null;
    if (effectiveVisualScale === 1 || !scaleOrigin) return avoidancePathViz;
    const scalePath = (path: ClusterAvoidanceViz['active_path']) => {
      if (!path?.points?.length) return path ?? null;
      return {
        ...path,
        points: path.points.map((point) => {
          const scaled = scalePointFromOperationalCenter(
            point.lat,
            point.lon,
            scaleOrigin,
            effectiveVisualScale,
          );
          return { lat: scaled.lat, lon: scaled.lon };
        }),
      };
    };
    const scaleGroup = (group: NonNullable<ClusterAvoidanceViz['group_paths']>[number]) => ({
      ...group,
      initial_path: scalePath(group.initial_path),
      active_path: scalePath(group.active_path),
      candidate_path: scalePath(group.candidate_path),
      rtb_path: scalePath(group.rtb_path),
    });
    return {
      ...avoidancePathViz,
      initial_path: scalePath(avoidancePathViz.initial_path),
      active_path: scalePath(avoidancePathViz.active_path),
      candidate_path: scalePath(avoidancePathViz.candidate_path),
      rtb_path: scalePath(avoidancePathViz.rtb_path),
      group_paths: Array.isArray(avoidancePathViz.group_paths)
        ? avoidancePathViz.group_paths.map(scaleGroup)
        : avoidancePathViz.group_paths,
    };
  }, [avoidancePathViz, effectiveVisualScale, scaleOrigin]);

  const visibleAircrafts = useMemo(
    () =>
      visualAircrafts.filter((aircraft) => {
        if (aircraft.status === 'destroyed') return false;
        if (!showFriendly && aircraft.coalition === 'blue') return false;
        if (!showEnemy && aircraft.coalition === 'red') return false;
        return true;
      }),
    [visualAircrafts, showFriendly, showEnemy],
  );

  const visibleMissiles = useMemo(
    () =>
      visualMissiles.filter((missile) => {
        if (!showFriendly && missile.coalition === 'blue') return false;
        if (!showEnemy && missile.coalition === 'red') return false;
        return true;
      }),
    [visualMissiles, showFriendly, showEnemy],
  );

  const overlayAircrafts = useThrottledValue(visibleAircrafts, overlayThrottleMs);
  const radarAircrafts = useMemo(
    () => {
      if (radarOverlayCoalition === 'blue') {
        return overlayAircrafts.filter((aircraft) => aircraft.coalition === 'blue');
      }
      if (radarOverlayCoalition === 'red') {
        return overlayAircrafts.filter((aircraft) => aircraft.coalition === 'red');
      }
      return overlayAircrafts;
    },
    [overlayAircrafts, radarOverlayCoalition],
  );
  const markerAircrafts = useThrottledValue(visibleAircrafts, markerThrottleMs);
  const markerMissiles = useThrottledValue(visibleMissiles, markerThrottleMs);

  useEffect(() => {
    if (events.length === 0) return;
    const scalePoint = (lat: number, lon: number) => {
      if (effectiveVisualScale === 1 || !scaleOrigin) return { lat, lon };
      const [scaledLat, scaledLon] = scalePointAroundOrigin(scaleOrigin, [lat, lon], effectiveVisualScale);
      return { lat: scaledLat, lon: scaledLon };
    };
    const next = eventsToMapExplosions(
      events,
      visualAircrafts,
      visualMissiles,
      processedExplosionEventIdsRef.current,
      scalePoint,
    );
    if (next.length === 0) return;
    setMapExplosions((prev) => [...prev, ...next].slice(-48));
  }, [events, visualAircrafts, visualMissiles, effectiveVisualScale, scaleOrigin]);

  useEffect(() => {
    processedExplosionEventIdsRef.current.clear();
    setMapExplosions([]);
  }, [resetKey]);

  const visibleCommLinks = useMemo(() => {
    if (!showCommunicationLinks || throttledCommLinks.length === 0) return [];
    const formationFilteredLinks = filterCommLinksByFormation(throttledCommLinks, overlayAircrafts);
    const aircraftMetaMap = new Map(
      overlayAircrafts.map((aircraft) => [
        aircraft.id,
        {
          position: [aircraft.position.lat, aircraft.position.lon] as [number, number],
          formationId: getAircraftFormationId(aircraft),
        },
      ]),
    );

    const colorByFormationId = buildFormationLinkColorMap(
      formationFilteredLinks.map((link) => aircraftMetaMap.get(link.from_id)?.formationId),
    );

    return formationFilteredLinks
      .map((link, index) => {
        const fromMeta = aircraftMetaMap.get(link.from_id);
        const toMeta = aircraftMetaMap.get(link.to_id);
        const formationId = fromMeta?.formationId ?? toMeta?.formationId ?? null;
        return {
          id: `${link.from_id}-${link.to_id}-${link.link_type}-${index}`,
          from: fromMeta?.position,
          to: toMeta?.position,
          quality: link.signal_quality ?? 1,
          color: resolveFormationLinkColor(formationId, colorByFormationId),
        };
      })
      .filter((link) => link.from && link.to);
  }, [showCommunicationLinks, throttledCommLinks, overlayAircrafts]);

  const radarPolygonDetail = useMemo(() => {
    const count = radarAircrafts.length;
    if (count > 36) return { coverage: 12, beam: 6 };
    if (count > 20) return { coverage: 18, beam: 8 };
    if (count > 10) return { coverage: 28, beam: 12 };
    return { coverage: 40, beam: 16 };
  }, [radarAircrafts.length]);

  const radarOverlays = useMemo(
    () => buildRadarOverlayItems(
      radarAircrafts,
      effectiveVisualScale,
      buildSectorPolygon,
      buildAxisLine,
      radarPolygonDetail,
      DEFAULT_RADAR_FOV_DEG,
    ),
    [radarAircrafts, effectiveVisualScale, radarPolygonDetail],
  );

  const radarThreatZoneOverlays = useMemo(() => {
    if (!showRadar || radarOverlayCoalition !== 'all') return [];
    return visualThreatZones
      .filter((zone) => String(zone.type).toLowerCase() === 'radar' && Number.isFinite(zone.radius) && zone.radius > 0)
      .map((zone, index) => {
        const zoneCenter: LatLngTuple = [zone.center.lat, zone.center.lon];
        let heading = 0;
        let bestDistance = Number.POSITIVE_INFINITY;

        overlayAircrafts.forEach((aircraft) => {
          if (aircraft.coalition !== zone.coalition || aircraft.status !== 'active') return;
          const aircraftCenter: LatLngTuple = [aircraft.position.lat, aircraft.position.lon];
          const d = distanceMeters(zoneCenter, aircraftCenter);
          if (d < bestDistance) {
            bestDistance = d;
            heading = normalizeBearing(Number(aircraft.attitude?.heading ?? 0));
          }
        });

        const displayRange = resolveCoalitionRadarRangeMeters(overlayAircrafts, zone.coalition, effectiveVisualScale);
        return {
          id: `${zone.id}-${index}`,
          center: zoneCenter,
          range: displayRange,
          coalition: zone.coalition,
          heading,
          coveragePolygon: buildSectorPolygon(zoneCenter, displayRange, heading, DEFAULT_RADAR_FOV_DEG, radarPolygonDetail.coverage),
        };
      });
  }, [showRadar, visualThreatZones, overlayAircrafts, radarPolygonDetail, effectiveVisualScale]);

  const dedupedRadarThreatZoneOverlays = useMemo(() => {
    if (!showRadar) return [];
    return radarThreatZoneOverlays.filter((zoneOverlay) => {
      return !radarOverlays.some((aircraftOverlay) => {
        if (aircraftOverlay.coalition !== zoneOverlay.coalition) return false;
        const centerDistance = distanceMeters(zoneOverlay.center, aircraftOverlay.center);
        if (centerDistance > RADAR_DUPLICATE_DISTANCE_METERS) return false;
        const rangeDelta = Math.abs(zoneOverlay.range - aircraftOverlay.range);
        return rangeDelta <= Math.max(zoneOverlay.range, aircraftOverlay.range) * RADAR_RANGE_MATCH_RATIO;
      });
    });
  }, [showRadar, radarThreatZoneOverlays, radarOverlays]);

  return (
    <div className="relative h-full w-full overflow-hidden bg-[#0a0f14]">
      <StaticMap2D
        center={mapCenter}
        zoom={mapZoom}
        resizeTrigger={resizeTrigger}
        baseLayer={baseLayer}
        bboxPickingEnabled={bboxPickingEnabled}
        onBboxSelect={handleBboxSelectDisplay}
        bbox={displayBbox}
        bboxFocusKey={bboxFocusKey}
        restrictPanToBbox={restrictPanToBbox}
        showBboxBorder={showBboxBorder}
        bboxSearchAreaHighlight={bboxSearchAreaHighlight}
      >
        <TrailLayer
          aircrafts={showTrails ? markerAircrafts : []}
          missiles={showTrails ? markerMissiles : []}
          maxTrailLength={trailMaxLength}
          showTrails={showTrails}
          showMissileTrails={showTrails}
          trailColorMode={trailColorMode}
        />

        {showThreatZones && <ThreatZoneHeatmap2D zones={visualThreatZones} />}
        {showCoverageGrid && visualCoverageGridCells.length > 0 && (
          <SearchCoverageGrid2D cells={visualCoverageGridCells} />
        )}

        {showAvoidancePaths && <AvoidancePathLayers2D viz={visualAvoidancePathViz} />}

        {showOrchestrationRoutes && (
          <SearchOrchestrationRoutes2D orchestration={visualClusterOrchestration} />
        )}

        {showRadar && <RadarScanOverlay2D overlays={radarOverlays} />}
        {showDetectionErrorTrails && visualDetectionTargets.length > 0 && (
          <DetectionErrorTrailLayer2D
            targets={visualDetectionTargets}
            maxTrailLength={trailMaxLength}
            visible={showDetectionErrorTrails}
          />
        )}
        {showDetectionErrors && visualDetectionTargets.length > 0 && (
          <DetectionErrorOverlay2D targets={visualDetectionTargets} />
        )}

        {showRadar &&
          dedupedRadarThreatZoneOverlays.map((overlay) => {
            const palette = overlay.coalition === 'blue' ? RADAR_COLORS.blue : RADAR_COLORS.red;
            const corePolygon = buildSectorPolygon(
              overlay.center,
              overlay.range * 0.92,
              overlay.heading,
              DEFAULT_RADAR_FOV_DEG * 0.08,
              radarPolygonDetail.beam,
            );
            const axisLine = buildAxisLine(overlay.center, overlay.range, overlay.heading);
            return (
              <Fragment key={`threat-radar-${overlay.id}`}>
                <Polygon
                  positions={overlay.coveragePolygon}
                  pathOptions={{
                    color: palette.edge,
                    weight: 1.8,
                    opacity: palette.edgeOpacity,
                    fillColor: palette.volume,
                    fillOpacity: palette.fillOpacity,
                  }}
                />
                <Polygon
                  positions={corePolygon}
                  pathOptions={{
                    color: palette.beamCore,
                    weight: 1.2,
                    opacity: 0.9,
                    fillColor: palette.beamCore,
                    fillOpacity: palette.coreOpacity,
                  }}
                />
                <Polyline
                  positions={axisLine}
                  pathOptions={{
                    color: palette.axis,
                    weight: 2,
                    opacity: 0.88,
                  }}
                />
              </Fragment>
            );
          })}

        {showCommunicationLinks &&
          visibleCommLinks.map((link) => (
            <Polyline
              key={link.id}
              positions={[link.from!, link.to!]}
              pathOptions={{
                color: link.color,
                weight: 2,
                opacity: Math.max(0.25, Math.min(link.quality, 1)),
                dashArray: '6 6',
              }}
            />
          ))}

        {showPatrolWaypoints && visualPatrolWaypoints.length > 0 && (
          <>
            {/* The active avoidance path is the authoritative route after
                takeoff; keep the setup patrol line out of the same anchor. */}
            {showPatrolPolyline && !showAvoidancePaths && (
              <Polyline
                positions={visualPatrolWaypoints.map((point) => [point.lat, point.lon])}
                pathOptions={{
                  color: patrolRouteLive ? '#0ea5e9' : '#38bdf8',
                  weight: patrolRouteLive ? 2.8 : 2.4,
                  opacity: patrolRouteLive ? 0.9 : 0.85,
                  dashArray: patrolRouteLive ? '10 6' : '8 8',
                }}
              />
            )}
            {visualPatrolWaypoints.map((point, index) => {
              const role = point.role ?? 'via';
              const isActive = patrolRouteLive
                && typeof patrolActiveIndex === 'number'
                && index === patrolActiveIndex;
              const colors = isActive
                ? { stroke: '#0ea5e9', fill: '#e0f2fe' }
                : role === 'start'
                  ? { stroke: '#22c55e', fill: '#dcfce7' }
                  : role === 'end'
                    ? { stroke: '#ef4444', fill: '#fee2e2' }
                    : { stroke: '#f59e0b', fill: '#fef3c7' };
              return (
                <CircleMarker
                  key={point.id}
                  center={[point.lat, point.lon]}
                  radius={isActive ? 9 : role === 'via' ? 5 : 7}
                  pathOptions={{
                    color: colors.stroke,
                    weight: isActive ? 3 : 2,
                    fillColor: colors.fill,
                    fillOpacity: patrolRouteLive && !isActive ? 0.75 : 0.95,
                  }}
                />
              );
            })}
          </>
        )}

        <EntityMarkersLayer
          aircrafts={markerAircrafts}
          missiles={markerMissiles}
          showLabels={showLabels}
          showFriendly={showFriendly}
          showEnemy={showEnemy}
          selectedEntity={selectedEntity}
          onEntitySelect={onEntitySelect}
          destroyedEntityRemovalDelay={destroyedEntityRemovalDelay}
        />

        {showExplosions && <ExplosionLayer2D explosions={mapExplosions} />}

        <AutoFitBounds
          aircrafts={visualAircrafts}
          missiles={visualMissiles}
          patrolWaypoints={visualPatrolWaypoints}
          threatZones={visualThreatZones}
          bbox={displayBbox}
          resetKey={resetKey}
          bboxFocusKey={bboxFocusKey}
          fleetFocusKey={fleetFocusKey}
          fitCoalition={fitCoalition}
          maxZoom={visualPatrolWaypoints.length > 0 || throttledThreatZones.length > 0 ? 11 : 12}
          enabled={TACTICAL_AREA_DISPLAY_MAGNIFY <= 1}
        />
        <MapClickCapture onMapClick={handleMapClickDisplay} />
        <MapStateCapture onMapStateChange={() => {}} />
        {hasMountedPlotLayer && (
          <PlotDrawLayer
            toolsVisible={plotToolsOpen}
            symbolsVisible={showPlotOverlay}
            onCloseTools={onClosePlotTools}
          />
        )}
      </StaticMap2D>


      <div className="absolute bottom-4 right-4 z-[570] rounded-xl border border-slate-600/60 bg-slate-800/90 p-1 shadow-lg backdrop-blur-md">
        <div className="flex items-center gap-1">
          {MAP_LAYER_OPTIONS.map((option) => {
            const active = baseLayer === option.id;
            return (
              <button
                key={option.id}
                type="button"
                onClick={() => setBaseLayer(option.id)}
                className={`rounded-lg px-2.5 py-1.5 text-[11px] font-semibold transition-colors ${
                  active
                    ? 'bg-blue-500/20 text-blue-300 ring-1 ring-blue-500/40'
                    : 'text-slate-300 hover:bg-slate-700 hover:text-gray-200'
                  }`}
                title={`切换到底图：${option.label}`}
              >
                {option.label}
              </button>
            );
          })}
        </div>
      </div>


    </div>
  );
}

export default memo(Battlefield2DView);
