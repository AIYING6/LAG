import { useState } from 'react'
import { 
  Lock, 
  Eye, 
  EyeOff, 
  ShieldCheck,
  Loader2,
  CheckCircle2,
  XCircle,
  AlertCircle
} from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'
import toast from 'react-hot-toast'
import { PasswordChangeRequest } from '@/types'

interface SecurityFormProps {
  isLoading: boolean
  onSubmit: (data: PasswordChangeRequest) => void
}

export function SecurityForm({ isLoading, onSubmit }: SecurityFormProps) {
  const [passwordData, setPasswordData] = useState({
    current_password: '',
    new_password: '',
    confirm_password: '',
  })
  
  const [showCurrentPassword, setShowCurrentPassword] = useState(false)
  const [showNewPassword, setShowNewPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [focusedField, setFocusedField] = useState<string | null>(null)

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setPasswordData({
      ...passwordData,
      [e.target.name]: e.target.value,
    })
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    
    if (passwordData.new_password !== passwordData.confirm_password) {
      toast.error('两次输入的新密码不一致')
      return
    }
    
    if (passwordData.new_password.length < 6) {
      toast.error('新密码长度至少为6位')
      return
    }

    if (passwordData.current_password === passwordData.new_password) {
      toast.error('新密码不能与当前密码相同')
      return
    }

    onSubmit({
      current_password: passwordData.current_password,
      new_password: passwordData.new_password,
    })
  }

  const isPasswordValid = passwordData.new_password.length >= 6
  const isPasswordMatch = passwordData.new_password === passwordData.confirm_password && passwordData.new_password !== ''
  const canSubmit = 
    passwordData.current_password && 
    passwordData.new_password && 
    passwordData.confirm_password && 
    isPasswordValid && 
    isPasswordMatch

  const containerVariants = {
    hidden: { opacity: 0, y: 20 },
    visible: { 
      opacity: 1, 
      y: 0,
      transition: { duration: 0.4, delay: 0.1, ease: 'easeOut' as const }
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
        <PasswordInput
          id="current_password"
          name="current_password"
          label="当前密码"
          value={passwordData.current_password}
          onChange={handleChange}
          showPassword={showCurrentPassword}
          onTogglePassword={() => setShowCurrentPassword(!showCurrentPassword)}
          onFocus={() => setFocusedField('current_password')}
          onBlur={() => setFocusedField(null)}
          isFocused={focusedField === 'current_password'}
          disabled={isLoading}
          placeholder="输入当前使用的密码"
        />

        <div className="space-y-3 border-t border-slate-800/80 pt-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <PasswordInput
              id="new_password"
              name="new_password"
              label="新密码"
              value={passwordData.new_password}
              onChange={handleChange}
              showPassword={showNewPassword}
              onTogglePassword={() => setShowNewPassword(!showNewPassword)}
              onFocus={() => setFocusedField('new_password')}
              onBlur={() => setFocusedField(null)}
              isFocused={focusedField === 'new_password'}
              disabled={isLoading}
              placeholder="至少6位字符"
            />

            <PasswordInput
              id="confirm_password"
              name="confirm_password"
              label="确认新密码"
              value={passwordData.confirm_password}
              onChange={handleChange}
              showPassword={showConfirmPassword}
              onTogglePassword={() => setShowConfirmPassword(!showConfirmPassword)}
              onFocus={() => setFocusedField('confirm_password')}
              onBlur={() => setFocusedField(null)}
              isFocused={focusedField === 'confirm_password'}
              disabled={isLoading}
              placeholder="再次输入新密码"
            />
          </div>

          <div className="flex flex-wrap gap-2">
            <ValidationBadge
              isValid={passwordData.new_password.length >= 6}
              text="长度至少6位"
            />
            
            <AnimatePresence>
              {passwordData.confirm_password && (
                <motion.div
                  initial={{ opacity: 0, scale: 0.9 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.9 }}
                >
                  <ValidationBadge
                    isValid={isPasswordMatch}
                    text={isPasswordMatch ? '密码匹配' : '密码不匹配'}
                    isError={!isPasswordMatch}
                  />
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </div>

        <div className="flex justify-end pt-1">
          <motion.button
            whileHover={{ scale: 1.02 }}
            whileTap={{ scale: 0.98 }}
            type="submit"
            disabled={isLoading || !canSubmit}
            className={`
              inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium transition-colors
              ${isLoading || !canSubmit
                ? 'cursor-not-allowed bg-slate-800 text-slate-500'
                : 'bg-cyan-600 text-white hover:bg-cyan-500'
              }
            `}
          >
            {isLoading ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                修改中...
              </>
            ) : (
              <>
                <ShieldCheck className="h-4 w-4" />
                修改密码
              </>
            )}
          </motion.button>
        </div>
      </form>
    </motion.div>
  )
}

interface PasswordInputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label: string
  showPassword: boolean
  onTogglePassword: () => void
  isFocused?: boolean
}

function PasswordInput({
  label,
  showPassword,
  onTogglePassword,
  isFocused,
  className,
  disabled,
  ...props
}: PasswordInputProps) {
  return (
    <div>
      <label htmlFor={props.id} className="mb-2 block text-sm font-medium text-slate-400">
        {label}
      </label>
      <div className="relative">
        <Lock className={`absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 transition-colors ${isFocused ? 'text-cyan-400' : 'text-slate-500'}`} />
        <input
          {...props}
          type={showPassword ? 'text' : 'password'}
          disabled={disabled}
          className={`
            w-full rounded-xl border bg-slate-950/50 py-2.5 pl-10 pr-12 text-sm outline-none transition-colors
            ${isFocused
              ? 'border-cyan-500/60 bg-slate-900/80'
              : 'border-slate-700/60 hover:border-slate-600'
            }
            ${disabled ? 'cursor-not-allowed border-slate-800 bg-slate-900/40 text-slate-500' : 'text-slate-200'}
            ${className || ''}
          `}
        />
        <button
          type="button"
          onClick={onTogglePassword}
          className="absolute right-3 top-1/2 -translate-y-1/2 rounded-md p-1 text-slate-500 transition-colors hover:bg-slate-800 hover:text-slate-300 focus:outline-none"
          tabIndex={-1}
        >
          {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>
      </div>
    </div>
  )
}

function ValidationBadge({ isValid, text, isError }: { isValid: boolean; text: string; isError?: boolean }) {
  const colorClass = isError
    ? 'bg-rose-500/10 text-rose-300 ring-rose-500/30'
    : isValid
      ? 'bg-emerald-500/10 text-emerald-300 ring-emerald-500/30'
      : 'bg-slate-800/80 text-slate-500 ring-slate-700/50'

  const Icon = isError ? XCircle : isValid ? CheckCircle2 : AlertCircle

  return (
    <div className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ring-1 ${colorClass}`}>
      <Icon className="h-3.5 w-3.5" />
      <span>{text}</span>
    </div>
  )
}
