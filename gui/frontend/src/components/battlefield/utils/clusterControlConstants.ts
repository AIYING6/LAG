import type {
  ClusterDecisionMode,
  ClusterExecutionMode,
  ClusterOpponentBehavior,
  ClusterPresetMissionType,
  ClusterSearchRouteMode,
  ClusterStrikeTrackingAlgorithm,
} from '@/types/clusterControl';

export const CLUSTER_PRESET_MISSION_OPTIONS: Array<{ value: ClusterPresetMissionType; label: string }> = [
  { value: 'search', label: '搜索' },
  { value: 'cluster_avoidance', label: '追踪避障' },
  { value: 'track_strike', label: '对抗打击' },
];

export const CLUSTER_DECISION_MODE_OPTIONS: Array<{ value: ClusterDecisionMode; label: string; hint: string }> = [
  { value: 'open_loop', label: '开环', hint: '指令直接下发执行，无反馈修正' },
  { value: 'software_closed', label: '闭环', hint: '软件自动感知—决策—执行' },
  { value: 'human_in_loop', label: '人在回路', hint: '打击等敏感指令需人工批准' },
];
export const CLUSTER_PRESET_DEFAULTS: Record<
  ClusterPresetMissionType,
  { formation: string; redFormation: string; executionMode: ClusterExecutionMode; decisionMode: ClusterDecisionMode }
> = {
  search: { formation: 'line', redFormation: 'line', executionMode: 'algorithm', decisionMode: 'software_closed' },
  cluster_avoidance: { formation: 'diamond', redFormation: 'line', executionMode: 'algorithm', decisionMode: 'software_closed' },
  track_strike: { formation: 'diamond', redFormation: 'diamond', executionMode: 'hybrid', decisionMode: 'software_closed' },
};
/** Backend requires formation spacing >= 50 m. */
export const MIN_CLUSTER_FORMATION_SPACING_M = 50;
/**
 * Default inter-aircraft spacing for cluster formation plans (meters).
 * Keep large enough to be visible on the ~10 km operational map (50 m reads as stacked).
 */
export const DEFAULT_CLUSTER_FORMATION_SPACING_M = 400;

export const CLUSTER_FORMATION_TYPE_OPTIONS = [
  { value: 'line', label: '线形', hint: '横向展开，适合区域搜索与广域巡逻' },
  { value: 'column', label: '纵队', hint: '前后跟随，适合狭窄通道' },
  { value: 'diamond', label: '菱形', hint: '前尖+左右+后尖，四边菱形全向警戒' },
  { value: 'square', label: '方形', hint: '矩形网格展开，适合区域覆盖与协同占位' },
] as const;

export const FORMATION_TYPE_LABELS: Record<string, string> = Object.fromEntries(
  CLUSTER_FORMATION_TYPE_OPTIONS.map((o) => [o.value, o.label]),
);

/** Human-readable label for backend/sim formation type strings. */
export function formatFormationTypeLabel(type: string): string {
  if (!type) return '—';
  return FORMATION_TYPE_LABELS[type] ?? ({
    combat_spread: '展开',
    line_abreast: '线形',
    line_astern: '纵队',
    spread: '散开',
    trail: '尾随',
    wedge: '楔形',
    echelon: '梯队',
    echelon_left: '左梯队',
    echelon_right: '右梯队',
    finger_four: '四指',
    box: '方形',
  } as Record<string, string>)[type] ?? type;
}

export const CLUSTER_PRESET_LABELS: Record<ClusterPresetMissionType, string> = {
  search: '搜索',
  cluster_avoidance: '追踪避障',
  track_strike: '对抗打击',
};

/** 红方为我方、蓝方为敌方的集群预设（搜索 / 避障 / 对抗打击） */
export function isRedFriendlyClusterPreset(preset: ClusterPresetMissionType): boolean {
  return (
    preset === 'search'
    || preset === 'cluster_avoidance'
    || preset === 'track_strike'
  );
}

/** 搜索/避障/对抗打击预设：红方为我方；默认均可配红蓝数量（避障允许蓝方为 0） */
export function isPresetFleetClusterMission(preset: ClusterPresetMissionType): boolean {
  return isRedFriendlyClusterPreset(preset);
}

export const CLUSTER_DECISION_LABELS: Record<ClusterDecisionMode, string> = {
  open_loop: '开环',
  software_closed: '闭环',
  human_in_loop: '人在回路',
};

export const CLUSTER_SEARCH_ROUTE_OPTIONS: Array<{
  value: ClusterSearchRouteMode;
  label: string;
  hint: string;
}> = [
  { value: 'lawnmower', label: 'BCP', hint: 'Boustrophedon Coverage Path：Z 字形往返扫描，覆盖均匀' },
  { value: 'parallel', label: 'PTS', hint: 'Parallel Track Search：平行航道同向扫描，适合条带区域' },
  { value: 'expanding_square', label: 'ESS', hint: 'Expanding Square Search：由中心向外扩展方形，适合定点搜索' },
];
export const CLUSTER_STRIKE_TRACKING_OPTIONS: Array<{
  value: ClusterStrikeTrackingAlgorithm;
  label: string;
  hint: string;
}> = [
  { value: 'lead_pursuit', label: 'LP', hint: 'Lead Pursuit：预测目标提前点拦截' },
  { value: 'proportional_nav', label: 'PN', hint: 'Proportional Navigation：视线角速率闭合' },
  { value: 'pure_pursuit', label: 'PP', hint: 'Pure Pursuit：直接飞向当前目标位置' },
];
