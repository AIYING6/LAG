export type OperationalBbox = {
  minLat: number;
  minLon: number;
  maxLat: number;
  maxLon: number;
};

export function isValidOperationalBbox(bbox: OperationalBbox | null | undefined): bbox is OperationalBbox {
  return Boolean(
    bbox
      && Number.isFinite(bbox.minLat)
      && Number.isFinite(bbox.minLon)
      && Number.isFinite(bbox.maxLat)
      && Number.isFinite(bbox.maxLon)
      && bbox.minLat < bbox.maxLat
      && bbox.minLon < bbox.maxLon,
  );
}

export function clampLatLonToBbox(lat: number, lon: number, bbox: OperationalBbox): { lat: number; lon: number } {
  return {
    lat: Math.max(bbox.minLat, Math.min(bbox.maxLat, lat)),
    lon: Math.max(bbox.minLon, Math.min(bbox.maxLon, lon)),
  };
}

/** 0 = deep inside, 1 = on/near bbox edge within band. */
export function bboxEdgeProximity(
  lat: number,
  lon: number,
  bbox: OperationalBbox,
  bandRatio = 0.10,
): number {
  const latSpan = Math.max(bbox.maxLat - bbox.minLat, 1e-6);
  const lonSpan = Math.max(bbox.maxLon - bbox.minLon, 1e-6);
  const bandLat = latSpan * bandRatio;
  const bandLon = lonSpan * bandRatio;
  const latProx = Math.max(
    Math.max(0, (bbox.minLat + bandLat - lat) / bandLat),
    Math.max(0, (lat - (bbox.maxLat - bandLat)) / bandLat),
  );
  const lonProx = Math.max(
    Math.max(0, (bbox.minLon + bandLon - lon) / bandLon),
    Math.max(0, (lon - (bbox.maxLon - bandLon)) / bandLon),
  );
  return Math.min(1, Math.max(latProx, lonProx));
}

/** 接近边界且未明显朝内飞行时，应掉头反向（含贴边切向滑行）。 */
export function shouldReverseAtBboxBoundary(
  current: { lat: number; lon: number },
  next: { lat: number; lon: number },
  bbox: OperationalBbox,
  marginRatio = 0.06,
): boolean {
  if (!isValidOperationalBbox(bbox)) return false;
  const latSpan = Math.max(bbox.maxLat - bbox.minLat, 1e-6);
  const lonSpan = Math.max(bbox.maxLon - bbox.minLon, 1e-6);
  const marginLat = latSpan * marginRatio;
  const marginLon = lonSpan * marginRatio;
  const dLat = next.lat - current.lat;
  const dLon = next.lon - current.lon;
  const inwardEps = 1e-9;
  if (current.lon >= bbox.maxLon - marginLon && dLon >= -inwardEps) return true;
  if (current.lon <= bbox.minLon + marginLon && dLon <= inwardEps) return true;
  if (current.lat >= bbox.maxLat - marginLat && dLat >= -inwardEps) return true;
  if (current.lat <= bbox.minLat + marginLat && dLat <= inwardEps) return true;
  return !isPointInOperationalBbox(next.lat, next.lon, bbox);
}

export function isPointInOperationalBbox(lat: number, lon: number, bbox: OperationalBbox): boolean {
  return lat >= bbox.minLat && lat <= bbox.maxLat && lon >= bbox.minLon && lon <= bbox.maxLon;
}

export function parseTileBoundsToBbox(boundsStr: string | undefined): OperationalBbox | null {
  if (!boundsStr) return null;
  const parts = boundsStr.split(',').map(Number);
  if (parts.length !== 4 || !parts.every(Number.isFinite)) return null;
  const [minLon, minLat, maxLon, maxLat] = parts;
  if (minLat >= maxLat || minLon >= maxLon) return null;
  return { minLat, minLon, maxLat, maxLon };
}

export function operationalBboxCenter(bbox: OperationalBbox): [number, number] {
  return [(bbox.minLat + bbox.maxLat) / 2, (bbox.minLon + bbox.maxLon) / 2];
}

/** Scale bbox edge distances from center (display-only; linear lat/lon). */
export function scaleOperationalBboxFromCenter(bbox: OperationalBbox, scale: number): OperationalBbox {
  if (!Number.isFinite(scale) || scale === 1) return bbox;
  const [centerLat, centerLon] = operationalBboxCenter(bbox);
  const halfLat = ((bbox.maxLat - bbox.minLat) / 2) * scale;
  const halfLon = ((bbox.maxLon - bbox.minLon) / 2) * scale;
  return {
    minLat: centerLat - halfLat,
    maxLat: centerLat + halfLat,
    minLon: centerLon - halfLon,
    maxLon: centerLon + halfLon,
  };
}

export function scalePointFromOperationalCenter(
  lat: number,
  lon: number,
  center: [number, number],
  scale: number,
): { lat: number; lon: number } {
  if (!Number.isFinite(scale) || scale === 1) return { lat, lon };
  const [centerLat, centerLon] = center;
  return {
    lat: centerLat + (lat - centerLat) * scale,
    lon: centerLon + (lon - centerLon) * scale,
  };
}

export function formatOperationalBbox(bbox: OperationalBbox): string {
  return `${bbox.minLat.toFixed(4)},${bbox.minLon.toFixed(4)} → ${bbox.maxLat.toFixed(4)},${bbox.maxLon.toFixed(4)}`;
}

/** 根据作战范围自动生成东西向巡逻航线（无需用户手动点选） */
export function buildDefaultPatrolWaypointsFromBbox(bbox: OperationalBbox): Array<{ lat: number; lon: number }> {
  const centerLat = (bbox.minLat + bbox.maxLat) / 2;
  const lonSpan = bbox.maxLon - bbox.minLon;
  return [
    { lat: centerLat, lon: bbox.minLon + lonSpan * 0.30 },
    { lat: centerLat, lon: bbox.minLon + lonSpan * 0.50 },
    { lat: centerLat, lon: bbox.minLon + lonSpan * 0.70 },
  ];
}

/** 与 satellite-2017-11-02_china_beijing.mbtiles 默认覆盖范围一致 */
export const DEFAULT_OFFLINE_MAP_BBOX: OperationalBbox = {
  minLat: 39.414,
  minLon: 115.686,
  maxLat: 40.426,
  maxLon: 117.119,
};

/**
 * 默认作战范围边长（公里）。搜索场景默认 10 km 作战区域。
 */
export const CLUSTER_OPERATIONAL_BBOX_SIZE_KM = 10;

/** 小于该边长的作战范围会被扩充到默认范围，保证集群有足够机动空间。 */
export const CLUSTER_OPERATIONAL_MIN_SIZE_KM = 10;

/** Build a square operational bbox centered at lat/lon with edge length sizeKm. */
export function buildSearchOperationalBboxAtCenter(
  centerLat: number,
  centerLon: number,
  sizeKm = CLUSTER_OPERATIONAL_BBOX_SIZE_KM,
): OperationalBbox {
  const halfHeightDeg = (sizeKm / 2) / 111.0;
  const halfWidthDeg = (sizeKm / 2) / (111.0 * Math.max(Math.cos((centerLat * Math.PI) / 180), 0.2));
  return {
    minLat: centerLat - halfHeightDeg,
    maxLat: centerLat + halfHeightDeg,
    minLon: centerLon - halfWidthDeg,
    maxLon: centerLon + halfWidthDeg,
  };
}

/** Shift/shrink bbox so it stays inside bounds while preserving center when possible. */
export function fitOperationalBboxWithinBounds(bbox: OperationalBbox, bounds: OperationalBbox): OperationalBbox {
  const latSpan = Math.min(bbox.maxLat - bbox.minLat, bounds.maxLat - bounds.minLat);
  const lonSpan = Math.min(bbox.maxLon - bbox.minLon, bounds.maxLon - bounds.minLon);
  let [centerLat, centerLon] = operationalBboxCenter(bbox);
  centerLat = Math.max(bounds.minLat + latSpan / 2, Math.min(bounds.maxLat - latSpan / 2, centerLat));
  centerLon = Math.max(bounds.minLon + lonSpan / 2, Math.min(bounds.maxLon - lonSpan / 2, centerLon));
  return {
    minLat: centerLat - latSpan / 2,
    maxLat: centerLat + latSpan / 2,
    minLon: centerLon - lonSpan / 2,
    maxLon: centerLon + lonSpan / 2,
  };
}

/** 默认搜索区域：以离线北京瓦片覆盖中心为基准的 10 km 作战方框。 */
export function buildDefaultSearchOperationalBbox(
  offlineBbox: OperationalBbox = DEFAULT_OFFLINE_MAP_BBOX,
  sizeKm = CLUSTER_OPERATIONAL_BBOX_SIZE_KM,
): OperationalBbox {
  const [centerLat, centerLon] = operationalBboxCenter(offlineBbox);
  return fitOperationalBboxWithinBounds(
    buildSearchOperationalBboxAtCenter(centerLat, centerLon, sizeKm),
    offlineBbox,
  );
}

export const DEFAULT_SEARCH_OPERATIONAL_BBOX = buildDefaultSearchOperationalBbox();

/** Legacy F-03 default was anchored near 60°N for JSBSim YAML spawns. */
export function isLegacyArcticSearchBbox(bbox: OperationalBbox): boolean {
  const [centerLat] = operationalBboxCenter(bbox);
  return centerLat > 45;
}

/**
 * True when bbox is essentially the whole offline tile coverage.
 * Drawing that as the “operational” purple box looks like there is no border
 * (it coincides with the map edge / pan clamp).
 */
export function isFullCoverageOperationalBbox(
  bbox: OperationalBbox,
  coverage: OperationalBbox = DEFAULT_OFFLINE_MAP_BBOX,
  toleranceDeg = 0.005,
): boolean {
  if (!isValidOperationalBbox(bbox)) return false;
  return (
    Math.abs(bbox.minLat - coverage.minLat) <= toleranceDeg
    && Math.abs(bbox.maxLat - coverage.maxLat) <= toleranceDeg
    && Math.abs(bbox.minLon - coverage.minLon) <= toleranceDeg
    && Math.abs(bbox.maxLon - coverage.maxLon) <= toleranceDeg
  );
}

/** Prefer the default 20 km box over a full-map or arctic legacy bbox. */
export function needsDefaultClusterOperationalBbox(bbox: OperationalBbox | null | undefined): boolean {
  if (!isValidOperationalBbox(bbox)) return true;
  if (isLegacyArcticSearchBbox(bbox)) return true;
  if (isFullCoverageOperationalBbox(bbox)) return true;
  return false;
}

/** 将用户在地图上的选取归一化为默认 10 km 搜索方框，并裁剪到离线瓦片范围内。 */
export function normalizeSearchOperationalBbox(
  bbox: OperationalBbox,
  offlineBounds: OperationalBbox = DEFAULT_OFFLINE_MAP_BBOX,
  sizeKm = CLUSTER_OPERATIONAL_BBOX_SIZE_KM,
): OperationalBbox {
  const [centerLat, centerLon] = operationalBboxCenter(bbox);
  const sized = isSearchScaleOperationalBbox(bbox)
    ? bbox
    : buildSearchOperationalBboxAtCenter(centerLat, centerLon, sizeKm);
  return fitOperationalBboxWithinBounds(sized, offlineBounds);
}

export function operationalBboxSpanKm(bbox: OperationalBbox): { widthKm: number; heightKm: number } {
  const latMid = (bbox.minLat + bbox.maxLat) / 2;
  const widthKm = Math.abs(bbox.maxLon - bbox.minLon) * 111.0 * Math.max(Math.cos((latMid * Math.PI) / 180), 0.2);
  const heightKm = Math.abs(bbox.maxLat - bbox.minLat) * 111.0;
  return { widthKm, heightKm };
}

/** Cluster missions need a large enough operational area, not a small map pick. */
export function isSearchScaleOperationalBbox(
  bbox: OperationalBbox,
  minKm = CLUSTER_OPERATIONAL_MIN_SIZE_KM,
): boolean {
  const { widthKm, heightKm } = operationalBboxSpanKm(bbox);
  return widthKm >= minKm && heightKm >= minKm;
}

export const CLUSTER_OPERATIONAL_BBOX_STORAGE_KEY = 'cac.cluster.operational_bbox';

export function loadSavedClusterOperationalBbox(): OperationalBbox | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = localStorage.getItem(CLUSTER_OPERATIONAL_BBOX_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as OperationalBbox;
    return isValidOperationalBbox(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function saveClusterOperationalBbox(bbox: OperationalBbox): void {
  if (typeof window === 'undefined' || !isValidOperationalBbox(bbox)) return;
  localStorage.setItem(CLUSTER_OPERATIONAL_BBOX_STORAGE_KEY, JSON.stringify(bbox));
}

export function resolveInitialClusterOperationalBbox(): OperationalBbox {
  const saved = loadSavedClusterOperationalBbox();
  if (saved && !needsDefaultClusterOperationalBbox(saved)) {
    const [centerLat, centerLon] = operationalBboxCenter(saved);
    // 区域切换（如台湾→北京）后丢弃落在离线瓦片外的旧作战范围
    if (isPointInOperationalBbox(centerLat, centerLon, DEFAULT_OFFLINE_MAP_BBOX)) {
      // 过小（低于默认边长）的作战范围会就地扩充到默认大小，保证集群有基本机动空间
      if (!isSearchScaleOperationalBbox(saved)) {
        const expanded = fitOperationalBboxWithinBounds(
          buildSearchOperationalBboxAtCenter(centerLat, centerLon),
          DEFAULT_OFFLINE_MAP_BBOX,
        );
        saveClusterOperationalBbox(expanded);
        return expanded;
      }
      return saved;
    }
  }
  return DEFAULT_SEARCH_OPERATIONAL_BBOX;
}

export function parseOfflineTileStatusBbox(data: {
  available?: boolean;
  metadata?: { bounds?: string };
} | null | undefined): OperationalBbox | null {
  if (!data?.available) return null;
  return parseTileBoundsToBbox(data.metadata?.bounds) ?? DEFAULT_OFFLINE_MAP_BBOX;
}

export function clampAircraftPositionsToBbox<T extends { position?: { lat?: number; lon?: number; alt?: number } }>(
  aircrafts: T[],
  bbox: OperationalBbox | null | undefined,
): T[] {
  if (!isValidOperationalBbox(bbox)) return aircrafts;
  return aircrafts.map((aircraft) => {
    const lat = aircraft.position?.lat;
    const lon = aircraft.position?.lon;
    if (typeof lat !== 'number' || typeof lon !== 'number') return aircraft;
    if (isPointInOperationalBbox(lat, lon, bbox)) return aircraft;
    const pulled = pullPointInwardFromBboxEdges(lat, lon, bbox, 0.12);
    return {
      ...aircraft,
      position: {
        ...aircraft.position,
        lat: pulled.lat,
        lon: pulled.lon,
      },
    };
  });
}

/** Pull a point slightly inward when it sits on the bbox edge. */
export function pullPointInwardFromBboxEdges(
  lat: number,
  lon: number,
  bbox: OperationalBbox,
  insetRatio = 0.012,
): { lat: number; lon: number } {
  const latSpan = Math.max(bbox.maxLat - bbox.minLat, 1e-6);
  const lonSpan = Math.max(bbox.maxLon - bbox.minLon, 1e-6);
  const insetLat = latSpan * insetRatio;
  const insetLon = lonSpan * insetRatio;
  let nextLat = Math.max(bbox.minLat, Math.min(bbox.maxLat, lat));
  let nextLon = Math.max(bbox.minLon, Math.min(bbox.maxLon, lon));
  if (nextLat <= bbox.minLat + insetLat) nextLat = bbox.minLat + insetLat;
  else if (nextLat >= bbox.maxLat - insetLat) nextLat = bbox.maxLat - insetLat;
  if (nextLon <= bbox.minLon + insetLon) nextLon = bbox.minLon + insetLon;
  else if (nextLon >= bbox.maxLon - insetLon) nextLon = bbox.maxLon - insetLon;
  return { lat: nextLat, lon: nextLon };
}

/**
 * When movement would exit the bbox, reverse direction and fly back inward.
 */
export function reverseMovementAtBboxBoundary(
  current: { lat: number; lon: number },
  next: { lat: number; lon: number },
  bbox: OperationalBbox,
): { lat: number; lon: number; reversed: boolean } {
  if (!isValidOperationalBbox(bbox)) {
    return { lat: next.lat, lon: next.lon, reversed: false };
  }
  if (!shouldReverseAtBboxBoundary(current, next, bbox)) {
    return { lat: next.lat, lon: next.lon, reversed: false };
  }

  const dLat = next.lat - current.lat;
  const dLon = next.lon - current.lon;
  const latSpan = Math.max(bbox.maxLat - bbox.minLat, 1e-6);
  const lonSpan = Math.max(bbox.maxLon - bbox.minLon, 1e-6);
  const marginLat = latSpan * 0.06;
  const marginLon = lonSpan * 0.06;
  const [centerLat, centerLon] = operationalBboxCenter(bbox);
  const nearLonEdge = current.lon >= bbox.maxLon - marginLon || current.lon <= bbox.minLon + marginLon;
  const nearLatEdge = current.lat >= bbox.maxLat - marginLat || current.lat <= bbox.minLat + marginLat;
  const tangential = (
    nearLonEdge && Math.abs(dLon) < Math.max(Math.abs(dLat) * 0.35, 1e-12)
  ) || (
    nearLatEdge && Math.abs(dLat) < Math.max(Math.abs(dLon) * 0.35, 1e-12)
  );

  let revLat: number;
  let revLon: number;
  if (tangential || (Math.abs(dLat) < 1e-12 && Math.abs(dLon) < 1e-12)) {
    revLat = current.lat + (centerLat - current.lat) * 0.35;
    revLon = current.lon + (centerLon - current.lon) * 0.35;
  } else {
    revLat = current.lat - dLat * 2.0;
    revLon = current.lon - dLon * 2.0;
  }

  const clamped = clampLatLonToBbox(revLat, revLon, bbox);
  const pulled = pullPointInwardFromBboxEdges(clamped.lat, clamped.lon, bbox, 0.1);
  return { lat: pulled.lat, lon: pulled.lon, reversed: true };
}

/** Per-aircraft boundary reverse for formation wingmen (leader handled separately). */
export function constrainClusterAircraftMovementToBbox<
  T extends {
    id?: string;
    position?: { lat?: number; lon?: number; alt?: number };
    attitude?: { heading?: number; pitch?: number; roll?: number };
  },
>(
  aircrafts: T[],
  previous: T[],
  bbox: OperationalBbox | null | undefined,
): T[] {
  if (!isValidOperationalBbox(bbox)) return aircrafts;
  const prevById = new Map(previous.map((item) => [item.id, item]));
  return aircrafts.map((aircraft) => {
    const lat = aircraft.position?.lat;
    const lon = aircraft.position?.lon;
    if (typeof lat !== 'number' || typeof lon !== 'number') return aircraft;
    const prev = prevById.get(aircraft.id);
    const prevLat = prev?.position?.lat;
    const prevLon = prev?.position?.lon;
    if (typeof prevLat !== 'number' || typeof prevLon !== 'number') return aircraft;
    const result = reverseMovementAtBboxBoundary({ lat: prevLat, lon: prevLon }, { lat, lon }, bbox);
    if (!result.reversed) return aircraft;
    const heading = aircraft.attitude?.heading ?? 0;
    return {
      ...aircraft,
      position: {
        ...aircraft.position,
        lat: result.lat,
        lon: result.lon,
      },
      attitude: {
        ...aircraft.attitude,
        heading: (heading + 180) % 360,
      },
    };
  });
}

/** WS/display: pull aircraft inward near edges instead of snapping to perimeter. */
export function displayClusterAircraftWithinBbox<
  T extends {
    id?: string;
    position?: { lat?: number; lon?: number; alt?: number };
    attitude?: { heading?: number; pitch?: number; roll?: number };
  },
>(
  aircrafts: T[],
  bbox: OperationalBbox | null | undefined,
  previous: T[] = [],
): T[] {
  if (!isValidOperationalBbox(bbox)) return aircrafts;
  const prevById = new Map(previous.map((item) => [item.id, item]));
  return aircrafts.map((aircraft) => {
    const lat = aircraft.position?.lat;
    const lon = aircraft.position?.lon;
    if (typeof lat !== 'number' || typeof lon !== 'number') return aircraft;

    let nextLat = lat;
    let nextLon = lon;
    const proximity = bboxEdgeProximity(lat, lon, bbox, 0.10);
    if (proximity > 0.02 || !isPointInOperationalBbox(lat, lon, bbox)) {
      const pulled = pullPointInwardFromBboxEdges(lat, lon, bbox, 0.12);
      const blend = Math.min(1, proximity * 1.25);
      nextLat = lat * (1 - blend) + pulled.lat * blend;
      nextLon = lon * (1 - blend) + pulled.lon * blend;
    }

    const prev = prevById.get(aircraft.id);
    const prevLat = prev?.position?.lat;
    const prevLon = prev?.position?.lon;
    if (typeof prevLat === 'number' && typeof prevLon === 'number') {
      const reversed = reverseMovementAtBboxBoundary(
        { lat: prevLat, lon: prevLon },
        { lat: nextLat, lon: nextLon },
        bbox,
      );
      if (reversed.reversed) {
        const heading = aircraft.attitude?.heading ?? 0;
        return {
          ...aircraft,
          position: { ...aircraft.position, lat: reversed.lat, lon: reversed.lon },
          attitude: { ...aircraft.attitude, heading: (heading + 180) % 360 },
        };
      }
    }

    if (nextLat === lat && nextLon === lon) return aircraft;
    return {
      ...aircraft,
      position: { ...aircraft.position, lat: nextLat, lon: nextLon },
    };
  });
}

export function formationOffsetScaleForBbox(
  bbox: OperationalBbox | null | undefined,
  baseScale: number,
): number {
  if (!isValidOperationalBbox(bbox)) return baseScale;
  const span = Math.min(bbox.maxLat - bbox.minLat, bbox.maxLon - bbox.minLon);
  const maxOffset = span * 0.035;
  return Math.min(baseScale, maxOffset);
}
