import api from '@/lib/api'

export type SystemImportCommitRequest = {
  job_id: number
  conflict_strategy?: 'reject' | 'rename' | 'new_version' | 'overwrite'
  name?: string | null
}

export type SystemExportRequest = {
  runtime_task_id?: number | null
  asset_id?: number | null
  asset_type?: string
  metrics?: Record<string, unknown> | null
}

export const systemDataService = {
  async listAssets(params?: { asset_type?: string; limit?: number; offset?: number }) {
    const response = await api.get('/api/v1/system/data/assets', { params })
    return response.data
  },

  async getAsset(assetId: number) {
    const response = await api.get(`/api/v1/system/data/assets/${assetId}`)
    return response.data
  },

  async downloadAsset(assetId: number): Promise<Blob> {
    const response = await api.get(`/api/v1/system/data/assets/${assetId}/download`, {
      responseType: 'blob',
    })
    return response.data
  },

  async deleteAsset(assetId: number) {
    const response = await api.delete(`/api/v1/system/data/assets/${assetId}`)
    return response.data
  },

  async getAssetAssignments(assetId: number): Promise<{ asset_id: number; assignments: Array<{ user_id: number; username: string; expires_at?: string | null }> }> {
    const response = await api.get(`/api/v1/system/data/assets/${assetId}/assignments`)
    return response.data
  },

  async updateAssetAssignments(assetId: number, userIds: number[]) {
    const response = await api.put(`/api/v1/system/data/assets/${assetId}/assignments`, { user_ids: userIds })
    return response.data
  },

  async validateImport(file: File) {
    const form = new FormData()
    form.append('file', file)
    const response = await api.post('/api/v1/system/data/imports/validate', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    return response.data
  },

  async commitImport(payload: SystemImportCommitRequest) {
    const response = await api.post('/api/v1/system/data/imports/commit', payload)
    return response.data
  },

  async exportData(payload: SystemExportRequest) {
    const response = await api.post('/api/v1/system/data/exports', payload)
    return response.data
  },

  async listJobs(params?: { limit?: number; offset?: number }) {
    const response = await api.get('/api/v1/system/data/jobs', { params })
    return response.data
  },

  async getJob(jobId: number) {
    const response = await api.get(`/api/v1/system/data/jobs/${jobId}`)
    return response.data
  },
}

export default systemDataService
