export type ClusterGanttTaskStatus = 'pending' | 'running' | 'done' | 'failed' | 'blocked' | 'cancelled';

export type ClusterGanttTaskType =
  | 'wait'
  | 'takeoff'
  | 'takeoff_with_route'
  | 'patrol'
  | 'search'
  | 'area_search'
  | 'detect'
  | 'engage'
  | 'formation'
  | 'rtb'
  | 'gap_fill'
  | 'target_verify'
  | 'track_target';

export interface ClusterGanttTaskItem {
  taskId: string;
  taskType: ClusterGanttTaskType | string;
  status: ClusterGanttTaskStatus;
  durationS: number;
  startedAtS?: number;
  endedAtS?: number;
  /** Backend override for remaining time of the current block (seconds). */
  etaRemainingS?: number;
  /** Override chip label when assignment differs from task type (e.g. 漏扫补位). */
  label?: string;
}

export interface ClusterGanttRow {
  aircraftId: string;
  tasks: ClusterGanttTaskItem[];
  currentIndex: number;
  /** Current auto-assigned sub-task from simulation (e.g. 打击 A0001). */
  assignment?: string;
  role?: 'leader' | 'wingman';
  targetId?: string;
}

export interface ClusterAircraftGanttSnapshot {
  aircraft_id: string;
  role?: 'leader' | 'wingman';
  assignment: string;
  stage: string;
  stage_status: ClusterGanttTaskStatus;
  target_id?: string;
  /** Planned duration of the current assignment block (seconds). */
  estimated_duration_s?: number;
  /** Remaining ETA for the current assignment block (seconds). */
  eta_remaining_s?: number;
  /** Single-aircraft datalink loss: jump this jet to RTB. */
  comm_loss_rtb?: boolean;
  /** Pipeline stage that failed when comm_loss_rtb triggered. */
  failed_stage?: string;
}

export interface ClusterGanttPalette {
  bg: string;
  edge: string;
  text: string;
  progress: string;
}

const TASK_LABELS: Record<string, string> = {
  wait: '等待',
  takeoff: '起飞',
  takeoff_with_route: '起飞并下达航线',
  patrol: '巡逻',
  search: '搜索',
  area_search: '区域搜索',
  detect: '探测识别',
  engage: '打击',
  formation: '变阵',
  rtb: '返航',
  gap_fill: '漏扫补位',
  target_verify: '目标复核',
  track_target: '追踪目标',
};

const TASK_DURATIONS: Record<string, number> = {
  wait: 8,
  takeoff: 12,
  takeoff_with_route: 18,
  patrol: 20,
  search: 24,
  area_search: 30,
  detect: 22,
  engage: 16,
  formation: 14,
  rtb: 20,
  gap_fill: 14,
  target_verify: 12,
  track_target: 18,
};

export function normalizeGanttTaskType(taskType: string): string {
  const raw = String(taskType || '').trim().toLowerCase();
  const alias: Record<string, string> = {
    巡逻: 'patrol',
    起飞: 'takeoff',
    起飞并下发航线: 'takeoff_with_route',
    搜索: 'search',
    区域搜索: 'area_search',
    打击: 'engage',
    返航: 'rtb',
    等待: 'wait',
  };
  return alias[raw] || raw;
}

export function ganttTaskLabel(taskType: string): string {
  const t = normalizeGanttTaskType(taskType);
  return TASK_LABELS[t] || taskType;
}

export function ganttTaskDuration(taskType: string): number {
  const t = normalizeGanttTaskType(taskType);
  return TASK_DURATIONS[t] ?? 18;
}

export function ganttTaskPalette(taskType: string, status: ClusterGanttTaskStatus): ClusterGanttPalette {
  const t = normalizeGanttTaskType(taskType);
  const base: Record<string, ClusterGanttPalette> = {
    wait: { bg: '#8b3a62', edge: '#ff80da', text: '#fff0fb', progress: '#ffb8e8' },
    takeoff: { bg: '#1f9d7a', edge: '#35f0b4', text: '#eafff7', progress: '#9cffd9' },
    takeoff_with_route: { bg: '#2f7fd6', edge: '#79c6ff', text: '#edf7ff', progress: '#9bd3ff' },
    patrol: { bg: '#d07a18', edge: '#ffb15c', text: '#fff6e9', progress: '#ffd18a' },
    search: { bg: '#1aa5a5', edge: '#58f0ed', text: '#eaffff', progress: '#8ff8f2' },
    area_search: { bg: '#b98a08', edge: '#ffd45c', text: '#fff9e6', progress: '#ffe58c' },
    detect: { bg: '#1aa5a5', edge: '#58f0ed', text: '#eaffff', progress: '#8ff8f2' },
    engage: { bg: '#c84338', edge: '#ff847d', text: '#fff0ee', progress: '#ffb0aa' },
    formation: { bg: '#b32f91', edge: '#ff80da', text: '#fff0fb', progress: '#ffb8e8' },
    rtb: { bg: '#8a4fd1', edge: '#c49cff', text: '#f8f1ff', progress: '#d8bdff' },
    gap_fill: { bg: '#0e7a6d', edge: '#45e6c8', text: '#e8fff9', progress: '#8ef0dd' },
    target_verify: { bg: '#6b4c9a', edge: '#b89cff', text: '#f5efff', progress: '#d4bcff' },
    track_target: { bg: '#a8432f', edge: '#ff9a7d', text: '#fff3ef', progress: '#ffc4aa' },
  };
  const palette = base[t] ?? { bg: '#54708d', edge: '#9ec7ee', text: '#eef7ff', progress: '#b7d7ff' };

  if (status === 'done') {
    return { ...palette, bg: '#315d78', edge: '#75b9d8', text: '#d8f3ff', progress: '#9bd3e8' };
  }
  if (status === 'failed') {
    return { ...palette, bg: '#7d2632', edge: '#ff6e83', text: '#ffe9ee', progress: '#ff9aaa' };
  }
  if (status === 'cancelled') {
    return { ...palette, bg: '#465462', edge: '#8499aa', text: '#dce6ee', progress: '#aab8c4' };
  }
  return palette;
}

export function ganttStatusLabel(status: ClusterGanttTaskStatus): string {
  const map: Record<ClusterGanttTaskStatus, string> = {
    pending: '待执行',
    running: '执行中',
    done: '已完成',
    failed: '失败',
    blocked: '阻塞',
    cancelled: '已取消',
  };
  return map[status] || status;
}

export function createTaskItem(taskType: ClusterGanttTaskType | string, status: ClusterGanttTaskStatus = 'pending'): ClusterGanttTaskItem {
  const normalized = normalizeGanttTaskType(taskType);
  return {
    taskId: `${normalized}-${Math.random().toString(36).slice(2, 10)}`,
    taskType: normalized,
    status,
    durationS: ganttTaskDuration(normalized),
  };
}

export function buildDefaultGanttRows(
  aircraftIds: string[],
  preset: 'search' | 'cluster_avoidance' | 'track_strike',
  options?: { fixedWingByIndex?: boolean[] },
): ClusterGanttRow[] {
  return aircraftIds.map((aircraftId, index) => {
    const isFixedWing = options?.fixedWingByIndex
      ? Boolean(options.fixedWingByIndex[index])
      : /fixed|wing/i.test(aircraftId);
    const tasks: ClusterGanttTaskItem[] = [];
    if (!isFixedWing) {
      tasks.push(createTaskItem('wait', 'pending'));
    }
    tasks.push(createTaskItem('takeoff_with_route', 'pending'));
    if (preset === 'search' || preset === 'track_strike') {
      tasks.push(createTaskItem('area_search', 'pending'));
    } else if (preset === 'cluster_avoidance') {
      tasks.push(createTaskItem('patrol', 'pending'));
    }
    if (preset === 'track_strike') {
      tasks.push(createTaskItem('detect', 'pending'));
      tasks.push(createTaskItem('engage', 'pending'));
    }
    if (
      preset === 'search'
      || preset === 'track_strike'
      || !isFixedWing
    ) {
      tasks.push(createTaskItem('rtb', 'pending'));
    }
    return { aircraftId, tasks, currentIndex: 0 };
  });
}

export function computeRowTimelineTasks(row: ClusterGanttRow): Array<ClusterGanttTaskItem & { startS: number }> {
  let cursor = 0;
  return row.tasks.map((task) => {
    const item = { ...task, startS: cursor };
    cursor += Math.max(1, task.durationS);
    return item;
  });
}

export function getRowElapsedS(row: ClusterGanttRow, nowS: number, executionEnabled = true): number {
  if (!executionEnabled) return 0;
  const timeline = computeRowTimelineTasks(row);
  const idx = Math.max(0, Math.min(row.currentIndex, timeline.length - 1));
  const current = timeline[idx];
  if (!current) return 0;
  if (current.status === 'done') {
    if (current.startedAtS != null && current.endedAtS != null) {
      return Math.max(0, current.endedAtS - current.startedAtS);
    }
    if (current.endedAtS != null) {
      return Math.max(0, current.endedAtS - current.startS);
    }
  }
  // Prefer actual block entry time so each aircraft's current chip has its own clock.
  if (current.startedAtS != null) {
    return Math.max(0, nowS - current.startedAtS);
  }
  return Math.max(0, nowS - current.startS);
}

/** Remaining ETA for the aircraft's current task block only (not the whole mission). */
export function getRowEtaRemainingS(
  row: ClusterGanttRow,
  nowS: number,
  executionEnabled = true,
): number | null {
  if (!executionEnabled) return null;
  const current = row.tasks[row.currentIndex];
  if (!current) return null;
  if (current.status !== 'running' && current.status !== 'blocked') return null;
  if (typeof current.etaRemainingS === 'number' && Number.isFinite(current.etaRemainingS)) {
    return Math.max(0, current.etaRemainingS);
  }
  const elapsed = getRowElapsedS(row, nowS, executionEnabled);
  return Math.max(0, Math.max(1, current.durationS) - elapsed);
}

export function advanceGanttRows(rows: ClusterGanttRow[], nowS: number, executionEnabled: boolean): ClusterGanttRow[] {
  if (!executionEnabled) {
    return rows.map((row) => ({
      ...row,
      tasks: row.tasks.map((t) => ({ ...t, status: t.status === 'running' ? 'blocked' : t.status })),
    }));
  }

  return rows.map((row) => {
    const tasks = row.tasks.map((t) => ({ ...t }));
    let idx = Math.max(0, Math.min(row.currentIndex, tasks.length - 1));
    const timeline = computeRowTimelineTasks({ ...row, tasks });

    while (idx < tasks.length) {
      const task = tasks[idx];
      const startS = timeline[idx]?.startS ?? 0;
      const endS = startS + task.durationS;

      if (nowS < startS) {
        task.status = 'pending';
      } else if (nowS >= endS) {
        task.status = 'done';
        task.startedAtS = task.startedAtS ?? startS;
        task.endedAtS = endS;
        idx += 1;
        continue;
      } else {
        task.status = 'running';
        task.startedAtS = task.startedAtS ?? startS;
        for (let j = 0; j < idx; j += 1) {
          if (tasks[j].status !== 'done') {
            tasks[j].status = 'done';
            tasks[j].endedAtS = timeline[j].startS + tasks[j].durationS;
          }
        }
        for (let j = idx + 1; j < tasks.length; j += 1) {
          if (tasks[j].status === 'running') tasks[j].status = 'pending';
        }
        break;
      }
    }

    return {
      ...row,
      tasks,
      currentIndex: Math.min(idx, Math.max(0, tasks.length - 1)),
    };
  });
}

const PRESET_PIPELINE: Record<string, string[]> = {
  search: ['wait', 'takeoff_with_route', 'area_search', 'rtb'],
  cluster_avoidance: ['wait', 'takeoff_with_route', 'patrol', 'rtb'],
  track_strike: ['wait', 'takeoff_with_route', 'area_search', 'detect', 'engage', 'rtb'],
};

const PHASE_PIPELINE_INDEX: Record<string, number> = {
  idle: 0,
  takeoff: 1,
  patrol: 2,
  detect: 3,
  engage: 4,
  rtb: 5,
  completed: 6,
};

function pipelineIndexForPhase(preset: string, phase: string, pipeline?: string[]): number {
  const normalizedPreset = preset === 'cluster_avoidance' ? 'cluster_avoidance' : preset;
  const activePipeline = pipeline ?? PRESET_PIPELINE[normalizedPreset] ?? PRESET_PIPELINE.search;
  const phaseIdx = PHASE_PIPELINE_INDEX[phase] ?? 0;
  if (phase === 'detect' && normalizedPreset === 'search') {
    const idx = activePipeline.indexOf('area_search');
    return idx >= 0 ? idx : 0;
  }
  if (phase === 'detect' && normalizedPreset === 'track_strike') {
    const idx = activePipeline.indexOf('detect');
    return idx >= 0 ? idx : 0;
  }
  if (phase === 'engage') {
    const idx = activePipeline.indexOf('engage');
    return idx >= 0 ? idx : activePipeline.length - 1;
  }
  if (phase === 'patrol') {
    const key = normalizedPreset === 'cluster_avoidance' ? 'patrol' : 'area_search';
    const idx = activePipeline.indexOf(key);
    return idx >= 0 ? idx : Math.min(1, activePipeline.length - 1);
  }
  if (phase === 'takeoff') {
    const idx = activePipeline.indexOf('takeoff_with_route');
    return idx >= 0 ? idx : 0;
  }
  if (phase === 'rtb') {
    const idx = activePipeline.indexOf('rtb');
    return idx >= 0 ? idx : activePipeline.length - 1;
  }
  if (phase === 'completed') {
    return activePipeline.length;
  }
  return Math.min(phaseIdx, activePipeline.length - 1);
}

export function buildFallbackGanttSnapshots(
  aircraftIds: string[],
  preset: 'search' | 'cluster_avoidance' | 'track_strike',
  phase: string,
  formations: Array<{ leader_id?: string | null; member_ids?: string[] }> = [],
  routeEta?: { estimated_duration_s?: number | null; eta_remaining_s?: number | null } | null,
): ClusterAircraftGanttSnapshot[] {
  const leaders = new Set<string>();
  formations.forEach((group) => {
    if (group.leader_id) leaders.add(String(group.leader_id));
  });
  if (aircraftIds[0]) leaders.add(aircraftIds[0]);

  return aircraftIds.map((aircraftId) => {
    const isLeader = leaders.has(aircraftId);
    let assignment = '等待';
    let stage = 'wait';
    let stageStatus: ClusterGanttTaskStatus = 'pending';

    if (phase === 'takeoff') {
      assignment = '起飞并下达航线';
      stage = 'takeoff_with_route';
      stageStatus = 'running';
    } else if (phase === 'rtb') {
      assignment = '返航';
      stage = 'rtb';
      stageStatus = 'running';
    } else if (phase === 'completed') {
      assignment = '任务完成';
      stage = 'rtb';
      stageStatus = 'done';
    } else if (phase === 'patrol') {
      if (preset === 'cluster_avoidance') {
        assignment = isLeader ? '带队追踪' : '编队协同追踪';
        stage = 'patrol';
      } else {
        assignment = isLeader ? '带队区域搜索' : '编队跟随搜索';
        stage = 'area_search';
      }
      stageStatus = 'running';
    } else if (phase === 'detect') {
      assignment = '探测识别';
      stage = preset === 'track_strike' ? 'detect' : 'area_search';
      stageStatus = 'running';
    } else if (phase === 'engage') {
      assignment = '打击';
      stage = 'engage';
      stageStatus = 'running';
    }

    const snap: ClusterAircraftGanttSnapshot = {
      aircraft_id: aircraftId,
      role: isLeader ? 'leader' : 'wingman',
      assignment,
      stage,
      stage_status: stageStatus,
    };

    if (
      stageStatus === 'running'
      && routeEta
      && (
        stage === 'patrol'
        || stage === 'area_search'
        || stage === 'rtb'
        || stage === 'detect'
        || stage === 'engage'
        || stage === 'takeoff_with_route'
      )
    ) {
      if (typeof routeEta.estimated_duration_s === 'number' && Number.isFinite(routeEta.estimated_duration_s)) {
        snap.estimated_duration_s = routeEta.estimated_duration_s;
      }
      if (typeof routeEta.eta_remaining_s === 'number' && Number.isFinite(routeEta.eta_remaining_s)) {
        snap.eta_remaining_s = routeEta.eta_remaining_s;
      }
    }

    return snap;
  });
}

export function syncGanttRowsFromSimulation(
  rows: ClusterGanttRow[],
  preset: 'search' | 'cluster_avoidance' | 'track_strike',
  phase: string,
  snapshots: ClusterAircraftGanttSnapshot[],
  taskRunning: boolean,
  nowS = 0,
): ClusterGanttRow[] {
  if (snapshots.length === 0) return rows;
  const snapMap = new Map(snapshots.map((item) => [item.aircraft_id, item]));
  return rows.map((row) => {
    const snap = snapMap.get(row.aircraftId);
    if (!snap) return row;

    const rowPipeline = row.tasks.map((task) => normalizeGanttTaskType(task.taskType));
    const globalProgressIdx = pipelineIndexForPhase(preset, phase, rowPipeline);
    const specialStage = normalizeGanttTaskType(snap.stage);
    const isCommLossRtb =
      Boolean(snap.comm_loss_rtb)
      || (specialStage === 'rtb' && Boolean(snap.failed_stage));
    const failedStage = normalizeGanttTaskType(snap.failed_stage || '');
    const failedIdx = failedStage ? rowPipeline.indexOf(failedStage) : -1;
    const rtbIdx = rowPipeline.indexOf('rtb');
    // When failed_stage is a special overlay (gap_fill/track), fail the current fleet block.
    const interruptIdx =
      failedIdx >= 0
        ? failedIdx
        : isCommLossRtb
          ? Math.min(globalProgressIdx, Math.max(0, (rtbIdx >= 0 ? rtbIdx : rowPipeline.length) - 1))
          : -1;

    const tasks = row.tasks.map((task) => {
      const normalized = normalizeGanttTaskType(task.taskType);
      const taskPipelineIdx = rowPipeline.indexOf(normalized);
      let status: ClusterGanttTaskStatus = 'pending';
      let label: string | undefined;

      if (isCommLossRtb && taskRunning && phase !== 'idle') {
        if (interruptIdx >= 0 && taskPipelineIdx >= 0 && taskPipelineIdx < interruptIdx) {
          status = 'done';
        } else if (interruptIdx >= 0 && taskPipelineIdx === interruptIdx && normalized !== 'rtb') {
          status = 'failed';
          label = '通信中断';
        } else if (
          interruptIdx >= 0
          && rtbIdx >= 0
          && taskPipelineIdx > interruptIdx
          && taskPipelineIdx < rtbIdx
        ) {
          status = 'cancelled';
        } else if (normalized === 'rtb') {
          status = snap.stage_status === 'done' ? 'done' : 'running';
          label = snap.assignment || '通信中断返航';
        } else if (phase === 'completed') {
          status = 'done';
        } else {
          status = 'pending';
        }
      } else if (!taskRunning || phase === 'idle') {
        status = 'pending';
      } else if (taskPipelineIdx >= 0 && taskPipelineIdx < globalProgressIdx) {
        status = 'done';
      } else if (taskPipelineIdx === globalProgressIdx) {
        status = snap.stage_status === 'blocked' ? 'blocked' : 'running';
      } else if (phase === 'completed') {
        status = 'done';
      }

      if (!isCommLossRtb) {
        if (['gap_fill', 'target_verify', 'track_target'].includes(specialStage)) {
          if (['area_search', 'patrol', 'search', 'detect'].includes(normalized)) {
            status = snap.stage_status === 'blocked' ? 'blocked' : 'running';
            label = snap.assignment;
          }
        }
        if (normalized === specialStage && snap.stage_status) {
          status = snap.stage_status;
          label = snap.assignment;
        }
      }

      const isActive = status === 'running' || status === 'blocked';
      const wasActive = task.status === 'running' || task.status === 'blocked' || task.status === 'failed';
      const sameBlock =
        wasActive
        && isActive
        && (task.label ?? '') === (label ?? '')
        && normalizeGanttTaskType(task.taskType) === normalized;
      let startedAtS = task.startedAtS;
      let endedAtS = task.endedAtS;
      if (isActive) {
        startedAtS = sameBlock && task.startedAtS != null ? task.startedAtS : nowS;
        endedAtS = undefined;
      } else if (status === 'done' || status === 'failed' || status === 'cancelled') {
        if (wasActive && task.startedAtS != null) {
          startedAtS = task.startedAtS;
          endedAtS = task.endedAtS ?? nowS;
        } else if (status === 'failed' && task.startedAtS == null) {
          startedAtS = nowS;
          endedAtS = nowS;
        }
      } else {
        startedAtS = undefined;
        endedAtS = undefined;
      }

      const next: ClusterGanttTaskItem = {
        ...task,
        status,
        label,
        startedAtS,
        endedAtS,
        etaRemainingS: undefined,
      };

      if (isActive) {
        if (typeof snap.estimated_duration_s === 'number' && Number.isFinite(snap.estimated_duration_s)) {
          next.durationS = Math.max(1, snap.estimated_duration_s);
        }
        if (typeof snap.eta_remaining_s === 'number' && Number.isFinite(snap.eta_remaining_s)) {
          next.etaRemainingS = Math.max(0, snap.eta_remaining_s);
        }
      }

      return next;
    });

    let currentIndex = tasks.findIndex((task) => task.status === 'running' || task.status === 'blocked');
    if (currentIndex < 0 && isCommLossRtb) {
      currentIndex = tasks.findIndex((task) => normalizeGanttTaskType(task.taskType) === 'rtb');
    }
    if (currentIndex < 0 && phase === 'completed') {
      currentIndex = Math.max(0, tasks.length - 1);
    }
    if (currentIndex < 0) {
      currentIndex = Math.min(globalProgressIdx, Math.max(0, tasks.length - 1));
    }

    return {
      ...row,
      tasks,
      currentIndex,
      assignment: snap.assignment,
      role: snap.role,
      targetId: snap.target_id,
    };
  });
}

/** Mark running/pending tasks failed when simulation reports aircraft destroyed. */
export function applyAircraftStatusToGanttRows(
  rows: ClusterGanttRow[],
  aircrafts: Array<{ id: string; status?: string }>,
): ClusterGanttRow[] {
  const destroyed = new Set(
    aircrafts.filter((item) => item.status === 'destroyed').map((item) => item.id),
  );
  if (destroyed.size === 0) return rows;

  return rows.map((row) => {
    if (!destroyed.has(row.aircraftId)) return row;
    const tasks = row.tasks.map((task) => {
      if (task.status === 'done' || task.status === 'failed' || task.status === 'cancelled') {
        return task;
      }
      return { ...task, status: 'failed' as ClusterGanttTaskStatus };
    });
    const failedIndex = tasks.findIndex((task) => task.status === 'failed');
    return {
      ...row,
      tasks,
      currentIndex: failedIndex >= 0 ? failedIndex : row.currentIndex,
    };
  });
}
