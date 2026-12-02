import type { ThreatZone, ThreatZoneType } from '@/types/battlefield';

const THREAT_TYPES: ThreatZoneType[] = ['missile', 'aircraft', 'no_escape_zone', 'sam', 'radar'];

function normalizeThreatType(value: unknown): ThreatZoneType {
  const normalized = String(value ?? 'sam').toLowerCase();
  return (THREAT_TYPES.includes(normalized as ThreatZoneType) ? normalized : 'sam') as ThreatZoneType;
}

export function normalizeThreatZone(raw: unknown): ThreatZone | null {
  if (!raw || typeof raw !== 'object') return null;
  const item = raw as Record<string, unknown>;
  const centerRaw = (item.center ?? {}) as Record<string, unknown>;

  const lat = Number(
    centerRaw.lat
    ?? centerRaw.latitude
    ?? item.center_lat
    ?? item.lat,
  );
  const lon = Number(
    centerRaw.lon
    ?? centerRaw.longitude
    ?? item.center_lon
    ?? item.lon,
  );
  const radius = Number(item.radius ?? 0);

  if (!Number.isFinite(lat) || !Number.isFinite(lon) || !Number.isFinite(radius) || radius <= 0) {
    return null;
  }

  const coalitionRaw = String(item.coalition ?? 'red').toLowerCase();

  return {
    id: String(item.id ?? `threat-${lat}-${lon}-${radius}`),
    type: normalizeThreatType(item.type),
    center: { lat, lon },
    radius,
    threat_level: Number.isFinite(Number(item.threat_level)) ? Number(item.threat_level) : undefined,
    coalition: coalitionRaw === 'blue' ? 'blue' : 'red',
    is_dynamic: Boolean(item.is_dynamic),
    source_id: typeof item.source_id === 'string' ? item.source_id : undefined,
  };
}

export function normalizeThreatZoneList(raw: unknown): ThreatZone[] {
  const list = Array.isArray(raw) ? raw : Object.values((raw as Record<string, unknown>) ?? {});
  return list
    .map((item) => normalizeThreatZone(item))
    .filter((item): item is ThreatZone => item !== null);
}
