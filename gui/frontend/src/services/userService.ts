import api from '@/lib/api'
import type { User } from '@/types'

export interface UserUpdateByAdmin {
  email?: string | null
  full_name?: string | null
  bio?: string | null
  phone?: string | null
  role?: string
  is_active?: boolean
}

export interface UserCreateByAdmin {
  username: string
  password: string
  email?: string | null
  full_name?: string | null
  role?: string
  is_active?: boolean
}

export const userService = {
  // 获取用户列表（仅管理员）
  async listUsers(skip: number = 0, limit: number = 100): Promise<User[]> {
    const response = await api.get('/api/v1/users/', {
      params: { skip, limit }
    })
    return response.data
  },

  // 创建用户（仅管理员）
  async createUser(data: UserCreateByAdmin): Promise<User> {
    const response = await api.post('/api/v1/users/', data)
    return response.data
  },

  // 获取单个用户详情
  async getUser(userId: number): Promise<User> {
    const response = await api.get(`/api/v1/users/${userId}`)
    return response.data
  },

  // 更新用户信息（管理员可修改角色和状态）
  async updateUser(userId: number, data: UserUpdateByAdmin): Promise<User> {
    const response = await api.put(`/api/v1/users/${userId}`, data)
    return response.data
  },

  // 删除用户（仅管理员）
  async deleteUser(userId: number): Promise<{ message: string }> {
    const response = await api.delete(`/api/v1/users/${userId}`)
    return response.data
  },

  // 切换用户启用/禁用状态
  async toggleUserActive(userId: number, isActive: boolean): Promise<User> {
    return this.updateUser(userId, { is_active: isActive })
  },

  // 修改用户角色
  async changeUserRole(userId: number, role: string): Promise<User> {
    return this.updateUser(userId, { role })
  },

  // 重置用户密码（仅管理员）
  async resetUserPassword(userId: number, newPassword: string): Promise<{ message: string }> {
    const response = await api.post(`/api/v1/users/${userId}/reset-password`, {
      new_password: newPassword
    })
    return response.data
  },
}
