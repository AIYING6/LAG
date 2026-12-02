import api from '@/lib/api'
import type { LoginRequest, LoginResponse, RegisterRequest, User, UserUpdateRequest, PasswordChangeRequest } from '@/types'

export const authService = {
  // 登录
  async login(data: LoginRequest): Promise<LoginResponse> {
    const response = await api.post('/api/v1/auth/login', data)
    return response.data
  },

  // 注册
  async register(data: RegisterRequest): Promise<User> {
    const response = await api.post('/api/v1/auth/register', data)
    return response.data
  },

  // 刷新 Token
  async refreshToken(refreshToken: string): Promise<{ access_token: string; refresh_token: string }> {
    const response = await api.post('/api/v1/auth/refresh', {
      refresh_token: refreshToken,
    })
    return response.data
  },

  // 登出
  async logout(): Promise<void> {
    await api.post('/api/v1/auth/logout')
  },

  // 获取当前用户信息
  async getCurrentUser(): Promise<User> {
    const response = await api.get('/api/v1/users/me')
    return response.data
  },

  // 更新当前用户信息
  async updateCurrentUser(data: UserUpdateRequest): Promise<User> {
    const response = await api.put('/api/v1/users/me', data)
    return response.data
  },

  // 修改密码
  async changePassword(data: PasswordChangeRequest): Promise<{ message: string }> {
    const response = await api.post('/api/v1/users/me/password', data)
    return response.data
  },

  // 上传头像
  async uploadAvatar(file: File): Promise<User> {
    const formData = new FormData()
    formData.append('file', file)
    const response = await api.post('/api/v1/users/me/avatar', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })
    return response.data
  },

  // 删除头像
  async deleteAvatar(): Promise<User> {
    const response = await api.delete('/api/v1/users/me/avatar')
    return response.data
  },

  // 申请邮箱验证链接（返回 token，前端可拼接 /verify-email?token=...）
  async requestEmailVerification(): Promise<{ message: string; token?: string | null; expires_in?: number | null }> {
    const response = await api.post('/api/v1/users/me/verify-email/request')
    return response.data
  },

  // 验证邮箱（无需登录，凭 token 即可）
  async verifyEmail(token: string): Promise<User> {
    const response = await api.get('/api/v1/users/verify-email', { params: { token } })
    return response.data
  },
}
