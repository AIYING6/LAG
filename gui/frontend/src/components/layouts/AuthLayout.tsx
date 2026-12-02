import { useEffect } from 'react'
import { Outlet, Navigate } from 'react-router-dom'
import { useAuthStore } from '@/store/authStore'
import { Plane } from 'lucide-react'

export default function AuthLayout() {
  const { isAuthenticated } = useAuthStore()
  const token = typeof window !== 'undefined' ? localStorage.getItem('access_token') : null

  useEffect(() => {
    if (!token && isAuthenticated) {
      useAuthStore.getState().clearAuth()
    }
  }, [token, isAuthenticated])

  if (token) {
    return <Navigate to="/battlefield?mode=cluster" replace />
  }

  return (
    <div className="min-h-screen bg-[#0a0f1c] flex items-center justify-center p-4 relative overflow-hidden">
      {/* 星空背景效果 */}
      <div className="absolute inset-0 overflow-hidden pointer-events-none">
        {/* 星星点 */}
        {[...Array(50)].map((_, i) => (
          <div
            key={i}
            className="absolute w-0.5 h-0.5 bg-white/30 rounded-full"
            style={{
              left: `${Math.random() * 100}%`,
              top: `${Math.random() * 100}%`,
              opacity: Math.random() * 0.5 + 0.2,
            }}
          />
        ))}
        {/* 光晕 */}
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[800px] h-[800px] bg-blue-500/5 rounded-full blur-[150px]" />
      </div>

      <div className="w-full max-w-md relative z-10">
        {/* Logo */}
        <div className="text-center mb-6">
          <div className="inline-flex items-center justify-center w-14 h-14 mb-4">
            <div className="w-full h-full bg-gradient-to-br from-blue-500 to-cyan-400 rounded-xl flex items-center justify-center shadow-lg shadow-blue-500/25">
              <Plane className="w-7 h-7 text-white" />
            </div>
          </div>
          <h1 className="text-xl font-bold text-white mb-1">异构无人机群仿真验证平台</h1>
        </div>

        {/* 卡片 */}
        <div className="bg-slate-900/80 backdrop-blur-sm border border-slate-700/50 rounded-xl shadow-2xl shadow-black/50 overflow-hidden">
          <div className="p-6 sm:p-8">
            <Outlet />
          </div>
        </div>
      </div>
    </div>
  )
}
