import { Navigate } from 'react-router-dom'
import { useAuthStore } from '@/store/authStore'

type PermissionRouteProps = {
  permission: string | string[]
  children: React.ReactNode
  /** 无权限时跳转目标 */
  fallback?: string
}

/**
 * 按权限码守卫路由。管理员始终通过。
 */
export function PermissionRoute({
  permission,
  children,
  fallback = '/battlefield?mode=cluster',
}: PermissionRouteProps) {
  const { user, hasPermission } = useAuthStore()
  const codes = Array.isArray(permission) ? permission : [permission]
  const allowed =
    user?.role === 'admin' || codes.some((code) => hasPermission(code))

  if (!allowed) {
    return <Navigate to={fallback} replace />
  }
  return <>{children}</>
}

export default PermissionRoute
