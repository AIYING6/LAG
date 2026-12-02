/**
 * 2D 打击爆炸特效：在 Leaflet 地图上播放短暂的闪光 + 冲击波。
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { Marker } from 'react-leaflet';
import L from 'leaflet';
import type { Aircraft, BattlefieldEvent, Missile } from '@/types/battlefield';

const EXPLOSION_EVENT_TYPES = new Set(['missile_hit', 'aircraft_destroyed', 'aircraft_damaged']);
const DEFAULT_DURATION_MS = 1800;
const MAX_ACTIVE = 24;

export interface MapExplosion {
  id: string;
  lat: number;
  lon: number;
  timestamp: number;
}

interface ExplosionLayer2DProps {
  explosions: MapExplosion[];
  durationMs?: number;
}

function hasValidLatLon(lat: number, lon: number): boolean {
  return Number.isFinite(lat) && Number.isFinite(lon) && !(lat === 0 && lon === 0);
}

function buildExplosionIcon(sizePx: number): L.DivIcon {
  return L.divIcon({
    className: 'bf-explosion-marker',
    iconSize: [sizePx, sizePx],
    iconAnchor: [sizePx / 2, sizePx / 2],
    html: `
      <div class="bf-explosion">
        <span class="bf-explosion-flash"></span>
        <span class="bf-explosion-shock"></span>
        <span class="bf-explosion-shock bf-explosion-shock-delayed"></span>
        <span class="bf-explosion-core"></span>
      </div>
    `,
  });
}

function resolveEventLatLon(
  event: BattlefieldEvent,
  aircraftById: Map<string, Aircraft>,
  missileById: Map<string, Missile>,
  scalePoint?: (lat: number, lon: number) => { lat: number; lon: number },
): { lat: number; lon: number } | null {
  const targetId = event.target_id || event.source_id || '';
  const aircraft = targetId ? aircraftById.get(targetId) : undefined;
  if (aircraft?.position && hasValidLatLon(aircraft.position.lat, aircraft.position.lon)) {
    return { lat: aircraft.position.lat, lon: aircraft.position.lon };
  }

  const missile = targetId ? missileById.get(targetId) : undefined;
  if (missile?.position && hasValidLatLon(missile.position.lat, missile.position.lon)) {
    return { lat: missile.position.lat, lon: missile.position.lon };
  }

  const data = event.data ?? {};
  const geo =
    data.geo_position ||
    data.position_geo ||
    data.target_position ||
    data.source_position ||
    null;

  let lat = NaN;
  let lon = NaN;
  if (geo && typeof geo === 'object') {
    lat = Number(geo.lat ?? geo.latitude);
    lon = Number(geo.lon ?? geo.longitude);
  } else {
    lat = Number(data.lat ?? data.latitude);
    lon = Number(data.lon ?? data.longitude);
  }
  if (!hasValidLatLon(lat, lon)) return null;
  return scalePoint ? scalePoint(lat, lon) : { lat, lon };
}

export function eventsToMapExplosions(
  events: BattlefieldEvent[],
  aircrafts: Aircraft[],
  missiles: Missile[] = [],
  processedIds?: Set<string>,
  scalePoint?: (lat: number, lon: number) => { lat: number; lon: number },
): MapExplosion[] {
  if (!events.length) return [];

  const aircraftById = new Map(aircrafts.map((aircraft) => [aircraft.id, aircraft]));
  const missileById = new Map(missiles.map((missile) => [missile.id, missile]));
  const seenTargets = new Set<string>();
  const out: MapExplosion[] = [];

  for (const event of events) {
    if (!EXPLOSION_EVENT_TYPES.has(event.type)) continue;
    if (processedIds?.has(event.id)) continue;

    const pos = resolveEventLatLon(event, aircraftById, missileById, scalePoint);
    if (!pos) continue;

    const dedupeKey = `${event.target_id || event.source_id || event.id}:${Math.floor(Number(event.timestamp) || 0)}`;
    if (seenTargets.has(dedupeKey)) {
      processedIds?.add(event.id);
      continue;
    }
    seenTargets.add(dedupeKey);
    processedIds?.add(event.id);

    out.push({
      id: `map-explosion-${event.id}`,
      lat: pos.lat,
      lon: pos.lon,
      timestamp: Date.now(),
    });
  }

  return out;
}

export default function ExplosionLayer2D({
  explosions,
  durationMs = DEFAULT_DURATION_MS,
}: ExplosionLayer2DProps) {
  const [active, setActive] = useState<MapExplosion[]>([]);
  const seenIdsRef = useRef<Set<string>>(new Set());
  const icon = useMemo(() => buildExplosionIcon(96), []);

  useEffect(() => {
    const fresh: MapExplosion[] = [];
    for (const explosion of explosions) {
      if (seenIdsRef.current.has(explosion.id)) continue;
      seenIdsRef.current.add(explosion.id);
      fresh.push(explosion);
    }
    if (fresh.length === 0) return;
    setActive((prev) => [...prev, ...fresh].slice(-MAX_ACTIVE));
  }, [explosions]);

  useEffect(() => {
    if (active.length === 0) return undefined;
    const timer = window.setInterval(() => {
      const now = Date.now();
      setActive((prev) => {
        const next = prev.filter((item) => now - item.timestamp < durationMs);
        return next.length === prev.length ? prev : next;
      });
    }, 200);
    return () => window.clearInterval(timer);
  }, [active.length, durationMs]);

  if (active.length === 0) return null;

  return (
    <>
      {active.map((explosion) => (
        <Marker
          key={explosion.id}
          position={[explosion.lat, explosion.lon]}
          icon={icon}
          interactive={false}
          zIndexOffset={900}
        />
      ))}
    </>
  );
}
