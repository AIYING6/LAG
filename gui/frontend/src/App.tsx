import React, { Suspense, lazy, Component, ErrorInfo, ReactNode } from 'react'
import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { useAuthStore } from './store/authStore'
import { PermissionRoute } from './components/auth/PermissionRoute'

// Layouts
import AuthLayout from './components/layouts/AuthLayout'
import DashboardLayout from './components/layouts/DashboardLayout'
import SystemAdminLayout from './components/layouts/SystemAdminLayout'
import SplashScreen from './components/SplashScreen'
import BattlefieldCommandPage from './pages/BattlefieldCommandPage'

// 加载中占位组件
const LoadingFallback = () => {
  const [showTimeout, setShowTimeout] = React.useState(false)
  
  React.useEffect(() => {
    const timer = setTimeout(() => {
      setShowTimeout(true)
    }, 10000)
    
    return () => clearTimeout(timer)
  }, [])
  
  return (
    <div className="flex items-center justify-center min-h-screen">
      <div className="text-center">
        <div className="inline-block animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600 mb-4"></div>
        <p className="text-gray-600">加载中...</p>
        {showTimeout && (
          <div className="mt-4 text-sm text-red-600">
            <p>加载时间较长，请检查网络连接或刷新页面</p>
            <button
              onClick={() => window.location.reload()}
              className="mt-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
            >
              刷新页面
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

// 错误边界组件
class ErrorBoundary extends Component<
  { children: ReactNode },
  { hasError: boolean; error?: Error }
> {
  constructor(props: { children: ReactNode }) {
    super(props)
    this.state = { hasError: false }
  }

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, error }
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error('页面加载错误:', error, errorInfo)
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex items-center justify-center min-h-screen bg-gray-50">
          <div className="text-center max-w-md p-6">
            <div className="text-red-600 text-6xl mb-4">⚠️</div>
            <h2 className="text-2xl font-bold text-gray-900 mb-2">页面加载失败</h2>
            <p className="text-gray-600 mb-4">
              {this.state.error?.message || '加载页面时发生错误'}
            </p>
            <button
              onClick={() => {
                this.setState({ hasError: false, error: undefined })
                window.location.reload()
              }}
              className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
            >
              刷新页面
            </button>
          </div>
        </div>
      )
    }

    return this.props.children
  }
}

// 懒加载页面
const LoginPage = lazy(() => import('./pages/LoginPage'))
const RegisterPage = lazy(() => import('./pages/RegisterPage'))
const ProfilePage = lazy(() => import('./pages/ProfilePage'))
const MyDataPage = lazy(() => import('./pages/MyDataPage'))
const SystemUsersPage = lazy(() => import('./pages/system/SystemUsersPage'))
const SystemPermissionsPage = lazy(() => import('./pages/system/SystemPermissionsPage'))
const SystemLogsPage = lazy(() => import('./pages/system/SystemLogsPage'))
const SystemDataPage = lazy(() => import('./pages/system/SystemDataPage'))
const EmailVerifyPage = lazy(() => import('./pages/EmailVerifyPage'))

function shouldSkipSplash(search: string) {
  const params = new URLSearchParams(search)
  return params.get('embedded') === '1' || params.get('skipSplash') === '1'
}

// Protected Route Component
function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, permissions, setPermissions } = useAuthStore()
  
  const token = typeof window !== 'undefined' ? localStorage.getItem('access_token') : null
  
  React.useEffect(() => {
    if (!token && isAuthenticated) {
      useAuthStore.getState().clearAuth()
    }
  }, [token, isAuthenticated])

  React.useEffect(() => {
    if (!token) return
    if (permissions.length > 0) return
    let cancelled = false
    import('@/services/permissionService').then(({ permissionService }) =>
      permissionService.getMyPermissions().then((perms) => {
        if (!cancelled) setPermissions(perms)
      }).catch(() => {
        if (!cancelled) setPermissions([])
      }),
    )
    return () => { cancelled = true }
  }, [token, permissions.length, setPermissions])
  
  if (!token) {
    return <Navigate to="/login" replace />
  }
  
  return <>{children}</>
}

function App() {
  const location = useLocation()
  const skipSplash = React.useMemo(() => shouldSkipSplash(location.search), [location.search])
  
  // 使用 localStorage 判断是否为首次访问，只在首次访问时显示启动页面
  const [showSplash, setShowSplash] = React.useState(() => {
    if (skipSplash) return false
    const hasSeenSplash = localStorage.getItem('hasSeenSplash')
    return !hasSeenSplash
  })

  const handleSplashClose = () => {
    setShowSplash(false)
    localStorage.setItem('hasSeenSplash', 'true')
  }

  React.useEffect(() => {
    if (skipSplash) {
      setShowSplash(false)
    }
  }, [skipSplash])

  React.useEffect(() => {
    console.log('✅ App 组件已渲染')
  }, [])
  
  return (
    <ErrorBoundary>
      {showSplash ? (
        <SplashScreen onClose={handleSplashClose} />
      ) : (
        <Suspense fallback={<LoadingFallback />}>
        <Routes>
          {/* 公开路由 - 认证页面 */}
          <Route element={<AuthLayout />}>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
          </Route>

          {/* 公开路由 - 邮箱验证（允许未登录访问） */}
          <Route path="/verify-email" element={<EmailVerifyPage />} />

          {/* 受保护路由 */}
          <Route
            element={
              <ProtectedRoute>
                <DashboardLayout />
              </ProtectedRoute>
            }
          >
            {/* The platform opens directly into the cluster-control workspace. */}
            <Route path="/" element={<Navigate to="/battlefield?mode=cluster" replace />} />
            <Route path="/battlefield" element={<BattlefieldCommandPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/my-data" element={<MyDataPage />} />
            <Route path="/users" element={<Navigate to="/system/users" replace />} />
            <Route path="/system" element={<SystemAdminLayout />}>
              <Route
                path="users"
                element={
                  <PermissionRoute permission={['system.user.read', 'system.permission.manage']}>
                    <SystemUsersPage />
                  </PermissionRoute>
                }
              />
              <Route
                path="permissions"
                element={
                  <PermissionRoute
                    permission={[
                      'system.permission.manage',
                      'system.permission.read',
                      'system.permission.write',
                    ]}
                  >
                    <SystemPermissionsPage />
                  </PermissionRoute>
                }
              />
              <Route
                path="logs"
                element={
                  <PermissionRoute permission={['system.log.manage', 'system.log.read']}>
                    <SystemLogsPage />
                  </PermissionRoute>
                }
              />
              <Route
                path="data"
                element={
                  <PermissionRoute permission={['system.data.manage', 'system.data.read']}>
                    <SystemDataPage />
                  </PermissionRoute>
                }
              />
            </Route>
          </Route>

          {/* 默认重定向 */}
          <Route path="*" element={<Navigate to="/battlefield?mode=cluster" replace />} />
        </Routes>
        </Suspense>
      )}
    </ErrorBoundary>
  )
}

export default App
