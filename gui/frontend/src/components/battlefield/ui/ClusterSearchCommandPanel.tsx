import { MapPin, Split, Users } from 'lucide-react';

import { clusterSidebarUi as ui } from '@/components/battlefield/utils/clusterSidebarStyles';
import type {
  ClusterDecisionMode,
  ClusterFormationEventSummary,
  ClusterMissionProgress,
  ClusterTaskPhase,
} from '@/types/clusterControl';

const SEARCH_PHASE_LABELS: Record<ClusterTaskPhase, string> = {
  idle: '待命',
  takeoff: '起飞',
  patrol: '区域搜索',
  detect: '识别确认',
  engage: '—',
  rtb: '返航',
  completed: '任务完成',
};

const FORMATION_EVENT_LABELS: Record<string, string> = {
  search_gap_small: '小漏扫补位',
  search_gap_large: '大漏扫 split',
  gap_cleared: '漏扫清除 merge',
  rtb_reform: '返航重组',
};

function formatFormationEvent(event: ClusterFormationEventSummary): string {
  const reason = FORMATION_EVENT_LABELS[event.reason || ''] || event.reason || event.type;
  const step = typeof event.step === 'number' ? `@${event.step}` : '';
  return `${reason}${step}`;
}

function MetricRow({
  label,
  value,
  tone = 'default',
}: {
  label: string;
  value: string | number;
  tone?: 'default' | 'warn' | 'ok' | 'muted';
}) {
  const toneClass =
    tone === 'warn'
      ? 'text-amber-300'
      : tone === 'ok'
        ? 'text-emerald-300'
        : tone === 'muted'
          ? 'text-slate-500'
          : 'text-slate-200';
  return (
    <div className="flex items-center justify-between rounded-md bg-slate-800/35 px-2 py-1">
      <span className="text-slate-400">{label}</span>
      <span className={`font-medium tabular-nums ${toneClass}`}>{value}</span>
    </div>
  );
}

export type ClusterSearchCommandPanelProps = {
  decisionMode: ClusterDecisionMode;
  missionProgress: ClusterMissionProgress | null;
  commandBusy: boolean;
  wsConnected: boolean;
  onApplySearchArea?: () => void;
};

export default function ClusterSearchCommandPanel({
  decisionMode,
  missionProgress,
  commandBusy,
  wsConnected,
  onApplySearchArea,
}: ClusterSearchCommandPanelProps) {
  const adaptation = missionProgress?.adaptation;
  const gapRatio = adaptation?.gap_ratio ?? 0;
  const gapPercent = Math.round(gapRatio * 1000) / 10;
  const recentEvents = adaptation?.recent_formation_events ?? [];
  const formationLocked = Boolean(adaptation?.formation_locked);

  return (
    <div className="space-y-2 text-[11px]">
      <div className="rounded-lg border border-indigo-500/25 bg-indigo-950/15 p-2.5">
        <div className="mb-2 flex items-center justify-between">
          <span className="font-medium text-indigo-200">决策模式 · 态势适应</span>
          <span
            className={`rounded px-1.5 py-0.5 text-[10px] ${
              formationLocked
                ? 'border border-slate-600/60 bg-slate-800/60 text-slate-300'
                : 'border border-emerald-500/30 bg-emerald-950/30 text-emerald-300'
            }`}
          >
            {formationLocked ? '编队锁定' : '可 split/merge'}
          </span>
        </div>
        <div className="space-y-1">
          <MetricRow
            label="漏扫比例"
            value={`${gapPercent}% (${adaptation?.gap_cells ?? 0} 格)`}
            tone={gapRatio > 0.05 ? 'warn' : 'muted'}
          />
          <MetricRow label="雷达探测范围" value="12km" />
          <MetricRow
            label="Split / Merge"
            value={`${adaptation?.formation_splits ?? 0} / ${adaptation?.formation_merges ?? 0}`}
            tone={(adaptation?.formation_splits ?? 0) > 0 ? 'ok' : 'default'}
          />
          <MetricRow
            label="适应事件"
            value={adaptation?.adaptation_events ?? 0}
            tone={(adaptation?.adaptation_events ?? 0) > 0 ? 'ok' : 'default'}
          />
        </div>
        {recentEvents.length > 0 && (
          <div className="mt-2 rounded-md border border-slate-700/50 bg-slate-900/40 px-2 py-1.5">
            <div className="mb-1 flex items-center gap-1 text-[10px] text-slate-400">
              {recentEvents.some((e) => e.type === 'split') ? (
                <Split className="h-3 w-3" />
              ) : (
                <Users className="h-3 w-3" />
              )}
              最近编队事件
            </div>
            <ul className="space-y-0.5 text-[10px] text-slate-300">
              {recentEvents
                .slice()
                .reverse()
                .slice(0, 4)
                .map((event, idx) => (
                  <li key={`${event.type}-${event.step}-${idx}`} className="truncate">
                    {formatFormationEvent(event)}
                  </li>
                ))}
            </ul>
          </div>
        )}
        {decisionMode === 'open_loop' && (adaptation?.formation_splits ?? 0) === 0 && (
          <div className="mt-2 text-[10px] text-slate-500">
            开环格：无 split 为预期；与闭环对比请看 Split 计数。
          </div>
        )}
        {decisionMode === 'software_closed' && (adaptation?.formation_splits ?? 0) === 0 && gapRatio === 0 && (
          <div className="mt-2 text-[10px] text-amber-400/90">
            闭环已启用但尚无 split：可能 patrol 已扫满，或漏扫未超阈值。
          </div>
        )}
      </div>

      {decisionMode === 'human_in_loop' && onApplySearchArea && (
        <div className="rounded-lg border border-slate-700/60 bg-slate-900/40 p-2.5">
          <div className="mb-2 font-medium text-slate-200">人工干预</div>
          <button
            type="button"
            onClick={onApplySearchArea}
            disabled={commandBusy || !wsConnected}
            className={`${ui.btnBase} ${ui.btnPrimary} flex w-full items-center justify-center gap-1.5 py-2`}
          >
            <MapPin className="h-3.5 w-3.5" />
            应用当前搜索区 (H1)
          </button>
        </div>
      )}
    </div>
  );
}

export { SEARCH_PHASE_LABELS };
