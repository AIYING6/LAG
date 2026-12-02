import api from '@/lib/api'
import type { TrainingTask, TrainingEpisode, TrainingEpisodeResult } from '@/types'

/**
 * 任务统计信息（对应后端 TaskStats schema）
 */
export interface TaskStats {
  task_id: number
  total_episodes: number
  completed_episodes: number
  avg_reward: number
  max_reward: number
  min_reward: number
  win_rate: number
  avg_episode_length: number
  reward_history: Array<Record<string, any>>
}

export const trainingService = {
  /**
   * 获取训练任务列表
   * 后端返回 List[TaskResponse]（非分页），前端做分页处理
   * @param params.page - 页码（1-based，前端分页用）
   * @param params.size - 每页大小（前端分页用）
   * @param params.status - 状态过滤
   */
  async getTasks(params?: {
    page?: number
    size?: number
    status?: string
  }): Promise<{ items: TrainingTask[]; total: number; pages: number }> {
    // 后端使用 skip/limit 参数，返回平坦数组
    const response = await api.get('/api/v1/training/tasks', {
      params: {
        skip: 0,
        limit: 500, // 获取全部，前端做分页
        status_filter: params?.status,
      }
    })
    const allTasks: TrainingTask[] = response.data

    // 前端分页处理
    const page = params?.page ?? 1
    const size = params?.size ?? 20
    const total = allTasks.length
    const pages = Math.ceil(total / size)
    const start = (page - 1) * size
    const items = allTasks.slice(start, start + size)

    return { items, total, pages }
  },

  // 获取训练任务详情
  async getTask(taskId: number): Promise<TrainingTask> {
    const response = await api.get(`/api/v1/training/tasks/${taskId}`)
    return response.data
  },

  // 创建训练任务（与后端 TaskCreate schema 对齐）
  async createTask(data: {
    name: string
    description?: string
    algorithm: string
    scenario_id?: number
    total_episodes?: number
    config?: Record<string, any>
  }): Promise<TrainingTask> {
    const response = await api.post('/api/v1/training/tasks', data)
    return response.data
  },

  // 更新训练任务（与后端 TaskUpdate schema 对齐，使用 PUT）
  async updateTask(taskId: number, data: {
    name?: string
    description?: string
    total_episodes?: number
    config?: Record<string, any>
  }): Promise<TrainingTask> {
    const response = await api.put(`/api/v1/training/tasks/${taskId}`, data)
    return response.data
  },

  // 删除训练任务
  async deleteTask(taskId: number): Promise<void> {
    await api.delete(`/api/v1/training/tasks/${taskId}`)
  },

  // 启动训练任务
  async startTask(taskId: number): Promise<TrainingTask> {
    const response = await api.post(`/api/v1/training/tasks/${taskId}/start`)
    return response.data
  },

  // 停止训练任务
  async stopTask(taskId: number): Promise<TrainingTask> {
    const response = await api.post(`/api/v1/training/tasks/${taskId}/stop`)
    return response.data
  },

  // 暂停训练任务
  async pauseTask(taskId: number): Promise<TrainingTask> {
    const response = await api.post(`/api/v1/training/tasks/${taskId}/pause`)
    return response.data
  },

  // 恢复训练任务
  async resumeTask(taskId: number): Promise<TrainingTask> {
    const response = await api.post(`/api/v1/training/tasks/${taskId}/resume`)
    return response.data
  },

  // 获取训练回合数据（后端返回 List[EpisodeResponse]，非分页）
  async getEpisodes(taskId: number, params?: {
    skip?: number
    limit?: number
  }): Promise<TrainingEpisode[]> {
    const response = await api.get(`/api/v1/training/tasks/${taskId}/episodes`, {
      params: {
        skip: params?.skip ?? 0,
        limit: params?.limit ?? 100,
      }
    })
    return response.data
  },

  async getEpisodeResults(taskId: number, params?: {
    skip?: number
    limit?: number
  }): Promise<TrainingEpisodeResult[]> {
    const response = await api.get(`/api/v1/training/tasks/${taskId}/episode-results`, {
      params: {
        skip: params?.skip ?? 0,
        limit: params?.limit ?? 100,
      }
    })
    return response.data
  },

  // 获取训练任务统计（对应后端 /stats 端点）
  async getTaskStats(taskId: number): Promise<TaskStats> {
    const response = await api.get(`/api/v1/training/tasks/${taskId}/stats`)
    return response.data
  },

  // ============================================================
  //  Phase 2 新增 API 调用
  // ============================================================

  // 获取训练日志
  async getLogs(taskId: number, limit: number = 200): Promise<LogEntry[]> {
    const response = await api.get(`/api/v1/training/tasks/${taskId}/logs`, {
      params: { limit },
    })
    return response.data
  },

  // 获取检查点列表
  async getCheckpoints(taskId: number): Promise<CheckpointDetail[]> {
    const response = await api.get(`/api/v1/training/tasks/${taskId}/checkpoints`)
    return response.data
  },

  // 手动扫描检查点
  async scanCheckpoints(taskId: number): Promise<CheckpointDetail[]> {
    const response = await api.post(`/api/v1/training/tasks/${taskId}/checkpoints/scan`)
    return response.data
  },

  // 下载检查点（返回下载 URL）
  getCheckpointDownloadUrl(taskId: number, checkpointId: number): string {
    const baseUrl = api.defaults.baseURL || ''
    return `${baseUrl}/api/v1/training/tasks/${taskId}/checkpoints/${checkpointId}/download`
  },

  // 获取任务实时运行状态
  async getTaskStatus(taskId: number): Promise<RuntimeStatus> {
    const response = await api.get(`/api/v1/training/tasks/${taskId}/status`)
    return response.data
  },

  // ============================================================
  //  Phase 3 新增 API：评估渲染 / 战术统计 / 战场统计
  // ============================================================

  // 启动评估渲染
  async startEvalRender(taskId: number, params: EvalRenderRequest): Promise<EvalRenderStatus> {
    const response = await api.post(`/api/v1/training/tasks/${taskId}/eval-render`, params)
    return response.data
  },

  async startDirectEvalRender(params: EvalRenderRequest): Promise<EvalRenderStatus> {
    const response = await api.post('/api/v1/training/eval-render/direct', params)
    return response.data
  },

  // 获取评估渲染状态
  async getEvalRenderStatus(taskId: number, renderId: string): Promise<EvalRenderStatus> {
    const response = await api.get(`/api/v1/training/tasks/${taskId}/eval-render/${renderId}`)
    return response.data
  },

  async getDirectEvalRenderStatus(renderId: string): Promise<EvalRenderStatus> {
    const response = await api.get(`/api/v1/training/eval-render/${renderId}`)
    return response.data
  },

  // 获取ACMI文件下载URL
  getAcmiDownloadUrl(taskId: number, renderId: string, filename: string): string {
    const baseUrl = api.defaults.baseURL || ''
    return `${baseUrl}/api/v1/training/tasks/${taskId}/eval-render/${renderId}/acmi/${filename}`
  },

  getDirectAcmiDownloadUrl(renderId: string, filename: string): string {
    const baseUrl = api.defaults.baseURL || ''
    return `${baseUrl}/api/v1/training/eval-render/${renderId}/acmi/${filename}`
  },

  // 获取战术统计
  async getTacticsStats(taskId: number): Promise<TacticsStatsResponse> {
    const response = await api.get(`/api/v1/training/tasks/${taskId}/tactics-stats`)
    return response.data
  },

  // 获取战场统计
  async getBattleStats(taskId: number): Promise<BattleStatsResponse> {
    const response = await api.get(`/api/v1/training/tasks/${taskId}/battle-stats`)
    return response.data
  },
}

// ============================================================
//  新增类型定义
// ============================================================

export interface LogEntry {
  id: number
  timestamp: string
  level: 'info' | 'warning' | 'error' | 'debug'
  message: string
}

export interface CheckpointDetail {
  id: number
  task_id: number
  name: string | null
  file_path: string
  episode: number
  reward: number | null
  win_rate: number | null
  is_best: boolean
  size: string | null
  created_at: string
}

export interface RuntimeStatus {
  task_id: number
  running: boolean
  pid: number | null
  elapsed_time: string | null
  resource_usage: {
    cpu_percent?: number
    memory_percent?: number
    memory_mb?: number
    gpu_percent?: number
    gpu_memory_percent?: number
  } | null
}

// ============================================================
//  Phase 3 新增类型：评估渲染 / 战术统计 / 战场统计
// ============================================================

export interface EvalRenderRequest {
  checkpoint_id?: number | null
  checkpoint_path?: string | null
  algorithm?: string | null
  num_episodes?: number
  use_selfplay?: boolean
  enemy_checkpoint_id?: number | null
  scenario_name?: string | null
}

export interface EvalRenderStatus {
  task_id?: number | null
  stream_task_id?: number | null
  scope?: 'task' | 'direct'
  render_id: string
  status: 'pending' | 'running' | 'completed' | 'failed'
  progress: number
  acmi_files: string[]
  error: string | null
  started_at: string | null
  finished_at: string | null
}

export interface TacticsStatsResponse {
  task_id: number
  total_episodes: number
  tactics_usage: Record<string, number>
  tactics_win_rate: Record<string, number>
  phase_stats: Record<string, { count: number; avg_reward: number; win_rate: number; wins: number; total_reward: number }>
  maneuver_counts: Record<string, number>
  weapon_stats: Record<string, { fired: number; hit: number; kills: number; hit_rate?: number }>
}

export interface BattleStatsResponse {
  task_id: number
  total_episodes: number
  wins: number
  losses: number
  draws: number
  win_rate: number
  exchange_ratio: number
  survival_rate: number
  first_shot_kill_rate: number
  phase_win_rates: Array<{ start: number; end: number; win_rate: number; avg_reward: number }>
  reward_distribution: Record<string, number>
  length_distribution: Record<string, number>
  elo_history: Array<{ episode: number; elo: number }>
}
