import api from '@/lib/api'

export type LogSettingsUpdate = {
  retention_days: number
  archive_enabled: boolean
}

export const systemLogService = {
  async listFiles() {
    const response = await api.get('/api/v1/system/logs/files')
    return response.data
  },

  async getFile(
    fileId: string,
    params?: { keyword?: string; level?: string; limit?: number; offset?: number },
  ) {
    const response = await api.get(`/api/v1/system/logs/files/${encodeURIComponent(fileId)}`, {
      params,
    })
    return response.data
  },

  async downloadFile(fileId: string): Promise<Blob> {
    const response = await api.get(
      `/api/v1/system/logs/files/${encodeURIComponent(fileId)}/download`,
      { responseType: 'blob' },
    )
    return response.data
  },

  async exportLogs(payload: { file_ids?: string[] | null } = {}): Promise<Blob> {
    const response = await api.post('/api/v1/system/logs/export', payload, {
      responseType: 'blob',
    })
    return response.data
  },

  async archiveLogs() {
    const response = await api.post('/api/v1/system/logs/archive')
    return response.data
  },

  async deleteFile(fileId: string) {
    const response = await api.delete(`/api/v1/system/logs/files/${encodeURIComponent(fileId)}`)
    return response.data
  },

  async listAuditLogs(params?: {
    keyword?: string
    module?: string
    action?: string
    limit?: number
    offset?: number
  }) {
    const response = await api.get('/api/v1/system/audit-logs', { params })
    return response.data
  },

  async exportAuditLogs(payload: Record<string, unknown> = {}): Promise<Blob> {
    const response = await api.post('/api/v1/system/audit-logs/export', payload, {
      responseType: 'blob',
    })
    return response.data
  },

  async listClusterTaskLogs(params?: {
    keyword?: string
    runtime_task_id?: number
    limit?: number
    offset?: number
  }) {
    const response = await api.get('/api/v1/system/cluster-task-logs', { params })
    return response.data
  },

  async getSettings() {
    const response = await api.get('/api/v1/system/log-settings')
    return response.data
  },

  async updateSettings(payload: LogSettingsUpdate) {
    const response = await api.put('/api/v1/system/log-settings', payload)
    return response.data
  },
}

export default systemLogService
