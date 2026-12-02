import type { ThreatZone, ThreatZoneType } from '@/types/battlefield';
import {
  buildDefaultPatrolWaypointsFromBbox,
  isValidOperationalBbox,
  type OperationalBbox,
} from './operationalBboxUtils';
import { haversineMeters } from '@/utils/coordinateConverter';
/** Configured SAM footprint (planning + map share the same meters). */
export const CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M = 800;

const DEFAULT_RADIUS_M = CLUSTER_DEFAULT_THREAT_ZONE_RADIUS_M;
const ZONE_TYPES: ThreatZoneType[] = ['sam', 'radar'];

export type GenerateRandomThreatZonesOptions = {
  count?: number;
  minCount?: number;
  maxCount?: number;
  radiusM?: number;
  /** 沿默认巡逻走廊分布，便于避障任务 */
  alongPatrolCorridor?: boolean;
  patrolPoints?: Array<{ lat: number; lon: number }>;
  /** Keep threats clear of start/goal (and other keep-out points). */
  clearFromPoints?: Array<{ lat: number; lon: number }>;
  clearFromMarginM?: number;
};

function randomInRange(min: number, max: number): number {
  return min + Math.random() * (max - min);
}

function innerBboxForRadius(bbox: OperationalBbox, radiusM: number): OperationalBbox | null {
  const centerLat = (bbox.minLat + bbox.maxLat) / 2;
  const latSpan = bbox.maxLat - bbox.minLat;
  const lonSpan = bbox.maxLon - bbox.minLon;
  const radiusLatDeg = radiusM / 111000;
  const radiusLonDeg = radiusM / (111000 * Math.cos((centerLat * Math.PI) / 180));
  const insetLat = Math.max(latSpan * 0.12, radiusLatDeg * 0.35);
  const insetLon = Math.max(lonSpan * 0.12, radiusLonDeg * 0.35);
  const inner: OperationalBbox = {
    minLat: bbox.minLat + insetLat,
    minLon: bbox.minLon + insetLon,
    maxLat: bbox.maxLat - insetLat,
    maxLon: bbox.maxLon - insetLon,
  };
  return isValidOperationalBbox(inner) ? inner : null;
}

function resolveZoneCount(options: GenerateRandomThreatZonesOptions): number {
  if (options.count != null && options.count > 0) {
    return Math.floor(options.count);
  }
  const minCount = Math.max(1, options.minCount ?? 1);
  const maxCount = Math.max(minCount, options.maxCount ?? 2);
  return minCount + Math.floor(Math.random() * (maxCount - minCount + 1));
}

function interpolatePatrolPoint(
  patrolPoints: Array<{ lat: number; lon: number }>,
  ratio: number,
): { lat: number; lon: number } {
  if (patrolPoints.length === 1) return patrolPoints[0];
  const clamped = Math.min(1, Math.max(0, ratio));
  const scaled = clamped * (patrolPoints.length - 1);
  const index = Math.floor(scaled);
  const next = Math.min(patrolPoints.length - 1, index + 1);
  const t = scaled - index;
  const a = patrolPoints[index];
  const b = patrolPoints[next];
  return {
    lat: a.lat + (b.lat - a.lat) * t,
    lon: a.lon + (b.lon - a.lon) * t,
  };
}

function sampleCorridorPoint(
  bbox: OperationalBbox,
  inner: OperationalBbox,
  patrolPoints: Array<{ lat: number; lon: number }>,
): { lat: number; lon: number } {
  const latSpan = bbox.maxLat - bbox.minLat;
  // Keep threats on the mid-route segment so start/goal stay free for planning.
  const ratio = randomInRange(0.35, 0.72);
  const base = interpolatePatrolPoint(patrolPoints, ratio);
  return {
    lat: Math.max(inner.minLat, Math.min(inner.maxLat, base.lat + randomInRange(-latSpan * 0.04, latSpan * 0.04))),
    lon: Math.max(inner.minLon, Math.min(inner.maxLon, base.lon + randomInRange(-0.01, 0.01))),
  };
}

function createThreatZone(index: number, lat: number, lon: number, radiusM: number): ThreatZone {
  const type = ZONE_TYPES[Math.floor(Math.random() * ZONE_TYPES.length)];
  return {
    id: `cluster-threat-rand-${Date.now()}-${index}-${Math.random().toString(36).slice(2, 7)}`,
    type,
    center: { lat: roundCoord(lat), lon: roundCoord(lon) },
    radius: radiusM,
    threat_level: Math.round(randomInRange(0.65, 0.95) * 100) / 100,
    coalition: 'red',
  };
}

function roundCoord(value: number): number {
  return Math.round(value * 1e6) / 1e6;
}

function isClearOfKeepouts(
  point: { lat: number; lon: number },
  keepouts: Array<{ lat: number; lon: number }>,
  clearanceM: number,
): boolean {
  return keepouts.every((keepout) => haversineMeters(point, keepout) >= clearanceM);
}

/** 在作战范围内随机生成威胁区（默认沿巡逻走廊中段分布，避开起终点） */
export function generateRandomThreatZones(
  bbox: OperationalBbox,
  options: GenerateRandomThreatZonesOptions = {},
): ThreatZone[] {
  if (!isValidOperationalBbox(bbox)) return [];

  const radiusM = options.radiusM ?? DEFAULT_RADIUS_M;
  const inner = innerBboxForRadius(bbox, radiusM);
  if (!inner) return [];

  const count = resolveZoneCount(options);
  const alongCorridor = options.alongPatrolCorridor ?? true;
  const patrolPoints = options.patrolPoints?.length
    ? options.patrolPoints
    : buildDefaultPatrolWaypointsFromBbox(bbox);
  const keepouts = options.clearFromPoints?.length
    ? options.clearFromPoints
    : [patrolPoints[0], patrolPoints[patrolPoints.length - 1]].filter(Boolean) as Array<{ lat: number; lon: number }>;
  const clearMargin = options.clearFromMarginM ?? radiusM + 1200;
  const minSeparationM = radiusM * 1.05;
  const zones: ThreatZone[] = [];

  for (let index = 0; index < count; index += 1) {
    let placed = false;
    for (let attempt = 0; attempt < 64; attempt += 1) {
      const point = alongCorridor && patrolPoints.length >= 2
        ? sampleCorridorPoint(bbox, inner, patrolPoints)
        : {
          lat: randomInRange(inner.minLat, inner.maxLat),
          lon: randomInRange(inner.minLon, inner.maxLon),
        };
      const overlaps = zones.some(
        (zone) => haversineMeters(point, zone.center) < minSeparationM,
      );
      if (overlaps) continue;
      if (!isClearOfKeepouts(point, keepouts, clearMargin)) continue;
      zones.push(createThreatZone(index, point.lat, point.lon, radiusM));
      placed = true;
      break;
    }
    if (!placed) {
      const fallback = interpolatePatrolPoint(patrolPoints, 0.5 + index * 0.08);
      if (isClearOfKeepouts(fallback, keepouts, Math.max(radiusM + 400, clearMargin * 0.6))) {
        zones.push(createThreatZone(index, fallback.lat, fallback.lon, radiusM));
      }
    }
  }

  return zones;
}
