import type { LucideIcon } from 'lucide-react'
import { Database, FileText, Shield, Users } from 'lucide-react'

export type SystemNavItem = {
  id: 'users' | 'permissions' | 'logs' | 'data'
  name: string
  href: string
  icon: LucideIcon
  /** 任一命中即可显示该入口 */
  permissions: string[]
}

export const SYSTEM_NAV_ITEMS: SystemNavItem[] = [
  {
    id: 'users',
    name: '用户',
    href: '/system/users',
    icon: Users,
    permissions: ['system.user.read', 'system.user.write', 'system.permission.manage'],
  },
  {
    id: 'permissions',
    name: '权限',
    href: '/system/permissions',
    icon: Shield,
    permissions: [
      'system.permission.manage',
      'system.permission.read',
      'system.permission.write',
    ],
  },
  {
    id: 'logs',
    name: '日志',
    href: '/system/logs',
    icon: FileText,
    permissions: ['system.log.manage', 'system.log.read'],
  },
  {
    id: 'data',
    name: '系统数据',
    href: '/system/data',
    icon: Database,
    permissions: ['system.data.manage', 'system.data.read'],
  },
]

type HasPermissionFn = (code: string) => boolean

/** 按权限过滤系统管理子导航 */
export function getVisibleSystemNavItems(
  hasPermission: HasPermissionFn,
  role?: string | null,
): SystemNavItem[] {
  const isAdmin = role === 'admin'
  if (isAdmin) return SYSTEM_NAV_ITEMS
  return SYSTEM_NAV_ITEMS.filter((item) =>
    item.permissions.some((code) => hasPermission(code)),
  )
}

/** 系统管理默认落地页：第一个有权限的子页 */
export function getSystemAdminEntryHref(
  hasPermission: HasPermissionFn,
  role?: string | null,
): string | null {
  const items = getVisibleSystemNavItems(hasPermission, role)
  return items[0]?.href ?? null
}

export function canAccessSystemAdmin(
  hasPermission: HasPermissionFn,
  role?: string | null,
): boolean {
  return getSystemAdminEntryHref(hasPermission, role) != null
}
