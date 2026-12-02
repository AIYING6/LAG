import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link, useNavigate } from 'react-router-dom'
import { ChevronDown, Database, LogOut, Settings, User } from 'lucide-react'
import toast from 'react-hot-toast'

import { useAuthStore } from '@/store/authStore'
import { authService } from '@/services/authService'
import { resolveApiAssetUrl } from '@/utils/url'
import {
  canAccessSystemAdmin,
  getSystemAdminEntryHref,
} from '@/utils/systemNav'

const MENU_WIDTH = 176 // w-44

type UserMenuProps = {
  showUsername?: boolean
}

export default function UserMenu({ showUsername = true }: UserMenuProps) {
  const navigate = useNavigate()
  const { user, clearAuth, hasPermission } = useAuthStore()
  const [open, setOpen] = useState(false)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const [menuPosition, setMenuPosition] = useState<{ top: number; left: number } | null>(null)

  const displayName = user?.full_name?.trim() || user?.username || '用户'
  const avatarUrl = resolveApiAssetUrl(user?.avatar)
  const avatarFallback = (user?.username?.[0] || 'U').toUpperCase()
  const systemEntry = getSystemAdminEntryHref(hasPermission, user?.role)
  const showSystem = canAccessSystemAdmin(hasPermission, user?.role)

  const menuItems = [
    { name: '资料管理', href: '/profile', icon: User },
    { name: '数据管理', href: '/my-data', icon: Database },
    ...(showSystem && systemEntry
      ? [{ name: '系统管理', href: systemEntry, icon: Settings }]
      : []),
  ]

  useEffect(() => {
    if (!open) {
      setMenuPosition(null)
      return
    }

    const updateMenuPosition = () => {
      const button = buttonRef.current
      if (!button) return

      const rect = button.getBoundingClientRect()
      const left = Math.min(
        Math.max(8, rect.right - MENU_WIDTH),
        window.innerWidth - MENU_WIDTH - 8,
      )
      setMenuPosition({ top: rect.bottom + 8, left })
    }

    updateMenuPosition()
    window.addEventListener('resize', updateMenuPosition)
    window.addEventListener('scroll', updateMenuPosition, true)

    const handlePointerDown = (event: MouseEvent) => {
      const target = event.target as Node
      if (buttonRef.current?.contains(target)) return
      if (menuRef.current?.contains(target)) return
      setOpen(false)
    }

    document.addEventListener('mousedown', handlePointerDown)
    return () => {
      window.removeEventListener('resize', updateMenuPosition)
      window.removeEventListener('scroll', updateMenuPosition, true)
      document.removeEventListener('mousedown', handlePointerDown)
    }
  }, [open])

  const handleLogout = async () => {
    setOpen(false)
    try {
      await authService.logout()
    } catch {
      // 即使后端登出失败，也清理本地会话
    } finally {
      clearAuth()
      toast.success('已退出登录')
      navigate('/login')
    }
  }

  return (
    <div className="relative">
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-slate-200 transition-colors hover:bg-slate-800/60"
        aria-expanded={open}
        aria-haspopup="menu"
      >
        <span className="flex h-8 w-8 items-center justify-center overflow-hidden rounded-full bg-slate-700 text-sm font-semibold text-cyan-300 ring-1 ring-slate-600">
          {avatarUrl ? (
            <img src={avatarUrl} alt={displayName} className="h-full w-full object-cover" />
          ) : (
            avatarFallback
          )}
        </span>
        {showUsername ? (
          <>
            <span className="hidden max-w-[120px] truncate text-sm font-medium sm:inline">{displayName}</span>
            <ChevronDown className={`h-4 w-4 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`} />
          </>
        ) : (
          <ChevronDown className={`h-3.5 w-3.5 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`} />
        )}
      </button>

      {open && menuPosition
        ? createPortal(
            <div
              ref={menuRef}
              className="fixed z-[10000] w-44 overflow-hidden rounded-lg border border-slate-700/80 bg-slate-900/95 shadow-xl shadow-black/30 backdrop-blur-sm"
              style={{ top: menuPosition.top, left: menuPosition.left }}
              role="menu"
            >
              <div className="border-b border-slate-700/60 px-3 py-2">
                <p className="truncate text-sm font-medium text-slate-100">{displayName}</p>
                {user?.username ? <p className="truncate text-xs text-slate-400">@{user.username}</p> : null}
              </div>
              <div className="py-1">
                {menuItems.map((item) => {
                  const Icon = item.icon
                  return (
                    <Link
                      key={item.name}
                      to={item.href}
                      onClick={() => setOpen(false)}
                      className="flex items-center gap-2 px-3 py-2 text-sm text-slate-300 transition-colors hover:bg-slate-800/70 hover:text-cyan-300"
                    >
                      <Icon className="h-4 w-4 text-slate-500" />
                      <span>{item.name}</span>
                    </Link>
                  )
                })}
                <button
                  type="button"
                  onClick={handleLogout}
                  className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-slate-300 transition-colors hover:bg-slate-800/70 hover:text-rose-300"
                >
                  <LogOut className="h-4 w-4 text-slate-500" />
                  <span>退出登录</span>
                </button>
              </div>
            </div>,
            document.body,
          )
        : null}
    </div>
  )
}
