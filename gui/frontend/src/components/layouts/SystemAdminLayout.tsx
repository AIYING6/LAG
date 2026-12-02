import { Link, Navigate, Outlet, useLocation } from 'react-router-dom'
import { Settings } from 'lucide-react'
import { useAuthStore } from '@/store/authStore'
import {
  canAccessSystemAdmin,
  getSystemAdminEntryHref,
  getVisibleSystemNavItems,
} from '@/utils/systemNav'

export default function SystemAdminLayout() {
  const location = useLocation()
  const { user, hasPermission } = useAuthStore()
  const navItems = getVisibleSystemNavItems(hasPermission, user?.role)
  const entryHref = getSystemAdminEntryHref(hasPermission, user?.role)

  if (!canAccessSystemAdmin(hasPermission, user?.role) || !entryHref) {
    return <Navigate to="/battlefield?mode=cluster" replace />
  }

  if (location.pathname === '/system' || location.pathname === '/system/') {
    return <Navigate to={entryHref} replace />
  }

  return (
    <div className="mx-auto flex min-h-[calc(100vh-4rem)] max-w-7xl gap-0 px-0 sm:px-4 lg:px-6">
      <aside className="hidden w-52 shrink-0 border-r border-slate-700/60 bg-slate-900/40 py-6 md:block">
        <div className="mb-4 flex items-center gap-2 px-4 text-slate-100">
          <Settings className="h-5 w-5 text-cyan-400" />
          <div>
            <div className="text-sm font-semibold">系统管理</div>
            <div className="text-[11px] text-slate-500">用户 · 权限 · 日志 · 数据</div>
          </div>
        </div>
        <nav className="space-y-0.5 px-2">
          {navItems.map((item) => {
            const Icon = item.icon
            const active = location.pathname.startsWith(item.href)
            return (
              <Link
                key={item.id}
                to={item.href}
                className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm transition-colors ${
                  active
                    ? 'bg-cyan-500/15 font-medium text-cyan-300'
                    : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-200'
                }`}
              >
                <Icon className={`h-4 w-4 ${active ? 'text-cyan-400' : 'text-slate-500'}`} />
                <span>{item.name}</span>
              </Link>
            )
          })}
        </nav>
      </aside>

      <div className="min-w-0 flex-1">
        <div className="flex gap-1 overflow-x-auto border-b border-slate-700/50 px-4 py-2 md:hidden">
          {navItems.map((item) => {
            const Icon = item.icon
            const active = location.pathname.startsWith(item.href)
            return (
              <Link
                key={item.id}
                to={item.href}
                className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs ${
                  active
                    ? 'bg-cyan-500/20 text-cyan-300'
                    : 'text-slate-400 hover:bg-slate-800'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.name}
              </Link>
            )
          })}
        </div>
        <Outlet />
      </div>
    </div>
  )
}
