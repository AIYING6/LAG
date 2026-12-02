import type { FormationPlanInput } from '@/types/clusterControl';
import type { AircraftInfo } from '@/types/scenarioConfig';
import { generateAircraftId } from '@/types/scenarioConfig';
import { DEFAULT_CLUSTER_FORMATION_SPACING_M } from '@/components/battlefield/utils/clusterControlConstants';
import { getAirframeCruiseSpeedMps } from '@/utils/airframeUtils';
import type { OperationalBbox } from '@/utils/operationalBboxUtils';
export { DEFAULT_SEARCH_OPERATIONAL_BBOX } from '@/utils/operationalBboxUtils';

/** 集群搜索统一巡逻高度（米）— 红蓝编队全员一致。 */
export const SEARCH_PATROL_ALTITUDE_M = 800;

/** 单方（红/蓝）兵力上限：系统支持的最大无人机数量。 */
export const CLUSTER_FLEET_SIDE_MAX = 15;
/** 默认单方兵力：1 架固定翼（旗舰自由机）+ 11 架旋翼（红蓝共用）。 */
export const SEARCH_FLEET_SIDE_FIXED = 1;
export const SEARCH_FLEET_SIDE_ROTARY = 11;
export const SEARCH_FLEET_SIDE = SEARCH_FLEET_SIDE_FIXED + SEARCH_FLEET_SIDE_ROTARY;
export const SEARCH_FLEET_RED = SEARCH_FLEET_SIDE;
export const SEARCH_FLEET_BLUE = SEARCH_FLEET_SIDE;
export const SEARCH_RED_AIRCRAFT_IDS = Array.from(
  { length: SEARCH_FLEET_RED },
  (_, index) => generateAircraftId('Red', index),
) as readonly string[];
export const SEARCH_BLUE_AIRCRAFT_IDS = Array.from(
  { length: SEARCH_FLEET_BLUE },
  (_, index) => generateAircraftId('Blue', index),
) as readonly string[];
export const SEARCH_FLEET_ALL_IDS = [...SEARCH_RED_AIRCRAFT_IDS, ...SEARCH_BLUE_AIRCRAFT_IDS] as const;

/** 默认机型：固定翼为旗舰自由机，其余旋翼（搜索 / 突防 / 追踪共用）。 */
export function defaultPresetAirframe(index: number): 'fixed_wing' | 'rotary_wing' {
  return index < SEARCH_FLEET_SIDE_FIXED ? 'fixed_wing' : 'rotary_wing';
}

/** 对抗打击默认兵力种子（与搜索/避障一致：红蓝各 1 固+11 旋；可在侧栏自由加减）。 */
export const TRACK_STRIKE_FLEET_RED = SEARCH_FLEET_RED;
export const TRACK_STRIKE_FLEET_BLUE = SEARCH_FLEET_BLUE;
export const TRACK_STRIKE_RED_AIRCRAFT_IDS = SEARCH_RED_AIRCRAFT_IDS;
export const TRACK_STRIKE_FLEET_ALL_IDS = SEARCH_FLEET_ALL_IDS;

export function searchFleetAircraftId(coalition: 'Red' | 'Blue', index: number): string {
  return generateAircraftId(coalition, index);
}

function placeInBbox(
  bbox: OperationalBbox,
  lonRatio: number,
  latRatio: number,
): { lon: number; lat: number } {
  const lonSpan = Math.max(0.01, bbox.maxLon - bbox.minLon);
  const latSpan = Math.max(0.01, bbox.maxLat - bbox.minLat);
  return {
    lon: bbox.minLon + lonSpan * lonRatio,
    lat: bbox.minLat + latSpan * latRatio,
  };
}

function searchAircraft(
  coalition: 'Red' | 'Blue',
  index: number,
  bbox: OperationalBbox,
  role: 'leader' | 'wingman',
  airframe: 'fixed_wing' | 'rotary_wing' = 'fixed_wing',
  {
    layout = 'search',
    sideCount = 1,
  }: { layout?: 'search' | 'strike'; sideCount?: number } = {},
): AircraftInfo {
  const id = searchFleetAircraftId(coalition, index);
  const isRed = coalition === 'Red';
  const count = Math.max(1, sideCount);
  const t = count <= 1 ? 0 : index / (count - 1);
  // Strike: far corners + offset headings (not head-on). Search: compact mid-field.
  const pos = layout === 'strike'
    ? (isRed
      ? placeInBbox(bbox, 0.06 + t * 0.28, 0.12 + t * 0.28)
      : placeInBbox(bbox, 0.94 - t * 0.28, 0.88 - t * 0.28))
    : (isRed
      ? placeInBbox(bbox, 0.10 + t * 0.28, 0.28 + (index % 2) * 0.08)
      : placeInBbox(bbox, 0.62 + t * 0.28, 0.52 + (index % 2) * 0.08));
  const heading = layout === 'strike'
    ? (isRed ? 45 + index * 5 : 220 + index * 8)
    : (isRed ? 90 : 270);
  const model = airframe;
  // 固定翼长机作为「旗舰自由机」：独立航线巡逻，不参与旋翼编队，
  // 避免固定翼+旋翼混编导致队形命令对主编队无效（见 search_patrol 的混编独立航带策略）。
  const isFlagshipFixedWing = airframe === 'fixed_wing';
  const effectiveRole: 'leader' | 'wingman' | 'free' = isFlagshipFixedWing ? 'free' : role;
  const effectiveFormationId = isFlagshipFixedWing ? '' : (isRed ? 'red_a' : 'blue_a');
  return {
    id,
    name: id,
    coalition,
    model,
    position: {
      longitude: pos.lon,
      latitude: pos.lat,
      altitude: SEARCH_PATROL_ALTITUDE_M,
    },
    heading,
    speed: getAirframeCruiseSpeedMps(model),
    missiles: 0,
    aircraftType: model,
    formationRole: effectiveRole,
    formationId: effectiveFormationId,
    datalinkType: 'standard',
    autonomyLevel: 4,
    deploymentMode: 'simulation',
  };
}

/** Build a red/blue fleet of the given sizes inside the operational bbox. blueCount may be 0. */
export function buildFleetAircraft(
  bbox: OperationalBbox,
  redCount: number,
  blueCount: number,
  layout: 'search' | 'strike' = 'search',
): AircraftInfo[] {
  const safeRed = Math.max(1, redCount);
  const safeBlue = Math.max(0, blueCount);
  const red = Array.from({ length: safeRed }, (_, index) =>
    searchAircraft(
      'Red',
      index,
      bbox,
      index === 0 ? 'leader' : 'wingman',
      defaultPresetAirframe(index),
      { layout, sideCount: safeRed },
    ),
  );
  const blue = Array.from({ length: safeBlue }, (_, index) =>
    searchAircraft(
      'Blue',
      index,
      bbox,
      index === 0 ? 'leader' : 'wingman',
      defaultPresetAirframe(index),
      { layout, sideCount: safeBlue },
    ),
  );
  return [...red, ...blue];
}

/** 默认兵力：红蓝各 1 固+11 旋。 */
export function buildSearchFleetAircraft(bbox: OperationalBbox): AircraftInfo[] {
  return buildFleetAircraft(bbox, SEARCH_FLEET_RED, SEARCH_FLEET_BLUE);
}

/** 避障：默认与搜索相同兵力；蓝方可为 0（仅静态威胁）或 ≥1（动态躲避）。 */
export function buildAvoidanceFleetAircraft(bbox: OperationalBbox): AircraftInfo[] {
  return buildFleetAircraft(bbox, SEARCH_FLEET_RED, SEARCH_FLEET_BLUE);
}

/** 对抗打击：红方为我方打击编队，蓝方为敌方目标；对角远距侧接，避免对头贴脸。 */
export function buildTrackStrikeFleetAircraft(bbox: OperationalBbox): AircraftInfo[] {
  return buildFleetAircraft(bbox, TRACK_STRIKE_FLEET_RED, TRACK_STRIKE_FLEET_BLUE, 'strike').map((aircraft) => ({
    ...aircraft,
    missiles: aircraft.coalition === 'Red' ? 2 : 0,
    // Search/patrol first — ATTACK only after identify + engage gate.
    assignedTask: aircraft.coalition === 'Red' ? 'PATROL' : undefined,
  }));
}

/** 搜索/追踪预设任务下新增一架飞机（索引从 0 起；默认旋翼僚机）。 */
export function createPresetFleetAircraft(
  coalition: 'Red' | 'Blue',
  index: number,
  bbox: OperationalBbox,
  airframe: 'fixed_wing' | 'rotary_wing' = defaultPresetAirframe(index),
  layout: 'search' | 'strike' = 'search',
): AircraftInfo {
  return searchAircraft(coalition, index, bbox, index === 0 ? 'leader' : 'wingman', airframe, {
    layout,
    sideCount: index + 1,
  });
}

export function defaultSearchRedGanttIds(): string[] {
  return [...SEARCH_RED_AIRCRAFT_IDS];
}
