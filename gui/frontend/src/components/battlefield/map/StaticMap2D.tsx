import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { MapContainer, Polygon, TileLayer, useMap } from 'react-leaflet';
import type { LeafletMouseEvent } from 'leaflet';
import {
  isValidOperationalBbox,
  operationalBboxCenter,
  type OperationalBbox,
} from '@/utils/operationalBboxUtils';

export type AMapBaseLayer = 'vector' | 'arcgis' | 'offline';

interface StaticMap2DProps {
  center?: [number, number];
  zoom?: number;
  resizeTrigger?: number;
  baseLayer?: AMapBaseLayer;
  children?: ReactNode;
  bboxPickingEnabled?: boolean;
  onBboxSelect?: (bbox: { minLat: number; minLon: number; maxLat: number; maxLon: number }) => void;
  bbox?: { minLat: number; minLon: number; maxLat: number; maxLon: number } | null;
  bboxFocusKey?: number;
  restrictPanToBbox?: boolean;
  showBboxBorder?: boolean;
  bboxSearchAreaHighlight?: boolean;
}

const DEFAULT_CENTER: [number, number] = [35.0, 118.0];
const OFFLINE_CENTER: [number, number] = [39.92, 116.4025];
const OFFLINE_FALLBACK_ZOOM = 13;
const ONLINE_MAX_ZOOM = 18;
const MAP_MAX_ZOOM = 19;
const MAP_MIN_ZOOM = 2;
/** 离线瓦片只覆盖北京及周边（约 1.4°×1.0°），再往外缩小只剩空白 */
const OFFLINE_MIN_ZOOM = 8;

const GAODE_TILE_URL =
  'https://webrd01.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=7&x={x}&y={y}&z={z}';
const ARCGIS_TILE_URL =
  'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';
const OFFLINE_TILE_URL = '/api/v1/tiles/{z}/{x}/{y}.png';

const BASE_LAYER_TILES: Record<
  Exclude<AMapBaseLayer, 'offline'>,
  { url: string; maxZoom: number; attribution: string }
> = {
  vector: { url: GAODE_TILE_URL, maxZoom: ONLINE_MAX_ZOOM, attribution: '高德地图' },
  arcgis: { url: ARCGIS_TILE_URL, maxZoom: MAP_MAX_ZOOM, attribution: 'Esri' },
};

type OfflineMeta = {
  bounds: [[number, number], [number, number]] | null;
  maxZoom: number | null;
  minZoom: number | null;
};

const EMPTY_OFFLINE_META: OfflineMeta = { bounds: null, maxZoom: null, minZoom: null };

/** 地图运行时行为：视图同步、范围限制、尺寸刷新、bbox 聚焦。 */
function MapRuntime({
  center,
  zoom,
  isOffline,
  offlineBounds,
  offlineZoom,
  minZoom,
  maxZoom,
  restrictPanToBbox,
  bbox,
  resizeTrigger,
  bboxFocusKey,
}: {
  center: [number, number];
  zoom: number;
  isOffline: boolean;
  offlineBounds: [[number, number], [number, number]] | null;
  offlineZoom: number;
  minZoom: number;
  maxZoom: number;
  restrictPanToBbox: boolean;
  bbox: OperationalBbox | null | undefined;
  resizeTrigger?: number;
  bboxFocusKey: number;
}) {
  const map = useMap();
  const lastFocusKeyRef = useRef(bboxFocusKey);

  // 布局尺寸变化后修正 Leaflet 尺寸缓存
  useEffect(() => {
    map.invalidateSize();
  }, [map, resizeTrigger]);

  // MapContainer 只在创建时读取一次 options，这里按底图元数据动态调整缩放上下限
  useEffect(() => {
    map.setMinZoom(minZoom);
    map.setMaxZoom(maxZoom);
    if (map.getZoom() > maxZoom) {
      map.setZoom(maxZoom, { animate: false });
    }
  }, [map, minZoom, maxZoom]);

  const bboxKey = isValidOperationalBbox(bbox)
    ? `${bbox.minLat},${bbox.minLon},${bbox.maxLat},${bbox.maxLon}`
    : '';
  const offlineBoundsKey = offlineBounds
    ? `${offlineBounds[0][0]},${offlineBounds[0][1]},${offlineBounds[1][0]},${offlineBounds[1][1]}`
    : '';

  // 仅在显式要求时限制平移；默认允许自由拖动地图视角
  useEffect(() => {
    if (restrictPanToBbox && isValidOperationalBbox(bbox)) {
      map.setMaxBounds([
        [bbox.minLat, bbox.minLon],
        [bbox.maxLat, bbox.maxLon],
      ]);
      map.options.maxBoundsViscosity = 0.85;
      return;
    }
    map.setMaxBounds(undefined);
    map.options.maxBoundsViscosity = 0;
  }, [map, restrictPanToBbox, bboxKey]);

  // 离线底图：元数据就绪后定位到其覆盖范围
  useEffect(() => {
    if (!isOffline || !offlineBounds) return;
    const [[minLat, minLon], [maxLat, maxLon]] = offlineBounds;
    map.setView([(minLat + maxLat) / 2, (minLon + maxLon) / 2], offlineZoom, { animate: false });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, isOffline, offlineBoundsKey, offlineZoom]);

  // 在线底图：外部 center / zoom 变化时同步视图
  useEffect(() => {
    if (isOffline) return;
    map.setView([center[0], center[1]], zoom, { animate: false });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, center[0], center[1], zoom, isOffline]);

  // bbox 重新聚焦
  useEffect(() => {
    if (bboxFocusKey === lastFocusKeyRef.current) return;
    lastFocusKeyRef.current = bboxFocusKey;
    if (!isValidOperationalBbox(bbox)) return;
    const [lat, lon] = operationalBboxCenter(bbox);
    map.setView([lat, lon], isOffline ? offlineZoom : Math.min(zoom, 14), { animate: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bboxFocusKey, bboxKey, isOffline, offlineZoom, zoom, map]);

  return null;
}

/** 按住拖拽框选作战范围。 */
function BboxPicker({
  enabled,
  onSelect,
}: {
  enabled: boolean;
  onSelect?: (bbox: { minLat: number; minLon: number; maxLat: number; maxLon: number }) => void;
}) {
  const map = useMap();
  const startRef = useRef<{ lat: number; lon: number } | null>(null);

  useEffect(() => {
    if (!enabled || !onSelect) return;

    const handleDown = (event: LeafletMouseEvent) => {
      startRef.current = { lat: event.latlng.lat, lon: event.latlng.lng };
    };

    const handleUp = (event: LeafletMouseEvent) => {
      const start = startRef.current;
      startRef.current = null;
      if (!start) return;
      const end = { lat: event.latlng.lat, lon: event.latlng.lng };
      const minLat = Math.min(start.lat, end.lat);
      const maxLat = Math.max(start.lat, end.lat);
      const minLon = Math.min(start.lon, end.lon);
      const maxLon = Math.max(start.lon, end.lon);
      if (maxLat - minLat < 1e-5 || maxLon - minLon < 1e-5) return;
      onSelect({ minLat, minLon, maxLat, maxLon });
    };

    map.on('mousedown', handleDown);
    map.on('mouseup', handleUp);
    map.dragging.disable();

    return () => {
      map.off('mousedown', handleDown);
      map.off('mouseup', handleUp);
      map.dragging.enable();
    };
  }, [map, enabled, onSelect]);

  return null;
}

export default function StaticMap2D({
  center,
  zoom = 8,
  resizeTrigger,
  baseLayer = 'offline',
  children,
  bboxPickingEnabled = false,
  onBboxSelect,
  bbox,
  bboxFocusKey = 0,
  restrictPanToBbox = false,
  showBboxBorder = true,
  bboxSearchAreaHighlight = false,
}: StaticMap2DProps) {
  const [offlineMeta, setOfflineMeta] = useState<OfflineMeta>(EMPTY_OFFLINE_META);
  const [offlineAvailable, setOfflineAvailable] = useState<boolean | null>(null);

  const isOfflineLayer = baseLayer === 'offline';
  const offlineZoom = offlineMeta.maxZoom ?? OFFLINE_FALLBACK_ZOOM;

  const mapCenter = useMemo<[number, number]>(() => {
    if (center) return center;
    if (isValidOperationalBbox(bbox)) return operationalBboxCenter(bbox);
    if (isOfflineLayer) return OFFLINE_CENTER;
    return DEFAULT_CENTER;
  }, [center, bbox, isOfflineLayer]);

  const mapZoom = isOfflineLayer ? offlineZoom : zoom;

  useEffect(() => {
    if (baseLayer !== 'offline') {
      setOfflineMeta(EMPTY_OFFLINE_META);
      setOfflineAvailable(null);
      return;
    }
    let cancelled = false;
    fetch('/api/v1/tiles/status')
      .then((r) => r.json())
      .then((data) => {
        if (cancelled) return;
        setOfflineAvailable(Boolean(data.available));
        if (!data.available) return;
        const meta = data.metadata || {};
        const next: OfflineMeta = { ...EMPTY_OFFLINE_META };
        if (meta.bounds) {
          const parts = String(meta.bounds).split(',').map(Number);
          if (parts.length === 4 && parts.every(Number.isFinite)) {
            const [minLon, minLat, maxLon, maxLat] = parts;
            next.bounds = [
              [minLat, minLon],
              [maxLat, maxLon],
            ];
          }
        }
        if (meta.maxzoom != null) {
          const z = Number(meta.maxzoom);
          if (Number.isFinite(z)) next.maxZoom = z;
        }
        if (meta.minzoom != null) {
          const z = Number(meta.minzoom);
          if (Number.isFinite(z)) next.minZoom = z;
        }
        setOfflineMeta(next);
      })
      .catch(() => {
        if (!cancelled) {
          setOfflineAvailable(false);
          setOfflineMeta(EMPTY_OFFLINE_META);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [baseLayer]);

  const bboxCorners = useMemo<Array<[number, number]> | null>(() => {
    if (!isValidOperationalBbox(bbox)) return null;
    return [
      [bbox.minLat, bbox.minLon],
      [bbox.minLat, bbox.maxLon],
      [bbox.maxLat, bbox.maxLon],
      [bbox.maxLat, bbox.minLon],
    ];
  }, [bbox]);

  const offlineMinZoom = Math.max(offlineMeta.minZoom ?? MAP_MIN_ZOOM, OFFLINE_MIN_ZOOM);
  // 滚轮缩放整张地图；离线瓦片原生最高 offlineZoom，更高层级由 Leaflet 超采样显示
  const mapMaxZoom = MAP_MAX_ZOOM;

  return (
    <div className="relative h-full w-full">
      <MapContainer
        className="h-full w-full"
        style={{ width: '100%', height: '100%' }}
        center={mapCenter}
        zoom={mapZoom}
        minZoom={MAP_MIN_ZOOM}
        maxZoom={mapMaxZoom}
        zoomControl={false}
        attributionControl={false}
        preferCanvas={false}
      >
        {isOfflineLayer ? (
          <TileLayer
            key={`offline-${offlineZoom}`}
            url={OFFLINE_TILE_URL}
            maxZoom={mapMaxZoom}
            maxNativeZoom={offlineZoom}
            attribution="Offline Beijing Satellite"
          />
        ) : (
          <TileLayer
            key={baseLayer}
            url={BASE_LAYER_TILES[baseLayer].url}
            maxZoom={MAP_MAX_ZOOM}
            maxNativeZoom={BASE_LAYER_TILES[baseLayer].maxZoom}
            attribution={BASE_LAYER_TILES[baseLayer].attribution}
          />
        )}

        {showBboxBorder && bboxCorners && (
          <Polygon
            positions={bboxCorners}
            interactive={false}
            pathOptions={{
              color: '#a855f7',
              weight: 2.5,
              opacity: 0.9,
              fillColor: '#a855f7',
              fillOpacity: bboxSearchAreaHighlight ? 0.12 : 0,
            }}
          />
        )}

        <BboxPicker enabled={bboxPickingEnabled} onSelect={onBboxSelect} />

        <MapRuntime
          center={mapCenter}
          zoom={mapZoom}
          isOffline={isOfflineLayer}
          offlineBounds={offlineMeta.bounds}
          offlineZoom={offlineZoom}
          minZoom={isOfflineLayer ? offlineMinZoom : MAP_MIN_ZOOM}
          maxZoom={mapMaxZoom}
          restrictPanToBbox={restrictPanToBbox}
          bbox={bbox}
          resizeTrigger={resizeTrigger}
          bboxFocusKey={bboxFocusKey}
        />

        {children}
      </MapContainer>

      {isOfflineLayer && offlineAvailable === false && (
        <div className="pointer-events-none absolute inset-x-0 top-3 z-[500] flex justify-center px-4">
          <div className="rounded-lg border border-amber-500/40 bg-black/70 px-4 py-2 text-sm text-amber-100 shadow-lg">
            离线地图未就绪：请确认后端已启动且存在 satellite-2017-11-02_china_beijing.mbtiles，或切换为「标准 / ArcGIS」图层
          </div>
        </div>
      )}
    </div>
  );
}
