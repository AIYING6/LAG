import { useEffect, useMemo, useState } from 'react';
import { Combine, Split } from 'lucide-react';

import {
  DEFAULT_CLUSTER_FORMATION_SPACING_M,
} from '@/components/battlefield/utils/clusterControlConstants';
import {
  MIN_SOURCE_MEMBERS_TO_SPLIT,
  dedupeMemberIds,
  suggestNewFormationId,
  validateExtractSelection,
  type FriendlyCoalition,
} from '@/utils/clusterFormationUtils';
import {
  FormationCommandSection,
  FormationCommandSheet,
  FormationConfirmButton,
  FormationOptionChip,
  FormationOptionRow,
} from '@/components/battlefield/ui/ClusterFormationCommandSheet';
import type {
  ClusterFormationExtractRequest,
  ClusterFormationMergeRequest,
  SubFormationInfo,
} from '@/types/clusterControl';

interface AircraftLabel {
  id: string;
  name: string;
}

export type ReorganizeMode = 'split' | 'merge';

interface ClusterFormationReorganizePanelProps {
  mode: ReorganizeMode;
  onModeClose: () => void;
  subFormations: SubFormationInfo[];
  friendlyCoalition: FriendlyCoalition;
  aircraftLabels: AircraftLabel[];
  commandBusy: boolean;
  formationLocked?: boolean;
  onExtract: (payload: ClusterFormationExtractRequest) => void;
  onMerge: (payload: ClusterFormationMergeRequest) => void;
}

export default function ClusterFormationReorganizePanel({
  mode,
  onModeClose,
  subFormations,
  friendlyCoalition,
  aircraftLabels,
  commandBusy,
  formationLocked = false,
  onExtract,
  onMerge,
}: ClusterFormationReorganizePanelProps) {
  const nameById = useMemo(
    () => new Map(aircraftLabels.map((item) => [item.id, item.name])),
    [aircraftLabels],
  );
  const formationIds = useMemo(() => subFormations.map((sub) => sub.sub_id), [subFormations]);
  const splittableFormations = useMemo(
    () => subFormations.filter(
      (sub) => dedupeMemberIds(sub.member_ids).length >= MIN_SOURCE_MEMBERS_TO_SPLIT,
    ),
    [subFormations],
  );

  const [sourceFormationId, setSourceFormationId] = useState('');
  const [extractIds, setExtractIds] = useState<string[]>([]);
  const [mergeFormationIds, setMergeFormationIds] = useState<string[]>([]);

  const sourceFormation = subFormations.find((sub) => sub.sub_id === sourceFormationId);
  const sourceMemberIds = useMemo(
    () => dedupeMemberIds(sourceFormation?.member_ids ?? []),
    [sourceFormation],
  );

  useEffect(() => {
    if (splittableFormations.length === 0) return;
    if (!sourceFormationId || !splittableFormations.some((sub) => sub.sub_id === sourceFormationId)) {
      setSourceFormationId(splittableFormations[0].sub_id);
    }
  }, [sourceFormationId, splittableFormations]);

  useEffect(() => {
    if (!sourceFormation) {
      setExtractIds([]);
      return;
    }
    setExtractIds((prev) => prev.filter((id) => sourceMemberIds.includes(id)));
  }, [sourceMemberIds]);

  useEffect(() => {
    setExtractIds([]);
    setMergeFormationIds([]);
  }, [mode]);

  const extractValidation = sourceFormation
    ? validateExtractSelection(sourceMemberIds.length, extractIds)
    : { valid: false, message: '请选择源编队' };

  const mergedMemberIds = useMemo(() => {
    const ids: string[] = [];
    for (const sub of subFormations) {
      if (!mergeFormationIds.includes(sub.sub_id)) continue;
      for (const uid of dedupeMemberIds(sub.member_ids)) {
        if (!ids.includes(uid)) ids.push(uid);
      }
    }
    return ids;
  }, [mergeFormationIds, subFormations]);

  const formatAircraftLabel = (uid: string) => nameById.get(uid) ?? uid;

  const toggleExtractId = (uid: string) => {
    setExtractIds((prev) => (prev.includes(uid) ? prev.filter((id) => id !== uid) : [...prev, uid]));
  };

  const toggleMergeFormation = (fid: string) => {
    setMergeFormationIds((prev) => (
      prev.includes(fid) ? prev.filter((id) => id !== fid) : [...prev, fid]
    ));
  };

  const handleExtract = () => {
    if (!sourceFormation || !extractValidation.valid || extractIds.length === 0) return;
    onExtract({
      source_formation_id: sourceFormationId,
      extract_member_ids: extractIds,
      new_formation_id: suggestNewFormationId(formationIds, friendlyCoalition),
      new_formation_type: sourceFormation.formation_type || 'line',
      new_leader_id: extractIds[0],
      spacing_m: DEFAULT_CLUSTER_FORMATION_SPACING_M,
    });
    onModeClose();
  };

  const handleMerge = () => {
    if (mergeFormationIds.length < 2) return;
    const primary = subFormations.find((sub) => sub.sub_id === mergeFormationIds[0]);
    onMerge({
      formation_ids: mergeFormationIds,
      formation_type: primary?.formation_type || 'line',
      leader_id: mergedMemberIds[0],
      new_formation_id: suggestNewFormationId(formationIds, friendlyCoalition),
      spacing_m: DEFAULT_CLUSTER_FORMATION_SPACING_M,
    });
    onModeClose();
  };

  if (mode === 'split' && sourceFormation) {
    return (
      <FormationCommandSheet title="编队拆分" icon={Split} onClose={onModeClose}>
        {formationLocked && (
          <p className="mb-1 text-[9px] text-amber-300/80">
            编队已锁定，拆分不生效
          </p>
        )}
        {splittableFormations.length > 1 && (
          <FormationCommandSection label="源编队">
            <FormationOptionRow>
              {splittableFormations.map((sub) => (
                <FormationOptionChip
                  key={sub.sub_id}
                  active={sourceFormationId === sub.sub_id}
                  disabled={formationLocked}
                  onClick={() => setSourceFormationId(sub.sub_id)}
                >
                  {sub.sub_id}
                  <span className="ml-1 opacity-45">{dedupeMemberIds(sub.member_ids).length}架</span>
                </FormationOptionChip>
              ))}
            </FormationOptionRow>
          </FormationCommandSection>
        )}

        <FormationCommandSection label="拆出飞机">
          <FormationOptionRow>
            {sourceMemberIds.map((uid) => (
              <FormationOptionChip
                key={uid}
                active={extractIds.includes(uid)}
                disabled={formationLocked}
                onClick={() => toggleExtractId(uid)}
              >
                {formatAircraftLabel(uid)}
              </FormationOptionChip>
            ))}
          </FormationOptionRow>
          {!extractValidation.valid && extractIds.length > 0 && (
            <p className="text-[9px] text-amber-300/75">{extractValidation.message}</p>
          )}
        </FormationCommandSection>

        <FormationConfirmButton
          label="确认拆分"
          disabled={commandBusy || formationLocked || !extractValidation.valid || extractIds.length === 0}
          onClick={handleExtract}
        />
      </FormationCommandSheet>
    );
  }

  if (mode === 'merge') {
    return (
      <FormationCommandSheet title="编队组合" icon={Combine} onClose={onModeClose}>
        {formationLocked && (
          <p className="mb-1 text-[9px] text-amber-300/80">
            编队已锁定，组合不生效
          </p>
        )}
        <FormationCommandSection label="选择编队">
          <FormationOptionRow>
            {subFormations.map((sub) => (
              <FormationOptionChip
                key={sub.sub_id}
                active={mergeFormationIds.includes(sub.sub_id)}
                disabled={formationLocked}
                onClick={() => toggleMergeFormation(sub.sub_id)}
              >
                {sub.sub_id}
                <span className="ml-1 opacity-45">{sub.member_ids.length}架</span>
              </FormationOptionChip>
            ))}
          </FormationOptionRow>
        </FormationCommandSection>

        <FormationConfirmButton
          label="确认组合"
          disabled={commandBusy || formationLocked || mergeFormationIds.length < 2}
          onClick={handleMerge}
        />
      </FormationCommandSheet>
    );
  }

  return null;
}
