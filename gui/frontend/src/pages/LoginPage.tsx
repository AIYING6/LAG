import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { authService } from '@/services/authService'
import { useAuthStore } from '@/store/authStore'
import toast from 'react-hot-toast'
import { LogIn, Loader2, Eye, EyeOff } from 'lucide-react'

export default function LoginPage() {
  const navigate = useNavigate()
  const { setAuth, setPermissions } = useAuthStore()
  const [formData, setFormData] = useState({
    username: '',
    password: '',
  })
  const [showPassword, setShowPassword] = useState(false)

  const loginMutation = useMutation({
    mutationFn: authService.login,
    onSuccess: (data) => {
      setAuth(data.user, data.access_token, data.refresh_token)
      setPermissions(Array.isArray(data.permissions) ? data.permissions : [])
      toast.success('登录成功！')
      navigate('/battlefield?mode=cluster')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.detail || '登录失败，请检查用户名和密码')
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    
    if (!formData.username || !formData.password) {
      toast.error('请填写用户名和密码')
      return
    }

    loginMutation.mutate(formData)
  }

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setFormData({
      ...formData,
      [e.target.name]: e.target.value,
    })
  }

  return (
    <div>
      <h2 className="text-lg font-medium text-slate-100 mb-1">欢迎回来</h2>
      <p className="text-slate-500 text-sm mb-6">登录您的账户以继续</p>

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label htmlFor="username" className="block text-sm text-slate-400 mb-1.5">
            用户名
          </label>
          <input
            id="username"
            name="username"
            type="text"
            required
            value={formData.username}
            onChange={handleChange}
            className="w-full px-3 py-2.5 bg-slate-800/50 border border-slate-700 rounded-lg
                       text-slate-200 placeholder-slate-500 text-sm
                       focus:outline-none focus:border-cyan-500/50 focus:bg-slate-800
                       transition-colors"
            placeholder="请输入用户名"
            disabled={loginMutation.isPending}
          />
        </div>

        <div>
          <label htmlFor="password" className="block text-sm text-slate-400 mb-1.5">
            密码
          </label>
          <div className="relative">
            <input
              id="password"
              name="password"
              type={showPassword ? 'text' : 'password'}
              required
              value={formData.password}
              onChange={handleChange}
              className="w-full px-3 py-2.5 pr-10 bg-slate-800/50 border border-slate-700 rounded-lg
                         text-slate-200 placeholder-slate-500 text-sm
                         focus:outline-none focus:border-cyan-500/50 focus:bg-slate-800
                         transition-colors"
              placeholder="请输入密码"
              disabled={loginMutation.isPending}
            />
            <button
              type="button"
              onClick={() => setShowPassword(!showPassword)}
              className="absolute inset-y-0 right-0 pr-3 flex items-center text-slate-500 hover:text-slate-300 transition-colors"
              disabled={loginMutation.isPending}
            >
              {showPassword ? (
                <EyeOff className="w-4 h-4" />
              ) : (
                <Eye className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>

        <button
          type="submit"
          disabled={loginMutation.isPending}
          className="w-full flex items-center justify-center py-2.5 px-4 mt-2
                     bg-cyan-600 hover:bg-cyan-500 text-white text-sm font-medium rounded-lg
                     disabled:opacity-50 disabled:cursor-not-allowed
                     transition-colors"
        >
          {loginMutation.isPending ? (
            <>
              <Loader2 className="w-4 h-4 mr-2 animate-spin" />
              登录中...
            </>
          ) : (
            <>
              <LogIn className="w-4 h-4 mr-2" />
              登录
            </>
          )}
        </button>
      </form>

      <div className="mt-5 pt-4 border-t border-slate-800 text-center">
        <p className="text-sm text-slate-500">
          还没有账户？{' '}
          <Link to="/register" className="text-cyan-400 hover:text-cyan-300 transition-colors">
            立即注册
          </Link>
        </p>
      </div>
    </div>
  )
}
