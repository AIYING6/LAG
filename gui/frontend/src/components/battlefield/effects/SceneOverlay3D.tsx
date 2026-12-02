import { useMemo } from 'react';
import { Line } from '@react-three/drei';
import {
  COMBAT_ZONE_DISPLAY_SCALE,
  geoTo3D,
  scaleDecorForScene3D,
} from '@/utils/coordinateConverter';
import type { Position3D } from '@/types/battlefield';

interface PatrolWaypoint {
  id?: string;
  lat: number;
  lon: number;
}

interface OperationalBbox {
  minLat: number;
  minLon: number;
  maxLat: number;
  maxLon: number;
}

interface SceneOverlay3DProps {
  center: [number, number];
  patrolWaypoints?: PatrolWaypoint[];
  showPatrolWaypoints?: boolean;
  patrolRouteLive?: boolean;
  patrolActiveIndex?: number;
  bbox?: OperationalBbox | null;
  showBboxBorder?: boolean;
}

function toGroundPoint(lon: number, lat: number, center: [number, number]): Position3D {
  return geoTo3D(lon, lat, 80, center);
}

function computeCombatZoneAnchor(
  bbox: OperationalBbox | null,
  patrolPoints: Position3D[],
  center: [number, number],
): Position3D | null {
  if (bbox && bbox.minLat < bbox.maxLat && bbox.minLon < bbox.maxLon) {
    const corners = [
      toGroundPoint(bbox.minLon, bbox.minLat, center),
      toGroundPoint(bbox.maxLon, bbox.minLat, center),
      toGroundPoint(bbox.maxLon, bbox.maxLat, center),
      toGroundPoint(bbox.minLon, bbox.maxLat, center),
    ];
    const cx = corners.reduce((sum, point) => sum + point[0], 0) / corners.length;
    const cy = corners.reduce((sum, point) => sum + point[1], 0) / corners.length;
    const cz = corners.reduce((sum, point) => sum + point[2], 0) / corners.length;
    return [cx, cy, cz];
  }

  if (patrolPoints.length > 0) {
    const cx = patrolPoints.reduce((sum, point) => sum + point[0], 0) / patrolPoints.length;
    const cy = patrolPoints.reduce((sum, point) => sum + point[1], 0) / patrolPoints.length;
    const cz = patrolPoints.reduce((sum, point) => sum + point[2], 0) / patrolPoints.length;
    return [cx, cy, cz];
  }

  return null;
}

function expandFromAnchor(points: Position3D[], anchor: Position3D | null, factor: number): Position3D[] {
  if (!anchor || factor === 1) return points;
  const [cx, , cz] = anchor;
  return points.map((point) => [
    cx + (point[0] - cx) * factor,
    point[1],
    cz + (point[2] - cz) * factor,
  ]);
}

export default function SceneOverlay3D({
  center,
  patrolWaypoints = [],
  showPatrolWaypoints = false,
  patrolRouteLive = false,
  patrolActiveIndex,
  bbox = null,
  showBboxBorder = true,
}: SceneOverlay3DProps) {
  const rawPatrolPoints = useMemo(() => {
    if (!showPatrolWaypoints || patrolWaypoints.length === 0) return [] as Position3D[];
    return patrolWaypoints.map((waypoint) => toGroundPoint(waypoint.lon, waypoint.lat, center));
  }, [center, patrolWaypoints, showPatrolWaypoints]);

  const combatZoneAnchor = useMemo(
    () => computeCombatZoneAnchor(bbox, rawPatrolPoints, center),
    [bbox, center, rawPatrolPoints],
  );

  const patrolPoints = useMemo(
    () => expandFromAnchor(rawPatrolPoints, combatZoneAnchor, COMBAT_ZONE_DISPLAY_SCALE),
    [combatZoneAnchor, rawPatrolPoints],
  );

  const bboxRing = useMemo(() => {
    if (!bbox || bbox.minLat >= bbox.maxLat || bbox.minLon >= bbox.maxLon) return null;
    const corners = [
      toGroundPoint(bbox.minLon, bbox.minLat, center),
      toGroundPoint(bbox.maxLon, bbox.minLat, center),
      toGroundPoint(bbox.maxLon, bbox.maxLat, center),
      toGroundPoint(bbox.minLon, bbox.maxLat, center),
    ];
    const expanded = expandFromAnchor(corners, combatZoneAnchor, COMBAT_ZONE_DISPLAY_SCALE);
    return [...expanded, expanded[0]];
  }, [bbox, center, combatZoneAnchor]);

  const decorScale = COMBAT_ZONE_DISPLAY_SCALE;
  const markerRadius = scaleDecorForScene3D(420) * decorScale;

  return (
    <>
      {patrolPoints.length >= 2 && (
        <Line
          points={patrolPoints}
          color={patrolRouteLive ? '#0ea5e9' : '#f59e0b'}
          lineWidth={patrolRouteLive ? 2.4 : 2}
          dashed
          dashSize={scaleDecorForScene3D(900) * decorScale}
          gapSize={scaleDecorForScene3D(600) * decorScale}
        />
      )}

      {patrolPoints.map((point, index) => {
        const isActive = patrolRouteLive
          && typeof patrolActiveIndex === 'number'
          && index === patrolActiveIndex;
        return (
          <mesh key={`patrol-${index}`} position={point}>
            <sphereGeometry args={[markerRadius * (isActive ? 1.35 : 1), 12, 12]} />
            <meshBasicMaterial
              color={isActive ? '#0ea5e9' : '#fbbf24'}
              transparent
              opacity={patrolRouteLive && !isActive ? 0.7 : 0.95}
            />
          </mesh>
        );
      })}

      {showBboxBorder && bboxRing && (
        <Line
          points={bboxRing}
          color="#8b5cf6"
          lineWidth={1.2}
          dashed
          dashSize={scaleDecorForScene3D(1400) * decorScale}
          gapSize={scaleDecorForScene3D(900) * decorScale}
          transparent
          opacity={0.42}
        />
      )}
    </>
  );
}
