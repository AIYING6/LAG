import { useMemo } from 'react';
import { ChevronDown, ChevronUp } from 'lucide-react';

import {
  advanceGanttRows,
  createTaskItem,
  getRowElapsedS,
  getRowEtaRemainingS,
  ganttStatusLabel,
  ganttTaskLabel,
  ganttTaskPalette,
  type ClusterGanttRow,
} from '@/components/battlefield/utils/clusterGanttUtils';
import ClusterMissionProgressPanel from '@/components/battlefield/ui/ClusterMissionProgressPanel';
import type {
  ClusterMissionProgress,
  ClusterPresetMissionType,
  ClusterTaskPhase,
} from '@/types/clusterControl';

export type ClusterMissionGanttProps = {
  rows: ClusterGanttRow[];
  nowS: number;
  executionEnabled: boolean;
  selectedAircraftId: string;
  collapsed: boolean;
  missionProgress?: ClusterMissionProgress | null;
  presetMissionType?: ClusterPresetMissionType;
  taskPhase?: ClusterTaskPhase;
  onToggleCollapsed: () => void;
  onSelectAircraft: (aircraftId: string) => void;
  onRowsChange: (rows: ClusterGanttRow[]) => void;
  onEnableExecution?: () => void;
};

function TaskChip({
  label,
  palette,
  selected,
  current,
}: {
  label: string;
  palette: ReturnType<typeof ganttTaskPalette>;
  selected?: boolean;
  current?: boolean;
}) {
  return (
    <div
      className={`inline-flex min-w-[96px] shrink-0 items-center rounded-md border px-1.5 py-1 text-[10px] font-semibold leading-tight shadow-sm ${
        current ? 'ring-1 ring-cyan-300/80' : ''
      } ${selected ? 'ring-1 ring-white/50' : ''}`}
      style={{
        backgroundColor: palette.bg,
        borderColor: palette.edge,
        color: palette.text,
      }}
    >
      {label}
    </div>
  );
}

/** 任务块下方指向当前阶段的流动箭头 */
function TaskStagePointer({ active }: { active: boolean }) {
  const color = active ? '#67e8f9' : '#64748b';

  return (
    <span
      className={`inline-flex items-center justify-center ${active ? 'gantt-flow-arrow-active' : ''}`}
      style={{ opacity: active ? 1 : 0.45 }}
      aria-hidden
    >
      <svg width="10" height="14" viewBox="0 0 10 14" fill="none">
        <line
          className="gantt-flow-arrow-stem"
          x1="5"
          y1="13"
          x2="5"
          y2="4"
          stroke={color}
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeDasharray={active ? undefined : '2 3'}
        />
        <path
          d="M5 0.5L1.5 4.5h7L5 0.5z"
          fill={color}
        />
      </svg>
    </span>
  );
}

function formatEtaSeconds(etaS: number | null): string {
  if (etaS == null) return '—';
  return `${etaS.toFixed(1)}s`;
}

export default function ClusterMissionGantt({
  rows,
  nowS,
  executionEnabled,
  selectedAircraftId,
  collapsed,
  missionProgress = null,
  presetMissionType = 'search',
  taskPhase = 'idle',
  onToggleCollapsed,
  onSelectAircraft,
  onEnableExecution,
}: ClusterMissionGanttProps) {
  const displayRows = useMemo(
    () => (executionEnabled ? rows : advanceGanttRows(rows, nowS, false)),
    [rows, nowS, executionEnabled],
  );

  return (
    <div
      className={`flex flex-none flex-col border-t border-slate-700 bg-[#050a14] text-gray-100 shadow-[0_-4px_16px_rgba(0,0,0,0.25)] ${
        collapsed ? 'h-auto' : 'h-[min(36vh,280px)] max-h-[min(36vh,280px)]'
      }`}
    >
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-slate-700/80 px-2.5 py-1.5">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <span className="shrink-0 text-[12px] font-semibold text-cyan-300">实时任务时序</span>
          {onEnableExecution && (
            <button
              type="button"
              onClick={onEnableExecution}
              disabled={executionEnabled}
              className="inline-flex shrink-0 items-center rounded bg-emerald-700 px-2 py-0.5 text-[10px] font-semibold text-white hover:bg-emerald-600 disabled:opacity-50"
            >
              开始
            </button>
          )}
          <ClusterMissionProgressPanel
            missionProgress={missionProgress}
            presetMissionType={presetMissionType}
            taskPhase={taskPhase}
            visible={executionEnabled}
            compact
          />
        </div>
        <button
          type="button"
          onClick={onToggleCollapsed}
          className="inline-flex shrink-0 items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] text-slate-400 hover:bg-slate-800"
        >
          {collapsed ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          {collapsed ? '展开' : '折叠'}
        </button>
      </div>

      {!collapsed && (
        <div className="min-h-0 flex-1 overflow-auto">
          <table className="w-full min-w-[800px] border-collapse text-left">
            <thead className="sticky top-0 z-10 bg-[#0a1220] text-[10px] text-slate-400">
              <tr className="border-b border-slate-700/80">
                <th className="w-[80px] px-2 py-1.5 font-medium">无人机</th>
                <th className="w-[120px] px-2 py-1.5 font-medium">分配任务</th>
                <th className="px-2 py-1.5 font-medium">任务块(横向)</th>
                <th className="w-[72px] px-2 py-1.5 font-medium">当前阶段</th>
                <th className="w-[120px] px-2 py-1.5 font-medium">状态</th>
                <th className="w-[88px] px-2 py-1.5 font-medium">任务时间估算</th>
              </tr>
            </thead>
            <tbody>
              {displayRows.map((row) => {
                const elapsed = getRowElapsedS(row, nowS, executionEnabled);
                const etaRemaining = getRowEtaRemainingS(row, nowS, executionEnabled);
                const rowSelected = selectedAircraftId === row.aircraftId;
                const currentTask = row.tasks[row.currentIndex];
                const currentStageLabel = currentTask?.label
                  ?? (currentTask ? ganttTaskLabel(currentTask.taskType) : '—');
                const assignmentText = row.assignment ?? currentStageLabel;
                const statusText = !executionEnabled
                  ? '等待仿真'
                  : currentTask?.status === 'running'
                    ? `执行中 | 已执行 ${elapsed.toFixed(1)}s`
                    : currentTask?.status === 'blocked'
                      ? `阻塞 | ${assignmentText}`
                      : currentTask?.status === 'failed'
                        ? '已损失'
                        : currentTask?.status === 'done' && row.tasks.every((t) => t.status === 'done')
                          ? '已完成'
                          : currentTask?.status === 'done'
                            ? `已完成 | ${ganttTaskLabel(currentTask.taskType)}`
                            : `待执行 | ${currentStageLabel}`;

                return (
                  <tr
                    key={row.aircraftId}
                    className={`border-b border-slate-800/70 hover:bg-slate-900/40 ${rowSelected ? 'bg-cyan-950/20' : ''}`}
                    onClick={() => onSelectAircraft(row.aircraftId)}
                  >
                    <td className="px-2 py-1.5 align-top font-mono text-[10px] text-cyan-200">
                      <div>{row.aircraftId}</div>
                      {row.role && (
                        <div className="mt-0.5 text-[9px] font-normal text-slate-500">
                          {row.role === 'leader' ? '长机' : '僚机'}
                        </div>
                      )}
                    </td>
                    <td className="px-2 py-1.5 align-top text-[10px] text-sky-200/90">
                      {assignmentText}
                      {row.targetId && (
                        <div className="mt-0.5 text-[9px] text-slate-500">目标 {row.targetId}</div>
                      )}
                    </td>
                    <td className="px-2 py-1.5">
                      <div className="flex flex-col gap-0.5">
                        <div className="flex flex-wrap items-center gap-1">
                          {row.tasks.map((task, idx) => {
                            const palette = ganttTaskPalette(task.taskType, task.status);
                            const chipLabel = task.label ?? ganttTaskLabel(task.taskType);
                            return (
                              <TaskChip
                                key={task.taskId}
                                label={`${chipLabel} | ${ganttStatusLabel(task.status)}`}
                                palette={palette}
                                selected={rowSelected}
                                current={idx === row.currentIndex}
                              />
                            );
                          })}
                        </div>
                        <div className="flex flex-wrap items-start gap-1">
                          {row.tasks.map((task, idx) => (
                            <div
                              key={`${task.taskId}-pointer`}
                              className="flex min-w-[96px] shrink-0 justify-center"
                            >
                              {idx === row.currentIndex && (
                                <TaskStagePointer active={executionEnabled} />
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    </td>
                    <td className="px-2 py-1.5 align-top text-[10px] text-slate-300">{currentStageLabel}</td>
                    <td className="px-2 py-1.5 align-top text-[10px] text-amber-200/90">{statusText}</td>
                    <td
                      className={`px-2 py-1.5 align-top font-mono text-[10px] ${
                        etaRemaining != null ? 'text-emerald-300' : 'text-slate-500'
                      }`}
                      title={
                        etaRemaining != null
                          ? `${row.aircraftId} 当前任务块预估剩余 ${etaRemaining.toFixed(1)}s`
                          : undefined
                      }
                    >
                      {formatEtaSeconds(etaRemaining)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export { createTaskItem };
