import type {
  ClusterMissionProgress,
  ClusterPresetMissionType,
  ClusterTaskPhase,
} from '@/types/clusterControl';
import { formatAvoidanceFailureReason } from '@/utils/avoidanceFailureCopy';

const PHASE_LABELS: Record<ClusterTaskPhase, string> = {
  idle: '待命',
  takeoff: '起飞',
  patrol: '巡逻',
  detect: '探测',
  engage: '交战',
  rtb: '返航',
  completed: '已完成',
};

export type ClusterMissionProgressPanelProps = {
  missionProgress: ClusterMissionProgress | null;
  presetMissionType: ClusterPresetMissionType;
  taskPhase: ClusterTaskPhase;
  visible?: boolean;
  compact?: boolean;
};

export default function ClusterMissionProgressPanel({
  missionProgress,
  presetMissionType,
  taskPhase,
  visible = true,
  compact = false,
}: ClusterMissionProgressPanelProps) {
  if (!visible || !missionProgress) return null;

  const { search, avoidance, strike } = missionProgress;
  const phaseBadge = taskPhase !== 'completed' ? PHASE_LABELS[taskPhase] : undefined;
  const searchActive = Boolean(
    search?.enabled
    || (presetMissionType === 'search' && typeof search?.coverage_percent === 'number'),
  );

  if (compact) {
    return (
      <div className="flex min-w-0 flex-1 items-center gap-3 border-l border-slate-700/60 pl-3 text-[10px]">
        <span className="shrink-0 text-slate-500">任务进度</span>
        {phaseBadge && (
          <span className="shrink-0 rounded bg-sky-950/60 px-1 py-0.5 text-sky-300">{phaseBadge}</span>
        )}
        {presetMissionType === 'search' && searchActive && (
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <span className="shrink-0 text-slate-400">覆盖率</span>
            <div className="h-1 min-w-[60px] flex-1 overflow-hidden rounded-full bg-slate-800">
              <div
                className={`h-full ${search.target_met ? 'bg-emerald-500' : 'bg-sky-500'}`}
                style={{ width: `${Math.min(100, search.coverage_percent ?? 0)}%` }}
              />
            </div>
            <span className={`shrink-0 ${search.target_met ? 'text-emerald-400' : 'text-sky-300'}`}>
              {search.coverage_percent ?? 0}%
            </span>
            {taskPhase === 'rtb' && typeof missionProgress.rtb_progress === 'number' && (
              <span className="shrink-0 text-sky-300">
                返航 {Math.round(missionProgress.rtb_progress * 100)}%
              </span>
            )}
            {typeof missionProgress.targets_identified === 'number' && (
              <span className="shrink-0 text-violet-300">
                识别 {missionProgress.targets_identified}
                {typeof missionProgress.targets_required === 'number'
                  ? `/${missionProgress.targets_required}`
                  : ''}
              </span>
            )}
            <span className="hidden shrink-0 text-slate-500 sm:inline">
              {search.covered_cells ?? 0}/{search.total_cells ?? 0}
            </span>
            {typeof (search.eta_remaining_s ?? missionProgress.eta_remaining_s) === 'number' && (
              <span className="shrink-0 text-emerald-300">
                预估 {(search.eta_remaining_s ?? missionProgress.eta_remaining_s)!.toFixed(1)}s
              </span>
            )}
          </div>
        )}
        {presetMissionType === 'cluster_avoidance' && avoidance && (
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <span className="shrink-0 text-slate-400">
              {taskPhase === 'rtb' ? '返航' : '航路'}
            </span>
            <div className="h-1 min-w-[60px] flex-1 overflow-hidden rounded-full bg-slate-800">
              <div
                className={`h-full ${taskPhase === 'rtb' ? 'bg-sky-500' : 'bg-amber-500'}`}
                style={{
                  width: `${Math.min(
                    100,
                    (taskPhase === 'rtb' && typeof missionProgress.rtb_progress === 'number'
                      ? missionProgress.rtb_progress
                      : avoidance.route_progress ?? 0) * 100,
                  )}%`,
                }}
              />
            </div>
            <span className="shrink-0 text-sky-300">
              {Math.round(
                (taskPhase === 'rtb' && typeof missionProgress.rtb_progress === 'number'
                  ? missionProgress.rtb_progress
                  : avoidance.route_progress ?? 0) * 100,
              )}
              %
            </span>
            {typeof avoidance.eta_remaining_s === 'number' && (
              <span className="shrink-0 text-emerald-300">
                预估 {avoidance.eta_remaining_s.toFixed(1)}s
              </span>
            )}
            {typeof avoidance.active_path_version === 'number' && (
              <span className="shrink-0 text-blue-300">v{avoidance.active_path_version}</span>
            )}
            {avoidance.has_candidate_path && (
              <span className="shrink-0 text-amber-300">候选</span>
            )}
            {typeof avoidance.threat_version === 'number' && (
              <span className="hidden shrink-0 text-slate-500 sm:inline">
                威胁 {avoidance.threat_version}
              </span>
            )}
            {typeof avoidance.last_planning_time_ms === 'number' && (
              <span className="hidden shrink-0 text-slate-500 lg:inline">
                {avoidance.last_planning_time_ms.toFixed(0)}ms
              </span>
            )}
            {typeof avoidance.threat_exposure_s === 'number' && (
              <span
                className={`hidden shrink-0 sm:inline ${
                  avoidance.exposure_budget_ok === false ? 'text-rose-300' : 'text-slate-500'
                }`}
              >
                暴露 {avoidance.threat_exposure_s.toFixed(1)}s
              </span>
            )}
          </div>
        )}
        {presetMissionType === 'track_strike' && strike && (() => {
          const strikeTotal =
            strike.targets_total
            ?? strike.targets_required
            ?? (strike.targets_destroyed ?? 0) + (strike.targets_alive ?? 0);
          const identified =
            strike.targets_identified
            ?? missionProgress.targets_identified;
          const identifyRequired =
            strike.targets_required
            ?? missionProgress.targets_required;
          return (
          <div className="flex shrink-0 items-center gap-3 text-slate-300">
            <span>目标 {strikeTotal}</span>
            {typeof identified === 'number' && (
              <span className="text-violet-300">
                识别 {identified}
                {typeof identifyRequired === 'number' ? `/${identifyRequired}` : ''}
              </span>
            )}
            <span className="text-rose-400">毁 {strike.targets_destroyed ?? 0}</span>
            <span className="text-amber-300">存 {strike.targets_alive ?? 0}</span>
            {strike.mission_complete && <span className="text-emerald-400">已达成</span>}
            {taskPhase === 'rtb' && typeof missionProgress.rtb_progress === 'number' && (
              <span className="text-sky-300">返航 {Math.round(missionProgress.rtb_progress * 100)}%</span>
            )}
            {typeof (strike.eta_remaining_s ?? missionProgress.eta_remaining_s) === 'number' && (
              <span className="text-emerald-300">
                预估 {(strike.eta_remaining_s ?? missionProgress.eta_remaining_s)!.toFixed(1)}s
              </span>
            )}
          </div>
          );
        })()}
      </div>
    );
  }

  return (
    <div className="border-b border-slate-700/80 bg-[#071018] px-3 py-2">
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <span className="text-[11px] font-semibold text-slate-200">任务进度</span>
        {phaseBadge && (
          <span className="rounded bg-sky-950/60 px-1.5 py-0.5 text-[10px] text-sky-300">{phaseBadge}</span>
        )}
      </div>
      {presetMissionType === 'search' && searchActive && (
        <div>
          <div className="mb-0.5 flex items-center justify-between text-[10px] text-slate-400">
            <span>区域覆盖率</span>
            <span className={search.target_met ? 'text-emerald-400' : 'text-sky-300'}>
              {search.coverage_percent ?? 0}%
              {search.target_met ? ' · 达标' : ` / 目标 ${Math.round((search.target_ratio ?? 0.85) * 100)}%`}
            </span>
          </div>
          <div className="h-1 overflow-hidden rounded-full bg-slate-800">
            <div
              className={`h-full transition-all ${search.target_met ? 'bg-emerald-500' : 'bg-sky-500'}`}
              style={{ width: `${Math.min(100, search.coverage_percent ?? 0)}%` }}
            />
          </div>
        </div>
      )}
      {presetMissionType === 'cluster_avoidance' && avoidance && (
        <div className="space-y-1.5">
          <div>
            <div className="mb-0.5 flex items-center justify-between text-[10px] text-slate-400">
              <span>{taskPhase === 'rtb' ? '返航进度' : '追踪航路进度'}</span>
              <span className="text-sky-300">
                {Math.round(
                  (taskPhase === 'rtb' && typeof missionProgress.rtb_progress === 'number'
                    ? missionProgress.rtb_progress
                    : avoidance.route_progress ?? 0) * 100,
                )}
                %
              </span>
            </div>
            <div className="h-1 overflow-hidden rounded-full bg-slate-800">
              <div
                className={`h-full transition-all ${taskPhase === 'rtb' ? 'bg-sky-500' : 'bg-amber-500'}`}
                style={{
                  width: `${Math.min(
                    100,
                    (taskPhase === 'rtb' && typeof missionProgress.rtb_progress === 'number'
                      ? missionProgress.rtb_progress
                      : avoidance.route_progress ?? 0) * 100,
                  )}%`,
                }}
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-[10px] text-slate-300">
            {avoidance.decision_mode && <span>模式 {avoidance.decision_mode}</span>}
            {avoidance.algorithm && (
              <span>算法 {avoidance.algorithm}</span>
            )}
            {typeof avoidance.threat_version === 'number' && (
              <span>威胁版本 {avoidance.threat_version}</span>
            )}
            {typeof avoidance.active_path_version === 'number' && (
              <span>活动路径 v{avoidance.active_path_version}</span>
            )}
            {typeof avoidance.candidate_path_version === 'number' && avoidance.has_candidate_path && (
              <span className="text-amber-300">候选路径 v{avoidance.candidate_path_version}</span>
            )}
            {typeof avoidance.replan_count === 'number' && (
              <span>重规划 {avoidance.replan_count}</span>
            )}
            {typeof avoidance.last_planning_time_ms === 'number' && (
              <span>规划耗时 {avoidance.last_planning_time_ms.toFixed(1)} ms</span>
            )}
            {typeof avoidance.cross_track_error_m === 'number' && (
              <span>横向误差 {Math.round(avoidance.cross_track_error_m)} m</span>
            )}
            {typeof avoidance.threat_exposure_s === 'number' && (
              <span
                className={
                  avoidance.exposure_budget_ok === false ||
                  (typeof avoidance.max_threat_exposure_s === 'number' &&
                    avoidance.threat_exposure_s > avoidance.max_threat_exposure_s)
                    ? 'col-span-2 text-rose-300'
                    : 'col-span-2'
                }
              >
                威胁暴露 {avoidance.threat_exposure_s.toFixed(1)}s
                {typeof avoidance.max_threat_exposure_s === 'number'
                  ? ` / ${avoidance.max_threat_exposure_s.toFixed(1)}s`
                  : ''}
              </span>
            )}
            {avoidance.last_replan_outcome && (
              <span className="col-span-2 text-slate-400">
                最近结果 {avoidance.last_replan_outcome}
              </span>
            )}
            {avoidance.last_failure_reason && (
              <span className="col-span-2 text-rose-300">
                {String(avoidance.last_failure_reason).includes('threat_exposure_exceeded')
                  ? '任务失败：威胁暴露超时'
                  : `规划失败：${formatAvoidanceFailureReason(avoidance.last_failure_reason)}`}
              </span>
            )}
            {avoidance.active_path_frozen && (avoidance.active_path_version ?? 0) > 0 && (
              <span className="col-span-2 text-slate-400">开环：活动路径已冻结</span>
            )}
            {(avoidance.active_path_version ?? 0) <= 0 && avoidance.last_failure_reason && (
              <span className="col-span-2 text-amber-300">
                尚未生成活动路径：{formatAvoidanceFailureReason(avoidance.last_failure_reason)}
              </span>
            )}
            {avoidance.pending_command_id && (
              <span className="col-span-2 text-amber-300">等待批准航路重规划</span>
            )}
          </div>
        </div>
      )}
      {presetMissionType === 'track_strike' && strike && (() => {
        const strikeTotal =
          strike.targets_total
          ?? strike.targets_required
          ?? (strike.targets_destroyed ?? 0) + (strike.targets_alive ?? 0);
        const identified =
          strike.targets_identified
          ?? missionProgress.targets_identified;
        const identifyRequired =
          strike.targets_required
          ?? missionProgress.targets_required;
        return (
        <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-[10px] text-slate-300">
          <span>目标 {strikeTotal}</span>
          {typeof identified === 'number' && (
            <span className="text-violet-300">
              识别 {identified}
              {typeof identifyRequired === 'number' ? `/${identifyRequired}` : ''}
            </span>
          )}
          <span className="text-rose-400">已摧毁 {strike.targets_destroyed ?? 0}</span>
          <span className="text-amber-300">存活 {strike.targets_alive ?? 0}</span>
          {strike.mission_complete && <span className="text-emerald-400">毁伤目标已达成</span>}
          {taskPhase === 'rtb' && typeof missionProgress.rtb_progress === 'number' && (
            <span className="text-sky-300">返航 {Math.round(missionProgress.rtb_progress * 100)}%</span>
          )}
        </div>
        );
      })()}
    </div>
  );
}
