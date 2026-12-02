import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Shield, X } from 'lucide-react'
import toast from 'react-hot-toast'
import {
  permissionService,
  type PermissionCatalogItem,
  type UserPermissionOverride,
} from '@/services/permissionService'
import type { User } from '@/types'

type Props = {
  user: User
  onClose: () => void
}

const SCOPES = ['own', 'assigned', 'all'] as const

export function UserPermissionModal({ user, onClose }: Props) {
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState<Record<string, UserPermissionOverride | null>>({})

  const { data: catalog = [], isLoading: loadingCatalog } = useQuery({
    queryKey: ['permission-catalog'],
    queryFn: () => permissionService.getCatalog(),
  })

  const { data: detail, isLoading: loadingDetail } = useQuery({
    queryKey: ['user-permissions', user.id],
    queryFn: () => permissionService.getUserPermissions(user.id),
  })

  useEffect(() => {
    if (!detail) return
    const next: Record<string, UserPermissionOverride | null> = {}
    for (const item of detail.overrides || []) {
      if (item.expired) continue
      next[item.code] = {
        code: item.code,
        effect: (item.effect === 'deny' ? 'deny' : 'allow') as 'allow' | 'deny',
        scope: (item.scope as 'own' | 'assigned' | 'all') || 'own',
        expires_at: item.expires_at || null,
      }
    }
    setDraft(next)
  }, [detail])

  const saveMutation = useMutation({
    mutationFn: () =>
      permissionService.updateUserPermissions(
        user.id,
        Object.values(draft).filter(Boolean) as UserPermissionOverride[],
      ),
    onSuccess: () => {
      toast.success('权限已更新')
      queryClient.invalidateQueries({ queryKey: ['user-permissions', user.id] })
      onClose()
    },
    onError: (error: any) => {
      toast.error(error?.response?.data?.detail || '权限更新失败')
    },
  })

  const effectiveMap = useMemo(() => {
    const map = new Map<string, string>()
    for (const item of detail?.effective || []) {
      map.set(item.code, String(item.scope || 'own'))
    }
    return map
  }, [detail])

  const roleDefaultMap = useMemo(() => {
    const map = new Map<string, string>()
    for (const item of detail?.role_defaults || []) {
      map.set(item.code, String(item.scope || 'own'))
    }
    return map
  }, [detail])

  const grouped = useMemo(() => {
    const groups: Record<string, PermissionCatalogItem[]> = {}
    for (const item of catalog) {
      const key = `${item.module}.${item.resource}`
      if (!groups[key]) groups[key] = []
      groups[key].push(item)
    }
    return groups
  }, [catalog])

  const loading = loadingCatalog || loadingDetail

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col rounded-xl border border-slate-700 bg-slate-900 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-700 px-5 py-4">
          <div className="flex items-center gap-2 text-slate-100">
            <Shield className="h-5 w-5 text-cyan-400" />
            <div>
              <div className="font-semibold">权限配置 · {user.username}</div>
              <div className="text-xs text-slate-500">角色默认 / 单独授权 / 最终生效（后端实时校验）</div>
            </div>
          </div>
          <button type="button" onClick={onClose} className="rounded p-1 text-slate-400 hover:bg-slate-800">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4">
          {loading ? (
            <div className="flex items-center justify-center py-16 text-slate-400">
              <Loader2 className="mr-2 h-5 w-5 animate-spin" /> 加载权限…
            </div>
          ) : user.role === 'admin' ? (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-200">
              管理员拥有不可撤销的通配权限（* / all），无需单独授权。
            </div>
          ) : (
            <div className="space-y-4">
              {Object.entries(grouped).map(([group, items]) => (
                <div key={group} className="rounded-lg border border-slate-700/70 bg-slate-950/40">
                  <div className="border-b border-slate-800 px-3 py-2 text-xs font-medium uppercase tracking-wide text-slate-400">
                    {group}
                  </div>
                  <div className="divide-y divide-slate-800/80">
                    {items.map((item) => {
                      const override = draft[item.code]
                      return (
                        <div key={item.code} className="grid grid-cols-12 items-center gap-2 px-3 py-2 text-xs">
                          <div className="col-span-4">
                            <div className="font-medium text-slate-200">{item.code}</div>
                            <div className="text-slate-500">{item.description}</div>
                          </div>
                          <div className="col-span-2 text-slate-400">
                            角色: {roleDefaultMap.get(item.code) || '—'}
                          </div>
                          <div className="col-span-2 text-cyan-300">
                            生效: {effectiveMap.get(item.code) || '拒绝'}
                          </div>
                          <div className="col-span-2">
                            <select
                              className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200"
                              value={override?.effect || ''}
                              onChange={(e) => {
                                const effect = e.target.value as '' | 'allow' | 'deny'
                                setDraft((prev) => {
                                  if (!effect) {
                                    const next = { ...prev }
                                    delete next[item.code]
                                    return next
                                  }
                                  return {
                                    ...prev,
                                    [item.code]: {
                                      code: item.code,
                                      effect,
                                      scope: prev[item.code]?.scope || 'own',
                                    },
                                  }
                                })
                              }}
                            >
                              <option value="">不覆盖</option>
                              <option value="allow">允许</option>
                              <option value="deny">拒绝</option>
                            </select>
                          </div>
                          <div className="col-span-2">
                            <select
                              className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200 disabled:opacity-40"
                              disabled={!override || override.effect !== 'allow'}
                              value={override?.scope || 'own'}
                              onChange={(e) => {
                                const scope = e.target.value as 'own' | 'assigned' | 'all'
                                setDraft((prev) => ({
                                  ...prev,
                                  [item.code]: {
                                    code: item.code,
                                    effect: prev[item.code]?.effect || 'allow',
                                    scope,
                                  },
                                }))
                              }}
                            >
                              {SCOPES.map((scope) => (
                                <option key={scope} value={scope}>{scope}</option>
                              ))}
                            </select>
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="flex justify-end gap-2 border-t border-slate-700 px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-600 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
          >
            取消
          </button>
          {user.role !== 'admin' && (
            <button
              type="button"
              disabled={saveMutation.isPending}
              onClick={() => saveMutation.mutate()}
              className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-medium text-white hover:bg-cyan-500 disabled:opacity-50"
            >
              {saveMutation.isPending ? '保存中…' : '保存权限'}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
