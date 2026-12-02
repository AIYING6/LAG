import { useEffect, useRef } from 'react';
import { useMap } from 'react-leaflet';
import L from 'leaflet';
import type { DetectedTargetInfo } from '@/types/clusterControl';

export type DetectionErrorTrailLayer2DProps = {
  targets: DetectedTargetInfo[];
  maxTrailLength?: number;
  visible?: boolean;
};

const POSITION_EPS = 1e-6;
const ERROR_TRAIL_BASE_OFFSET_M = 55;

function readErr(
  bag: Record<string, number | undefined> | undefined,
  ...keys: string[]
): number {
  if (!bag) return 0;
  for (const key of keys) {
    const value = bag[key];
    if (typeof value === 'number' && Number.isFinite(value)) return value;
  }
  return 0;
}

function offsetLatLonByMeters(
  lat: number,
  lon: number,
  east_m: number,
  north_m: number,
): [number, number] {
  const dLat = north_m / 111_320;
  const cosLat = Math.cos((lat * Math.PI) / 180);
  const dLon = east_m / (111_320 * Math.max(cosLat, 1e-6));
  return [lat + dLat, lon + dLon];
}

function clearLayerMap(map: L.Map, layers: Map<string, L.Polyline>) {
  layers.forEach((layer) => {
    if (map.hasLayer(layer)) {
      map.removeLayer(layer);
    }
  });
  layers.clear();
}

type StableOffset = { east_m: number; north_m: number };

export default function DetectionErrorTrailLayer2D({
  targets,
  maxTrailLength = 64,
  visible = true,
}: DetectionErrorTrailLayer2DProps) {
  const map = useMap();
  const trailsRef = useRef<Map<string, L.Polyline>>(new Map());
  const truePointsRef = useRef<Map<string, [number, number][]>>(new Map());
  const stableOffsetRef = useRef<Map<string, StableOffset>>(new Map());

  useEffect(() => {
    if (!visible) {
      clearLayerMap(map, trailsRef.current);
      truePointsRef.current.clear();
      stableOffsetRef.current.clear();
      return;
    }

    const alive = targets.filter(
      (t) =>
        typeof t.target_id === 'string' &&
        typeof t.position?.lat === 'number' &&
        typeof t.position?.lon === 'number' &&
        Number.isFinite(t.position.lat) &&
        Number.isFinite(t.position.lon),
    );
    const currentIds = new Set(alive.map((t) => t.target_id));

    alive.forEach((target) => {
      const id = target.target_id;
      const pe = target.position_error as Record<string, number | undefined> | undefined;
      const sampleEast = readErr(pe, 'x', 'east_m', 'lon', 'e');
      const sampleNorth = readErr(pe, 'y', 'north_m', 'lat', 'n');

      const prev = stableOffsetRef.current.get(id);
      const prevMagnitudeOk =
        prev &&
        Math.abs(Math.abs(prev.east_m) - ERROR_TRAIL_BASE_OFFSET_M) < 1 &&
        Math.abs(Math.abs(prev.north_m) - ERROR_TRAIL_BASE_OFFSET_M) < 1;
      if (!prevMagnitudeOk) {
        const signE = sampleEast === 0 ? (prev ? Math.sign(prev.east_m) || 1 : 1) : Math.sign(sampleEast);
        const signN = sampleNorth === 0 ? (prev ? Math.sign(prev.north_m) || 1 : 1) : Math.sign(sampleNorth);
        stableOffsetRef.current.set(id, {
          east_m: signE * ERROR_TRAIL_BASE_OFFSET_M,
          north_m: signN * ERROR_TRAIL_BASE_OFFSET_M,
        });
      }
      const offset = stableOffsetRef.current.get(id)!;

      const truePoint: [number, number] = [
        Number(target.position.lat),
        Number(target.position.lon),
      ];
      let truePoints = truePointsRef.current.get(id) || [];
      const lastTrue = truePoints[truePoints.length - 1];
      const moved =
        !lastTrue ||
        Math.abs(lastTrue[0] - truePoint[0]) > POSITION_EPS ||
        Math.abs(lastTrue[1] - truePoint[1]) > POSITION_EPS;

      if (!moved) return;

      truePoints = [...truePoints, truePoint];
      if (truePoints.length > maxTrailLength) {
        truePoints = truePoints.slice(-maxTrailLength);
      }
      truePointsRef.current.set(id, truePoints);

      const drawnPoints = truePoints.map(([lat, lon]) =>
        offsetLatLonByMeters(lat, lon, offset.east_m, offset.north_m),
      );

      let trail = trailsRef.current.get(id);
      if (trail) {
        trail.setLatLngs(drawnPoints);
      } else if (drawnPoints.length >= 2) {
        trail = L.polyline(drawnPoints, {
          color: '#cbd5e1',
          weight: 2.5,
          opacity: 0.95,
          dashArray: '7, 6',
          interactive: false,
        }).addTo(map);
        trailsRef.current.set(id, trail);
      }
    });

    trailsRef.current.forEach((trail, id) => {
      if (currentIds.has(id)) return;
      if (map.hasLayer(trail)) {
        map.removeLayer(trail);
      }
      trailsRef.current.delete(id);
      truePointsRef.current.delete(id);
      stableOffsetRef.current.delete(id);
    });
  }, [targets, map, maxTrailLength, visible]);

  useEffect(() => {
    const trails = trailsRef.current;
    const truePoints = truePointsRef.current;
    const offsets = stableOffsetRef.current;
    return () => {
      clearLayerMap(map, trails);
      truePoints.clear();
      offsets.clear();
    };
  }, [map]);

  return null;
}
