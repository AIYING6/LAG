/**
 * 场景管理服务
 */
import api from '@/lib/api'

// ========== 类型定义 ==========

export interface ScenarioFile {
  name: string
  path: string
  full_path: string
  directory: string
  size: number
  modified_time: string
  scenario_type: string | null
}

export interface ScenarioFileContent {
  name: string
  path: string
  content: string
}

export interface ScenarioStats {
  total_files: number
  total_db_scenarios: number
  by_type: Record<string, number>
}

export interface ScenarioValidationResult {
  is_valid: boolean
  errors: string[]
  warnings: string[]
  aircraft_info: {
    total_count: number
    blue_count: number
    red_count: number
    aircraft_list: Array<{
      id: string
      color: string
      model: string
    }>
  } | null
}

export interface Scenario {
  id: number
  name: string
  description: string | null
  scenario_type: string
  config: Record<string, any> | null
  is_public: boolean
  tags: string[] | null
  thumbnail_url: string | null
  user_id: number | null
  created_at: string
  updated_at: string
}

export interface ScenarioCreate {
  name: string
  description?: string
  scenario_type?: string
  config?: Record<string, any>
  is_public?: boolean
  tags?: string[]
}

export interface ScenarioUpdate {
  name?: string
  description?: string
  scenario_type?: string
  config?: Record<string, any>
  is_public?: boolean
  tags?: string[]
}

// ========== 服务 ==========

export const scenarioService = {
  // ========== 文件系统相关 ==========

  /**
   * 获取场景配置文件列表
   */
  async getScenarioFiles(params?: {
    scenario_type?: string
  }): Promise<ScenarioFile[]> {
    const response = await api.get('/api/v1/scenarios/files', { params })
    return response.data
  },

  /**
   * 获取场景文件内容
   */
  async getFileContent(path: string): Promise<ScenarioFileContent> {
    const response = await api.get('/api/v1/scenarios/files/content', {
      params: { path },
    })
    return response.data
  },

  /**
   * 更新场景文件内容
   */
  async updateFileContent(
    path: string,
    content: string,
    options?: {
      failIfExists?: boolean
    },
  ): Promise<{ message: string; path: string }> {
    const response = await api.put('/api/v1/scenarios/files/content', { content }, {
      params: {
        path,
        fail_if_exists: options?.failIfExists ?? false,
      },
    })
    return response.data
  },

  /**
   * 删除场景文件
   */
  async deleteFile(path: string): Promise<{ message: string; path: string }> {
    const response = await api.delete('/api/v1/scenarios/files', {
      params: { path },
    })
    return response.data
  },

  /**
   * 下载场景文件
   */
  async downloadFile(path: string): Promise<Blob> {
    const response = await api.get('/api/v1/scenarios/files/download', {
      params: { path },
      responseType: 'blob',
    })
    return response.data
  },

  /**
   * 复制场景文件
   */
  async copyFile(sourcePath: string, targetPath: string): Promise<{
    message: string
    source_path: string
    target_path: string
  }> {
    const response = await api.post('/api/v1/scenarios/files/copy', {
      source_path: sourcePath,
      target_path: targetPath,
    })
    return response.data
  },

  /**
   * 获取场景统计信息
   */
  async getStats(): Promise<ScenarioStats> {
    const response = await api.get('/api/v1/scenarios/stats')
    return response.data
  },

  /**
   * 验证场景配置
   */
  async validateScenario(yamlContent: string): Promise<ScenarioValidationResult> {
    const response = await api.post('/api/v1/scenarios/validate', { yaml_content: yamlContent })
    return response.data
  },

  // ========== 数据库场景相关 ==========

  /**
   * 获取数据库场景列表
   */
  async getScenarios(params?: {
    skip?: number
    limit?: number
    scenario_type?: string
  }): Promise<Scenario[]> {
    const response = await api.get('/api/v1/scenarios/', { params })
    return response.data
  },

  /**
   * 获取场景详情
   */
  async getScenario(scenarioId: number): Promise<Scenario> {
    const response = await api.get(`/api/v1/scenarios/${scenarioId}`)
    return response.data
  },

  /**
   * 创建场景
   */
  async createScenario(data: ScenarioCreate): Promise<Scenario> {
    const response = await api.post('/api/v1/scenarios/', data)
    return response.data
  },

  /**
   * 更新场景
   */
  async updateScenario(scenarioId: number, data: ScenarioUpdate): Promise<Scenario> {
    const response = await api.put(`/api/v1/scenarios/${scenarioId}`, data)
    return response.data
  },

  /**
   * 删除场景
   */
  async deleteScenario(scenarioId: number): Promise<{ message: string }> {
    const response = await api.delete(`/api/v1/scenarios/${scenarioId}`)
    return response.data
  },

  /**
   * 复制场景
   */
  async duplicateScenario(scenarioId: number): Promise<Scenario> {
    const response = await api.post(`/api/v1/scenarios/${scenarioId}/duplicate`)
    return response.data
  },
}

export default scenarioService
