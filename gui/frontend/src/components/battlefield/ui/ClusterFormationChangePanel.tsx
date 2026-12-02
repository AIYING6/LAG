import {
  AlignHorizontalJustifyCenter,
  AlignVerticalJustifyCenter,
  Diamond,
  Shuffle,
  Square,
} from 'lucide-react';

import {
  CLUSTER_FORMATION_TYPE_OPTIONS,
  FORMATION_TYPE_LABELS,
} from '@/components/battlefield/utils/clusterControlConstants';
import { clusterSidebarUi as ui } from '@/components/battlefield/utils/clusterSidebarStyles';
import {
  FormationCommandSection,
  FormationCommandSheet,
  FormationOptionChip,
  FormationOptionRow,
} from '@/components/battlefield/ui/ClusterFormationCommandSheet';
import type { SubFormationInfo } from '@/types/clusterControl';

const FORMATION_TYPE_BUTTONS = [
  { value: 'line', label: '线形', icon: AlignHorizontalJustifyCenter },
  { value: 'column', label: '纵队', icon: AlignVerticalJustifyCenter },
  { value: 'diamond', label: '菱形', icon: Diamond },
  { value: 'square', label: '方形', icon: Square },
] as const;

export type ClusterFormationChangePanelProps = {
  subFormations: SubFormationInfo[];
  formationType: string;
  targetFormationId: string | null;
  onTargetFormationIdChange: (id: string | null) => void;
  commandBusy: boolean;
  formationLocked?: boolean;
  onClose: () => void;
  onApply: (type: string, formationId: string | null) => void;
};

export function ClusterFormationChangePanel({
  subFormations,
  formationType,
  targetFormationId,
  onTargetFormationIdChange,
  commandBusy,
  formationLocked = false,
  onClose,
  onApply,
}: ClusterFormationChangePanelProps) {
  return (
    <FormationCommandSheet title="编队变换" icon={Shuffle} onClose={onClose}>
      {formationLocked && (
        <p className="mb-1 text-[9px] text-amber-300/80">
          编队已锁定，选择编队与变换均不生效
        </p>
      )}
      <FormationCommandSection label="目标编队">
        <FormationOptionRow>
          {subFormations.length > 1 && (
            <FormationOptionChip
              active={targetFormationId === null}
              disabled={formationLocked}
              onClick={() => onTargetFormationIdChange(null)}
            >
              全部编队
            </FormationOptionChip>
          )}
          {subFormations.map((sub) => (
            <FormationOptionChip
              key={sub.sub_id}
              active={targetFormationId === sub.sub_id}
              disabled={formationLocked}
              onClick={() => onTargetFormationIdChange(sub.sub_id)}
            >
              {sub.sub_id}
              <span className="ml-1 opacity-45">{sub.member_ids.length}架</span>
            </FormationOptionChip>
          ))}
        </FormationOptionRow>
      </FormationCommandSection>

      <FormationCommandSection label="队形">
        <div className="grid grid-cols-2 gap-1">
          {FORMATION_TYPE_BUTTONS.map(({ value, label, icon: Icon }) => {
            const selected = formationType === value;
            return (
              <button
                key={value}
                type="button"
                title={CLUSTER_FORMATION_TYPE_OPTIONS.find((o) => o.value === value)?.hint}
                disabled={commandBusy || formationLocked}
                onClick={() => onApply(value, targetFormationId)}
                className={`${ui.tile} ${selected ? ui.tileSelected : ui.tileIdle}`}
              >
                <Icon className={ui.tileIcon} strokeWidth={1.75} />
                <span>{label}</span>
              </button>
            );
          })}
        </div>
        <p className="text-center text-[9px] text-slate-600">
          当前 · {FORMATION_TYPE_LABELS[formationType] ?? formationType}
        </p>
      </FormationCommandSection>
    </FormationCommandSheet>
  );
}
