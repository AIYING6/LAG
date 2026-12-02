import { useEffect, useRef } from 'react';
import { useMap } from 'react-leaflet';
import L from 'leaflet';
import type { Aircraft, Missile } from '@/types/battlefield';
import { isRenderableMissile } from '../utils/entityFilters';

interface TrailLayerProps {
  aircrafts: Aircraft[];
  missiles?: Missile[];
  maxTrailLength?: number;
  showTrails?: boolean;
  showMissileTrails?: boolean;
  trailColorMode?: 'coalition' | 'neutral';
}

const POSITION_EPS = 1e-5;

function clearLayerMap(map: L.Map, layers: Map<string, L.Polyline>) {
  layers.forEach((layer) => {
    if (map.hasLayer(layer)) {
      map.removeLayer(layer);
    }
  });
  layers.clear();
}

export default function TrailLayer({
  aircrafts,
  missiles = [],
  maxTrailLength = 100,
  showTrails = true,
  showMissileTrails = true,
  trailColorMode = 'coalition',
}: TrailLayerProps) {
  const map = useMap();
  const trailsRef = useRef<Map<string, L.Polyline>>(new Map());
  const trailPointsRef = useRef<Map<string, [number, number][]>>(new Map());
  const missileTrailsRef = useRef<Map<string, L.Polyline>>(new Map());
  const missileTrailPointsRef = useRef<Map<string, [number, number][]>>(new Map());

  useEffect(() => {
    if (!showTrails) {
      clearLayerMap(map, trailsRef.current);
      trailPointsRef.current.clear();
      return;
    }

    const aliveAircrafts = aircrafts.filter(
      (aircraft) => aircraft.position && aircraft.status !== 'destroyed',
    );
    const currentIds = new Set(aliveAircrafts.map((a) => a.id));

    aliveAircrafts.forEach((aircraft) => {
      const id = aircraft.id;
      const point: [number, number] = [aircraft.position.lat, aircraft.position.lon];
      let points = trailPointsRef.current.get(id) || [];

      const lastPoint = points[points.length - 1];
      const pointChanged =
        !lastPoint ||
        Math.abs(lastPoint[0] - point[0]) > POSITION_EPS ||
        Math.abs(lastPoint[1] - point[1]) > POSITION_EPS;

      if (!pointChanged) return;

      points.push(point);
      if (points.length > maxTrailLength) {
        points = points.slice(-maxTrailLength);
      }
      trailPointsRef.current.set(id, points);

      const color = trailColorMode === 'neutral'
        ? '#f8fafc'
        : aircraft.coalition === 'red'
          ? '#ef4444'
          : '#3b82f6';
      let trail = trailsRef.current.get(id);
      if (trail) {
        trail.setLatLngs(points);
        trail.setStyle({
          color,
          weight: trailColorMode === 'neutral' ? 2.4 : 2,
          opacity: trailColorMode === 'neutral' ? 0.85 : 0.6,
          dashArray: trailColorMode === 'neutral' ? undefined : '5, 5',
        });
      } else if (points.length >= 2) {
        trail = L.polyline(points, {
          color,
          weight: trailColorMode === 'neutral' ? 2.4 : 2,
          opacity: trailColorMode === 'neutral' ? 0.85 : 0.6,
          dashArray: trailColorMode === 'neutral' ? undefined : '5, 5',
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
      trailPointsRef.current.delete(id);
    });
  }, [aircrafts, map, maxTrailLength, showTrails, trailColorMode]);

  useEffect(() => {
    if (!showMissileTrails) {
      clearLayerMap(map, missileTrailsRef.current);
      missileTrailPointsRef.current.clear();
      return;
    }

    const activeMissiles = missiles.filter((missile) => isRenderableMissile(missile));
    const currentIds = new Set(activeMissiles.map((missile) => missile.id));

    activeMissiles.forEach((missile) => {
      const id = missile.id;
      const point: [number, number] = [missile.position.lat, missile.position.lon];
      let points = missileTrailPointsRef.current.get(id) || [];

      const lastPoint = points[points.length - 1];
      const pointChanged =
        !lastPoint ||
        Math.abs(lastPoint[0] - point[0]) > POSITION_EPS ||
        Math.abs(lastPoint[1] - point[1]) > POSITION_EPS;

      if (!pointChanged) return;

      points.push(point);
      if (points.length > maxTrailLength) {
        points = points.slice(-maxTrailLength);
      }
      missileTrailPointsRef.current.set(id, points);

      const color = missile.coalition === 'red' ? '#f87171' : '#60a5fa';
      let trail = missileTrailsRef.current.get(id);
      if (trail) {
        trail.setLatLngs(points);
      } else if (points.length >= 2) {
        trail = L.polyline(points, {
          color,
          weight: 3,
          opacity: 0.8,
        }).addTo(map);
        missileTrailsRef.current.set(id, trail);
      }
    });

    missileTrailsRef.current.forEach((trail, id) => {
      if (currentIds.has(id)) return;
      if (map.hasLayer(trail)) {
        map.removeLayer(trail);
      }
      missileTrailsRef.current.delete(id);
      missileTrailPointsRef.current.delete(id);
    });
  }, [missiles, map, maxTrailLength, showMissileTrails]);

  useEffect(() => {
    const trails = trailsRef.current;
    const missileTrails = missileTrailsRef.current;
    const trailPoints = trailPointsRef.current;
    const missileTrailPoints = missileTrailPointsRef.current;

    return () => {
      clearLayerMap(map, trails);
      clearLayerMap(map, missileTrails);
      trailPoints.clear();
      missileTrailPoints.clear();
    };
  }, [map]);

  return null;
}
