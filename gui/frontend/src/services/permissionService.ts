import api from '@/lib/api'
import type { PermissionGrant } from '@/store/authStore'

export type PermissionCatalogItem = {
  code: string
  module: string
  resource: string
  action: string
  description?: string
}

export type UserPermissionOverride = {
  code: string
  effect: 'allow' | 'deny'
  scope?: 'own' | 'assigned' | 'all'
  expires_at?: string | null
}

export type UserPermissionDetail = {
  user_id: number
  role: string
  role_defaults: Array<{ code: string; scope?: string; description?: string }>
  overrides: Array<{
    code: string
    effect: string
    scope?: string
    granted_by?: number
    granted_at?: string
    expires_at?: string
    expired?: boolean
    description?: string
  }>
  effective: PermissionGrant[]
}

export const permissionService = {
  async getMyPermissions(): Promise<PermissionGrant[]> {
    const response = await api.get('/api/v1/auth/me/permissions')
    return response.data
  },

  async getCatalog(): Promise<PermissionCatalogItem[]> {
    const response = await api.get('/api/v1/system/permissions/catalog')
    return response.data
  },

  async getUserPermissions(userId: number): Promise<UserPermissionDetail> {
    const response = await api.get(`/api/v1/system/permissions/users/${userId}`)
    return response.data
  },

  async updateUserPermissions(
    userId: number,
    grants: UserPermissionOverride[],
  ): Promise<UserPermissionDetail> {
    const response = await api.put(`/api/v1/system/permissions/users/${userId}`, { grants })
    return response.data
  },

  async revokeUserPermission(userId: number, permissionCode: string): Promise<void> {
    await api.delete(`/api/v1/system/permissions/users/${userId}/${encodeURIComponent(permissionCode)}`)
  },

  async getPermissionHistory(limit = 100): Promise<
    Array<{
      id: number
      created_at?: string
      username?: string
      user_id?: number
      action?: string
      result?: string
      resource_type?: string
      resource_id?: string | number
      before_data?: unknown
      after_data?: unknown
    }>
  > {
    const response = await api.get('/api/v1/system/permissions/history', {
      params: { limit },
    })
    return response.data
  },
}
