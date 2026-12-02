/**
 * 坐标转换工具
 * 将地理坐标（经纬度）转换为3D场景坐标
 * 针对CAC项目优化，增加更多实用函数
 */

import type { Position3D } from '@/types/battlefield';

// ==================== 常量定义 ====================

/** 地球平均半径 (米) */
export const EARTH_RADIUS = 6371000;

/** 每度纬度对应的米数 (约111km) */
const METERS_PER_DEGREE_LAT = 111000;

/**
 * 3D 场景坐标缩放因子（仅影响实体间距/高度，不影响机体模型尺寸）
 */
export const VISUAL_DISTANCE_SCALE = 6;
export const SCENE_SCALE = VISUAL_DISTANCE_SCALE;
/**
 * 3D 高度显示放大倍数（仅影响 Y 轴视觉，不改变仿真真实高度）
 */
export const VISUAL_ALTITUDE_DISPLAY_SCALE = 5;

/** 3D 雷达显示范围额外放大（在 2D 等效距离换算后再乘，仅影响视觉） */
export const RADAR_3D_VISUAL_SCALE = 1.5;

/** 雷达/威胁区等战术范围在 3D 中的显示压缩（真实 80km 不会铺满屏幕） */
export const VISUAL_RANGE_DISPLAY_FACTOR = 0.14;
export const VISUAL_RANGE_MAX_SCENE_METERS = 6500;

export function scaleDistanceForScene(meters: number): number {
  return meters * VISUAL_DISTANCE_SCALE;
}

export function unscaleDistanceFromScene(sceneDistance: number): number {
  return sceneDistance / VISUAL_DISTANCE_SCALE;
}

export function scaleAltitudeForScene(meters: number): number {
  return meters * VISUAL_ALTITUDE_DISPLAY_SCALE;
}

export function unscaleAltitudeFromScene(sceneAltitude: number): number {
  return sceneAltitude / VISUAL_ALTITUDE_DISPLAY_SCALE;
}

/** 威胁区 3D 显示半径（强压缩，避免铺满屏幕） */
export function scaleRangeForScene3D(meters: number): number {
  const raw = scaleDistanceForScene(meters) * VISUAL_RANGE_DISPLAY_FACTOR;
  const cap = scaleDistanceForScene(VISUAL_RANGE_MAX_SCENE_METERS);
  return Math.min(raw, cap);
}

/**
 * 将 2D 雷达显示距离（米，已乘 visualDistanceScale）换算为 3D 场景单位。
 * 与 Battlefield2DView / RadarScanOverlay2D 使用同一套 resolveRadarVisualization 结果。
 */
export function convertRadarRange2DToScene3D(
  range2DVisualMeters: number,
  visualDistanceScale2D: number,
): number {
  const scale2d = Number.isFinite(visualDistanceScale2D) && visualDistanceScale2D > 0
    ? visualDistanceScale2D
    : 1;
  return range2DVisualMeters * (VISUAL_DISTANCE_SCALE / scale2d) * RADAR_3D_VISUAL_SCALE;
}

/**
 * 集群 2D 战术叠加层显示压缩（底图 1:1）。
 * 仿真 20×20 km 战场在地图上显示为 5×5 km；雷达/飞机/覆盖格等同比例。
 */
export const CLUSTER_TACTICAL_DISPLAY_SCALE = 0.25;

/** 3D 作战区域（bbox/巡逻航线）显示放大倍数，仅影响叠加层，不改变仿真与场景 */
export const COMBAT_ZONE_DISPLAY_SCALE = 5;

/** 3D 飞机模型基础缩放与显示放大倍数（仅影响机体网格，不改变仿真坐标） */
export const AIRCRAFT_MODEL_BASE_SCALE = 60;
export const AIRCRAFT_MODEL_DISPLAY_SCALE = 6;

export function getAircraftModelScale(): number {
  return AIRCRAFT_MODEL_BASE_SCALE * AIRCRAFT_MODEL_DISPLAY_SCALE;
}

/** 机头相对机体中心的前移距离（+Z 为机头） */
export function getRadarAttachedOriginOffset(): number {
  const NOSE_Z_MODEL_UNITS = 185;
  const baselineModelScale = AIRCRAFT_MODEL_BASE_SCALE * 3;
  return getAircraftModelScale() * (NOSE_Z_MODEL_UNITS / baselineModelScale);
}

/** 航点标记、虚线等装饰尺寸，与机体视觉尺度绑定，不随战场间距放大 */
export function scaleDecorForScene3D(meters: number): number {
  return meters;
}

// ==================== 坐标转换函数 ====================

/**
 * 地理坐标转3D坐标
 * 使用简化的墨卡托投影
 * 
 * @param lon 经度
 * @param lat 纬度
 * @param alt 高度（米）
 * @param center 场景中心点 [经度, 纬度]
 * @returns 3D坐标 [x, y, z] - x:东西, y:高度, z:南北
 */
export function geoTo3D(
  lon: number,
  lat: number,
  alt: number,
  center: [number, number] = [0, 0]
): Position3D {
  const [centerLon, centerLat] = center;
  
  // 计算相对位置（米）
  // 1度经度 ≈ 111km * cos(纬度)
  // 1度纬度 ≈ 111km
  const dx = (lon - centerLon) * METERS_PER_DEGREE_LAT * Math.cos((lat * Math.PI) / 180);
  const dy = (lat - centerLat) * METERS_PER_DEGREE_LAT;
  const dz = alt;
  
  // 转换为3D坐标，乘以 SCENE_SCALE 放大间距避免模型重叠
  // Three.js 坐标系: X 向右(东), Y 向上(高度), Z 向前(负方向为北)
  return [scaleDistanceForScene(dx), scaleAltitudeForScene(dz), -scaleDistanceForScene(dy)];
}

// ==================== 距离计算函数 ====================

/** 地理点（十进制度） */
export interface GeoPoint {
  lat: number;
  lon: number;
}

/**
 * 两点间大圆距离（米），基于 Haversine 公式。
 * 供 clusterThreatZoneUtils / BattlefieldCommandPage / Battlefield2DView 复用，避免重复实现。
 */
export function haversineMeters(a: GeoPoint, b: GeoPoint): number {
  const phi1 = (a.lat * Math.PI) / 180;
  const phi2 = (b.lat * Math.PI) / 180;
  const dPhi = ((b.lat - a.lat) * Math.PI) / 180;
  const dLambda = ((b.lon - a.lon) * Math.PI) / 180;
  const sinHalf =
    Math.sin(dPhi / 2) ** 2 +
    Math.cos(phi1) * Math.cos(phi2) * Math.sin(dLambda / 2) ** 2;
  return 2 * EARTH_RADIUS * Math.atan2(Math.sqrt(sinHalf), Math.sqrt(Math.max(1e-12, 1 - sinHalf)));
}

// ==================== 场景中心计算 ====================

/**
 * 计算场景中心点（所有实体的平均位置）
 * 
 * @param positions 位置数组
 * @returns 中心点 [经度, 纬度]
 */
export function calculateSceneCenter(
  positions: Array<{ lon: number; lat: number; alt?: number }>
): [number, number] {
  if (positions.length === 0) {
    return [0, 0];
  }
  
  const validPositions = positions.filter(
    p => !isNaN(p.lon) && !isNaN(p.lat) && 
         p.lon >= -180 && p.lon <= 180 && 
         p.lat >= -90 && p.lat <= 90
  );
  
  if (validPositions.length === 0) {
    return [0, 0];
  }
  
  const sumLon = validPositions.reduce((sum, p) => sum + p.lon, 0);
  const sumLat = validPositions.reduce((sum, p) => sum + p.lat, 0);
  
  return [sumLon / validPositions.length, sumLat / validPositions.length];
}

// ==================== 角度和方向计算 ====================

/**
 * 从速度矢量计算航向和俯仰角
 * 
 * @param vx 东向速度
 * @param vy 北向速度
 * @param vz 垂直速度 (正为向上)
 * @returns { heading: 航向角(度), pitch: 俯仰角(度) }
 */
export function velocityToAttitude(
  vx: number,
  vy: number,
  vz: number
): { heading: number; pitch: number } {
  const totalSpeed = Math.sqrt(vx * vx + vy * vy + vz * vz);
  
  // 航向角 (以北为0, 顺时针增加)
  // 后端 velocity 字段: vx=v_north, vy=v_east, vz=v_up
  // atan2(east, north) 给出从北起顺时针的航向角
  let heading = Math.atan2(vy, vx) * (180 / Math.PI);
  heading = (heading + 360) % 360;
  
  // 俯仰角
  const pitch = totalSpeed > 0 
    ? Math.asin(vz / totalSpeed) * (180 / Math.PI) 
    : 0;
  
  return { heading, pitch };
}

// ==================== 单位转换 ====================

/**
 * 米转换为海里
 */
export function metersToNauticalMiles(meters: number): number {
  return meters / 1852;
}

/**
 * 米/秒转换为节 (knots)
 */
export function msToKnots(ms: number): number {
  return ms * 1.94384;
}

/**
 * 米转换为英尺
 */
export function metersToFeet(meters: number): number {
  return meters / 0.3048;
}

/**
 * 英尺转换为米
 */
export function feetToMeters(feet: number): number {
  return feet * 0.3048;
}

// ==================== 格式化函数 ====================

/**
 * 格式化高度显示
 */
export function formatAltitude(meters: number, useMetric: boolean = true): string {
  if (useMetric) {
    if (meters >= 1000) {
      return `${(meters / 1000).toFixed(1)} km`;
    }
    return `${Math.round(meters)} m`;
  } else {
    const feet = metersToFeet(meters);
    return `${Math.round(feet).toLocaleString()} ft`;
  }
}

/**
 * 格式化速度显示
 */
export function formatSpeed(ms: number, useMetric: boolean = true): string {
  if (useMetric) {
    const kmh = ms * 3.6;
    return `${Math.round(kmh)} km/h`;
  } else {
    const knots = msToKnots(ms);
    return `${Math.round(knots)} kts`;
  }
}
