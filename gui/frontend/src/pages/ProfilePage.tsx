import { useState } from 'react'
import { useAuthStore } from '@/store/authStore'
import { useMutation } from '@tanstack/react-query'
import { authService } from '@/services/authService'
import toast from 'react-hot-toast'
import { ProfileHeader } from '@/components/profile/ProfileHeader'
import { BasicInfoForm, BasicInfoData } from '@/components/profile/BasicInfoForm'
import { SecurityForm } from '@/components/profile/SecurityForm'
import { PasswordChangeRequest, UserUpdateRequest } from '@/types'
import { motion, AnimatePresence } from 'framer-motion'
import { User, Shield } from 'lucide-react'

// 辅助函数：安全地提取错误消息
const getErrorMessage = (error: any, defaultMessage: string) => {
  const detail = error.response?.data?.detail
  
  if (typeof detail === 'string') {
    return detail
  }
  
  // 处理 Pydantic 验证错误数组
  if (Array.isArray(detail)) {
    return detail.map((err: any) => err.msg || '参数错误').join(', ')
  }
  
  // 处理其他对象形式的错误
  if (typeof detail === 'object' && detail !== null) {
    return detail.msg || JSON.stringify(detail)
  }
  
  return defaultMessage
}

export default function ProfilePage() {
  const { user, updateUser } = useAuthStore()
  // 用于在成功后重置表单
  const [basicInfoFormKey, setBasicInfoFormKey] = useState(0)
  const [securityFormKey, setSecurityFormKey] = useState(0)
  // 当前激活的标签页
  const [activeTab, setActiveTab] = useState<'basic' | 'security'>('basic')
  
  // 更新个人信息
  const updateMutation = useMutation({
    mutationFn: authService.updateCurrentUser,
    onSuccess: (data) => {
      updateUser(data)
      toast.success('个人信息更新成功')
      // 重置表单（通过更新 key 强制重新挂载 BasicInfoForm）
      setBasicInfoFormKey(prev => prev + 1)
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '更新失败'))
    },
  })

  // 修改密码
  const passwordMutation = useMutation({
    mutationFn: authService.changePassword,
    onSuccess: () => {
      toast.success('密码修改成功')
      // 重置表单（通过更新 key 强制重新挂载 SecurityForm）
      setSecurityFormKey(prev => prev + 1)
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '密码修改失败'))
    },
  })

  // 上传头像
  const avatarMutation = useMutation({
    mutationFn: authService.uploadAvatar,
    onSuccess: (data) => {
      updateUser(data)
      toast.success('头像上传成功')
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '头像上传失败'))
    },
  })

  // 删除头像
  const deleteAvatarMutation = useMutation({
    mutationFn: authService.deleteAvatar,
    onSuccess: (data) => {
      updateUser(data)
      toast.success('头像已删除')
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '删除失败'))
    },
  })

  // 邮箱验证链接
  const emailVerifyMutation = useMutation({
    mutationFn: authService.requestEmailVerification,
    onSuccess: async (data) => {
      if (data?.token) {
        const verifyUrl = `${window.location.origin}/verify-email?token=${encodeURIComponent(data.token)}`

        try {
          await navigator.clipboard.writeText(verifyUrl)
          toast.success('验证链接已生成，已复制到剪贴板')
        } catch {
          toast.success('验证链接已生成')
        }

        // 尝试打开验证页面（可能会被浏览器拦截弹窗）
        window.open(verifyUrl, '_blank', 'noopener,noreferrer')
        return
      }

      toast.success(data?.message || '操作成功')
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '生成验证链接失败'))
    },
  })

  const handleBasicInfoSubmit = (data: BasicInfoData) => {
    // 构造更新请求，空字符串转为null
    const updateData: UserUpdateRequest = {
      full_name: data.full_name || null,
      email: data.email || null,
      bio: data.bio || null,
      phone: data.phone || null,
    }
    updateMutation.mutate(updateData)
  }

  const handleSecuritySubmit = (data: PasswordChangeRequest) => {
    passwordMutation.mutate(data)
  }

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-6 bg-slate-900 min-h-screen">
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        className="space-y-4"
      >
        <ProfileHeader 
          user={user}
          isUploadingAvatar={avatarMutation.isPending}
          isDeletingAvatar={deleteAvatarMutation.isPending}
          isRequestingEmailVerification={emailVerifyMutation.isPending}
          onUploadAvatar={(file) => avatarMutation.mutate(file)}
          onDeleteAvatar={() => deleteAvatarMutation.mutate()}
          onRequestEmailVerification={() => emailVerifyMutation.mutate()}
        />

        {/* 合并的设置卡片 */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.1 }}
          className="bg-slate-800/80 backdrop-blur-sm rounded-2xl border border-slate-700/50 overflow-hidden shadow-xl"
        >
          {/* 标签页导航 */}
          <div className="flex border-b border-slate-700/50">
            <button
              onClick={() => setActiveTab('basic')}
              className={`flex-1 flex items-center justify-center gap-2 px-4 py-3 text-sm font-medium transition-all ${
                activeTab === 'basic'
                  ? 'text-cyan-400 border-b-2 border-cyan-400 bg-cyan-500/5'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-700/30'
              }`}
            >
              <User className="w-4 h-4" />
              基本信息
            </button>
            <button
              onClick={() => setActiveTab('security')}
              className={`flex-1 flex items-center justify-center gap-2 px-4 py-3 text-sm font-medium transition-all ${
                activeTab === 'security'
                  ? 'text-orange-400 border-b-2 border-orange-400 bg-orange-500/5'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-700/30'
              }`}
            >
              <Shield className="w-4 h-4" />
              安全设置
            </button>
          </div>

          {/* 内容区域 */}
          <div className="p-5">
            <AnimatePresence mode="wait">
              {activeTab === 'basic' ? (
                <motion.div
                  key="basic"
                  initial={{ opacity: 0, x: -10 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: 10 }}
                  transition={{ duration: 0.2 }}
                >
                  <BasicInfoForm
                    key={`basic-${basicInfoFormKey}`}
                    user={user}
                    isLoading={updateMutation.isPending}
                    onSubmit={handleBasicInfoSubmit}
                  />
                </motion.div>
              ) : (
                <motion.div
                  key="security"
                  initial={{ opacity: 0, x: 10 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: -10 }}
                  transition={{ duration: 0.2 }}
                >
                  <SecurityForm
                    key={`security-${securityFormKey}`}
                    isLoading={passwordMutation.isPending}
                    onSubmit={handleSecuritySubmit}
                  />
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </motion.div>
      </motion.div>
    </div>
  )
}
