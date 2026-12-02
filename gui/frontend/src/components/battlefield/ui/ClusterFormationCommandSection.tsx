import { useEffect, useMemo, useState } from 'react';
import { ChevronDown, Combine, Shuffle, Split } from 'lucide-react';

import { ClusterFormationChangePanel } from '@/components/battlefield/ui/ClusterFormationChangePanel';
import ClusterFormationReorganizePanel from '@/components/battlefield/ui/ClusterFormationReorganizePanel';
import { clusterSidebarUi as ui } from '@/components/battlefield/utils/clusterSidebarStyles';
import {
  MIN_SOURCE_MEMBERS_TO_SPLIT,
  filterFriendlySubFormations,
  type FriendlyCoalition,
} from '@/utils/clusterFormationUtils';
import type {
  ClusterFormationExtractRequest,
  ClusterFormationMergeRequest,
  SubFormationInfo,
} from '@/types/clusterControl';
import type { AircraftInfo } from '@/types/scenarioConfig';

type FormationCommandMode = 'change' | 'split' | 'merge' | null;

export type ClusterFormationCommandSectionProps = {
  subFormations: SubFormationInfo[];
  formationType: string;
  friendlyCoalition: FriendlyCoalition;
  aircrafts: AircraftInfo[];
  commandBusy: boolean;
  /** 开环模式下编队由自主策略控制，手动编队命令会被锁定（与态势适应面板一致）。 */
  formationLocked?: boolean;
  onFormationChange: (type: string, formationId?: string | null) => void;
  onExtractFormation: (payload: ClusterFormationExtractRequest) => void;
  onMergeFormations: (payload: ClusterFormationMergeRequest) => void;
};

export function ClusterFormationCommandSection({
  subFormations,
  formationType,
  friendlyCoalition,
  aircrafts,
  commandBusy,
  formationLocked = false,
  onFormationChange,
  onExtractFormation,
  onMergeFormations,
}: ClusterFormationCommandSectionProps) {
  const [open, setOpen] = useState(true);
  const [formationCommandMode, setFormationCommandMode] = useState<FormationCommandMode>(null);
  const [changeTargetFormationId, setChangeTargetFormationId] = useState<string | null>(null);

  const friendlySubFormations = useMemo(
    () => filterFriendlySubFormations(subFormations, aircrafts, friendlyCoalition),
    [subFormations, aircrafts, friendlyCoalition],
  );

  useEffect(() => {
    // 仅在打开「变换」面板时重置为「全部编队」，避免跟随仿真同步的数据更新
    // 把用户刚选中的目标编队清掉。
    setChangeTargetFormationId(null);
  }, [formationCommandMode]);

  const canReorganizeFormations = useMemo(
    () => friendlySubFormations.length >= 2
      || friendlySubFormations.some((sub) => sub.member_ids.length >= MIN_SOURCE_MEMBERS_TO_SPLIT),
    [friendlySubFormations],
  );

  const canSplitFormations = useMemo(
    () => friendlySubFormations.some((sub) => sub.member_ids.length >= MIN_SOURCE_MEMBERS_TO_SPLIT),
    [friendlySubFormations],
  );
  const canMergeFormations = friendlySubFormations.length >= 2;

  const friendlyAircraftLabels = useMemo(
    () => aircrafts
      .filter((a) => a.coalition === friendlyCoalition)
      .map((a) => ({ id: a.id, name: a.name })),
    [aircrafts, friendlyCoalition],
  );

  return (
    <div className={ui.commandPanel}>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className={ui.commandPanelHeader}
      >
        <span className={ui.commandPanelTitle}>编队命令</span>
        <ChevronDown
          className={`h-3 w-3 shrink-0 text-slate-600 transition-transform duration-200 ${open ? 'rotate-180' : ''}`}
        />
      </button>
      {open && (
        <div className={ui.commandPanelBody}>
          {friendlySubFormations.length === 0 ? (
            <p className={`${ui.hint} py-0.5`}>等待仿真同步…</p>
          ) : (
            <>
              {formationLocked && (
                <p className={`${ui.hint} mb-1 py-0.5 text-amber-300/80`}>
                  编队锁定（由自主策略控制，手动编队命令无效）
                </p>
              )}
              <div className={ui.tileGrid}>
                <button
                  type="button"
                  disabled={commandBusy || formationLocked}
                  onClick={() => {
                    setFormationCommandMode((prev) => (prev === 'change' ? null : 'change'));
                  }}
                  className={`${ui.tile} ${
                    formationCommandMode === 'change' ? ui.tileSelected : ui.tileIdle
                  } ${!canReorganizeFormations ? 'col-span-3' : ''}`}
                >
                  <Shuffle className={ui.tileIcon} strokeWidth={1.75} />
                  <span>变换</span>
                </button>

                {canReorganizeFormations && (
                  <>
                    <button
                      type="button"
                      disabled={commandBusy || formationLocked || !canSplitFormations}
                      onClick={() => {
                        setFormationCommandMode((prev) => (prev === 'split' ? null : 'split'));
                      }}
                      className={`${ui.tile} ${
                        formationCommandMode === 'split' ? ui.tileSelected : ui.tileIdle
                      } ${!canSplitFormations || formationLocked ? ui.tileDisabled : ''}`}
                    >
                      <Split className={ui.tileIcon} strokeWidth={1.75} />
                      <span>拆分</span>
                    </button>
                    <button
                      type="button"
                      disabled={commandBusy || formationLocked || !canMergeFormations}
                      onClick={() => {
                        setFormationCommandMode((prev) => (prev === 'merge' ? null : 'merge'));
                      }}
                      className={`${ui.tile} ${
                        formationCommandMode === 'merge' ? ui.tileSelected : ui.tileIdle
                      } ${!canMergeFormations || formationLocked ? ui.tileDisabled : ''}`}
                    >
                      <Combine className={ui.tileIcon} strokeWidth={1.75} />
                      <span>组合</span>
                    </button>
                  </>
                )}
              </div>

              {formationCommandMode === 'change' && (
                <ClusterFormationChangePanel
                  subFormations={friendlySubFormations}
                  formationType={formationType}
                  targetFormationId={changeTargetFormationId}
                  onTargetFormationIdChange={setChangeTargetFormationId}
                  commandBusy={commandBusy}
                  formationLocked={formationLocked}
                  onClose={() => setFormationCommandMode(null)}
                  onApply={(type, formationId) => {
                    onFormationChange(type, formationId);
                    setFormationCommandMode(null);
                  }}
                />
              )}

              {canReorganizeFormations && (formationCommandMode === 'split' || formationCommandMode === 'merge') && (
                <ClusterFormationReorganizePanel
                  mode={formationCommandMode}
                  onModeClose={() => setFormationCommandMode(null)}
                  subFormations={friendlySubFormations}
                  friendlyCoalition={friendlyCoalition}
                  aircraftLabels={friendlyAircraftLabels}
                  commandBusy={commandBusy}
                  formationLocked={formationLocked}
                  onExtract={onExtractFormation}
                  onMerge={onMergeFormations}
                />
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

export default ClusterFormationCommandSection;
