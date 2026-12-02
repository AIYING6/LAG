import { useCallback, useMemo, useRef, useState } from 'react';
import { Download, Upload } from 'lucide-react';
import toast from 'react-hot-toast';

import { clusterSidebarUi as ui } from '@/components/battlefield/utils/clusterSidebarStyles';
import { formatFormationTypeLabel } from '@/components/battlefield/utils/clusterControlConstants';
import type { FormationPlanInput } from '@/types/clusterControl';
import {
  AIRCRAFT_TYPE_DEFAULTS,
  getAircraftModelConfig,
  type AircraftInfo,
  type AircraftType,
} from '@/types/scenarioConfig';
import {
  getAirframeCruiseSpeedMps,
  getAirframeDefaultAltitudeM,
  getAirframeDisplayLabel,
  resolveAirframeModel,
} from '@/utils/airframeUtils';

export type FormationStoreMember = {
  id: string;
  role: 'leader' | 'wingman';
  model: string | null;
  coalition: string | null;
  lat: number | null;
  lon: number | null;
  alt: number | null;
  heading: number | null;
};

export type FormationStoreEntry = {
  formation_id: string;
  formation_type: string;
  leader_id: string | null;
  member_ids: string[];
  member_count: number;
  spacing_m: number | null;
  members: FormationStoreMember[];
};

export type FormationStoreSnapshot = {
  name: string;
  saved_at: string;
  formations: FormationStoreEntry[];
};

export type FormationImportPayload = {
  aircrafts: AircraftInfo[];
  formations: FormationPlanInput[];
};

function pickNum(value: unknown): number | null {
  if (value == null || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function normalizeCoalition(value: string | null | undefined, aircraftId: string): 'Red' | 'Blue' {
  const raw = String(value || '').trim().toLowerCase();
  if (raw === 'red' || raw === 'r') return 'Red';
  if (raw === 'blue' || raw === 'b') return 'Blue';
  const id = String(aircraftId || '').toUpperCase();
  if (id.startsWith('A')) return 'Red';
  if (id.startsWith('B')) return 'Blue';
  return 'Blue';
}

function normalizeImportedFormations(raw: unknown): FormationStoreEntry[] {
  let list: unknown[] = [];
  if (Array.isArray(raw)) {
    list = raw;
  } else if (raw && typeof raw === 'object') {
    const obj = raw as Record<string, unknown>;
    if (Array.isArray(obj.formations)) list = obj.formations;
    else if (Array.isArray(obj.formation_store)) list = obj.formation_store;
  }
  return list
    .filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === 'object')
    .map((item, index) => {
      const member_ids = Array.isArray(item.member_ids)
        ? item.member_ids.map(String)
        : [];
      const membersRaw = Array.isArray(item.members) ? item.members : [];
      const members: FormationStoreMember[] = membersRaw
        .filter((m): m is Record<string, unknown> => Boolean(m) && typeof m === 'object')
        .map((m) => ({
          id: String(m.id || ''),
          role: String(m.role) === 'leader' ? 'leader' : 'wingman',
          model: m.model != null ? String(m.model) : null,
          coalition: m.coalition != null ? String(m.coalition) : null,
          lat: pickNum(m.lat),
          lon: pickNum(m.lon),
          alt: pickNum(m.alt),
          heading: pickNum(m.heading),
        }))
        .filter((m) => m.id);
      const ids = member_ids.length
        ? member_ids
        : members.map((m) => m.id);
      const leader_id = item.leader_id != null
        ? String(item.leader_id)
        : ids[0] || null;
      return {
        formation_id: String(item.formation_id || item.sub_id || `formation_${index + 1}`),
        formation_type: String(item.formation_type || 'line'),
        leader_id,
        member_ids: ids,
        member_count: ids.length,
        spacing_m: pickNum(item.spacing_m),
        members: members.length
          ? members
          : ids.map((id) => ({
              id,
              role: id === leader_id ? 'leader' : 'wingman',
              model: null,
              coalition: null,
              lat: null,
              lon: null,
              alt: null,
              heading: null,
            })),
      };
    })
    .filter((f) => f.member_ids.length > 0);
}

/** Rebuild fleet aircraft from imported formation members (count / type / role / coords). */
export function buildAircraftFromStoreMembers(
  formations: FormationStoreEntry[],
  existing: AircraftInfo[],
): AircraftInfo[] {
  const byId = new Map(existing.map((a) => [a.id, a]));
  const sidePools: Record<'Red' | 'Blue', AircraftInfo[]> = {
    Red: existing.filter((a) => a.coalition === 'Red'),
    Blue: existing.filter((a) => a.coalition === 'Blue'),
  };
  const sideUsed: Record<'Red' | 'Blue', number> = { Red: 0, Blue: 0 };
  const seen = new Set<string>();
  const result: AircraftInfo[] = [];

  for (const formation of formations) {
    const members = formation.members.length
      ? formation.members
      : formation.member_ids.map((id) => ({
          id,
          role: (id === formation.leader_id ? 'leader' : 'wingman') as 'leader' | 'wingman',
          model: null,
          coalition: null,
          lat: null,
          lon: null,
          alt: null,
          heading: null,
        }));

    for (const member of members) {
      if (!member.id || seen.has(member.id)) continue;
      seen.add(member.id);

      const coalition = normalizeCoalition(member.coalition, member.id);
      const prev = byId.get(member.id);
      const poolIndex = sideUsed[coalition];
      sideUsed[coalition] += 1;
      const template = prev ?? sidePools[coalition][poolIndex] ?? sidePools[coalition][0];

      const model = resolveAirframeModel(member.model || template?.model || 'fixed_wing');
      const modelConfig = getAircraftModelConfig(model);
      const aircraftType = (modelConfig?.defaultAircraftType ?? model) as AircraftType;
      const typeDefaults = AIRCRAFT_TYPE_DEFAULTS[aircraftType] ?? AIRCRAFT_TYPE_DEFAULTS.fixed_wing;
      const role: 'leader' | 'wingman' =
        member.role === 'leader' || member.id === formation.leader_id ? 'leader' : 'wingman';

      const lat = member.lat ?? template?.position?.latitude ?? null;
      const lon = member.lon ?? template?.position?.longitude ?? null;
      const alt = member.alt
        ?? template?.position?.altitude
        ?? getAirframeDefaultAltitudeM(model);
      const heading = member.heading
        ?? template?.heading
        ?? (coalition === 'Blue' ? 180 : 0);

      result.push({
        ...(template ?? {}),
        id: member.id,
        name: template?.name || member.id,
        coalition,
        model,
        aircraftType,
        position: {
          latitude: lat ?? 0,
          longitude: lon ?? 0,
          altitude: alt,
        },
        heading,
        speed: template?.speed ?? getAirframeCruiseSpeedMps(model),
        missiles: template?.missiles ?? 2,
        formationRole: role,
        formationId: formation.formation_id,
        datalinkType: template?.datalinkType ?? typeDefaults.datalinkType,
        autonomyLevel: template?.autonomyLevel ?? typeDefaults.autonomyLevel,
        deploymentMode: template?.deploymentMode
          ?? (coalition === 'Blue' ? 'simulation' : undefined),
      });
    }
  }

  return result;
}

export function buildFormationStoreEntries(
  formationsPlan: FormationPlanInput[],
  aircrafts: AircraftInfo[],
): FormationStoreEntry[] {
  const aircraftById = Object.fromEntries(aircrafts.map((a) => [a.id, a]));
  return formationsPlan.map((group) => {
    const member_ids = [...(group.member_ids || [])];
    const leader_id = group.leader_id || member_ids[0] || null;
    return {
      formation_id: group.formation_id,
      formation_type: group.formation_type,
      leader_id,
      member_ids,
      member_count: member_ids.length,
      spacing_m: group.spacing_m != null && Number.isFinite(group.spacing_m) ? group.spacing_m : null,
      members: member_ids.map((id) => {
        const ac = aircraftById[id];
        return {
          id,
          role: id === leader_id ? 'leader' : 'wingman',
          // Store canonical airframe key so import can restore type reliably.
          model: ac?.model ? resolveAirframeModel(ac.model) : null,
          coalition: ac?.coalition ?? null,
          lat: pickNum(ac?.position?.latitude),
          lon: pickNum(ac?.position?.longitude),
          alt: pickNum(ac?.position?.altitude),
          heading: pickNum(ac?.heading),
        };
      }),
    };
  });
}

export type ClusterFormationStorePanelProps = {
  formationsPlan: FormationPlanInput[];
  aircrafts: AircraftInfo[];
  /** Apply imported fleet + formations in one shot (count/type/shape/coords). */
  onApplyImport?: (payload: FormationImportPayload) => void;
  configLocked?: boolean;
};

export function ClusterFormationStorePanel({
  formationsPlan,
  aircrafts,
  onApplyImport,
  configLocked = false,
}: ClusterFormationStorePanelProps) {
  const [storeName, setStoreName] = useState('队形存储');
  const fileRef = useRef<HTMLInputElement>(null);

  const entries = useMemo(
    () => buildFormationStoreEntries(formationsPlan, aircrafts),
    [aircrafts, formationsPlan],
  );

  const hasMembers = entries.some((e) => e.member_ids.length > 0);

  const applySnapshot = useCallback((snapshot: FormationStoreSnapshot, label?: string) => {
    if (configLocked) {
      toast.error('任务运行中不可覆盖编队配置');
      return false;
    }
    if (!onApplyImport) {
      toast.error('当前无法应用导入配置');
      return false;
    }
    if (!snapshot.formations?.length) {
      toast.error('该文件没有可用编队数据');
      return false;
    }

    const importedMembers = buildAircraftFromStoreMembers(snapshot.formations, aircrafts);
    if (!importedMembers.length) {
      toast.error('导入文件中没有可用飞机成员');
      return false;
    }

    const coalitions = new Set(importedMembers.map((a) => a.coalition));
    const kept = aircrafts.filter((a) => !coalitions.has(a.coalition));
    const nextAircrafts = [...kept, ...importedMembers];

    const formations: FormationPlanInput[] = snapshot.formations.map((f) => ({
      formation_id: f.formation_id,
      formation_type: f.formation_type || 'line',
      member_ids: [...(f.member_ids || [])],
      leader_id: f.leader_id || f.member_ids?.[0],
      spacing_m: f.spacing_m ?? undefined,
    }));

    onApplyImport({ aircrafts: nextAircrafts, formations });
    toast.success(
      label
        || `已导入 ${formations.length} 个编队 / ${importedMembers.length} 架飞机`,
    );
    return true;
  }, [aircrafts, configLocked, onApplyImport]);

  const exportJson = () => {
    if (!hasMembers) {
      toast.error('当前没有可导出的编队数据');
      return;
    }
    const payload = {
      exported_at: new Date().toISOString(),
      name: storeName.trim() || '队形存储',
      formation_count: entries.length,
      formations: entries,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
    a.download = `${(storeName || 'formation_store').trim()}_${stamp}.json`;
    a.click();
    URL.revokeObjectURL(url);
    toast.success(`已导出 ${entries.length} 个编队（含队形与坐标）`);
  };

  const importJson = (file: File) => {
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const text = String(reader.result || '');
        const parsed = JSON.parse(text) as unknown;
        const formations = normalizeImportedFormations(parsed);
        if (!formations.length) {
          toast.error('无法识别队形 JSON');
          return;
        }
        const name = storeName.trim()
          || (parsed && typeof parsed === 'object' && 'name' in parsed
            ? String((parsed as { name?: unknown }).name || '')
            : '')
          || file.name.replace(/\.json$/i, '')
          || '导入队形';
        const snapshot: FormationStoreSnapshot = {
          name,
          saved_at: new Date().toISOString(),
          formations,
        };
        applySnapshot(
          snapshot,
          `已按导入配置应用 ${formations.length} 个编队`,
        );
      } catch {
        toast.error('JSON 解析失败');
      }
    };
    reader.onerror = () => toast.error('读取文件失败');
    reader.readAsText(file);
  };

  return (
    <div className="rounded-lg border border-slate-700/40 bg-slate-900/50 p-2.5">
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <div className="text-[11px] font-semibold text-slate-100">队形存储</div>
        <div className="text-[10px] tabular-nums text-slate-500">{entries.length} 编队</div>
      </div>

      <div className="mb-2 max-h-24 space-y-1 overflow-y-auto">
        {entries.map((f) => (
          <div
            key={f.formation_id}
            className="rounded border border-slate-800/80 bg-slate-950/50 px-2 py-1 text-[9px] text-slate-300"
          >
            <span className="font-medium text-slate-100">{f.formation_id}</span>
            <span className="mx-1 text-slate-600">·</span>
            {formatFormationTypeLabel(f.formation_type)}
            <span className="mx-1 text-slate-600">·</span>
            {f.member_count} 架
            {f.leader_id ? ` · 长机 ${f.leader_id}` : ''}
            {f.members[0]?.model ? (
              <>
                <span className="mx-1 text-slate-600">·</span>
                {getAirframeDisplayLabel(f.members[0].model)}
              </>
            ) : null}
          </div>
        ))}
        {!entries.length && (
          <div className="py-2 text-center text-[10px] text-slate-600">暂无编队</div>
        )}
      </div>

      <input
        value={storeName}
        onChange={(e) => setStoreName(e.target.value)}
        className={`${ui.field} mb-1.5 text-[10px]`}
        placeholder="导出名称"
        disabled={configLocked && !hasMembers}
      />

      <div className="flex gap-1.5">
        <input
          ref={fileRef}
          type="file"
          accept=".json,application/json"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file) importJson(file);
          }}
        />
        <button
          type="button"
          disabled={configLocked || !onApplyImport}
          onClick={() => fileRef.current?.click()}
          className={`${ui.btnBase} ${ui.btnGhost} flex-1 px-2 py-1 text-[10px]`}
        >
          <Upload className="mr-1 h-3 w-3" />
          导入
        </button>
        <button
          type="button"
          onClick={exportJson}
          disabled={!hasMembers}
          className={`${ui.btnBase} ${ui.btnGhost} flex-1 px-2 py-1 text-[10px]`}
        >
          <Download className="mr-1 h-3 w-3" />
          导出
        </button>
      </div>
    </div>
  );
}

export default ClusterFormationStorePanel;
