import { Crosshair, Radar, Target } from 'lucide-react';

import type {
  ClusterDecisionMode,
  ClusterMissionProgress,
  ClusterTaskPhase,
} from '@/types/clusterControl';

const TRACKING_ALGORITHM_LABELS: Record<string, string> = {
  lead_pursuit: 'LP',
  proportional_nav: 'PN',
  pure_pursuit: 'PP',
};

const OPPONENT_TACTIC_LABELS: Record<string, string> = {
  strike_game: '红蓝博弈',
  maneuver: '机动规避',
  search_pursue: '搜索追击',
  pursue: '最近追击',
  hybrid_maneuver: '混合机动',
  straight: '直飞',
  search_patrol: '巡逻搜索',
  lock_pursue: '锁定追击',
  close_maneuver: '近距机动',
  decoy_cross: '横向诱骗',
  breakaway: '脱离拉开',
  missile_evade: '导弹规避',
};

const STRIKE_PHASE_LABELS: Record<ClusterTaskPhase, string> = {
  idle: '待命',
  takeoff: '起飞',
  patrol: '出航搜索',
  detect: '接敌航路',
  engage: '交战打击',
  rtb: '返航',
  completed: '任务完成',
};

const MODE_BANNER: Record<
  ClusterDecisionMode,
  { title: string; tone: string; blurb: string }
> = {
  open_loop: {
    title: '开环 · 冻结坐标',
    tone: 'border-amber-500/50 bg-amber-950/40 text-amber-200',
    blurb: '蓝机动后红仍飞金色叉；自动开火；无 Pending。',
  },
  software_closed: {
    title: '闭环 · 自适应跟踪',
    tone: 'border-sky-500/50 bg-sky-950/40 text-sky-200',
    blurb: '接敌线跟着蓝机；adaptation 会增加；自动交战/补打。',
  },
  human_in_loop: {
    title: '人环 · 开火需批准',
    tone: 'border-rose-500/50 bg-rose-950/40 text-rose-200',
    blurb: '入开火包线后 Pending；不批无弹。',
  },
};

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

export type ClusterStrikeCommandPanelProps = {
  taskPhase: ClusterTaskPhase;
  decisionMode: ClusterDecisionMode;
  missionProgress: ClusterMissionProgress | null;
};

export default function ClusterStrikeCommandPanel({
  taskPhase,
  decisionMode,
  missionProgress,
}: ClusterStrikeCommandPanelProps) {
  const strike = missionProgress?.strike;
  const total =
    strike?.targets_total
    ?? strike?.targets_required
    ?? (strike?.targets_destroyed ?? 0) + (strike?.targets_alive ?? 0);
  const destroyed = strike?.targets_destroyed ?? 0;
  const alive = strike?.targets_alive ?? 0;
  const identified = strike?.targets_identified ?? missionProgress?.targets_identified ?? 0;
  const assignments = strike?.assignments ?? strike?.track_assignments ?? {};
  const assignmentEntries = Object.entries(assignments).slice(0, 6);
  const frozen = Boolean(strike?.assignments_frozen);
  const restrikePending = Boolean(strike?.restrike_pending);
  const engageApproved = Boolean(strike?.engage_approved);
  const bdaDone = Boolean(strike?.bda_complete || strike?.mission_complete || missionProgress?.objectives_met);
  const adaptation = missionProgress?.adaptation?.adaptation_events ?? 0;
  const inEnvelope = Boolean(strike?.in_engage_envelope);
  const banner = MODE_BANNER[decisionMode] ?? MODE_BANNER.software_closed;
  const trackingLabel = TRACKING_ALGORITHM_LABELS[strike?.tracking_algorithm || '']
    || strike?.tracking_algorithm
    || '未同步';
  const opponentLabel = OPPONENT_TACTIC_LABELS[strike?.opponent_behavior || '']
    || strike?.opponent_behavior
    || '未同步';

  return (
    <div className="space-y-2 text-[11px]">
      <div className={`rounded-lg border px-2.5 py-2 ${banner.tone}`}>
        <div className="text-[12px] font-semibold tracking-wide">{banner.title}</div>
        <div className="mt-0.5 text-[10px] opacity-90">{banner.blurb}</div>
      </div>

      <div className="rounded-lg border border-rose-500/25 bg-rose-950/15 p-2.5">
        <div className="mb-2 flex items-center justify-between">
          <span className="font-medium text-rose-200">对抗打击进度</span>
          <span
            className={`rounded px-1.5 py-0.5 text-[10px] ${
              frozen
                ? 'border border-amber-500/40 bg-amber-950/40 text-amber-200'
                : 'border border-emerald-500/30 bg-emerald-950/30 text-emerald-300'
            }`}
          >
            {frozen ? '分配已冻结' : '可再分配'}
          </span>
        </div>
        <div className="mb-2 flex items-center gap-1.5 text-[10px] text-slate-400">
          <Radar className="h-3 w-3" />
          阶段 {STRIKE_PHASE_LABELS[taskPhase] || taskPhase}
          {inEnvelope ? ' · 已入包线' : taskPhase === 'detect' ? ' · 接敌中' : ''}
        </div>
        <div className="space-y-1">
          <MetricRow label="当前导引" value={trackingLabel} tone="ok" />
          <MetricRow label="蓝方策略" value={opponentLabel} tone="warn" />
          <MetricRow label="雷达探测范围" value="12km" />
          <MetricRow label="目标总数" value={total} />
          <MetricRow label="已识别" value={identified} tone={identified > 0 ? 'ok' : 'muted'} />
          <MetricRow label="已摧毁" value={destroyed} tone={destroyed > 0 ? 'ok' : 'default'} />
          <MetricRow label="存活" value={alive} tone={alive > 0 ? 'warn' : 'ok'} />
          <MetricRow
            label="BDA / 作战目标"
            value={bdaDone ? '已达成' : '进行中'}
            tone={bdaDone ? 'ok' : 'muted'}
          />
          <MetricRow
            label="自适应次数"
            value={adaptation}
            tone={adaptation > 0 ? 'ok' : 'muted'}
          />
          {decisionMode === 'human_in_loop' && (
            <MetricRow
              label="交战许可"
              value={restrikePending ? '等待补打批准' : engageApproved ? '已批准' : '待批准'}
              tone={restrikePending || !engageApproved ? 'warn' : 'ok'}
            />
          )}
        </div>

        {assignmentEntries.length > 0 && (
          <div className="mt-2 rounded-md border border-slate-700/50 bg-slate-900/40 px-2 py-1.5">
            <div className="mb-1 flex items-center gap-1 text-[10px] text-slate-400">
              <Crosshair className="h-3 w-3" />
              打击分配
            </div>
            <ul className="space-y-0.5 text-[10px] text-slate-300">
              {assignmentEntries.map(([ego, tgt]) => (
                <li key={`${ego}-${tgt}`} className="truncate">
                  {ego} → {tgt}
                </li>
              ))}
            </ul>
          </div>
        )}

        {decisionMode === 'human_in_loop' && !engageApproved && (
          <div className="mt-2 flex items-start gap-1 text-[10px] text-amber-300">
            <Target className="mt-0.5 h-3 w-3 shrink-0" />
            顶部 Pending 批准「交战请求」后才会发弹。
          </div>
        )}
      </div>
    </div>
  );
}

export { STRIKE_PHASE_LABELS };
