import { useEffect, useMemo, useRef } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { authService } from '@/services/authService'
import { useAuthStore } from '@/store/authStore'
import toast from 'react-hot-toast'
import { ArrowLeft, CheckCircle2, Loader2, LogIn, Mail, XCircle } from 'lucide-react'

const getErrorMessage = (error: any, defaultMessage: string) => {
  const detail = error?.response?.data?.detail

  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((e: any) => e.msg || '参数错误').join(', ')
  if (detail && typeof detail === 'object') return detail.msg || JSON.stringify(detail)
  return error?.message || defaultMessage
}

export default function EmailVerifyPage() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const token = (searchParams.get('token') || '').trim()
  const hasAuthToken = typeof window !== 'undefined' ? !!localStorage.getItem('access_token') : false

  const hasRequestedRef = useRef(false)

  const verifyMutation = useMutation({
    mutationFn: (t: string) => authService.verifyEmail(t),
    onSuccess: (verifiedUser) => {
      // 如果用户已登录，尽量把最新的 is_verified 同步回 store
      const accessToken = localStorage.getItem('access_token')
      const refreshToken = localStorage.getItem('refresh_token')
      if (accessToken && refreshToken) {
        const state = useAuthStore.getState()
        if (state.user) {
          state.updateUser(verifiedUser)
        } else {
          state.setAuth(verifiedUser, accessToken, refreshToken)
        }
      }
      toast.success('邮箱验证成功')
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '邮箱验证失败'))
    },
  })

  useEffect(() => {
    if (!token) return
    if (hasRequestedRef.current) return
    hasRequestedRef.current = true
    verifyMutation.mutate(token)
  }, [token, verifyMutation])

  const errorText = useMemo(() => {
    if (!verifyMutation.isError) return ''
    return getErrorMessage(verifyMutation.error, '邮箱验证失败')
  }, [verifyMutation.isError, verifyMutation.error])

  const goNext = () => {
    if (hasAuthToken) {
      navigate('/profile', { replace: true })
    } else {
      navigate('/login', { replace: true })
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-xl border border-white/50 p-8">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-10 h-10 rounded-xl bg-blue-600 text-white flex items-center justify-center">
            <Mail className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-gray-900">邮箱验证</h1>
            <p className="text-sm text-gray-500">确认邮箱所有权以提升账户安全</p>
          </div>
        </div>

        {!token ? (
          <div className="text-center py-6">
            <XCircle className="w-10 h-10 mx-auto text-red-500 mb-3" />
            <p className="text-gray-900 font-medium">验证链接不完整</p>
            <p className="text-sm text-gray-500 mt-1">缺少 token 参数，请重新生成验证链接。</p>
          </div>
        ) : verifyMutation.isPending ? (
          <div className="text-center py-6">
            <Loader2 className="w-10 h-10 mx-auto text-blue-600 animate-spin mb-3" />
            <p className="text-gray-900 font-medium">正在验证邮箱...</p>
            <p className="text-sm text-gray-500 mt-1">请稍候，不要关闭页面。</p>
          </div>
        ) : verifyMutation.isSuccess ? (
          <div className="text-center py-6">
            <CheckCircle2 className="w-10 h-10 mx-auto text-emerald-500 mb-3" />
            <p className="text-gray-900 font-medium">邮箱验证成功</p>
            <p className="text-sm text-gray-500 mt-1">
              {hasAuthToken ? '已为当前账号更新验证状态。' : '你可以返回登录后查看个人资料。'}
            </p>
          </div>
        ) : (
          <div className="text-center py-6">
            <XCircle className="w-10 h-10 mx-auto text-red-500 mb-3" />
            <p className="text-gray-900 font-medium">邮箱验证失败</p>
            <p className="text-sm text-gray-500 mt-1 break-words">{errorText}</p>
          </div>
        )}

        <div className="mt-2 flex flex-col gap-3">
          {token && verifyMutation.isError && (
            <button
              type="button"
              onClick={() => {
                verifyMutation.reset()
                hasRequestedRef.current = false
                verifyMutation.mutate(token)
              }}
              className="w-full px-4 py-2.5 rounded-xl bg-red-600 text-white hover:bg-red-700 transition-colors"
            >
              重试验证
            </button>
          )}

          <button
            type="button"
            onClick={goNext}
            className="w-full px-4 py-2.5 rounded-xl bg-blue-600 text-white hover:bg-blue-700 transition-colors flex items-center justify-center gap-2"
          >
            {hasAuthToken ? (
              <>
                <ArrowLeft className="w-4 h-4" />
                返回个人资料
              </>
            ) : (
              <>
                <LogIn className="w-4 h-4" />
                去登录
              </>
            )}
          </button>

          <Link
            to={hasAuthToken ? '/battlefield?mode=cluster' : '/login'}
            className="w-full px-4 py-2.5 rounded-xl bg-gray-100 text-gray-700 hover:bg-gray-200 transition-colors text-center"
          >
            {hasAuthToken ? '进入系统' : '返回登录'}
          </Link>
        </div>
      </div>
    </div>
  )
}

