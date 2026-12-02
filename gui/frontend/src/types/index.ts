// 集群控制相关类型
export * from './clusterControl'

// 用户相关类型
export interface User {
  id: number
  username: string
  email: string | null
  full_name?: string | null
  role: 'admin' | 'developer' | 'user'
  is_active: boolean
  is_verified: boolean
  avatar?: string | null
  bio?: string | null
  phone?: string | null
  created_at: string
  updated_at?: string | null
  last_login_at?: string | null
}

export interface UserUpdateRequest {
  email?: string | null
  full_name?: string | null
  bio?: string | null
  phone?: string | null
  avatar?: string | null
}

export interface PasswordChangeRequest {
  current_password: string
  new_password: string
}

export interface LoginRequest {
  username: string
  password: string
}

export interface LoginResponse {
  access_token: string
  refresh_token: string
  token_type: string
  // 后端当前未返回 expires_in，保留为可选字段避免类型不一致
  expires_in?: number
  user: User
}

export interface RegisterRequest {
  username: string
  email: string
  password: string
  full_name?: string
}

// 训练任务相关类型（与后端 TaskResponse schema 对齐）
export interface TrainingTask {
  id: number
  name: string
  description?: string | null
  status: 'pending' | 'starting' | 'running' | 'paused' | 'completed' | 'failed' | 'cancelled'
  algorithm: string
  scenario_id?: number | null
  config?: Record<string, any> | null

  total_episodes: number
  current_episode: number
  progress_percent: number

  best_reward?: number | null
  avg_reward?: number | null
  win_rate?: number | null

  checkpoint_path?: string | null
  error_message?: string | null

  started_at?: string | null
  finished_at?: string | null
  created_at: string
  updated_at: string

  // 前端兼容字段（从后端字段计算/映射）
  /** @deprecated 请使用 name */
  task_name?: string
  /** @deprecated 请使用 progress_percent */
  progress?: number
}

// 训练回合（与后端 EpisodeResponse schema 对齐）
export interface TrainingEpisode {
  id: number
  task_id: number
  episode_num: number
  reward?: number | null
  length?: number | null
  win?: boolean | null
  actor_loss?: number | null
  critic_loss?: number | null
  entropy?: number | null
  extra_data?: Record<string, any> | null
  created_at: string
}

export interface TrainingEpisodeResult {
  id: number
  task_id: number
  episode_num: number
  reward: number
  length?: number | null
  created_at: string
}

export interface TrainingMetrics {
  episode: number
  reward: number
  length: number
  win_rate?: number
  loss?: number
  timestamp: string
}

// 仪表板统计
// 分页参数
// 分页响应
export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  size: number
  pages: number
  page_size?: number
  total_pages?: number
}
