import api from '@/lib/api'

export type MeImportCommitRequest = {
  job_id: number
  conflict_strategy?: 'reject' | 'rename' | 'new_version' | 'overwrite'
  name?: string | null
}

export type MeExportRequest = {
  runtime_task_id: number
  /** 统一导出整任务的完整数据包（配置 + 编队 + 航线 + 结果 + 日志 + 轨迹）。 */
  export_kind?: 'full_package' | 'mission_package' | 'result_package' | 'config_only'
  metrics?: Record<string, unknown> | null
}

export type MeSaveResultRequest = {
  runtime_task_id: number
  name?: string | null
  metrics?: Record<string, unknown> | null
}

export type MeClusterTaskSummary = {
  id: number
  runtime_task_id: number
  mission_id?: string | null
  preset_mission_type?: string | null
  decision_mode?: string | null
  execution_mode?: string | null
  state?: string | null
  phase?: string | null
  formation_count?: number
  aircraft_count?: number
  created_at?: string | null
  updated_at?: string | null
  completed_at?: string | null
}

export type MeClusterTaskDetail = MeClusterTaskSummary & {
  formation_store?: Array<Record<string, unknown>> | Record<string, unknown> | null
  aircraft_coordinates?: Array<Record<string, unknown>> | null
  config_snapshot?: Record<string, unknown> | null
  result_summary?: Record<string, unknown> | null
}

export type MeClusterTaskLog = {
  id: number
  task_id: number
  timestamp?: string | null
  phase?: string | null
  action?: string | null
  status?: string | null
  message?: string | null
  reason?: string | null
  correlation_id?: string | null
  payload?: unknown
}

export type MeTelemetryAircraft = {
  id: string
  lat: number
  lon: number
  alt?: number
  heading?: number
  speed?: number
  status?: string | null
  coalition?: string | null
  model?: string | null
}

export type MeTelemetrySample = {
  t?: number
  step?: number
  phase?: string | null
  wall_ts?: number
  aircraft: MeTelemetryAircraft[]
}

export type MeTelemetryResponse = {
  runtime_task_id: number
  sample_count: number
  aircraft_ids: string[]
  t_start?: number | null
  t_end?: number | null
  available: boolean
  samples: MeTelemetrySample[]
  returned?: number
  stride?: number
}

export const meDataService = {
  async listAssets(params?: { asset_type?: string; limit?: number }) {
    const response = await api.get('/api/v1/me/data/assets', { params })
    return response.data
  },

  async getAsset(assetId: number) {
    const response = await api.get(`/api/v1/me/data/assets/${assetId}`)
    return response.data
  },

  async downloadAsset(assetId: number): Promise<Blob> {
    const response = await api.get(`/api/v1/me/data/assets/${assetId}/download`, {
      responseType: 'blob',
    })
    return response.data
  },

  async listTasks(params?: { limit?: number; offset?: number }) {
    const response = await api.get('/api/v1/me/data/tasks', { params })
    return response.data as MeClusterTaskSummary[]
  },

  async getTask(runtimeTaskId: number) {
    const response = await api.get(`/api/v1/me/data/tasks/${runtimeTaskId}`)
    return response.data as MeClusterTaskDetail
  },

  async listTaskLogs(runtimeTaskId: number, params?: { limit?: number; offset?: number }) {
    const response = await api.get(`/api/v1/me/data/tasks/${runtimeTaskId}/logs`, { params })
    return response.data as MeClusterTaskLog[]
  },

  async getTaskTelemetry(
    runtimeTaskId: number,
    params?: { limit?: number; stride?: number; aircraft_id?: string },
  ) {
    const response = await api.get(`/api/v1/me/data/tasks/${runtimeTaskId}/telemetry`, {
      params,
      // @ts-expect-error custom axios flag consumed by interceptor
      silent: true,
    })
    return response.data as MeTelemetryResponse
  },

  async listTemplates() {
    const response = await api.get('/api/v1/me/data/templates')
    return response.data
  },

  async validateImport(file: File) {
    const form = new FormData()
    form.append('file', file)
    const response = await api.post('/api/v1/me/data/imports/validate', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    return response.data
  },

  async commitImport(payload: MeImportCommitRequest) {
    const response = await api.post('/api/v1/me/data/imports/commit', payload)
    return response.data
  },

  /** 把完整数据包还原成一条新的任务记录（配置 / 结果 / 日志 / 轨迹）。 */
  async restoreImport(file: File) {
    const form = new FormData()
    form.append('file', file)
    const response = await api.post('/api/v1/me/data/imports/restore', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    return response.data as MeClusterTaskDetail
  },

  async listImports(limit = 50) {
    const response = await api.get('/api/v1/me/data/imports', { params: { limit } })
    return response.data
  },

  async createExport(payload: MeExportRequest) {
    const response = await api.post('/api/v1/me/data/exports', payload)
    return response.data
  },

  async listExports(limit = 50) {
    const response = await api.get('/api/v1/me/data/exports', { params: { limit } })
    return response.data
  },

  async downloadExport(exportId: number): Promise<Blob> {
    const response = await api.get(`/api/v1/me/data/exports/${exportId}/download`, {
      responseType: 'blob',
    })
    return response.data
  },

  async saveResult(payload: MeSaveResultRequest) {
    const response = await api.post('/api/v1/me/data/results/save', payload)
    return response.data
  },

  async exportTaskLogs(runtimeTaskId: number) {
    const response = await api.post('/api/v1/me/data/logs/export', null, {
      params: { runtime_task_id: runtimeTaskId },
    })
    return response.data
  },
}

export default meDataService
