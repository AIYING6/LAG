import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { User } from '@/types'

export type PermissionGrant = {
  code: string
  scope?: 'own' | 'assigned' | 'all' | string | null
  effect?: string
  source?: string
  description?: string
}

interface AuthState {
  user: User | null
  accessToken: string | null
  refreshToken: string | null
  isAuthenticated: boolean
  permissions: PermissionGrant[]

  setAuth: (user: User, accessToken: string, refreshToken: string) => void
  setPermissions: (permissions: PermissionGrant[]) => void
  clearAuth: () => void
  updateUser: (user: Partial<User>) => void
  checkAuth: () => boolean
  syncTokensFromStorage: () => void
  hasPermission: (code: string, requiredScope?: string) => boolean
}

const SCOPE_RANK: Record<string, number> = {
  own: 1,
  assigned: 2,
  all: 3,
}

/** 与后端 permission_codes.PERMISSION_ALIASES 对齐：manage/简写码可覆盖细粒度码 */
const PERMISSION_ALIASES: Record<string, string[]> = {
  'cluster.read': ['cluster.task.read'],
  'cluster.write': ['cluster.task.create'],
  'cluster.control': ['cluster.task.control'],
  'system.permission.manage': ['system.permission.write', 'system.permission.read'],
  'system.data.manage': [
    'system.data.read',
    'system.data.import',
    'system.data.export',
    'system.data.delete',
  ],
  'system.log.manage': [
    'system.log.read',
    'system.log.export',
    'system.log.delete',
  ],
}

function permissionCodesMatch(haveCode: string, needCode: string): boolean {
  if (haveCode === needCode || haveCode === '*') return true
  const haveExpanded = new Set<string>([haveCode, ...(PERMISSION_ALIASES[haveCode] || [])])
  if (haveExpanded.has(needCode)) return true
  // 细粒度授权也可满足 manage/简写查询（菜单侧用 manage 探测时）
  for (const [alias, targets] of Object.entries(PERMISSION_ALIASES)) {
    if (needCode === alias && targets.includes(haveCode)) return true
    if (haveCode === alias && targets.includes(needCode)) return true
  }
  return false
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null,
      accessToken: null,
      refreshToken: null,
      isAuthenticated: false,
      permissions: [],

      setAuth: (user, accessToken, refreshToken) => {
        localStorage.setItem('access_token', accessToken)
        localStorage.setItem('refresh_token', refreshToken)
        set({
          user,
          accessToken,
          refreshToken,
          isAuthenticated: true,
        })
      },

      setPermissions: (permissions) => set({ permissions }),

      clearAuth: () => {
        localStorage.removeItem('access_token')
        localStorage.removeItem('refresh_token')
        set({
          user: null,
          accessToken: null,
          refreshToken: null,
          isAuthenticated: false,
          permissions: [],
        })
      },

      updateUser: (updatedUser) =>
        set((state) => ({
          user: state.user ? { ...state.user, ...updatedUser } : null,
        })),

      hasPermission: (code, requiredScope) => {
        const state = get()
        if (state.user?.role === 'admin') return true
        const grant = state.permissions.find((p) => permissionCodesMatch(p.code, code))
        if (!grant) return false
        if (!requiredScope) return true
        const have = SCOPE_RANK[String(grant.scope || 'own')] ?? 0
        const need = SCOPE_RANK[requiredScope] ?? 0
        return have >= need
      },

      checkAuth: () => {
        const token = localStorage.getItem('access_token')
        const state = get()
        const isAuth = !!token

        if (isAuth !== state.isAuthenticated) {
          set({ isAuthenticated: isAuth })
          if (!token) {
            set({
              user: null,
              accessToken: null,
              refreshToken: null,
              isAuthenticated: false,
              permissions: [],
            })
          }
        }

        if (isAuth) {
          const currentAccess = localStorage.getItem('access_token')
          const currentRefresh = localStorage.getItem('refresh_token')
          if (currentAccess !== state.accessToken || currentRefresh !== state.refreshToken) {
            set({
              accessToken: currentAccess,
              refreshToken: currentRefresh,
            })
          }
        }

        return isAuth
      },

      syncTokensFromStorage: () => {
        const access = localStorage.getItem('access_token')
        const refresh = localStorage.getItem('refresh_token')
        const state = get()
        if (access && access !== state.accessToken) {
          set({
            accessToken: access,
            refreshToken: refresh,
            isAuthenticated: true,
          })
        } else if (!access && state.isAuthenticated) {
          set({
            user: null,
            accessToken: null,
            refreshToken: null,
            isAuthenticated: false,
            permissions: [],
          })
        }
      },
    }),
    {
      name: 'auth-storage',
      onRehydrateStorage: () => (state) => {
        if (state) {
          const token = localStorage.getItem('access_token')
          const isAuth = !!token
          if (isAuth !== state.isAuthenticated) {
            state.isAuthenticated = isAuth
            if (!token) {
              state.user = null
              state.accessToken = null
              state.refreshToken = null
              state.isAuthenticated = false
              state.permissions = []
            }
          }
          if (token) {
            state.accessToken = token
            state.refreshToken = localStorage.getItem('refresh_token')
          }
        }
      },
    }
  )
)

if (typeof window !== 'undefined') {
  window.addEventListener('storage', (e) => {
    if (e.key === 'access_token' || e.key === 'refresh_token') {
      useAuthStore.getState().syncTokensFromStorage()
    }
  })

  setInterval(() => {
    useAuthStore.getState().syncTokensFromStorage()
  }, 10000)
}
