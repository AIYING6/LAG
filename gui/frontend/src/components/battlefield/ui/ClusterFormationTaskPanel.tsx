import { useCallback, useMemo, useState } from 'react';
import {
  ChevronDown,
  Crown,
  Plus,
  Save,
} from 'lucide-react';

import {
  CLUSTER_FORMATION_TYPE_OPTIONS,
} from '@/components/battlefield/utils/clusterControlConstants';
import {
  ClusterFormationStorePanel,
  type FormationImportPayload,
} from '@/components/battlefield/ui/ClusterFormationStorePanel';
import type { FormationPlanInput } from '@/types/clusterControl';
import {
  createEmptyFormationPlan,
  resolveFriendlyCoalition,
  validateFormationsPlan,
} from '@/utils/clusterFormationUtils';
import type { AircraftInfo } from '@/types/scenarioConfig';
import type { ClusterPresetMissionType } from '@/types/clusterControl';
import { clusterSidebarUi as ui } from '@/components/battlefield/utils/clusterSidebarStyles';

type ClusterAircraftType = AircraftInfo;

function formationDisplayName(formationId: string, index: number): string {
  if (
    formationId === 'blue_main'
    || formationId === 'blue_a'
    || formationId === 'red_a'
    || formationId === 'red_main'
  ) return '主编队';
  if (formationId === 'blue_alpha') return '编队 Alpha';
  if (formationId === 'blue_bravo') return '编队 Bravo';
  if (formationId.startsWith('blue_')) return `编队 ${formationId.replace('blue_', '').toUpperCase()}`;
  if (formationId.startsWith('red_')) return `编队 ${formationId.replace('red_', '').toUpperCase()}`;
  return formationId || `编队 ${index + 1}`;
}

export type ClusterFormationTaskPanelProps = {
  aircrafts: ClusterAircraftType[];
  formationsPlan: FormationPlanInput[];
  onFormationsPlanChange: (plan: FormationPlanInput[]) => void;
  onApplyFormationImport?: (payload: FormationImportPayload) => void;
  defaultFormationType: string;
  presetMissionType: ClusterPresetMissionType;
  configLocked: boolean;
  fieldClass: string;
};

export function ClusterFormationTaskPanel({
  aircrafts,
  formationsPlan,
  onFormationsPlanChange,
  onApplyFormationImport,
  defaultFormationType,
  presetMissionType,
  configLocked,
  fieldClass,
}: ClusterFormationTaskPanelProps) {
  const friendlyCoalition = resolveFriendlyCoalition(presetMissionType);
  const aircraftById = useMemo(
    () => Object.fromEntries(aircrafts.map((a) => [a.id, a])),
    [aircrafts],
  );

  const validation = useMemo(
    () => validateFormationsPlan(formationsPlan, aircrafts, friendlyCoalition),
    [aircrafts, formationsPlan, friendlyCoalition],
  );

  const [expandedFormations, setExpandedFormations] = useState<Record<string, boolean>>({});
  const [storeOpen, setStoreOpen] = useState(false);

  const updatePlan = useCallback((next: FormationPlanInput[]) => {
    onFormationsPlanChange(next);
  }, [onFormationsPlanChange]);

  const toggleExpanded = useCallback((formationId: string) => {
    setExpandedFormations((prev) => ({ ...prev, [formationId]: !prev[formationId] }));
  }, []);

  const assignToFormation = useCallback((formationId: string, aircraftId: string) => {
    const next = formationsPlan.map((group) => {
      const member_ids = group.member_ids.filter((id) => id !== aircraftId);
      if (group.formation_id === formationId) {
        const merged = [...member_ids, aircraftId];
        let leader_id = group.leader_id;
        if (!leader_id || !merged.includes(leader_id)) leader_id = merged[0];
        return { ...group, member_ids: merged, leader_id };
      }
      return { ...group, member_ids };
    });
    updatePlan(next);
  }, [formationsPlan, updatePlan]);

  const removeFromFormation = useCallback((formationId: string, aircraftId: string) => {
    const next = formationsPlan.map((group) => {
      if (group.formation_id !== formationId) return group;
      const member_ids = group.member_ids.filter((id) => id !== aircraftId);
      let leader_id = group.leader_id;
      if (!member_ids.includes(leader_id ?? '')) leader_id = member_ids[0];
      return { ...group, member_ids, leader_id };
    });
    updatePlan(next);
  }, [formationsPlan, updatePlan]);

  const setLeader = useCallback((formationId: string, leaderId: string) => {
    updatePlan(formationsPlan.map((g) => (
      g.formation_id === formationId ? { ...g, leader_id: leaderId } : g
    )));
  }, [formationsPlan, updatePlan]);

  const setFormationType = useCallback((formationId: string, formation_type: string) => {
    updatePlan(formationsPlan.map((g) => (
      g.formation_id === formationId ? { ...g, formation_type } : g
    )));
  }, [formationsPlan, updatePlan]);

  const addFormation = useCallback(() => {
    const next = [...formationsPlan, createEmptyFormationPlan(formationsPlan, defaultFormationType, friendlyCoalition)];
    updatePlan(next);
    const created = next[next.length - 1];
    setExpandedFormations((prev) => ({ ...prev, [created.formation_id]: true }));
  }, [defaultFormationType, formationsPlan, friendlyCoalition, updatePlan]);

  const removeFormation = useCallback((formationId: string) => {
    if (formationsPlan.length <= 1) return;
    updatePlan(formationsPlan.filter((g) => g.formation_id !== formationId));
  }, [formationsPlan, updatePlan]);

  return (
    <div className={ui.stepBody}>
      {!configLocked && (
        <button
          type="button"
          onClick={addFormation}
          className={`${ui.btnBase} ${ui.btnSecondary} w-full gap-1.5 py-1.5 text-[10px]`}
        >
          <Plus className="h-3.5 w-3.5" /> 添加编队
        </button>
      )}

      <div className="space-y-2">
        {formationsPlan.map((group, index) => {
          const expanded = expandedFormations[group.formation_id] ?? index === 0;
          const members = group.member_ids
            .map((id) => aircraftById[id])
            .filter(Boolean) as ClusterAircraftType[];

          return (
            <div key={group.formation_id} className={`${ui.surface} overflow-hidden`}>
              <button
                type="button"
                onClick={() => toggleExpanded(group.formation_id)}
                className="flex w-full items-center gap-2 px-2.5 py-2 text-left transition-colors hover:bg-slate-800/30"
              >
                <ChevronDown
                  className={`h-3.5 w-3.5 shrink-0 text-slate-500 transition-transform duration-200 ${expanded ? 'rotate-180' : ''}`}
                />
                <span className="min-w-0 flex-1 text-[11px] font-medium tracking-tight text-slate-200">
                  {formationDisplayName(group.formation_id, index)}
                </span>
                {!configLocked && formationsPlan.length > 1 && (
                  <span
                    role="button"
                    tabIndex={0}
                    onClick={(e) => { e.stopPropagation(); removeFormation(group.formation_id); }}
                    onKeyDown={(e) => { if (e.key === 'Enter') removeFormation(group.formation_id); }}
                    className="shrink-0 text-[10px] text-slate-500 transition-colors hover:text-rose-400"
                  >
                    删除
                  </span>
                )}
              </button>

              {expanded && (
                <div className="space-y-2 border-t border-slate-700/25 px-2.5 pb-2.5 pt-2">
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className={ui.label}>队形</label>
                      <select
                        value={group.formation_type}
                        disabled={configLocked}
                        onChange={(e) => setFormationType(group.formation_id, e.target.value)}
                        className={`${fieldClass} mt-1 disabled:opacity-50`}
                      >
                        {CLUSTER_FORMATION_TYPE_OPTIONS.map((o) => (
                          <option key={o.value} value={o.value}>{o.label}</option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className={ui.label}>长机</label>
                      <select
                        value={group.leader_id ?? ''}
                        disabled={configLocked || members.length === 0}
                        onChange={(e) => setLeader(group.formation_id, e.target.value)}
                        className={`${fieldClass} mt-1 disabled:opacity-50`}
                      >
                        {members.map((a) => (
                          <option key={a.id} value={a.id}>{a.id}</option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {members.length > 0 ? (
                    <div className={`max-h-32 overflow-y-auto rounded-md bg-slate-950/25 px-1 ${ui.listDivide}`}>
                      {members.map((aircraft) => {
                        const isLeader = aircraft.id === group.leader_id;
                        return (
                          <div
                            key={aircraft.id}
                            className="flex items-center gap-2 rounded-md px-1 py-1 transition-colors hover:bg-slate-800/25"
                          >
                            <div className="flex min-w-0 flex-1 items-center gap-1.5">
                              {isLeader && <Crown className="h-3 w-3 shrink-0 text-amber-400/90" />}
                              <span className="truncate font-mono text-[10px] text-slate-200">{aircraft.id}</span>
                            </div>
                            <span className={isLeader ? ui.roleLeader : ui.roleWingman}>
                              {isLeader ? '长机' : '僚机'}
                            </span>
                            {!configLocked && !isLeader && (
                              <button
                                type="button"
                                title="移出编队"
                                onClick={() => removeFromFormation(group.formation_id, aircraft.id)}
                                className="shrink-0 rounded p-0.5 text-slate-500 transition-colors hover:bg-rose-500/10 hover:text-rose-400"
                              >
                                ×
                              </button>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="py-1 text-center text-[10px] text-slate-600">选择长机后，从下方添加僚机</p>
                  )}

                  {!configLocked && validation.unassignedIds.length > 0 && (
                    <div>
                      <label className={ui.label}>添加僚机</label>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {validation.unassignedIds.map((uid) => (
                          <button
                            key={uid}
                            type="button"
                            onClick={() => assignToFormation(group.formation_id, uid)}
                            className={ui.chip}
                          >
                            + {uid}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {!configLocked && validation.unassignedIds.length > 0 && (
        <div className={`${ui.surface} px-2.5 py-2`}>
          <div className={ui.label}>
            待编入
            <span className="ml-1.5 tabular-nums text-slate-600">{validation.unassignedIds.length}</span>
          </div>
          <p className="mt-1 font-mono text-[10px] leading-relaxed text-slate-500">
            {validation.unassignedIds.join(' · ')}
          </p>
        </div>
      )}

      <button
        type="button"
        onClick={() => setStoreOpen((prev) => !prev)}
        className={`${ui.btnBase} ${storeOpen ? ui.btnPrimary : ui.btnSecondary} w-full gap-1.5 py-1.5 text-[10px]`}
      >
        <Save className="h-3.5 w-3.5" /> 队形存储
      </button>

      {storeOpen && (
        <ClusterFormationStorePanel
          formationsPlan={formationsPlan}
          aircrafts={aircrafts}
          configLocked={configLocked}
          onApplyImport={configLocked ? undefined : onApplyFormationImport}
        />
      )}
    </div>
  );
}

export { validateFormationsPlan };
