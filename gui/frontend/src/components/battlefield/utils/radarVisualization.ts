import type { Aircraft } from '@/types/battlefield';

export interface RadarVisualizationParams {
  range: number;
  azimuthFov: number;
  elevationFov: number;
  scanAzimuth: number;
  heading: number;
  locked: boolean;
  dimmed: boolean;
}

const DEFAULT_BLUE_RADAR = {
  azimuthFov: 120,
  elevationFov: 55,
  scanAzimuth: 0,
};

/** 集群任务默认探测距离（米），与 cluster_control_config.detection_range_m 一致 */
export const CLUSTER_DETECTION_RANGE_M_DEFAULT = 200;

export const RADAR_DISPLAY_ELEVATION_FOV_MAX = 30;

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function buildDefaultRadarParams(
  displayRange: number,
  heading: number,
  dimmed: boolean,
  locked = false,
): RadarVisualizationParams {
  return {
    range: displayRange,
    azimuthFov: DEFAULT_BLUE_RADAR.azimuthFov,
    elevationFov: clamp(DEFAULT_BLUE_RADAR.elevationFov, 10, RADAR_DISPLAY_ELEVATION_FOV_MAX),
    scanAzimuth: DEFAULT_BLUE_RADAR.scanAzimuth,
    heading,
    locked,
    dimmed,
  };
}

function normalizeBearing(deg: number): number {
  return ((deg % 360) + 360) % 360;
}

/** 使用仿真/配置下发的雷达距离（米），地图显示与设计值一致 */
export function resolveRadarRangeMeters(
  aircraft: Aircraft,
  visualScale = 1,
  fallbackRangeM = CLUSTER_DETECTION_RANGE_M_DEFAULT,
): number {
  const radar = aircraft.sensorStatus?.radar;
  if (radar && Number.isFinite(Number(radar.range)) && Number(radar.range) > 0) {
    return Number(radar.range) * visualScale;
  }
  return fallbackRangeM * visualScale;
}

export function resolveCoalitionRadarRangeMeters(
  aircrafts: Aircraft[],
  coalition: 'blue' | 'red',
  visualScale = 1,
  fallbackRangeM = CLUSTER_DETECTION_RANGE_M_DEFAULT,
): number {
  const ranges = aircrafts
    .filter((aircraft) => aircraft.coalition === coalition && aircraft.status === 'active')
    .map((aircraft) => resolveRadarRangeMeters(aircraft, visualScale, fallbackRangeM))
    .filter((range) => range > 0);
  if (ranges.length === 0) {
    return fallbackRangeM * visualScale;
  }
  return Math.max(...ranges);
}

export function resolveRadarVisualization(
  aircraft: Aircraft,
  visualScale = 1,
  allAircrafts: Aircraft[] = [],
  fallbackRangeM = CLUSTER_DETECTION_RANGE_M_DEFAULT,
): RadarVisualizationParams | null {
  if (aircraft.status !== 'active') return null;

  const radar = aircraft.sensorStatus?.radar;
  const mode = String(radar?.mode ?? '').toLowerCase();
  const heading = normalizeBearing(Number(aircraft.attitude?.heading ?? 0));
  const displayRange = resolveRadarRangeMeters(aircraft, visualScale, fallbackRangeM);

  if (radar && Number.isFinite(Number(radar.range)) && Number(radar.range) > 0) {
    if (mode === 'off' && aircraft.coalition !== 'blue') return null;
    const rawElevation = Number(radar.elevation_fov ?? 55);
    return {
      range: displayRange,
      azimuthFov: clamp(Number(radar.azimuth_fov ?? 75), 20, 360),
      elevationFov: clamp(Math.min(rawElevation, RADAR_DISPLAY_ELEVATION_FOV_MAX), 10, 89),
      scanAzimuth: Number.isFinite(Number(radar.azimuth)) ? Number(radar.azimuth) : 0,
      heading,
      locked: Boolean(radar.locked_target),
      dimmed: mode === 'off' || mode === 'standby',
    };
  }

  if (aircraft.coalition === 'blue' && aircraft.has_radar !== false) {
    return buildDefaultRadarParams(displayRange, heading, true);
  }

  return null;
}
