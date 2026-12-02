import type { FormationPlanInput } from '@/types/clusterControl';
import type { AircraftInfo } from '@/types/scenarioConfig';
import {
  DEFAULT_CLUSTER_FORMATION_SPACING_M,
  MIN_CLUSTER_FORMATION_SPACING_M,
} from '@/components/battlefield/utils/clusterControlConstants';
import { isRedFriendlyClusterPreset } from '@/components/battlefield/utils/clusterControlConstants';
import type { ClusterPresetMissionType } from '@/types/clusterControl';

type ClusterAircraftType = AircraftInfo;
export type FriendlyCoalition = 'Blue' | 'Red';

export function resolveFriendlyCoalition(presetMissionType: ClusterPresetMissionType): FriendlyCoalition {
  return isRedFriendlyClusterPreset(presetMissionType) ? 'Red' : 'Blue';
}

export function defaultFormationIdForCoalition(coalition: FriendlyCoalition): string {
  return coalition === 'Red' ? 'red_a' : 'blue_a';
}

export function formationIdPrefixForCoalition(coalition: FriendlyCoalition): string {
  return coalition === 'Red' ? 'red' : 'blue';
}

/** 编队命令（变换/拆分/组合）仅展示友方编队。 */
export function filterFriendlySubFormations<T extends { sub_id: string; member_ids: string[] }>(
  subFormations: T[],
  aircrafts: Array<{ id: string; coalition?: string | null }>,
  friendlyCoalition: FriendlyCoalition,
): T[] {
  const friendlyIds = new Set(
    aircrafts.filter((aircraft) => aircraft.coalition === friendlyCoalition).map((aircraft) => aircraft.id),
  );
  const prefix = formationIdPrefixForCoalition(friendlyCoalition);
  return subFormations.filter((sub) => {
    const members = sub.member_ids ?? [];
    if (members.length > 0) {
      return members.every((uid) => friendlyIds.has(uid));
    }
    const sid = sub.sub_id.toLowerCase();
    return sid === prefix || sid.startsWith(`${prefix}_`);
  });
}

export function clampFormationSpacingM(spacingM?: number): number {
  const value = spacingM ?? DEFAULT_CLUSTER_FORMATION_SPACING_M;
  return Math.max(MIN_CLUSTER_FORMATION_SPACING_M, value);
}

export const MIN_FORMATION_MEMBERS = 1;
/** Source formation must have at least this many aircraft to split (e.g. 1+1 solo). */
export const MIN_SOURCE_MEMBERS_TO_SPLIT = 2;

export interface FormationPlanValidation {
  valid: boolean;
  issues: string[];
  unassignedIds: string[];
  formationCount: number;
  assignedCount: number;
  friendlyCount: number;
  /** @deprecated use friendlyCount */
  blueCount: number;
}

export function validateFormationsPlan(
  plan: FormationPlanInput[],
  aircrafts: ClusterAircraftType[],
  friendlyCoalition: FriendlyCoalition = 'Blue',
): FormationPlanValidation {
  const friendlyLabel = friendlyCoalition === 'Red' ? '红方' : '蓝方';
  const friendlyIds = aircrafts.filter((a) => a.coalition === friendlyCoalition).map((a) => a.id);
  const issues: string[] = [];
  const assigned = new Set<string>();

  if (plan.length === 0) {
    issues.push(`至少配置一个${friendlyLabel}编队`);
  }

  plan.forEach((group, index) => {
    const label = group.formation_id || `编队${index + 1}`;
    if (group.member_ids.length === 0) {
      issues.push(`${label} 无成员`);
    }
    if (!group.leader_id || !group.member_ids.includes(group.leader_id)) {
      issues.push(`${label} 需指定长机`);
    }
    group.member_ids.forEach((uid) => {
      if (assigned.has(uid)) {
        issues.push(`飞机 ${uid} 被重复分配`);
      }
      assigned.add(uid);
      if (!friendlyIds.includes(uid)) {
        issues.push(`飞机 ${uid} 不存在于${friendlyLabel}列表`);
      }
    });
  });

  const unassignedIds = friendlyIds.filter((id) => !assigned.has(id));
  if (unassignedIds.length > 0) {
    issues.push(`${unassignedIds.length} 架${friendlyLabel}飞机未编入编队`);
  }

  return {
    valid: issues.length === 0,
    issues,
    unassignedIds,
    formationCount: plan.length,
    assignedCount: assigned.size,
    friendlyCount: friendlyIds.length,
    blueCount: friendlyIds.length,
  };
}

export function reconcileFormationsPlanWithFleet(
  plan: FormationPlanInput[],
  friendlyAircrafts: ClusterAircraftType[],
  defaultFormationType: string,
  friendlyCoalition: FriendlyCoalition = 'Blue',
): FormationPlanInput[] {
  const friendlyIds = new Set(friendlyAircrafts.map((a) => a.id));
  if (friendlyAircrafts.length === 0) return [];

  const defaultFormationId = defaultFormationIdForCoalition(friendlyCoalition);
  const leader = friendlyAircrafts.find((a) => a.formationRole === 'leader') ?? friendlyAircrafts[0];
  const allMemberIds = friendlyAircrafts.map((a) => a.id);

  if (plan.length === 0) {
    return [{
      formation_id: defaultFormationId,
      formation_type: defaultFormationType,
      member_ids: allMemberIds,
      leader_id: leader.id,
      spacing_m: DEFAULT_CLUSTER_FORMATION_SPACING_M,
    }];
  }

  const next = plan.map((group) => {
    const member_ids = group.member_ids.filter((id) => friendlyIds.has(id));
    const leader_id = member_ids.length === 0
      ? undefined
      : (group.leader_id && member_ids.includes(group.leader_id) ? group.leader_id : member_ids[0]);
    return {
      ...group,
      member_ids,
      leader_id,
      spacing_m: clampFormationSpacingM(group.spacing_m),
    };
  }).filter((group) => {
    if (group.member_ids.length > 0) return true;
    // Keep intentionally empty groups (e.g. user clicked "添加编队").
    // Drop groups that became empty only because every former member left the fleet.
    const original = plan.find((p) => p.formation_id === group.formation_id);
    return (original?.member_ids.length ?? 0) === 0;
  });

  if (next.length === 0) {
    return [{
      formation_id: defaultFormationId,
      formation_type: defaultFormationType,
      member_ids: allMemberIds,
      leader_id: leader.id,
      spacing_m: DEFAULT_CLUSTER_FORMATION_SPACING_M,
    }];
  }

  // Do not auto-reassign unassigned aircraft here. The formation editor lets users
  // remove wingmen (×) and create empty formations; auto-filling undoes those edits
  // via the fleet reconcile effect. Takeoff still requires a valid complete plan.
  return next;
}

export function buildFormationsPlanFromAircraft(
  aircrafts: ClusterAircraftType[],
  defaultFormationType: string,
  explicitPlan?: FormationPlanInput[],
): FormationPlanInput[] {
  if (explicitPlan && explicitPlan.length > 0) {
    return explicitPlan.map((group) => ({
      formation_id: group.formation_id,
      formation_type: group.formation_type || defaultFormationType,
      member_ids: [...group.member_ids],
      leader_id: group.leader_id,
      spacing_m: clampFormationSpacingM(group.spacing_m),
    }));
  }

  const fleet = aircrafts.filter((a) => a.coalition === 'Blue' || a.coalition === 'Red');
  const defaultFormationId = fleet[0]?.coalition === 'Red' ? 'red_main' : 'blue_main';
  const groups = new Map<string, ClusterAircraftType[]>();
  for (const aircraft of fleet) {
    // 旗舰自由机（固定翼）不参与编队：独立航线巡逻，避免与旋翼混编导致
    // 队形命令对其无效（见 search_patrol 的混编独立航带策略）。
    if (aircraft.formationRole === 'free' || !aircraft.formationId) continue;
    const fid = aircraft.formationId ?? defaultFormationId;
    if (!groups.has(fid)) groups.set(fid, []);
    groups.get(fid)!.push(aircraft);
  }

  return Array.from(groups.entries()).map(([formation_id, members]) => {
    const leader = members.find((m) => m.formationRole === 'leader') ?? members[0];
    const wingmen = members.filter((m) => m.id !== leader?.id);
    return {
      formation_id,
      formation_type: defaultFormationType,
      member_ids: leader ? [leader.id, ...wingmen.map((m) => m.id)] : members.map((m) => m.id),
      leader_id: leader?.id,
      spacing_m: DEFAULT_CLUSTER_FORMATION_SPACING_M,
    };
  });
}

export function createEmptyFormationPlan(
  existingPlans: FormationPlanInput[],
  defaultFormationType: string,
  friendlyCoalition: FriendlyCoalition = 'Blue',
): FormationPlanInput {
  const formation_id = suggestNewFormationId(
    existingPlans.map((p) => p.formation_id),
    friendlyCoalition,
  );
  return {
    formation_id,
    formation_type: defaultFormationType,
    member_ids: [],
    leader_id: undefined,
    spacing_m: DEFAULT_CLUSTER_FORMATION_SPACING_M,
  };
}

export function mergeFormationsToSingle(
  blueAircrafts: ClusterAircraftType[],
  formationType: string,
): FormationPlanInput[] {
  const ids = blueAircrafts.map((a) => a.id);
  const leader = blueAircrafts.find((a) => a.formationRole === 'leader') ?? blueAircrafts[0];
  return [{
    formation_id: 'blue_main',
    formation_type: formationType,
    member_ids: ids,
    leader_id: leader?.id,
    spacing_m: DEFAULT_CLUSTER_FORMATION_SPACING_M,
  }];
}

export function syncAircraftFormationIds(
  aircrafts: ClusterAircraftType[],
  plans: FormationPlanInput[],
  friendlyCoalition: FriendlyCoalition = 'Blue',
): ClusterAircraftType[] {
  const assignment = new Map<string, { formationId: string; role: ClusterAircraftType['formationRole'] }>();
  for (const plan of plans) {
    for (const uid of plan.member_ids) {
      assignment.set(uid, {
        formationId: plan.formation_id,
        role: uid === plan.leader_id ? 'leader' : 'wingman',
      });
    }
  }
  return aircrafts.map((aircraft) => {
    if (aircraft.coalition !== friendlyCoalition) return aircraft;
    const mapped = assignment.get(aircraft.id);
    if (!mapped) {
      return { ...aircraft, formationRole: 'free' as const, formationId: undefined };
    }
    return {
      ...aircraft,
      formationId: mapped.formationId,
      formationRole: mapped.role,
    };
  });
}

export function suggestDefaultTaskForPreset(
  presetMissionType: string,
  coalition: 'Blue' | 'Red',
): string {
  if (presetMissionType === 'search') {
    return coalition === 'Red' ? 'SEARCH' : '';
  }
  if (presetMissionType === 'track_strike') {
    return coalition === 'Red' || coalition === 'Blue' ? 'ATTACK' : '';
  }
  if (presetMissionType === 'cluster_avoidance') {
    return coalition === 'Red' ? 'PATROL' : '';
  }
  if (coalition === 'Red') return '';
  return 'PATROL';
}

export function dedupeMemberIds(memberIds: string[]): string[] {
  const seen = new Set<string>();
  const ordered: string[] = [];
  for (const uid of memberIds) {
    if (!uid || seen.has(uid)) continue;
    seen.add(uid);
    ordered.push(uid);
  }
  return ordered;
}

export function normalizeSubFormation<T extends { member_ids: string[]; leader_id?: string | null }>(
  sub: T,
): T {
  const member_ids = dedupeMemberIds(sub.member_ids ?? []);
  const leader_id = sub.leader_id && member_ids.includes(sub.leader_id)
    ? sub.leader_id
    : (member_ids[0] ?? null);
  return { ...sub, member_ids, leader_id };
}

export function suggestNewFormationId(
  existingIds: string[],
  friendlyCoalition: FriendlyCoalition = 'Blue',
): string {
  const prefix = formationIdPrefixForCoalition(friendlyCoalition);
  const letters = 'abcdefghijklmnopqrstuvwxyz'.split('');
  for (const letter of letters) {
    const id = `${prefix}_${letter}`;
    if (!existingIds.includes(id)) return id;
  }
  let index = 1;
  while (existingIds.includes(`${prefix}_${index}`)) {
    index += 1;
  }
  return `${prefix}_${index}`;
}

export function validateExtractSelection(
  sourceMemberCount: number,
  extractIds: string[],
): { valid: boolean; message?: string } {
  if (sourceMemberCount < MIN_SOURCE_MEMBERS_TO_SPLIT) {
    return { valid: false, message: `源编队至少 ${MIN_SOURCE_MEMBERS_TO_SPLIT} 架才可拆分` };
  }
  if (extractIds.length < MIN_FORMATION_MEMBERS) {
    return { valid: false, message: '至少选择1架飞机拆出' };
  }
  if (sourceMemberCount - extractIds.length < MIN_FORMATION_MEMBERS) {
    return { valid: false, message: '源编队至少保留1架飞机' };
  }
  return { valid: true };
}

export function subFormationsToPlan(
  subs: Array<{ sub_id: string; formation_type: string; member_ids: string[]; leader_id?: string | null }>,
): FormationPlanInput[] {
  return subs.map((sub) => ({
    formation_id: sub.sub_id,
    formation_type: sub.formation_type,
    member_ids: [...sub.member_ids],
    leader_id: sub.leader_id ?? sub.member_ids[0],
    spacing_m: DEFAULT_CLUSTER_FORMATION_SPACING_M,
  }));
}

export function formationsPlanToSubFormations(
  plan: FormationPlanInput[],
): Array<{ sub_id: string; formation_type: string; member_ids: string[]; leader_id?: string | null }> {
  return plan.map((group) => ({
    sub_id: group.formation_id,
    formation_type: group.formation_type,
    member_ids: [...group.member_ids],
    leader_id: group.leader_id ?? group.member_ids[0] ?? null,
  }));
}

/** Relative wingman slot in meters (forward +, right +), aligned with JSBSim Formation. */
export function getFormationRelativeOffsetMeters(
  wingmanIndex: number,
  formationType: string,
  spacingM: number = DEFAULT_CLUSTER_FORMATION_SPACING_M,
): { forwardM: number; rightM: number } {
  const spacing = spacingM;
  const type = (formationType || 'line').toLowerCase().replace(/-/g, '_');

  if (type === 'column' || type === 'line_astern' || type === 'astern' || type === 'trail') {
    return { forwardM: -(wingmanIndex + 1) * spacing, rightM: 0 };
  }
  if (type === 'line' || type === 'line_abreast' || type === 'abreast') {
    const sideIndex = Math.floor(wingmanIndex / 2) + 1;
    const side = wingmanIndex % 2 === 0 ? -1 : 1;
    return { forwardM: 0, rightM: side * sideIndex * spacing };
  }
  if (type === 'diamond') {
    // Four-vertex diamond: leader (front) + left + right + trail (not a wedge/triangle).
    const diamondSlots = [
      { forwardM: -spacing, rightM: -spacing },
      { forwardM: -spacing, rightM: spacing },
      { forwardM: -2 * spacing, rightM: 0 },
    ];
    if (wingmanIndex < diamondSlots.length) {
      return diamondSlots[wingmanIndex];
    }
    const extra = wingmanIndex - 2;
    const side = extra % 2 === 0 ? -1 : 1;
    const rank = Math.floor(extra / 2) + 2;
    return { forwardM: -rank * spacing, rightM: side * spacing };
  }
  if (type === 'square' || type === 'box') {
    // 2-column box/square grid; fleet index 0 is leader at (0,0).
    const fleetIndex = wingmanIndex + 1;
    const row = Math.floor(fleetIndex / 2);
    const col = fleetIndex % 2;
    return { forwardM: -row * spacing, rightM: col * spacing };
  }
  if (type === 'echelon_left') {
    const rank = wingmanIndex + 1;
    return { forwardM: -rank * spacing * 0.7, rightM: -rank * spacing * 0.7 };
  }
  if (type === 'echelon' || type === 'echelon_right') {
    const rank = wingmanIndex + 1;
    return { forwardM: -rank * spacing * 0.7, rightM: rank * spacing * 0.7 };
  }
  // Legacy wedge / combat_spread fallback.
  const side = wingmanIndex % 2 === 0 ? -1 : 1;
  const rank = Math.floor(wingmanIndex / 2) + 1;
  return { forwardM: -rank * spacing, rightM: side * rank * spacing };
}

export function offsetLatLonByMeters(
  lat: number,
  lon: number,
  headingDeg: number,
  forwardM: number,
  rightM: number,
): { lat: number; lon: number } {
  const h = (headingDeg * Math.PI) / 180;
  const northM = forwardM * Math.cos(h) - rightM * Math.sin(h);
  const eastM = forwardM * Math.sin(h) + rightM * Math.cos(h);
  const dLat = northM / 111320;
  const lonScale = 111320 * Math.cos((lat * Math.PI) / 180);
  const dLon = lonScale > 1 ? eastM / lonScale : 0;
  return { lat: lat + dLat, lon: lon + dLon };
}

export function buildFormationMeterOffsets(
  count: number,
  formationType: string,
  spacingM: number = DEFAULT_CLUSTER_FORMATION_SPACING_M,
): Array<{ forwardM: number; rightM: number }> {
  const safeCount = Math.max(1, count);
  const offsets: Array<{ forwardM: number; rightM: number }> = [{ forwardM: 0, rightM: 0 }];
  for (let idx = 1; idx < safeCount; idx += 1) {
    offsets.push(getFormationRelativeOffsetMeters(idx - 1, formationType, spacingM));
  }
  return offsets;
}

export function applyPresetTasksToAircraft(
  aircrafts: ClusterAircraftType[],
  presetMissionType: string,
): ClusterAircraftType[] {
  return aircrafts.map((aircraft) => {
    if (aircraft.assignedTask) return aircraft;
    const task = suggestDefaultTaskForPreset(presetMissionType, aircraft.coalition);
    return task ? { ...aircraft, assignedTask: task } : aircraft;
  });
}
