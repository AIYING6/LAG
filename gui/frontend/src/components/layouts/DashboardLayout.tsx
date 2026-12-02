import { Outlet, Link, useLocation } from 'react-router-dom'
import { useAuthStore } from '@/store/authStore'
import {
  User,
  Menu,
  X,
  Plane,
  Settings,
  Database,
} from 'lucide-react'
import { useState } from 'react'
import UserMenu from '@/components/layouts/UserMenu'
import {
  canAccessSystemAdmin,
  getSystemAdminEntryHref,
} from '@/utils/systemNav'

export default function DashboardLayout() {
  const location = useLocation()
  const { user, hasPermission } = useAuthStore()
  const isFullscreenRoute = location.pathname.startsWith('/battlefield')
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  const systemEntry = getSystemAdminEntryHref(hasPermission, user?.role)
  const showSystem = canAccessSystemAdmin(hasPermission, user?.role)

  const userMenuItems = [
    { name: '资料管理', href: '/profile', icon: User },
    { name: '数据管理', href: '/my-data', icon: Database },
    ...(showSystem && systemEntry
      ? [{ name: '系统管理', href: systemEntry, icon: Settings }]
      : []),
  ]

  const isActive = (path: string) => {
    if (path.startsWith('/system')) {
      return location.pathname.startsWith('/system')
    }
    return location.pathname.startsWith(path)
  }

  return (
    <div className={`flex flex-col bg-slate-900 ${isFullscreenRoute ? 'h-[100dvh]' : 'min-h-screen'}`}>
      {!isFullscreenRoute && (
        <header className="sticky top-0 z-50 bg-slate-900/95 backdrop-blur-sm border-b border-slate-700/50 shadow-lg shadow-cyan-500/5">
        <div className="px-4 sm:px-6 lg:px-8">
          <div className="flex h-16 items-center justify-between">
            <Link to="/battlefield?mode=cluster" className="flex flex-shrink-0 items-center">
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-gradient-to-br from-cyan-500 to-cyan-600 shadow-lg shadow-cyan-500/20">
                <Plane className="h-6 w-6 text-white" />
              </div>
              <span className="ml-3 text-xl font-bold text-slate-100">
                异构无人机群仿真验证平台
              </span>
            </Link>

            <div className="flex items-center space-x-3">
              <UserMenu />

              <button
                onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
                className="rounded-lg p-2 hover:bg-slate-800/50 text-slate-400 md:hidden"
              >
                {mobileMenuOpen ? <X className="h-6 w-6" /> : <Menu className="h-6 w-6" />}
              </button>
            </div>
          </div>

          {mobileMenuOpen && (
            <nav className="border-t border-slate-700/50 py-4 md:hidden">
              <div className="space-y-1">
                {userMenuItems.map((item) => {
                  const Icon = item.icon
                  const active = isActive(item.href)
                  return (
                    <Link
                      key={item.name}
                      to={item.href}
                      onClick={() => setMobileMenuOpen(false)}
                      className={`flex items-center space-x-3 rounded-lg px-4 py-3 transition-colors ${
                        active
                          ? 'bg-cyan-500/20 font-medium text-cyan-400'
                          : 'text-slate-400 hover:bg-slate-800/50'
                      }`}
                    >
                      <Icon className={`h-5 w-5 ${active ? 'text-cyan-400' : 'text-slate-500'}`} />
                      <span>{item.name}</span>
                    </Link>
                  )
                })}
              </div>
            </nav>
          )}
        </div>
        </header>
      )}

      <main className={`flex-1 ${isFullscreenRoute ? 'min-h-0 overflow-hidden' : 'overflow-auto'}`}>
        <Outlet />
      </main>
    </div>
  )
}
