import { useEffect, useMemo, useState } from 'react';
import type {
  Aircraft,
  Missile,
  ThreatZone,
  Aircraft3D,
  Missile3D,
  ThreatZone3D,
  Position3D,
  BattlefieldRealtimeStore,
  BattlefieldRenderSnapshot,
} from '@/types/battlefield';
import {
  geoTo3D,
  calculateSceneCenter,
  velocityToAttitude,
  scaleDistanceForScene,
  scaleRangeForScene3D,
} from '@/utils/coordinateConverter';
import { isRenderableMissile } from '@/components/battlefield/utils/entityFilters';

interface UseBattlefield3DProps {
  aircrafts?: Aircraft[];
  missiles?: Missile[];
  threatZones?: ThreatZone[];
  sceneCenter?: [number, number];
  realtimeStore?: BattlefieldRealtimeStore;
  renderIntervalMs?: number;
}

interface UseBattlefield3DResult {
  center: [number, number];
  aircrafts3D: Aircraft3D[];
  missiles3D: Missile3D[];
  threatZones3D: ThreatZone3D[];
  bounds: {
    minX: number;
    maxX: number;
    minY: number;
    maxY: number;
    minZ: number;
    maxZ: number;
  } | null;
  sourceSnapshot: BattlefieldRenderSnapshot;
}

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

function safeGeoTo3D(
  lon: number | undefined,
  lat: number | undefined,
  alt: number | undefined,
  center: [number, number],
): Position3D | null {
  if (
    lon === undefined ||
    lat === undefined ||
    alt === undefined ||
    !Number.isFinite(lon) ||
    !Number.isFinite(lat) ||
    !Number.isFinite(alt)
  ) {
    return null;
  }

  try {
    return geoTo3D(lon, lat, alt, center);
  } catch {
    return null;
  }
}

function isValidAircraft(aircraft: Aircraft): boolean {
  return !!(
    aircraft &&
    aircraft.id &&
    aircraft.position &&
    Number.isFinite(aircraft.position.lon) &&
    Number.isFinite(aircraft.position.lat) &&
    Number.isFinite(aircraft.position.alt)
  );
}

function isValidMissile(missile: Missile): boolean {
  return !!(
    missile &&
    missile.id &&
    isRenderableMissile(missile) &&
    missile.position &&
    Number.isFinite(missile.position.lon) &&
    Number.isFinite(missile.position.lat) &&
    Number.isFinite(missile.position.alt)
  );
}

export function useBattlefield3D({
  aircrafts = [],
  missiles = [],
  threatZones = [],
  sceneCenter,
  realtimeStore,
  renderIntervalMs = 0,
}: UseBattlefield3DProps): UseBattlefield3DResult {
  const fallbackSnapshot = useMemo<BattlefieldRenderSnapshot>(() => ({
    ...EMPTY_RENDER_SNAPSHOT,
    aircrafts,
    missiles,
    threatZones,
  }), [aircrafts, missiles, threatZones]);

  const [renderSnapshot, setRenderSnapshot] = useState<BattlefieldRenderSnapshot>(() => (
    realtimeStore?.getSnapshot() ?? fallbackSnapshot
  ));

  useEffect(() => {
    if (realtimeStore) return;
    setRenderSnapshot(fallbackSnapshot);
  }, [fallbackSnapshot, realtimeStore]);

  useEffect(() => {
    if (!realtimeStore) return;

    const latestSnapshotRef = { current: realtimeStore.getSnapshot() };
    const lastAppliedSnapshotRef = { current: latestSnapshotRef.current };
    const lastAppliedAtRef = { current: 0 };
    let rafId: number | null = null;

    setRenderSnapshot(latestSnapshotRef.current);

    const flush = () => {
      rafId = null;
      const latest = latestSnapshotRef.current;
      if (latest === lastAppliedSnapshotRef.current) return;

      const now = performance.now();
      if (
        renderIntervalMs > 0
        && lastAppliedAtRef.current > 0
        && now - lastAppliedAtRef.current < renderIntervalMs
      ) {
        rafId = window.requestAnimationFrame(flush);
        return;
      }

      lastAppliedAtRef.current = now;
      lastAppliedSnapshotRef.current = latest;
      setRenderSnapshot(latest);

      if (latestSnapshotRef.current !== lastAppliedSnapshotRef.current) {
        rafId = window.requestAnimationFrame(flush);
      }
    };

    const schedule = () => {
      latestSnapshotRef.current = realtimeStore.getSnapshot();
      if (rafId !== null) return;
      rafId = window.requestAnimationFrame(flush);
    };

    const unsubscribe = realtimeStore.subscribe(schedule);

    return () => {
      unsubscribe();
      if (rafId !== null) {
        cancelAnimationFrame(rafId);
      }
    };
  }, [realtimeStore, renderIntervalMs]);

  const sourceSnapshot = realtimeStore ? renderSnapshot : fallbackSnapshot;

  const center = useMemo<[number, number]>(() => {
    if (sceneCenter) return sceneCenter;

    const allPositions: Array<{ lon: number; lat: number }> = [];
    sourceSnapshot.aircrafts.filter(isValidAircraft).forEach((aircraft) => {
      allPositions.push({ lon: aircraft.position.lon, lat: aircraft.position.lat });
    });
    sourceSnapshot.missiles.filter(isValidMissile).forEach((missile) => {
      allPositions.push({ lon: missile.position.lon, lat: missile.position.lat });
    });

    if (allPositions.length === 0) return [0, 0];
    return calculateSceneCenter(allPositions);
  }, [sceneCenter, sourceSnapshot.aircrafts, sourceSnapshot.missiles]);

  const aircrafts3D = useMemo<Aircraft3D[]>(() => {
    const result: Aircraft3D[] = [];

    sourceSnapshot.aircrafts.filter(isValidAircraft).forEach((aircraft) => {
      const pos3D = safeGeoTo3D(aircraft.position.lon, aircraft.position.lat, aircraft.position.alt, center);
      if (!pos3D) return;

      result.push({
        id: aircraft.id,
        position: pos3D,
        attitude: {
          heading: aircraft.attitude?.heading || 0,
          pitch: aircraft.attitude?.pitch || 0,
          roll: aircraft.attitude?.roll || 0,
        },
        velocity: {
          speed: aircraft.velocity?.speed || 0,
          vx: aircraft.velocity?.vx || 0,
          vy: aircraft.velocity?.vy || 0,
          vz: aircraft.velocity?.vz || 0,
        },
        coalition: aircraft.coalition,
        type: aircraft.type || 'Unknown',
        status: aircraft.status,
        name: aircraft.name,
      });
    });

    return result;
  }, [sourceSnapshot.aircrafts, center]);

  const missiles3D = useMemo<Missile3D[]>(() => {
    const result: Missile3D[] = [];

    sourceSnapshot.missiles.filter(isValidMissile).forEach((missile) => {
      const pos3D = safeGeoTo3D(missile.position.lon, missile.position.lat, missile.position.alt, center);
      if (!pos3D) return;

      let heading = 0;
      let pitch = 0;
      if (
        missile.velocity?.vx !== undefined &&
        missile.velocity?.vy !== undefined &&
        missile.velocity?.vz !== undefined
      ) {
        const attitude = velocityToAttitude(missile.velocity.vx, missile.velocity.vy, missile.velocity.vz);
        heading = attitude.heading;
        pitch = attitude.pitch;
      } else if (missile.attitude) {
        heading = missile.attitude.heading || 0;
        pitch = missile.attitude.pitch || 0;
      }

      result.push({
        id: missile.id,
        position: pos3D,
        velocity: {
          speed: missile.velocity?.speed || 0,
          vx: missile.velocity?.vx,
          vy: missile.velocity?.vy,
          vz: missile.velocity?.vz,
        },
        target_id: missile.target_id,
        coalition: missile.coalition,
        attitude: { heading, pitch },
      });
    });

    return result;
  }, [sourceSnapshot.missiles, center]);

  const threatZones3D = useMemo<ThreatZone3D[]>(() => {
    const result: ThreatZone3D[] = [];

    sourceSnapshot.threatZones.forEach((zone) => {
      if (!zone.center || !zone.radius) return;
      const pos3D = safeGeoTo3D(zone.center.lon, zone.center.lat, 0, center);
      if (!pos3D) return;

      result.push({
        id: zone.id,
        center: pos3D,
        radius: scaleRangeForScene3D(zone.radius),
        type: zone.type,
        coalition: zone.coalition,
      });
    });

    return result;
  }, [sourceSnapshot.threatZones, center]);

  const bounds = useMemo(() => {
    if (aircrafts3D.length === 0 && missiles3D.length === 0) return null;

    let minX = Number.POSITIVE_INFINITY;
    let maxX = Number.NEGATIVE_INFINITY;
    let minY = Number.POSITIVE_INFINITY;
    let maxY = Number.NEGATIVE_INFINITY;
    let minZ = Number.POSITIVE_INFINITY;
    let maxZ = Number.NEGATIVE_INFINITY;

    [...aircrafts3D, ...missiles3D].forEach((entity) => {
      const [x, y, z] = entity.position;
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
      if (z < minZ) minZ = z;
      if (z > maxZ) maxZ = z;
    });

    return { minX, maxX, minY, maxY, minZ, maxZ };
  }, [aircrafts3D, missiles3D]);

  return {
    center,
    aircrafts3D,
    missiles3D,
    threatZones3D,
    bounds,
    sourceSnapshot,
  };
}

export default useBattlefield3D;
