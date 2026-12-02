import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { authService } from '@/services/authService'
import toast from 'react-hot-toast'
import { UserPlus, Loader2, User, Mail, Lock } from 'lucide-react'
import { motion } from 'framer-motion'

export default function RegisterPage() {
  const navigate = useNavigate()
  const [formData, setFormData] = useState({
    username: '',
    email: '',
    password: '',
    confirmPassword: '',
  })

  const registerMutation = useMutation({
    mutationFn: authService.register,
    onSuccess: () => {
      toast.success('注册成功！请登录')
      navigate('/login')
    },
    onError: (error: any) => {
      toast.error(error.response?.data?.detail || '注册失败，请检查输入信息')
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()

    if (!formData.username || !formData.email || !formData.password) {
      toast.error('请填写所有必填字段')
      return
    }

    if (formData.password !== formData.confirmPassword) {
      toast.error('两次输入的密码不一致')
      return
    }

    if (formData.password.length < 8) {
      toast.error('密码长度至少为 8 个字符')
      return
    }

    // eslint-disable-next-line @typescript-eslint/no-unused-vars
    const { confirmPassword, ...registerData } = formData
    registerMutation.mutate(registerData)
  }

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setFormData({
      ...formData,
      [e.target.name]: e.target.value,
    })
  }

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.3, delay: 0.2 }}
    >
      <div className="text-center mb-8">
        <h2 className="text-xl font-semibold text-white">创建账户</h2>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label htmlFor="username" className="block text-sm font-medium text-slate-400 mb-1.5">
            用户名 <span className="text-red-500">*</span>
          </label>
          <div className="relative">
            <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
              <User className="h-5 w-5 text-slate-500" />
            </div>
            <input
              id="username"
              name="username"
              type="text"
              required
              value={formData.username}
              onChange={handleChange}
              className="w-full pl-10 pr-4 py-2.5 bg-slate-950/50 border border-slate-700/50 rounded-xl 
                         text-slate-200 placeholder-slate-600
                         focus:outline-none focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-500/50
                         transition-all duration-200"
              placeholder="3-50 个字符"
              disabled={registerMutation.isPending}
            />
          </div>
        </div>

        <div>
          <label htmlFor="email" className="block text-sm font-medium text-slate-400 mb-1.5">
            邮箱 <span className="text-red-500">*</span>
          </label>
          <div className="relative">
            <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
              <Mail className="h-5 w-5 text-slate-500" />
            </div>
            <input
              id="email"
              name="email"
              type="email"
              required
              value={formData.email}
              onChange={handleChange}
              className="w-full pl-10 pr-4 py-2.5 bg-slate-950/50 border border-slate-700/50 rounded-xl 
                         text-slate-200 placeholder-slate-600
                         focus:outline-none focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-500/50
                         transition-all duration-200"
              placeholder="your@email.com"
              disabled={registerMutation.isPending}
            />
          </div>
        </div>

        <div>
          <label htmlFor="password" className="block text-sm font-medium text-slate-400 mb-1.5">
            密码 <span className="text-red-500">*</span>
          </label>
          <div className="relative">
            <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
              <Lock className="h-5 w-5 text-slate-500" />
            </div>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="new-password"
              required
              value={formData.password}
              onChange={handleChange}
              className="w-full pl-10 pr-4 py-2.5 bg-slate-950/50 border border-slate-700/50 rounded-xl 
                         text-slate-200 placeholder-slate-600
                         focus:outline-none focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-500/50
                         transition-all duration-200"
              placeholder="至少 8 个字符"
              disabled={registerMutation.isPending}
            />
          </div>
        </div>

        <div>
          <label htmlFor="confirmPassword" className="block text-sm font-medium text-slate-400 mb-1.5">
            确认密码 <span className="text-red-500">*</span>
          </label>
          <div className="relative">
            <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
              <Lock className="h-5 w-5 text-slate-500" />
            </div>
            <input
              id="confirmPassword"
              name="confirmPassword"
              type="password"
              autoComplete="new-password"
              required
              value={formData.confirmPassword}
              onChange={handleChange}
              className="w-full pl-10 pr-4 py-2.5 bg-slate-950/50 border border-slate-700/50 rounded-xl 
                         text-slate-200 placeholder-slate-600
                         focus:outline-none focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-500/50
                         transition-all duration-200"
              placeholder="再次输入密码"
              disabled={registerMutation.isPending}
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={registerMutation.isPending}
          className="w-full group relative flex items-center justify-center py-2.5 px-4
                     bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500
                     text-white font-medium rounded-xl
                     shadow-lg shadow-cyan-500/20 hover:shadow-cyan-500/30
                     disabled:opacity-50 disabled:cursor-not-allowed disabled:shadow-none
                     transition-all duration-200"
        >
          {registerMutation.isPending ? (
            <>
              <Loader2 className="w-5 h-5 mr-2 animate-spin" />
              注册中...
            </>
          ) : (
            <>
              <UserPlus className="w-5 h-5 mr-2 group-hover:scale-110 transition-transform" />
              注册
            </>
          )}
        </button>
      </form>

      <div className="mt-6 pt-5 border-t border-slate-800 text-center">
        <p className="text-sm text-slate-500">
          已有账户？{' '}
          <Link to="/login" className="text-cyan-400 hover:text-cyan-300 font-medium transition-colors">
            立即登录
          </Link>
        </p>
      </div>
    </motion.div>
  )
}
