import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Navigate } from 'react-router-dom'
import { CheckCircle2, Search, Shield, ShieldAlert, SlidersHorizontal, UserCog, Users } from 'lucide-react'
import { useAuthStore } from '@/store/authStore'
import { permissionService } from '@/services/permissionService'
import { userService } from '@/services/userService'
import { UserPermissionModal } from '@/components/users/UserPermissionModal'
import { SystemPageHeader } from '@/components/system/SystemPageHeader'
import type { User } from '@/types'

const ROLE_LABEL: Record<string, string> = { admin: '管理员', developer: '开发人员', user: '操作员' }

export default function SystemPermissionsPage() {
  const { user, hasPermission } = useAuthStore()
  const canRead = user?.role === 'admin' || hasPermission('system.permission.read') || hasPermission('system.permission.manage')
  const canWrite = user?.role === 'admin' || hasPermission('system.permission.write') || hasPermission('system.permission.manage')
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState<User | null>(null)
  const [configUser, setConfigUser] = useState<User | null>(null)

  const usersQuery = useQuery({ queryKey: ['users-list-for-permission'], queryFn: () => userService.listUsers(0, 200), enabled: canRead })
  const selectedUser = selected || usersQuery.data?.[0] || null
  const detailQuery = useQuery({
    queryKey: ['user-permissions', selectedUser?.id],
    queryFn: () => permissionService.getUserPermissions(selectedUser!.id),
    enabled: Boolean(selectedUser) && canRead,
  })
  const historyQuery = useQuery({ queryKey: ['permission-history'], queryFn: () => permissionService.getPermissionHistory(6), enabled: canRead })

  const users = useMemo(() => {
    const keyword = query.trim().toLowerCase()
    return (usersQuery.data || []).filter((item) => !keyword || [item.username, item.email, item.full_name].some((v) => String(v || '').toLowerCase().includes(keyword)))
  }, [query, usersQuery.data])
  const effective = detailQuery.data?.effective || []
  const overrides = detailQuery.data?.overrides?.filter((item) => !item.expired) || []
  const allowed = effective.length
  const denied = overrides.filter((item) => item.effect === 'deny').length
  const scopes = new Set(effective.map((item) => item.scope || 'own'))

  if (!canRead) return <Navigate to="/battlefield?mode=cluster" replace />

  return (
    <div className="px-4 py-7 sm:px-6">
      <SystemPageHeader icon={Shield} title="权限与数据范围" subtitle="按成员查看最终生效权限；角色默认、个人例外和数据范围在同一处核对。" />
      <div className="mb-5 grid gap-3 sm:grid-cols-3">
        <Metric icon={Users} label="受管成员" value={String(usersQuery.data?.length || 0)} hint="可按成员配置" />
        <Metric icon={CheckCircle2} label="当前成员生效权限" value={selectedUser ? String(allowed) : '—'} hint="含角色默认授权" tone="cyan" />
        <Metric icon={ShieldAlert} label="个人拒绝规则" value={selectedUser ? String(denied) : '—'} hint="拒绝优先于允许" tone="amber" />
      </div>

      <div className="grid min-h-[560px] gap-4 lg:grid-cols-[290px_minmax(0,1fr)]">
        <aside className="rounded-2xl border border-slate-700/60 bg-slate-900/60 p-3">
          <div className="mb-3 flex items-center justify-between px-1"><div className="text-sm font-semibold text-slate-100">成员</div><span className="text-xs text-slate-500">{users.length}</span></div>
          <label className="relative mb-3 block"><Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索成员…" className="w-full rounded-xl border border-slate-700 bg-slate-950/70 py-2 pl-9 pr-3 text-sm text-slate-200 outline-none focus:border-cyan-500/60" /></label>
          <div className="max-h-[470px] space-y-1 overflow-y-auto pr-1">
            {users.map((member) => <button key={member.id} type="button" onClick={() => setSelected(member)} className={`w-full rounded-xl px-3 py-2.5 text-left transition ${selectedUser?.id === member.id ? 'border border-cyan-500/35 bg-cyan-500/10' : 'border border-transparent hover:bg-slate-800/80'}`}>
              <div className="flex items-center justify-between gap-2"><span className="font-medium text-slate-200">{member.username}</span><span className={`h-2 w-2 rounded-full ${member.is_active ? 'bg-emerald-400' : 'bg-slate-600'}`} /></div>
              <div className="mt-1 flex items-center justify-between text-xs"><span className="text-slate-500">{ROLE_LABEL[member.role] || member.role}</span><span className="text-slate-600">{member.full_name || member.email || '—'}</span></div>
            </button>)}
            {!usersQuery.isLoading && users.length === 0 && <div className="px-3 py-10 text-center text-sm text-slate-500">未找到成员</div>}
          </div>
        </aside>

        <main className="min-w-0 rounded-2xl border border-slate-700/60 bg-slate-900/60 p-5">
          {!selectedUser ? <div className="py-24 text-center text-slate-500">正在加载成员信息…</div> : <>
            <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-800 pb-5">
              <div className="flex gap-3"><div className="flex h-11 w-11 items-center justify-center rounded-xl bg-cyan-500/15 text-lg font-semibold text-cyan-300">{selectedUser.username.slice(0, 1).toUpperCase()}</div><div><h2 className="text-lg font-semibold text-slate-100">{selectedUser.username}</h2><p className="mt-0.5 text-sm text-slate-500">{selectedUser.full_name || selectedUser.email || '未填写身份信息'} · {selectedUser.is_active ? '正常' : '已禁用'}</p></div></div>
              {canWrite && <button type="button" onClick={() => setConfigUser(selectedUser)} className="inline-flex items-center gap-2 rounded-xl bg-cyan-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-cyan-500"><SlidersHorizontal className="h-4 w-4" />配置个人例外</button>}
            </div>
            <section className="grid gap-3 py-5 sm:grid-cols-3"><Summary label="角色基线" value={ROLE_LABEL[detailQuery.data?.role || selectedUser.role] || selectedUser.role} hint="角色默认权限" /><Summary label="最终数据范围" value={scopes.has('all') ? '全部数据' : scopes.has('assigned') ? '已分配数据' : '本人数据'} hint="按权限分别生效" /><Summary label="个人例外" value={`${overrides.length} 条`} hint={denied ? `其中 ${denied} 条拒绝规则` : '无拒绝规则'} /></section>
            <section className="rounded-xl border border-slate-700/60 bg-slate-950/35"><div className="flex items-center justify-between border-b border-slate-800 px-4 py-3"><div><h3 className="font-medium text-slate-100">最终可用能力</h3><p className="mt-1 text-xs text-slate-500">以下为后端鉴权后真正生效的权限，非单纯角色清单。</p></div><span className="rounded-full bg-cyan-500/10 px-2.5 py-1 text-xs text-cyan-300">{allowed} 项</span></div><div className="flex flex-wrap gap-2 p-4">{effective.map((item) => <span key={item.code} className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300"><b className="font-medium text-cyan-300">{item.description || item.code}</b><span className="ml-2 text-slate-500">{scopeName(String(item.scope || 'own'))}</span></span>)}{!detailQuery.isLoading && !effective.length && <span className="text-sm text-slate-500">该成员暂无可用权限。</span>}</div></section>
            <section className="mt-4 grid gap-4 xl:grid-cols-2"><div className="rounded-xl border border-slate-700/60 bg-slate-950/35 p-4"><h3 className="font-medium text-slate-100">授权来源</h3><p className="mt-1 text-xs text-slate-500">个人拒绝优先于允许；不覆盖则沿用角色默认。</p><div className="mt-3 space-y-2">{overrides.length ? overrides.map((item) => <div key={item.code} className="flex items-center justify-between rounded-lg bg-slate-900 px-3 py-2 text-xs"><span className="text-slate-300">{item.description || item.code}</span><span className={item.effect === 'deny' ? 'text-rose-300' : 'text-emerald-300'}>{item.effect === 'deny' ? '个人拒绝' : `个人允许 · ${scopeName(item.scope || 'own')}`}</span></div>) : <div className="py-4 text-sm text-slate-500">没有个人覆盖，完全使用角色默认权限。</div>}</div></div><div className="rounded-xl border border-slate-700/60 bg-slate-950/35 p-4"><h3 className="font-medium text-slate-100">最近权限变更</h3><div className="mt-3 space-y-2">{(historyQuery.data || []).slice(0, 4).map((row) => <div key={row.id} className="rounded-lg bg-slate-900 px-3 py-2 text-xs text-slate-400"><span className="text-slate-200">{row.username || `用户 #${row.user_id}`}</span><span className="mx-1.5 text-slate-600">·</span>{row.action}<span className="float-right text-slate-600">{row.created_at?.replace('T', ' ').slice(0, 16)}</span></div>)}{!historyQuery.data?.length && <div className="py-4 text-sm text-slate-500">暂无权限变更记录。</div>}</div></div></section>
          </>}
        </main>
      </div>
      {configUser && <UserPermissionModal user={configUser} onClose={() => setConfigUser(null)} />}
    </div>
  )
}

function Metric({ icon: Icon, label, value, hint, tone = 'slate' }: { icon: typeof Users; label: string; value: string; hint: string; tone?: 'slate' | 'cyan' | 'amber' }) { const color = tone === 'cyan' ? 'text-cyan-300 bg-cyan-500/10' : tone === 'amber' ? 'text-amber-300 bg-amber-500/10' : 'text-slate-300 bg-slate-800'; return <div className="rounded-2xl border border-slate-700/60 bg-slate-900/60 p-4"><div className="flex items-center justify-between"><span className="text-sm text-slate-400">{label}</span><span className={`rounded-lg p-2 ${color}`}><Icon className="h-4 w-4" /></span></div><div className="mt-3 text-2xl font-semibold text-slate-100">{value}</div><div className="mt-1 text-xs text-slate-500">{hint}</div></div> }
function Summary({ label, value, hint }: { label: string; value: string; hint: string }) { return <div className="rounded-xl border border-slate-700/60 bg-slate-950/35 p-3"><div className="text-xs text-slate-500">{label}</div><div className="mt-1 font-medium text-slate-100">{value}</div><div className="mt-1 text-xs text-slate-600">{hint}</div></div> }
function scopeName(scope: string) { return scope === 'all' ? '全部' : scope === 'assigned' ? '已分配' : '本人' }
