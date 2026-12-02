import { useState, useEffect } from 'react'
import { 
  User as UserIcon, 
  Mail, 
  Phone, 
  FileText, 
  Save, 
  Loader2,
  AlertCircle
} from 'lucide-react'
import { motion } from 'framer-motion'
import toast from 'react-hot-toast'
import { User } from '@/types'

// 邮箱格式验证
const isValidEmail = (email: string): boolean => {
  if (!email) return true // 允许为空
  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
  return emailRegex.test(email)
}

export interface BasicInfoData {
  full_name: string
  email: string
  bio: string
  phone: string
}

interface BasicInfoFormProps {
  user: User | null
  isLoading: boolean
  onSubmit: (data: BasicInfoData) => void
}

export function BasicInfoForm({ user, isLoading, onSubmit }: BasicInfoFormProps) {
  const [formData, setFormData] = useState<BasicInfoData>({
    full_name: '',
    email: '',
    bio: '',
    phone: '',
  })
  const [isDirty, setIsDirty] = useState(false)
  const [focusedField, setFocusedField] = useState<string | null>(null)

  // 当 user 数据加载或更新时，同步到表单（如果用户没有正在编辑）
  useEffect(() => {
    if (!user) return
    if (isDirty) return // 防止用户输入时被覆盖
    
    setFormData({
      full_name: user.full_name || '',
      email: user.email || '',
      bio: user.bio || '',
      phone: user.phone || '',
    })
  }, [user, isDirty])

  const handleChange = (
    e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>
  ) => {
    setIsDirty(true)
    setFormData({
      ...formData,
      [e.target.name]: e.target.value,
    })
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    
    // 前端邮箱格式验证
    const trimmedEmail = formData.email.trim()
    if (trimmedEmail && !isValidEmail(trimmedEmail)) {
      toast.error('请输入有效的邮箱地址')
      return
    }
    
    onSubmit({
      full_name: formData.full_name.trim(),
      email: trimmedEmail,
      bio: formData.bio.trim(),
      phone: formData.phone.trim(),
    })
    // isDirty 重置由父组件通过 key 控制（成功后重新挂载组件）
  }

  // 检查邮箱格式是否有效
  const emailError = formData.email.trim() && !isValidEmail(formData.email.trim())

  const containerVariants = {
    hidden: { opacity: 0, y: 20 },
    visible: { 
      opacity: 1, 
      y: 0,
      transition: { duration: 0.4, ease: 'easeOut' as const }
    }
  }

  return (
    <motion.div
      variants={containerVariants}
      initial="hidden"
      animate="visible"
      className="space-y-4"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <InputField
            id="username"
            label="用户名"
            value={user?.username || ''}
            disabled={true}
            icon={UserIcon}
            helperText="用户名用于系统唯一标识，不可修改"
          />

          <InputField
            id="full_name"
            name="full_name"
            label="姓名"
            value={formData.full_name}
            onChange={handleChange}
            onFocus={() => setFocusedField('full_name')}
            onBlur={() => setFocusedField(null)}
            isFocused={focusedField === 'full_name'}
            disabled={isLoading}
            icon={UserIcon}
            placeholder="您的姓名"
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <InputField
              id="email"
              name="email"
              type="email"
              label="邮箱地址"
              value={formData.email}
              onChange={handleChange}
              onFocus={() => setFocusedField('email')}
              onBlur={() => setFocusedField(null)}
              isFocused={focusedField === 'email'}
              disabled={isLoading}
              icon={Mail}
              placeholder="your@email.com"
              hasError={!!emailError}
              helperText={emailError ? '邮箱格式不正确' : undefined}
            />

            <InputField
              id="phone"
              name="phone"
              type="tel"
              label="手机号码"
              value={formData.phone}
              onChange={handleChange}
              onFocus={() => setFocusedField('phone')}
              onBlur={() => setFocusedField(null)}
              isFocused={focusedField === 'phone'}
              disabled={isLoading}
              icon={Phone}
              placeholder="联系电话"
            />
          </div>

          <div>
            <label htmlFor="bio" className="mb-2 block text-sm font-medium text-slate-400">
              个人简介
            </label>
            <div className="relative">
              <FileText className={`absolute left-3 top-3.5 h-4 w-4 transition-colors ${focusedField === 'bio' ? 'text-cyan-400' : 'text-slate-500'}`} />
              <textarea
                id="bio"
                name="bio"
                rows={3}
                value={formData.bio}
                onChange={handleChange}
                onFocus={() => setFocusedField('bio')}
                onBlur={() => setFocusedField(null)}
                className={`w-full resize-none rounded-xl border bg-slate-950/50 py-3 pl-10 pr-4 text-sm text-slate-200 outline-none transition-colors
                  ${focusedField === 'bio' 
                    ? 'border-cyan-500/60 bg-slate-900/80' 
                    : 'border-slate-700/60 hover:border-slate-600'
                  }
                  ${isLoading ? 'cursor-not-allowed opacity-60' : ''}
                `}
                placeholder="简单介绍一下自己..."
                maxLength={500}
                disabled={isLoading}
              />
              <div className="absolute bottom-3 right-3 rounded-md bg-slate-900/80 px-1.5 py-0.5 font-mono text-xs text-slate-500">
                {formData.bio.length}/500
              </div>
            </div>
          </div>

          <div className="flex justify-end pt-1">
            <motion.button
              whileHover={{ scale: 1.02 }}
              whileTap={{ scale: 0.98 }}
              type="submit"
              disabled={isLoading || !isDirty || !!emailError}
              className={`
                inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium transition-colors
                ${isLoading || !isDirty || emailError
                  ? 'cursor-not-allowed bg-slate-800 text-slate-500'
                  : 'bg-cyan-600 text-white hover:bg-cyan-500'
                }
              `}
            >
              {isLoading ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  保存中...
                </>
              ) : (
                <>
                  <Save className="h-4 w-4" />
                  保存更改
                </>
              )}
            </motion.button>
          </div>
        </form>
      </motion.div>
  )
}

interface InputFieldProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label: string
  icon: React.ComponentType<{ className?: string }>
  helperText?: string
  isFocused?: boolean
  hasError?: boolean
}

function InputField({ label, icon: Icon, helperText, isFocused, hasError, className, disabled, ...props }: InputFieldProps) {
  return (
    <div>
      <label htmlFor={props.id} className="mb-2 block text-sm font-medium text-slate-400">
        {label}
      </label>
      <div className="relative">
        <Icon className={`absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 transition-colors ${
          hasError ? 'text-rose-400' : isFocused ? 'text-cyan-400' : 'text-slate-500'
        }`} />
        <input
          {...props}
          disabled={disabled}
          className={`
            w-full rounded-xl border bg-slate-950/50 py-2.5 pl-10 pr-4 text-sm outline-none transition-colors
            ${hasError
              ? 'border-rose-500/60'
              : isFocused 
                ? 'border-cyan-500/60 bg-slate-900/80' 
                : 'border-slate-700/60 hover:border-slate-600'
            }
            ${disabled ? 'cursor-not-allowed border-slate-800 bg-slate-900/40 text-slate-500' : 'text-slate-200'}
            ${className || ''}
          `}
        />
      </div>
      {helperText && (
        <p className={`mt-1.5 flex items-center gap-1 text-xs ${hasError ? 'text-rose-400' : 'text-slate-500'}`}>
          {hasError && <AlertCircle className="h-3.5 w-3.5" />}
          {helperText}
        </p>
      )}
    </div>
  )
}
