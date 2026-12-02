/**
 * 自动适配地图视野到所有实体位置
 */
import { useEffect, useMemo, useRef } from 'react';
import { useMap } from 'react-leaflet';
import L from 'leaflet';
import type { Aircraft, Missile, ThreatZone } from '@/types/battlefield';

interface PatrolWaypoint {
  id: string;
  lat: number;
  lon: number;
}

interface SceneBbox {
  minLat: number;
  minLon: number;
  maxLat: number;
  maxLon: number;
}

interface AutoFitBoundsProps {
  aircrafts: Aircraft[];
  missiles: Missile[];
  patrolWaypoints?: PatrolWaypoint[];
  threatZones?: ThreatZone[];
  bbox?: SceneBbox | null;
  resetKey?: number;
  bboxFocusKey?: number;
  fleetFocusKey?: number;
  fitCoalition?: 'red' | 'blue';
  onceOnly?: boolean;
  padding?: [number, number];
  maxZoom?: number;
  /** 态势视觉放大时关闭自动适配，避免底图被拉远 */
  enabled?: boolean;
}

function hasValidLatLon(lat: number, lon: number): boolean {
  return Number.isFinite(lat) && Number.isFinite(lon) && !(lat === 0 && lon === 0);
}

function collectScenePoints(
  aircrafts: Aircraft[],
  missiles: Missile[],
  patrolWaypoints: PatrolWaypoint[],
  threatZones: ThreatZone[],
  bbox?: SceneBbox | null,
): L.LatLngExpression[] {
  const points: L.LatLngExpression[] = [];

  aircrafts.forEach((aircraft) => {
    const lat = aircraft.position?.lat;
    const lon = aircraft.position?.lon;
    if (hasValidLatLon(lat as number, lon as number)) points.push([lat as number, lon as number]);
  });

  missiles.forEach((missile) => {
    const lat = missile.position?.lat;
    const lon = missile.position?.lon;
    if (hasValidLatLon(lat as number, lon as number)) points.push([lat as number, lon as number]);
  });

  patrolWaypoints.forEach((waypoint) => {
    if (hasValidLatLon(waypoint.lat, waypoint.lon)) {
      points.push([waypoint.lat, waypoint.lon]);
    }
  });

  threatZones.forEach((zone) => {
    const lat = zone.center?.lat;
    const lon = zone.center?.lon;
    if (hasValidLatLon(lat as number, lon as number)) {
      points.push([lat as number, lon as number]);
      if (Number.isFinite(zone.radius) && zone.radius > 0) {
        const latOffset = zone.radius / 111320;
        const lonOffset = zone.radius / (111320 * Math.max(Math.cos(((lat as number) * Math.PI) / 180), 0.2));
        points.push([(lat as number) + latOffset, (lon as number) + lonOffset]);
        points.push([(lat as number) - latOffset, (lon as number) - lonOffset]);
      }
    }
  });

  if (bbox) {
    points.push([bbox.minLat, bbox.minLon]);
    points.push([bbox.maxLat, bbox.maxLon]);
  }

  return points;
}

function buildSceneSignature(
  aircrafts: Aircraft[],
  missiles: Missile[],
  patrolWaypoints: PatrolWaypoint[],
  threatZones: ThreatZone[],
  bbox: SceneBbox | null | undefined,
): string {
  return [
    aircrafts.length,
    missiles.length,
    patrolWaypoints.map((point) => `${point.id}:${point.lat.toFixed(5)}:${point.lon.toFixed(5)}`).join('|'),
    threatZones.map((zone) => `${zone.id}:${zone.radius}`).join('|'),
    bbox ? `${bbox.minLat},${bbox.minLon},${bbox.maxLat},${bbox.maxLon}` : '',
  ].join('#');
}

function isValidOperationalBboxOnly(
  bbox: SceneBbox | null | undefined,
  aircrafts: Aircraft[],
  missiles: Missile[],
  patrolWaypoints: PatrolWaypoint[],
  threatZones: ThreatZone[],
): boolean {
  if (!bbox || bbox.minLat >= bbox.maxLat || bbox.minLon >= bbox.maxLon) return false;
  return aircrafts.length === 0
    && missiles.length === 0
    && patrolWaypoints.length === 0
    && threatZones.length === 0;
}

export default function AutoFitBounds({
  aircrafts,
  missiles,
  patrolWaypoints = [],
  threatZones = [],
  bbox = null,
  resetKey = 0,
  bboxFocusKey = 0,
  fleetFocusKey = 0,
  fitCoalition,
  onceOnly = true,
  padding = [60, 60],
  maxZoom = 12,
  enabled = true,
}: AutoFitBoundsProps) {
  const map = useMap();
  const hasFittedRef = useRef(false);
  const lastResetKeyRef = useRef(resetKey);
  const lastBboxFocusKeyRef = useRef(bboxFocusKey);
  const lastFleetFocusKeyRef = useRef(fleetFocusKey);
  const lastSignatureRef = useRef('');
  const userInteractedRef = useRef(false);

  const scopedAircrafts = useMemo(
    () => (fitCoalition ? aircrafts.filter((aircraft) => aircraft.coalition === fitCoalition) : aircrafts),
    [aircrafts, fitCoalition],
  );

  useEffect(() => {
    const handleUserInteract = () => {
      userInteractedRef.current = true;
    };
    map.on('dragstart', handleUserInteract);
    map.on('zoomstart', handleUserInteract);
    return () => {
      map.off('dragstart', handleUserInteract);
      map.off('zoomstart', handleUserInteract);
    };
  }, [map]);

  useEffect(() => {
    if (!map || !enabled) return;

    if (resetKey !== lastResetKeyRef.current) {
      lastResetKeyRef.current = resetKey;
      hasFittedRef.current = false;
      userInteractedRef.current = false;
    }

    if (bboxFocusKey !== lastBboxFocusKeyRef.current) {
      lastBboxFocusKeyRef.current = bboxFocusKey;
      hasFittedRef.current = false;
      userInteractedRef.current = false;
    }

    const fleetFocusChanged = fleetFocusKey !== lastFleetFocusKeyRef.current;
    if (fleetFocusChanged) {
      lastFleetFocusKeyRef.current = fleetFocusKey;
      hasFittedRef.current = false;
    }

    const signature = buildSceneSignature(scopedAircrafts, missiles, patrolWaypoints, threatZones, bbox);

    if (!fleetFocusChanged && userInteractedRef.current) return;
    if (hasFittedRef.current && signature === lastSignatureRef.current && !fleetFocusChanged) return;

    const points = collectScenePoints(
      scopedAircrafts,
      missiles,
      patrolWaypoints,
      threatZones,
      fleetFocusChanged ? null : bbox,
    );
    if (points.length === 0) return;

    try {
      const bounds = L.latLngBounds(points);
      if (!bounds.isValid()) return;

      map.fitBounds(bounds, {
        padding,
        maxZoom: isValidOperationalBboxOnly(bbox, aircrafts, missiles, patrolWaypoints, threatZones) ? 16 : maxZoom,
        animate: !hasFittedRef.current,
        duration: 0.5,
      });
      hasFittedRef.current = true;
      lastSignatureRef.current = signature;
      void onceOnly;
    } catch {
      // ignore invalid bounds
    }
  }, [
    map,
    enabled,
    scopedAircrafts,
    missiles,
    patrolWaypoints,
    threatZones,
    bbox,
    resetKey,
    bboxFocusKey,
    fleetFocusKey,
    onceOnly,
    padding,
    maxZoom,
    aircrafts,
  ]);

  return null;
}
