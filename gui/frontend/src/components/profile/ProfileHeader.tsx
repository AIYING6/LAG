import { useRef } from 'react'
import {
  Camera,
  Trash2,
  Calendar,
  Clock,
  CheckCircle2,
  XCircle,
  Shield,
  Loader2,
  Mail,
  User as UserIcon,
  Crown,
  Code2,
} from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'
import toast from 'react-hot-toast'
import { User } from '@/types'
import { resolveApiAssetUrl } from '@/utils/url'

interface ProfileHeaderProps {
  user: User | null
  isUploadingAvatar: boolean
  isDeletingAvatar: boolean
  isRequestingEmailVerification?: boolean
  onUploadAvatar: (file: File) => void
  onDeleteAvatar: () => void
  onRequestEmailVerification?: () => void
}

export function ProfileHeader({
  user,
  isUploadingAvatar,
  isDeletingAvatar,
  isRequestingEmailVerification = false,
  onUploadAvatar,
  onDeleteAvatar,
  onRequestEmailVerification,
}: ProfileHeaderProps) {
  const fileInputRef = useRef<HTMLInputElement>(null)

  const handleAvatarClick = () => {
    fileInputRef.current?.click()
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      if (!file.type.startsWith('image/')) {
        toast.error('请选择图片文件')
        e.target.value = ''
        return
      }
      if (file.size > 5 * 1024 * 1024) {
        toast.error('图片大小不能超过 5MB')
        e.target.value = ''
        return
      }
      onUploadAvatar(file)
    }
    e.target.value = ''
  }

  const avatarUrl = resolveApiAssetUrl(user?.avatar)

  const getRoleConfig = (role?: string) => {
    switch (role) {
      case 'admin':
        return {
          label: '管理员',
          color: 'bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/30',
          icon: Crown,
        }
      case 'developer':
        return {
          label: '开发者',
          color: 'bg-cyan-500/15 text-cyan-300 ring-1 ring-cyan-500/30',
          icon: Code2,
        }
      default:
        return {
          label: '用户',
          color: 'bg-slate-800 text-slate-400 ring-1 ring-slate-700/60',
          icon: UserIcon,
        }
    }
  }

  const roleConfig = getRoleConfig(user?.role)
  const RoleIcon = roleConfig.icon

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      className="overflow-hidden rounded-xl border border-slate-700/60 bg-slate-900/50"
    >
      <div className="relative h-24 overflow-hidden bg-gradient-to-r from-slate-800 via-cyan-900/50 to-slate-800">
        <div className="absolute inset-0 bg-[linear-gradient(to_right,rgba(148,163,184,0.06)_1px,transparent_1px),linear-gradient(to_bottom,rgba(148,163,184,0.06)_1px,transparent_1px)] bg-[length:20px_20px]" />
        <div className="absolute inset-0 bg-gradient-to-t from-slate-900/80 to-transparent" />
      </div>

      <div className="px-5 pb-5">
        <div className="relative mb-5 flex flex-col items-end justify-between gap-4 md:flex-row -mt-10">
          <div className="flex w-full flex-col items-center gap-4 md:w-auto md:flex-row md:items-end">
            <div className="relative group">
              <motion.div
                whileHover={{ scale: 1.02 }}
                whileTap={{ scale: 0.98 }}
                className="relative z-10 flex h-20 w-20 cursor-pointer items-center justify-center overflow-hidden rounded-xl border-2 border-slate-800 bg-slate-800 shadow-lg"
                onClick={handleAvatarClick}
              >
                <AnimatePresence mode="wait">
                  {avatarUrl ? (
                    <motion.img
                      key="avatar"
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      exit={{ opacity: 0 }}
                      src={avatarUrl}
                      alt="头像"
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <motion.div
                      key="placeholder"
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      exit={{ opacity: 0 }}
                      className="flex h-full w-full items-center justify-center bg-cyan-500/20"
                    >
                      <span className="text-3xl font-semibold text-cyan-300">
                        {user?.username?.charAt(0)?.toUpperCase() || 'U'}
                      </span>
                    </motion.div>
                  )}
                </AnimatePresence>

                <div className="absolute inset-0 flex flex-col items-center justify-center bg-black/50 opacity-0 transition-opacity duration-200 group-hover:opacity-100">
                  {isUploadingAvatar ? (
                    <Loader2 className="h-6 w-6 animate-spin text-white" />
                  ) : (
                    <>
                      <Camera className="mb-1 h-5 w-5 text-white" />
                      <span className="text-xs font-medium text-white">更换头像</span>
                    </>
                  )}
                </div>
              </motion.div>

              <AnimatePresence>
                {user?.avatar && (
                  <motion.button
                    initial={{ scale: 0, opacity: 0 }}
                    animate={{ scale: 1, opacity: 1 }}
                    exit={{ scale: 0, opacity: 0 }}
                    onClick={(e) => {
                      e.stopPropagation()
                      onDeleteAvatar()
                    }}
                    disabled={isDeletingAvatar}
                    className="absolute -bottom-1.5 -right-1.5 z-20 rounded-lg border border-slate-700 bg-slate-800 p-1.5 text-rose-400 shadow transition-colors hover:bg-rose-500/10 hover:text-rose-300"
                    title="删除头像"
                  >
                    {isDeletingAvatar ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Trash2 className="h-3.5 w-3.5" />
                    )}
                  </motion.button>
                )}
              </AnimatePresence>

              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                onChange={handleFileChange}
                className="hidden"
              />
            </div>

            <div className="mb-0.5 space-y-2 text-center md:text-left">
              <div className="flex flex-col items-center gap-2.5 md:flex-row">
                <h1 className="text-2xl font-semibold tracking-tight text-slate-50">
                  {user?.username}
                </h1>
                <div className="flex items-center gap-2">
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ${roleConfig.color}`}
                  >
                    <RoleIcon className="h-3.5 w-3.5" />
                    {roleConfig.label}
                  </span>
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ring-1 ${
                      user?.is_active
                        ? 'bg-emerald-500/15 text-emerald-300 ring-emerald-500/30'
                        : 'bg-rose-500/15 text-rose-300 ring-rose-500/30'
                    }`}
                  >
                    <Shield className="h-3.5 w-3.5" />
                    {user?.is_active ? '状态正常' : '已禁用'}
                  </span>
                </div>
              </div>
              <div className="flex flex-col items-center gap-2 text-sm text-slate-400 md:flex-row">
                <div className="inline-flex items-center gap-2 rounded-lg border border-slate-700/60 bg-slate-950/40 px-3 py-1.5">
                  <Mail className="h-4 w-4 text-slate-500" />
                  <span>{user?.email || '未设置邮箱'}</span>
                </div>
                <div className="inline-flex items-center gap-2 rounded-lg border border-slate-700/60 bg-slate-950/40 px-3 py-1.5 font-mono">
                  <span className="text-slate-500">ID</span>
                  <span className="text-slate-300">#{user?.id}</span>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <StatCard
            icon={Calendar}
            label="注册时间"
            value={
              user?.created_at
                ? new Date(user.created_at).toLocaleDateString('zh-CN')
                : '—'
            }
          />
          <StatCard
            icon={Clock}
            label="上次登录"
            value={
              user?.last_login_at
                ? new Date(user.last_login_at).toLocaleString('zh-CN')
                : '首次登录'
            }
          />
          <StatCard
            icon={user?.is_verified ? CheckCircle2 : XCircle}
            label="邮箱验证"
            value={user?.is_verified ? '已验证' : '未验证'}
            valueTone={user?.is_verified ? 'ok' : 'warn'}
          />
        </div>

        {user?.email && !user.is_verified && onRequestEmailVerification && (
          <div className="mt-4 flex flex-col items-start justify-between gap-3 rounded-xl border border-amber-500/25 bg-amber-500/10 px-4 py-3 sm:flex-row sm:items-center">
            <div className="space-y-0.5 text-sm">
              <p className="font-medium text-amber-300">邮箱尚未验证</p>
              <p className="text-amber-200/70">生成验证链接后打开页面完成验证。</p>
            </div>
            <button
              type="button"
              onClick={onRequestEmailVerification}
              disabled={isRequestingEmailVerification}
              className="inline-flex items-center gap-2 rounded-lg border border-amber-500/30 bg-amber-500/15 px-3.5 py-2 text-sm font-medium text-amber-300 transition-colors hover:bg-amber-500/25 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isRequestingEmailVerification ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  生成中...
                </>
              ) : (
                <>
                  <Mail className="h-4 w-4" />
                  生成验证链接
                </>
              )}
            </button>
          </div>
        )}
      </div>
    </motion.div>
  )
}

function StatCard({
  icon: Icon,
  label,
  value,
  valueTone,
}: {
  icon: React.ComponentType<{ className?: string }>
  label: string
  value: string
  valueTone?: 'ok' | 'warn'
}) {
  const valueClass =
    valueTone === 'ok'
      ? 'text-emerald-300'
      : valueTone === 'warn'
        ? 'text-amber-300'
        : 'text-slate-100'

  return (
    <div className="flex items-center gap-3 rounded-xl border border-slate-700/50 bg-slate-950/40 px-3.5 py-3">
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-cyan-500/10 ring-1 ring-cyan-500/20">
        <Icon className="h-4 w-4 text-cyan-400" />
      </div>
      <div className="min-w-0">
        <p className="text-sm text-slate-500">{label}</p>
        <p className={`truncate text-sm font-medium ${valueClass}`}>{value}</p>
      </div>
    </div>
  )
}
