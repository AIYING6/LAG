import { useState, useMemo, useEffect, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuthStore } from '@/store/authStore'
import { userService, UserCreateByAdmin, UserUpdateByAdmin } from '@/services/userService'
import { Navigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import { motion, AnimatePresence, LayoutGroup } from 'framer-motion'
import { UserPermissionModal } from '@/components/users/UserPermissionModal'
import { resolveApiAssetUrl } from '@/utils/url'
import {
  Users,
  Search,
  ShieldCheck,
  ShieldX,
  Crown,
  Code2,
  User as UserIcon,
  Trash2,
  Loader2,
  CheckCircle2,
  XCircle,
  Mail,
  Filter,
  AlertTriangle,
  UserPlus,
  Edit3,
  Key,
  X,
  Phone,
  FileText,
  Eye,
  EyeOff,
  ChevronLeft,
  ChevronRight
} from 'lucide-react'
import type { User } from '@/types'

type FilterRole = 'all' | 'admin' | 'developer' | 'user'
type FilterStatus = 'all' | 'active' | 'disabled'

const PAGE_SIZE = 12

// 辅助函数：安全地提取错误消息
const getErrorMessage = (error: any, defaultMessage: string) => {
  const detail = error?.response?.data?.detail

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

  return error?.message || defaultMessage
}

export default function UsersPage() {
  const { user: currentUser, hasPermission } = useAuthStore()
  const queryClient = useQueryClient()
  const canRead =
    currentUser?.role === 'admin' ||
    hasPermission('system.user.read') ||
    hasPermission('system.permission.manage')
  const canWrite = currentUser?.role === 'admin' || hasPermission('system.user.write')
  const canAssignPermission =
    currentUser?.role === 'admin' ||
    hasPermission('system.permission.write') ||
    hasPermission('system.permission.manage')
  
  // 搜索和筛选
  const [searchTerm, setSearchTerm] = useState('')
  const [filterRole, setFilterRole] = useState<FilterRole>('all')
  const [filterStatus, setFilterStatus] = useState<FilterStatus>('all')
  const [showFilters, setShowFilters] = useState(false)
  
  // 分页
  const [currentPage, setCurrentPage] = useState(1)
  
  // 弹窗状态
  const [deleteConfirm, setDeleteConfirm] = useState<number | null>(null)
  const [createModalOpen, setCreateModalOpen] = useState(false)
  const [editUser, setEditUser] = useState<User | null>(null)
  const [resetPasswordUser, setResetPasswordUser] = useState<User | null>(null)
  const [permissionUser, setPermissionUser] = useState<User | null>(null)

  // 获取用户列表
  const { data: users, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['users-list'],
    queryFn: () => userService.listUsers(),
    enabled: canRead,
  })

  // 创建用户
  const createMutation = useMutation({
    mutationFn: (data: UserCreateByAdmin) => userService.createUser(data),
    onSuccess: (newUser) => {
      queryClient.invalidateQueries({ queryKey: ['users-list'] })
      toast.success(`用户 ${newUser.username} 创建成功`)
      setCreateModalOpen(false)
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '创建失败'))
    },
  })

  // 更新用户
  const updateMutation = useMutation({
    mutationFn: ({ userId, data }: { userId: number; data: UserUpdateByAdmin }) =>
      userService.updateUser(userId, data),
    onSuccess: (updatedUser) => {
      queryClient.invalidateQueries({ queryKey: ['users-list'] })
      toast.success(`用户 ${updatedUser.username} 信息已更新`)
      setEditUser(null)
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '更新失败'))
    },
  })

  // 切换用户状态
  const toggleActiveMutation = useMutation({
    mutationFn: ({ userId, isActive }: { userId: number; isActive: boolean }) =>
      userService.toggleUserActive(userId, isActive),
    onSuccess: (updatedUser) => {
      queryClient.invalidateQueries({ queryKey: ['users-list'] })
      toast.success(`用户 ${updatedUser.username} 已${updatedUser.is_active ? '启用' : '禁用'}`)
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '操作失败'))
    },
  })

  // 删除用户
  const deleteMutation = useMutation({
    mutationFn: (userId: number) => userService.deleteUser(userId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users-list'] })
      toast.success('用户已删除')
      setDeleteConfirm(null)
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '删除失败'))
    },
  })

  // 重置密码
  const resetPasswordMutation = useMutation({
    mutationFn: ({ userId, password }: { userId: number; password: string }) =>
      userService.resetUserPassword(userId, password),
    onSuccess: (result) => {
      toast.success(result.message)
      setResetPasswordUser(null)
    },
    onError: (error: any) => {
      toast.error(getErrorMessage(error, '重置密码失败'))
    },
  })

  // 过滤用户
  const filteredUsers = useMemo(() => {
    if (!users) return []
    
    return users.filter(user => {
      // 搜索过滤
      const matchSearch = searchTerm === '' ||
        user.username.toLowerCase().includes(searchTerm.toLowerCase()) ||
        user.email?.toLowerCase().includes(searchTerm.toLowerCase()) ||
        user.full_name?.toLowerCase().includes(searchTerm.toLowerCase())
      
      // 角色过滤
      const matchRole = filterRole === 'all' || user.role === filterRole
      
      // 状态过滤
      const matchStatus = filterStatus === 'all' ||
        (filterStatus === 'active' && user.is_active) ||
        (filterStatus === 'disabled' && !user.is_active)
      
      return matchSearch && matchRole && matchStatus
    })
  }, [users, searchTerm, filterRole, filterStatus])

  // 分页数据
  const totalPages = Math.ceil(filteredUsers.length / PAGE_SIZE)
  const paginatedUsers = filteredUsers.slice(
    (currentPage - 1) * PAGE_SIZE,
    currentPage * PAGE_SIZE
  )

  // 当筛选条件改变时重置页码
  useEffect(() => {
    setCurrentPage(1)
  }, [searchTerm, filterRole, filterStatus])

  const hasActiveFilters = filterRole !== 'all' || filterStatus !== 'all'
  const resetFilters = () => {
    setFilterRole('all')
    setFilterStatus('all')
  }

  // 获取角色配置
  const getRoleConfig = (role?: string) => {
    switch (role) {
      case 'admin':
        return { label: '管理员', color: 'bg-red-50 text-red-700 border-red-200', icon: Crown }
      case 'developer':
        return { label: '开发者', color: 'bg-indigo-50 text-indigo-700 border-indigo-200', icon: Code2 }
      default:
        return { label: '用户', color: 'bg-slate-50 text-slate-700 border-slate-200', icon: UserIcon }
    }
  }

  // 格式化日期
  const formatDate = (dateString?: string | null) => {
    if (!dateString) return '-'
    return new Date(dateString).toLocaleString('zh-CN')
  }

  // 权限检查：system.user.read（注意：Hook 必须保持顺序一致，因此放在所有 Hook 之后）
  if (!canRead) {
    return <Navigate to="/battlefield?mode=cluster" replace />
  }

  return (
    <div className="px-4 py-6 sm:px-6 lg:px-8 bg-slate-900 min-h-full">
      <div className="mb-6">
        <h1 className="text-xl font-semibold text-slate-100">用户管理</h1>
        <p className="text-sm text-slate-500">账号创建、编辑与状态；权限单独授权请使用权限配置</p>
      </div>
      {/* 搜索和筛选栏 */}
      <div className="bg-slate-800/80 backdrop-blur-xl rounded-2xl border border-slate-700/50 shadow-xl shadow-cyan-500/5 mb-8 sticky top-4 z-30">
        <div className="p-4">
          <div className="flex flex-col md:flex-row gap-4 justify-between">
            <div className="flex flex-1 gap-4 flex-wrap">
              {/* 搜索框 */}
              <div className="relative flex-1 min-w-[260px] max-w-md group">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-slate-500 group-focus-within:text-cyan-400 transition-colors" />
                <input
                  type="text"
                  placeholder="搜索用户名、邮箱或姓名..."
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  className="w-full pl-10 pr-10 py-2.5 border border-slate-600/50 rounded-xl focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 transition-all outline-none bg-slate-900/50 text-slate-200 placeholder:text-slate-500"
                />
                {searchTerm && (
                  <button
                    onClick={() => setSearchTerm('')}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300 transition-colors"
                    aria-label="清除搜索"
                  >
                    <X className="w-4 h-4" />
                  </button>
                )}
              </div>

              <motion.button
                whileHover={{ scale: 1.02 }}
                whileTap={{ scale: 0.98 }}
                onClick={() => setShowFilters(!showFilters)}
                className={`flex items-center gap-2 px-4 py-2.5 rounded-xl transition-all ${
                  showFilters
                    ? 'text-cyan-400 drop-shadow-[0_0_8px_rgba(255,255,255,0.3)]'
                    : 'text-slate-400 hover:text-cyan-400 hover:drop-shadow-[0_0_8px_rgba(34,211,238,0.8)]'
                }`}
              >
                <Filter className="w-4 h-4" />
                筛选
              </motion.button>
            </div>

            <div className="flex items-center gap-3">
              {canWrite && (
                <motion.button
                  whileHover={{ scale: 1.02 }}
                  whileTap={{ scale: 0.98 }}
                  onClick={() => setCreateModalOpen(true)}
                  className="flex items-center gap-2 px-4 py-2.5 text-cyan-400 hover:text-cyan-300 transition-all"
                >
                  <UserPlus className="w-4 h-4" />
                  创建用户
                </motion.button>
              )}
            </div>
          </div>

          <AnimatePresence>
            {showFilters && (
              <motion.div
                initial={{ height: 0, opacity: 0 }}
                animate={{ height: 'auto', opacity: 1 }}
                exit={{ height: 0, opacity: 0 }}
                className="overflow-hidden"
              >
                <div className="mt-4 pt-4 border-t border-slate-700/50">
                  <div className="flex flex-wrap gap-3 items-center">
                    <select
                      value={filterRole}
                      onChange={(e) => setFilterRole(e.target.value as FilterRole)}
                      className="px-4 py-2.5 border border-slate-600/50 rounded-xl text-sm focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 outline-none bg-slate-900/50 text-slate-200 hover:border-slate-500/50 transition-all cursor-pointer"
                    >
                      <option value="all">所有角色</option>
                      <option value="admin">管理员</option>
                      <option value="developer">开发者</option>
                      <option value="user">普通用户</option>
                    </select>
                    <select
                      value={filterStatus}
                      onChange={(e) => setFilterStatus(e.target.value as FilterStatus)}
                      className="px-4 py-2.5 border border-slate-600/50 rounded-xl text-sm focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 outline-none bg-slate-900/50 text-slate-200 hover:border-slate-500/50 transition-all cursor-pointer"
                    >
                      <option value="all">所有状态</option>
                      <option value="active">正常</option>
                      <option value="disabled">已禁用</option>
                    </select>

                    {hasActiveFilters && (
                      <div className="flex items-center gap-3 ml-auto">
                        <span className="text-sm text-slate-500">已启用筛选</span>
                        <motion.button
                          whileHover={{ scale: 1.02 }}
                          whileTap={{ scale: 0.98 }}
                          onClick={resetFilters}
                          className="px-3 py-2 text-sm text-red-400 hover:text-red-300 hover:bg-red-500/10 rounded-lg transition-colors flex items-center gap-1.5"
                        >
                          <X className="w-4 h-4" />
                          清除
                        </motion.button>
                      </div>
                    )}
                  </div>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>

      {/* 用户列表内容区域 */}
      <LayoutGroup>
        {isLoading ? (
          <div className="p-16 text-center bg-slate-800/80 backdrop-blur-sm rounded-2xl border border-slate-700/50 shadow-xl">
            <Loader2 className="w-10 h-10 animate-spin mx-auto text-cyan-400 mb-4" />
            <p className="text-slate-400">正在加载用户数据...</p>
          </div>
        ) : isError ? (
          <div className="p-16 text-center bg-slate-800/80 backdrop-blur-sm rounded-2xl border border-red-500/30">
            <div className="w-16 h-16 bg-red-500/20 rounded-full flex items-center justify-center mx-auto mb-4">
              <AlertTriangle className="w-8 h-8 text-red-400" />
            </div>
            <h3 className="text-lg font-medium text-slate-200 mb-1">加载用户失败</h3>
            <p className="text-slate-500 max-w-md mx-auto">
              {getErrorMessage(error, '请检查网络连接或登录状态后重试。')}
            </p>
            <button
              onClick={() => refetch()}
              className="mt-4 px-4 py-2 text-sm text-white bg-red-600 rounded-lg hover:bg-red-700 transition-colors"
            >
              重试
            </button>
          </div>
        ) : filteredUsers.length === 0 ? (
          <div className="p-16 text-center bg-slate-800/80 backdrop-blur-sm rounded-2xl border border-slate-700/50 border-dashed">
            <div className="w-16 h-16 bg-slate-700/50 rounded-full flex items-center justify-center mx-auto mb-4">
              <Users className="w-8 h-8 text-slate-500" />
            </div>
            <h3 className="text-lg font-medium text-slate-200 mb-1">未找到用户</h3>
            <p className="text-slate-500 max-w-sm mx-auto">
              没有找到符合条件的用户，请尝试调整搜索词或筛选条件。
            </p>
            {(searchTerm || filterRole !== 'all' || filterStatus !== 'all') && (
              <button
                onClick={() => {
                  setSearchTerm('')
                  setFilterRole('all')
                  setFilterStatus('all')
                }}
                className="mt-4 px-4 py-2 text-sm text-cyan-400 bg-cyan-500/10 border border-cyan-500/30 rounded-lg hover:bg-cyan-500/20 transition-colors"
              >
                清除所有筛选
              </button>
            )}
          </div>
        ) : (
          <div className="space-y-6">
            <AnimatePresence mode="wait">
              <motion.div
                key="list"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                className="bg-slate-800/80 backdrop-blur-sm rounded-xl border border-slate-700/50 shadow-xl overflow-hidden"
              >
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-700/50">
                    <thead className="bg-slate-700/50">
                      <tr>
                        <th className="px-6 py-4 text-left text-xs font-semibold text-slate-400 uppercase tracking-wider">用户</th>
                        <th className="px-6 py-4 text-left text-xs font-semibold text-slate-400 uppercase tracking-wider">角色</th>
                        <th className="px-6 py-4 text-left text-xs font-semibold text-slate-400 uppercase tracking-wider">状态</th>
                        <th className="px-6 py-4 text-left text-xs font-semibold text-slate-400 uppercase tracking-wider">注册时间</th>
                        <th className="px-6 py-4 text-left text-xs font-semibold text-slate-400 uppercase tracking-wider">上次登录</th>
                        <th className="px-6 py-4 text-right text-xs font-semibold text-slate-400 uppercase tracking-wider">操作</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-700/50">
                      {paginatedUsers.map((user, idx) => {
                        const roleConfig = getRoleConfig(user.role)
                        const RoleIcon = roleConfig.icon
                        const isCurrentUser = user.id === currentUser?.id
                        const avatarUrl = resolveApiAssetUrl(user.avatar)

                        return (
                          <motion.tr
                            key={user.id}
                            initial={{ opacity: 0, y: 10 }}
                            animate={{ opacity: 1, y: 0 }}
                            exit={{ opacity: 0, y: -10 }}
                            transition={{ delay: idx * 0.03 }}
                            className={`hover:bg-slate-700/30 transition-all duration-200 group ${isCurrentUser ? 'bg-slate-700/20' : ''}`}
                          >
                            <td className="px-6 py-4 whitespace-nowrap">
                              <div className="flex items-center">
                                <div className="flex-shrink-0 h-10 w-10">
                                  {avatarUrl ? (
                                    <img className="h-10 w-10 rounded-full object-cover border-2 border-slate-600" src={avatarUrl} alt={user.username} />
                                  ) : (
                                    <div className="h-10 w-10 rounded-full bg-gradient-to-br from-cyan-500 to-cyan-600 flex items-center justify-center text-white font-bold border-2 border-slate-600">
                                      {user.username.charAt(0).toUpperCase()}
                                    </div>
                                  )}
                                </div>
                                <div className="ml-4">
                                  <div className="text-sm font-medium text-slate-200 flex items-center gap-2">
                                    {user.username}
                                    {isCurrentUser && <span className="text-xs px-1.5 py-0.5 bg-cyan-500/20 text-cyan-400 rounded border border-cyan-500/30">我</span>}
                                  </div>
                                  <div className="text-sm text-slate-500">{user.email || '无邮箱'}</div>
                                </div>
                              </div>
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap">
                              <span className={`flex items-center gap-1.5 w-fit px-2.5 py-1 rounded-full text-xs font-medium border ${
                                user.role === 'admin' ? 'bg-amber-500/20 text-amber-400 border-amber-500/30' :
                                user.role === 'developer' ? 'bg-indigo-500/20 text-indigo-400 border-indigo-500/30' :
                                'bg-slate-500/20 text-slate-400 border-slate-500/30'
                              }`}>
                                <RoleIcon className="w-3.5 h-3.5" />
                                {roleConfig.label}
                              </span>
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap">
                              <button
                                onClick={() =>
                                  canWrite &&
                                  !isCurrentUser &&
                                  toggleActiveMutation.mutate({ userId: user.id, isActive: !user.is_active })
                                }
                                disabled={!canWrite || isCurrentUser || toggleActiveMutation.isPending}
                                className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border transition-all
                                  ${user.is_active ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/30' : 'bg-slate-500/20 text-slate-400 border-slate-500/30'}
                                  ${canWrite && !isCurrentUser && 'cursor-pointer hover:opacity-80'}`}
                              >
                                {user.is_active ? <CheckCircle2 className="w-3.5 h-3.5" /> : <XCircle className="w-3.5 h-3.5" />}
                                {user.is_active ? '正常' : '禁用'}
                              </button>
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap text-sm text-slate-500">
                              {formatDate(user.created_at)}
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap text-sm text-slate-500">
                              {formatDate(user.last_login_at)}
                            </td>
                            <td className="px-6 py-4 whitespace-nowrap text-right text-sm font-medium">
                              <div className="flex items-center justify-end gap-1">
                                {canAssignPermission && (
                                  <button
                                    onClick={() => setPermissionUser(user)}
                                    className="p-2 text-indigo-400 hover:bg-indigo-500/10 rounded-lg transition-colors"
                                    title="权限配置"
                                  >
                                    <ShieldCheck className="w-4 h-4" />
                                  </button>
                                )}
                                {canWrite && !isCurrentUser && (
                                  <>
                                    <button
                                      onClick={() => setEditUser(user)}
                                      className="p-2 text-cyan-400 hover:bg-cyan-500/10 rounded-lg transition-colors"
                                      title="编辑"
                                    >
                                      <Edit3 className="w-4 h-4" />
                                    </button>
                                    <button
                                      onClick={() => setResetPasswordUser(user)}
                                      className="p-2 text-amber-400 hover:bg-amber-500/10 rounded-lg transition-colors"
                                      title="重置密码"
                                    >
                                      <Key className="w-4 h-4" />
                                    </button>
                                    <button
                                      onClick={() => setDeleteConfirm(user.id)}
                                      className="p-2 text-red-400 hover:bg-red-500/10 rounded-lg transition-colors"
                                      title="删除"
                                    >
                                      <Trash2 className="w-4 h-4" />
                                    </button>
                                  </>
                                )}
                              </div>
                            </td>
                          </motion.tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </motion.div>
            </AnimatePresence>

            {/* 分页控件 */}
            {totalPages > 1 && (
              <div className="flex items-center justify-between pt-4 border-t border-slate-700/50">
                <div className="text-sm text-slate-500">
                  显示 {((currentPage - 1) * PAGE_SIZE) + 1} 到 {Math.min(currentPage * PAGE_SIZE, filteredUsers.length)} 条，共 {filteredUsers.length} 条
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
                    disabled={currentPage === 1}
                    className="p-2 border border-slate-600/50 rounded-lg disabled:opacity-50 disabled:cursor-not-allowed hover:bg-slate-700/50 text-slate-400"
                  >
                    <ChevronLeft className="w-5 h-5" />
                  </button>
                  <div className="flex items-center gap-1">
                    {Array.from({ length: totalPages }, (_, i) => i + 1).map(page => (
                      <button
                        key={page}
                        onClick={() => setCurrentPage(page)}
                        className={`w-9 h-9 rounded-lg text-sm font-medium transition-colors
                          ${currentPage === page 
                            ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30' 
                            : 'text-slate-400 hover:bg-slate-700/50 border border-transparent'
                          }`}
                      >
                        {page}
                      </button>
                    ))}
                  </div>
                  <button
                    onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
                    disabled={currentPage === totalPages}
                    className="p-2 border border-slate-600/50 rounded-lg disabled:opacity-50 disabled:cursor-not-allowed hover:bg-slate-700/50 text-slate-400"
                  >
                    <ChevronRight className="w-5 h-5" />
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </LayoutGroup>

      {/* 创建用户弹窗 */}
      {createModalOpen && (
        <CreateUserModal
          onClose={() => setCreateModalOpen(false)}
          onCreate={(data) => createMutation.mutate(data)}
          isLoading={createMutation.isPending}
        />
      )}

      {/* 编辑用户弹窗 */}
      {editUser && (
        <EditUserModal
          user={editUser}
          onClose={() => setEditUser(null)}
          onSave={(data) => updateMutation.mutate({ userId: editUser.id, data })}
          isLoading={updateMutation.isPending}
        />
      )}

      {permissionUser && (
        <UserPermissionModal
          user={permissionUser}
          onClose={() => setPermissionUser(null)}
        />
      )}

      {/* 重置密码弹窗 */}
      {resetPasswordUser && (
        <ResetPasswordModal
          user={resetPasswordUser}
          onClose={() => setResetPasswordUser(null)}
          onReset={(password) => resetPasswordMutation.mutate({ userId: resetPasswordUser.id, password })}
          isLoading={resetPasswordMutation.isPending}
        />
      )}

      {/* 删除确认弹窗 */}
      <DeleteConfirmModal 
        isOpen={!!deleteConfirm}
        onClose={() => setDeleteConfirm(null)}
        onConfirm={() => deleteConfirm && deleteMutation.mutate(deleteConfirm)}
        isLoading={deleteMutation.isPending}
      />
    </div>
  )
}

// 动画数字组件
function AnimatedNumber({ value, duration = 500 }: { value: number; duration?: number }) {
  const [displayValue, setDisplayValue] = useState(0)
  const displayValueRef = useRef(0)

  // 保持 ref 与 state 同步
  useEffect(() => {
    displayValueRef.current = displayValue
  }, [displayValue])
  
  useEffect(() => {
    let startTime: number
    let animationFrame: number
    const startValue = displayValueRef.current
    
    const animate = (currentTime: number) => {
      if (!startTime) startTime = currentTime
      const progress = Math.min((currentTime - startTime) / duration, 1)
      
      // easeOutQuart 缓动函数
      const easeProgress = 1 - Math.pow(1 - progress, 4)
      setDisplayValue(Math.round(startValue + (value - startValue) * easeProgress))
      
      if (progress < 1) {
        animationFrame = requestAnimationFrame(animate)
      }
    }
    
    animationFrame = requestAnimationFrame(animate)
    return () => cancelAnimationFrame(animationFrame)
  }, [value, duration])
  
  return <span>{displayValue}</span>
}

// 统计卡片组件
function StatCard({ 
  label, 
  value, 
  total,
  icon: Icon, 
  color,
  isActive,
  onClick
}: { 
  label: string
  value: number
  total: number
  icon: any
  color: string
  isActive?: boolean
  onClick?: () => void
}) {
  const percentage = total > 0 ? Math.round((value / total) * 100) : 0
  
  const colors: Record<string, { bg: string; text: string; ring: string; bar: string; iconBg: string; border: string }> = {
    blue: { 
      bg: 'bg-blue-50', 
      text: 'text-blue-600', 
      ring: 'ring-blue-100',
      bar: 'bg-blue-500',
      iconBg: 'bg-gradient-to-br from-blue-500 to-blue-600',
      border: 'border-blue-200'
    },
    emerald: { 
      bg: 'bg-emerald-50', 
      text: 'text-emerald-600', 
      ring: 'ring-emerald-100',
      bar: 'bg-emerald-500',
      iconBg: 'bg-gradient-to-br from-emerald-500 to-emerald-600',
      border: 'border-emerald-200'
    },
    rose: { 
      bg: 'bg-rose-50', 
      text: 'text-rose-600', 
      ring: 'ring-rose-100',
      bar: 'bg-rose-500',
      iconBg: 'bg-gradient-to-br from-rose-500 to-rose-600',
      border: 'border-rose-200'
    },
    amber: { 
      bg: 'bg-amber-50', 
      text: 'text-amber-600', 
      ring: 'ring-amber-100',
      bar: 'bg-amber-500',
      iconBg: 'bg-gradient-to-br from-amber-500 to-amber-600',
      border: 'border-amber-200'
    },
  }
  
  const colorConfig = colors[color]
  
  return (
    <motion.div
      whileHover={{ scale: 1.02, y: -2 }}
      whileTap={{ scale: 0.98 }}
      onClick={onClick}
      className={`relative bg-white rounded-2xl p-5 border transition-all duration-300 cursor-pointer group overflow-hidden h-full ${
        isActive 
          ? `${colorConfig.border} shadow-lg ring-2 ${colorConfig.ring}` 
          : 'border-gray-100 shadow-sm hover:shadow-lg hover:border-gray-200'
      }`}
    >
      <div className="relative flex items-start gap-4">
        <motion.div 
          whileHover={{ rotate: 5 }}
          className={`p-3 rounded-xl ${colorConfig.iconBg} text-white shadow-lg flex-shrink-0`}
        >
          <Icon className="w-6 h-6" />
        </motion.div>
        <div className="flex-1 min-w-0">
          <p className="text-sm font-medium text-gray-500 mb-1">{label}</p>
          <div className="flex items-baseline gap-2">
            <p className="text-3xl font-bold text-gray-900">
              <AnimatedNumber value={value} />
            </p>
          </div>
        </div>

        {/* 选中指示器 */}
        {isActive && (
          <motion.div
            initial={{ scale: 0 }}
            animate={{ scale: 1 }}
            className={`absolute top-3 right-3 w-2 h-2 rounded-full ${colorConfig.iconBg}`}
          />
        )}
      </div>
      
      {/* 底部进度条 */}
      {label !== '总用户' && (
        <div className="mt-4 pt-3 border-t border-gray-50">
          <div className="flex items-center justify-between text-[10px] text-gray-400 mb-1.5">
            <span>占比</span>
            <span className={`font-medium ${colorConfig.text}`}>{percentage}%</span>
          </div>
          <div className="h-1.5 bg-gray-100 rounded-full overflow-hidden">
            <motion.div
              initial={{ width: 0 }}
              animate={{ width: `${percentage}%` }}
              transition={{ duration: 0.8, ease: "easeOut", delay: 0.2 }}
              className={`h-full rounded-full bg-gradient-to-r ${
                color === 'emerald' ? 'from-emerald-400 to-emerald-500' :
                color === 'rose' ? 'from-rose-400 to-rose-500' :
                color === 'amber' ? 'from-amber-400 to-amber-500' :
                'from-blue-400 to-blue-500'
              }`}
            />
          </div>
        </div>
      )}
    </motion.div>
  )
}

function CreateUserModal({
  onClose,
  onCreate,
  isLoading,
}: {
  onClose: () => void
  onCreate: (data: UserCreateByAdmin) => void
  isLoading: boolean
}) {
  const [formData, setFormData] = useState<UserCreateByAdmin>({
    username: '',
    password: '',
    email: '',
    full_name: '',
    role: 'user',
    is_active: true,
  })
  const [showPassword, setShowPassword] = useState(false)
  const [step, setStep] = useState(1) // 1: 基本信息, 2: 角色和权限

  // 生成随机密码
  const generatePassword = () => {
    const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789!@#$%'
    let password = ''
    for (let i = 0; i < 12; i++) {
      password += chars.charAt(Math.floor(Math.random() * chars.length))
    }
    setFormData({ ...formData, password })
    setShowPassword(true)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!formData.username || !formData.password) {
      toast.error('请填写用户名和密码')
      return
    }
    if (formData.password.length < 6) {
      toast.error('密码至少需要6个字符')
      return
    }
    onCreate({
      ...formData,
      email: formData.email || null,
      full_name: formData.full_name || null,
    })
  }

  const canProceed = formData.username.length >= 3 && formData.password.length >= 6

  const roleOptions = [
    { value: 'user', label: '普通用户', icon: UserIcon, color: 'slate', desc: '基础功能访问权限' },
    { value: 'developer', label: '开发者', icon: Code2, color: 'indigo', desc: '可访问开发者工具' },
    { value: 'admin', label: '管理员', icon: Crown, color: 'amber', desc: '完整系统管理权限' },
  ]

  return (
    <AnimatePresence>
      <motion.div 
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4"
        onClick={(e) => e.target === e.currentTarget && onClose()}
      >
        <motion.div
          initial={{ opacity: 0, scale: 0.95, y: 20 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.95, y: 20 }}
          transition={{ type: "spring", duration: 0.5 }}
          className="bg-slate-800 rounded-2xl border border-slate-700/50 shadow-2xl max-w-lg w-full max-h-[90vh] flex flex-col overflow-hidden"
        >
          {/* 头部 */}
          <div className="relative bg-slate-700/50 p-5 text-slate-100 overflow-hidden flex-shrink-0 border-b border-slate-600/50">
            {/* 装饰背景 */}
            <div className="absolute inset-0 opacity-10">
              <div className="absolute -right-10 -top-10 w-40 h-40 bg-cyan-500 rounded-full blur-3xl" />
              <div className="absolute -left-10 -bottom-10 w-32 h-32 bg-cyan-500 rounded-full blur-3xl" />
            </div>
            
            <div className="relative flex items-center justify-between">
              <div className="flex items-center gap-3">
                <motion.div
                  initial={{ rotate: -180, opacity: 0 }}
                  animate={{ rotate: 0, opacity: 1 }}
                  transition={{ delay: 0.2 }}
                  className="w-11 h-11 bg-cyan-500/20 border border-cyan-500/30 rounded-xl flex items-center justify-center"
                >
                  <UserPlus className="w-5 h-5 text-cyan-400" />
                </motion.div>
                <div>
                  <h2 className="text-lg font-bold text-slate-100">创建新用户</h2>
                  <p className="text-slate-400 text-xs">填写信息以创建系统账号</p>
                </div>
              </div>
              <button 
                onClick={onClose} 
                className="p-2 hover:bg-slate-700/50 rounded-xl transition-colors"
              >
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>

            {/* 步骤指示器 */}
            <div className="relative flex items-center gap-2 mt-4">
              <div className="flex items-center gap-1.5">
                <div className={`w-7 h-7 rounded-full flex items-center justify-center font-medium text-xs transition-all
                  ${step >= 1 ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30' : 'bg-slate-600/50 text-slate-500'}`}
                >
                  1
                </div>
                <span className="text-xs font-medium text-slate-400">基本信息</span>
              </div>
              <div className={`flex-1 h-0.5 rounded ${step >= 2 ? 'bg-cyan-500/50' : 'bg-slate-600/50'}`} />
              <div className="flex items-center gap-1.5">
                <div className={`w-7 h-7 rounded-full flex items-center justify-center font-medium text-xs transition-all
                  ${step >= 2 ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30' : 'bg-slate-600/50 text-slate-500'}`}
                >
                  2
                </div>
                <span className="text-xs font-medium text-slate-400">权限设置</span>
              </div>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="flex flex-col flex-1 min-h-0">
            <div className="p-5 overflow-y-auto flex-1">
              <AnimatePresence mode="wait">
                {step === 1 ? (
                  <motion.div
                    key="step1"
                    initial={{ opacity: 0, x: -20 }}
                    animate={{ opacity: 1, x: 0 }}
                    exit={{ opacity: 0, x: 20 }}
                    className="space-y-4"
                  >
                    {/* 用户名 */}
                    <div className="group">
                      <label className="block text-sm font-medium text-slate-400 mb-1.5 flex items-center gap-1.5">
                        <UserIcon className="w-4 h-4 text-slate-500" />
                        用户名 <span className="text-red-400">*</span>
                      </label>
                      <input
                        type="text"
                        value={formData.username}
                        onChange={(e) => setFormData({ ...formData, username: e.target.value })}
                        className="w-full px-4 py-3 border border-slate-600/50 rounded-xl focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 transition-all outline-none bg-slate-900/50 text-slate-200 placeholder:text-slate-500"
                        placeholder="请输入用户名（至少3个字符）"
                        required
                        autoFocus
                      />
                    </div>

                    {/* 密码 */}
                    <div className="group">
                      <label className="block text-sm font-medium text-slate-400 mb-1.5 flex items-center gap-1.5">
                        <Key className="w-4 h-4 text-slate-500" />
                        密码 <span className="text-red-400">*</span>
                      </label>
                      <div className="relative">
                        <input
                          type={showPassword ? 'text' : 'password'}
                          value={formData.password}
                          onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                          className="w-full px-4 py-3 pr-24 border border-slate-600/50 rounded-xl focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 transition-all outline-none bg-slate-900/50 text-slate-200 placeholder:text-slate-500"
                          placeholder="至少6个字符"
                          required
                          minLength={6}
                        />
                        <div className="absolute right-2 top-1/2 -translate-y-1/2 flex items-center gap-1">
                          <button
                            type="button"
                            onClick={generatePassword}
                            className="px-2 py-1.5 text-xs font-medium text-cyan-400 hover:bg-cyan-500/10 rounded-lg transition-colors"
                            title="生成随机密码"
                          >
                            生成
                          </button>
                          <button
                            type="button"
                            onClick={() => setShowPassword(!showPassword)}
                            className="p-1.5 text-slate-400 hover:text-slate-300 hover:bg-slate-700/50 rounded-lg transition-colors"
                          >
                            {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                          </button>
                        </div>
                      </div>
                      {/* 密码强度指示 */}
                      {formData.password && (
                        <div className="mt-2 flex items-center gap-2">
                          <div className="flex-1 h-1.5 bg-slate-700 rounded-full overflow-hidden flex gap-0.5">
                            <div className={`h-full transition-all rounded-full ${
                              formData.password.length >= 6 ? 'w-1/3 bg-red-400' : 'w-0'
                            }`} />
                            <div className={`h-full transition-all rounded-full ${
                              formData.password.length >= 8 ? 'w-1/3 bg-yellow-400' : 'w-0'
                            }`} />
                            <div className={`h-full transition-all rounded-full ${
                              formData.password.length >= 10 && /[!@#$%^&*]/.test(formData.password) ? 'w-1/3 bg-emerald-400' : 'w-0'
                            }`} />
                          </div>
                          <span className={`text-xs font-medium ${
                            formData.password.length < 6 ? 'text-slate-500' :
                            formData.password.length < 8 ? 'text-red-400' :
                            formData.password.length < 10 ? 'text-yellow-400' : 'text-emerald-400'
                          }`}>
                            {formData.password.length < 6 ? '太短' :
                             formData.password.length < 8 ? '弱' :
                             formData.password.length < 10 ? '中等' : '强'}
                          </span>
                        </div>
                      )}
                    </div>

                    {/* 邮箱 */}
                    <div className="group">
                      <label className="block text-sm font-medium text-slate-400 mb-1.5 flex items-center gap-1.5">
                        <Mail className="w-4 h-4 text-slate-500" />
                        邮箱 <span className="text-slate-500 text-xs font-normal">(可选)</span>
                      </label>
                      <input
                        type="email"
                        value={formData.email || ''}
                        onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                        className="w-full px-4 py-3 border border-slate-600/50 rounded-xl focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 transition-all outline-none bg-slate-900/50 text-slate-200 placeholder:text-slate-500"
                        placeholder="user@example.com"
                      />
                    </div>

                    {/* 姓名 */}
                    <div className="group">
                      <label className="block text-sm font-medium text-slate-400 mb-1.5 flex items-center gap-1.5">
                        <UserIcon className="w-4 h-4 text-slate-500" />
                        姓名 <span className="text-slate-500 text-xs font-normal">(可选)</span>
                      </label>
                      <input
                        type="text"
                        value={formData.full_name || ''}
                        onChange={(e) => setFormData({ ...formData, full_name: e.target.value })}
                        className="w-full px-4 py-3 border border-slate-600/50 rounded-xl focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 transition-all outline-none bg-slate-900/50 text-slate-200 placeholder:text-slate-500"
                        placeholder="输入真实姓名"
                      />
                    </div>
                  </motion.div>
                ) : (
                  <motion.div
                    key="step2"
                    initial={{ opacity: 0, x: 20 }}
                    animate={{ opacity: 1, x: 0 }}
                    exit={{ opacity: 0, x: -20 }}
                    className="space-y-4"
                  >
                    {/* 角色选择 */}
                    <div>
                      <label className="block text-sm font-medium text-slate-400 mb-2">选择用户角色</label>
                      <div className="grid gap-2">
                        {roleOptions.map((role) => {
                          const Icon = role.icon
                          const isSelected = formData.role === role.value
                          return (
                            <motion.button
                              key={role.value}
                              type="button"
                              whileHover={{ scale: 1.01 }}
                              whileTap={{ scale: 0.99 }}
                              onClick={() => setFormData({ ...formData, role: role.value })}
                              className={`flex items-center gap-3 p-3 rounded-xl border transition-all text-left
                                ${isSelected 
                                  ? 'border-cyan-500 bg-cyan-500/10 ring-2 ring-cyan-500/20' 
                                  : 'border-slate-600/50 hover:border-slate-500 hover:bg-slate-700/30'
                                }`}
                            >
                              <div className={`p-2.5 rounded-lg ${
                                role.color === 'slate' ? 'bg-slate-500/20 text-slate-400 border border-slate-500/30' :
                                role.color === 'indigo' ? 'bg-indigo-500/20 text-indigo-400 border border-indigo-500/30' :
                                'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                              }`}>
                                <Icon className="w-4 h-4" />
                              </div>
                              <div className="flex-1 min-w-0">
                                <div className="font-medium text-slate-200 text-sm">{role.label}</div>
                                <div className="text-xs text-slate-500">{role.desc}</div>
                              </div>
                              <div className={`w-4 h-4 rounded-full border-2 flex items-center justify-center transition-all flex-shrink-0
                                ${isSelected ? 'border-cyan-500 bg-cyan-500' : 'border-slate-600'}`}
                              >
                                {isSelected && (
                                  <motion.div
                                    initial={{ scale: 0 }}
                                    animate={{ scale: 1 }}
                                    className="w-1.5 h-1.5 bg-slate-900 rounded-full"
                                  />
                                )}
                              </div>
                            </motion.button>
                          )
                        })}
                      </div>
                    </div>

                    {/* 账号状态 */}
                    <div>
                      <label className="block text-sm font-medium text-slate-400 mb-2">账号状态</label>
                      <div className="flex gap-2">
                        <motion.button
                          type="button"
                          whileHover={{ scale: 1.02 }}
                          whileTap={{ scale: 0.98 }}
                          onClick={() => setFormData({ ...formData, is_active: true })}
                          className={`flex-1 flex items-center justify-center gap-2 py-2.5 px-3 rounded-lg border transition-all
                            ${formData.is_active 
                              ? 'border-emerald-500 bg-emerald-500/10 text-emerald-400' 
                              : 'border-slate-600/50 text-slate-400 hover:border-slate-500'
                            }`}
                        >
                          <CheckCircle2 className="w-4 h-4" />
                          <span className="font-medium text-sm">正常启用</span>
                        </motion.button>
                        <motion.button
                          type="button"
                          whileHover={{ scale: 1.02 }}
                          whileTap={{ scale: 0.98 }}
                          onClick={() => setFormData({ ...formData, is_active: false })}
                          className={`flex-1 flex items-center justify-center gap-2 py-2.5 px-3 rounded-lg border transition-all
                            ${!formData.is_active 
                              ? 'border-rose-500 bg-rose-500/10 text-rose-400' 
                              : 'border-slate-600/50 text-slate-400 hover:border-slate-500'
                            }`}
                        >
                          <XCircle className="w-4 h-4" />
                          <span className="font-medium text-sm">暂时禁用</span>
                        </motion.button>
                      </div>
                    </div>

                    {/* 用户预览 */}
                    <div className="p-3 bg-slate-700/30 rounded-xl border border-slate-600/50">
                      <div className="text-xs font-medium text-slate-500 mb-2 uppercase tracking-wider">预览</div>
                      <div className="flex items-center gap-2.5">
                        <div className="w-10 h-10 rounded-lg bg-gradient-to-br from-cyan-500 to-cyan-600 flex items-center justify-center text-white font-bold text-sm shadow-md">
                          {formData.username ? formData.username.charAt(0).toUpperCase() : '?'}
                        </div>
                        <div className="flex-1 min-w-0">
                          <div className="font-semibold text-slate-200 truncate text-sm">
                            {formData.username || '用户名'}
                          </div>
                          <div className="text-xs text-slate-500 truncate">
                            {formData.email || '无邮箱'}
                          </div>
                        </div>
                        <div className={`px-2 py-0.5 rounded-full text-xs font-medium border
                          ${formData.role === 'admin' ? 'bg-amber-500/20 text-amber-400 border-amber-500/30' :
                            formData.role === 'developer' ? 'bg-indigo-500/20 text-indigo-400 border-indigo-500/30' :
                            'bg-slate-500/20 text-slate-400 border-slate-500/30'
                          }`}
                        >
                          {roleOptions.find(r => r.value === formData.role)?.label}
                        </div>
                      </div>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>

            {/* 底部操作栏 */}
            <div className="px-5 py-3 bg-slate-800 border-t border-slate-700/50 flex items-center justify-between flex-shrink-0">
              {step === 1 ? (
                <>
                  <button
                    type="button"
                    onClick={onClose}
                    className="px-5 py-2.5 text-slate-400 font-medium hover:text-slate-300 hover:bg-slate-700/50 rounded-xl transition-colors"
                  >
                    取消
                  </button>
                  <motion.button
                    type="button"
                    whileHover={{ scale: 1.02 }}
                    whileTap={{ scale: 0.98 }}
                    onClick={() => setStep(2)}
                    disabled={!canProceed}
                    className="px-6 py-2.5 bg-cyan-500/20 text-cyan-400 border border-cyan-500/50 font-medium rounded-xl 
                      hover:bg-cyan-500/30 disabled:opacity-50 disabled:cursor-not-allowed 
                      transition-all flex items-center gap-2"
                  >
                    下一步
                    <ChevronRight className="w-4 h-4" />
                  </motion.button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={() => setStep(1)}
                    className="px-5 py-2.5 text-slate-400 font-medium hover:text-slate-300 hover:bg-slate-700/50 rounded-xl transition-colors flex items-center gap-2"
                  >
                    <ChevronLeft className="w-4 h-4" />
                    上一步
                  </button>
                  <motion.button
                    type="submit"
                    whileHover={{ scale: 1.02 }}
                    whileTap={{ scale: 0.98 }}
                    disabled={isLoading}
                    className="px-6 py-2.5 bg-cyan-500/20 text-cyan-400 border border-cyan-500/50 font-medium rounded-xl 
                      hover:bg-cyan-500/30 disabled:opacity-50 disabled:cursor-not-allowed 
                      transition-all flex items-center gap-2"
                  >
                    {isLoading ? (
                      <>
                        <Loader2 className="w-4 h-4 animate-spin" />
                        创建中...
                      </>
                    ) : (
                      <>
                        <CheckCircle2 className="w-4 h-4" />
                        创建用户
                      </>
                    )}
                  </motion.button>
                </>
              )}
            </div>
          </form>
        </motion.div>
      </motion.div>
    </AnimatePresence>
  )
}

// 编辑用户弹窗组件
function EditUserModal({
  user,
  onClose,
  onSave,
  isLoading,
}: {
  user: User
  onClose: () => void
  onSave: (data: UserUpdateByAdmin) => void
  isLoading: boolean
}) {
  const [formData, setFormData] = useState<UserUpdateByAdmin>({
    email: user.email || '',
    full_name: user.full_name || '',
    bio: user.bio || '',
    phone: user.phone || '',
    role: user.role,
    is_active: user.is_active,
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    onSave({
      email: formData.email || null,
      full_name: formData.full_name || null,
      bio: formData.bio || null,
      phone: formData.phone || null,
      role: formData.role,
      is_active: formData.is_active,
    })
  }

  return (
    <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="bg-slate-800 rounded-2xl border border-slate-700/50 shadow-2xl max-w-md w-full">
        <div className="p-6 border-b border-slate-700/50 flex items-center justify-between">
          <h2 className="text-xl font-bold text-slate-100 flex items-center gap-2">
            <Edit3 className="w-5 h-5 text-cyan-400" />
            编辑用户: {user.username}
          </h2>
          <button onClick={onClose} className="p-2 hover:bg-slate-700/50 rounded-lg">
            <X className="w-5 h-5 text-slate-400" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-slate-400 mb-1">角色</label>
              <select
                value={formData.role}
                onChange={(e) => setFormData({ ...formData, role: e.target.value })}
                className="w-full px-3 py-2 border border-slate-600/50 rounded-lg focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 outline-none bg-slate-900/50 text-slate-200"
              >
                <option value="user">用户</option>
                <option value="developer">开发者</option>
                <option value="admin">管理员</option>
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-400 mb-1">状态</label>
              <select
                value={formData.is_active ? 'active' : 'disabled'}
                onChange={(e) => setFormData({ ...formData, is_active: e.target.value === 'active' })}
                className="w-full px-3 py-2 border border-slate-600/50 rounded-lg focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 outline-none bg-slate-900/50 text-slate-200"
              >
                <option value="active">正常</option>
                <option value="disabled">禁用</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-400 mb-1">
              <Mail className="w-4 h-4 inline mr-1" />
              邮箱
            </label>
            <input
              type="email"
              value={formData.email || ''}
              onChange={(e) => setFormData({ ...formData, email: e.target.value })}
              className="w-full px-3 py-2 border border-slate-600/50 rounded-lg focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 outline-none bg-slate-900/50 text-slate-200"
              placeholder="user@example.com"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-400 mb-1">
              <UserIcon className="w-4 h-4 inline mr-1" />
              姓名
            </label>
            <input
              type="text"
              value={formData.full_name || ''}
              onChange={(e) => setFormData({ ...formData, full_name: e.target.value })}
              className="w-full px-3 py-2 border border-slate-600/50 rounded-lg focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 outline-none bg-slate-900/50 text-slate-200"
              placeholder="输入姓名"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-400 mb-1">
              <Phone className="w-4 h-4 inline mr-1" />
              电话
            </label>
            <input
              type="tel"
              value={formData.phone || ''}
              onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
              className="w-full px-3 py-2 border border-slate-600/50 rounded-lg focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 outline-none bg-slate-900/50 text-slate-200"
              placeholder="输入电话号码"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-400 mb-1">
              <FileText className="w-4 h-4 inline mr-1" />
              个人简介
            </label>
            <textarea
              value={formData.bio || ''}
              onChange={(e) => setFormData({ ...formData, bio: e.target.value })}
              className="w-full px-3 py-2 border border-slate-600/50 rounded-lg focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 outline-none bg-slate-900/50 text-slate-200 resize-none"
              rows={3}
              placeholder="输入个人简介"
              maxLength={500}
            />
          </div>
          <div className="flex justify-end gap-3 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-slate-300 bg-slate-700/50 rounded-lg hover:bg-slate-700 transition-colors"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={isLoading}
              className="px-4 py-2 bg-cyan-500/20 text-cyan-400 border border-cyan-500/50 rounded-lg hover:bg-cyan-500/30 disabled:opacity-50 transition-colors flex items-center gap-2"
            >
              {isLoading && <Loader2 className="w-4 h-4 animate-spin" />}
              保存
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// 重置密码弹窗组件
function ResetPasswordModal({
  user,
  onClose,
  onReset,
  isLoading,
}: {
  user: User
  onClose: () => void
  onReset: (password: string) => void
  isLoading: boolean
}) {
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (password.length < 6) {
      toast.error('密码至少需要6个字符')
      return
    }
    if (password !== confirmPassword) {
      toast.error('两次输入的密码不一致')
      return
    }
    onReset(password)
  }

  return (
    <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="bg-slate-800 rounded-2xl border border-slate-700/50 shadow-2xl max-w-md w-full">
        <div className="p-6 border-b border-slate-700/50 flex items-center justify-between">
          <h2 className="text-xl font-bold text-slate-100 flex items-center gap-2">
            <Key className="w-5 h-5 text-amber-400" />
            重置密码
          </h2>
          <button onClick={onClose} className="p-2 hover:bg-slate-700/50 rounded-lg">
            <X className="w-5 h-5 text-slate-400" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          <div className="p-3 bg-amber-500/10 border border-amber-500/30 rounded-lg text-sm text-amber-400">
            即将为用户 <strong>{user.username}</strong> 重置密码
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-400 mb-1">
              新密码 <span className="text-red-400">*</span>
            </label>
            <div className="relative">
              <input
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full px-3 py-2 pr-10 border border-slate-600/50 rounded-lg focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 outline-none bg-slate-900/50 text-slate-200"
                placeholder="至少6个字符"
                required
                minLength={6}
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-300"
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-400 mb-1">
              确认密码 <span className="text-red-400">*</span>
            </label>
            <input
              type={showPassword ? 'text' : 'password'}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className="w-full px-3 py-2 border border-slate-600/50 rounded-lg focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 outline-none bg-slate-900/50 text-slate-200"
              placeholder="再次输入密码"
              required
            />
          </div>
          <div className="flex justify-end gap-3 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-slate-300 bg-slate-700/50 rounded-lg hover:bg-slate-700 transition-colors"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={isLoading}
              className="px-4 py-2 bg-amber-500/20 text-amber-400 border border-amber-500/50 rounded-lg hover:bg-amber-500/30 disabled:opacity-50 transition-colors flex items-center gap-2"
            >
              {isLoading && <Loader2 className="w-4 h-4 animate-spin" />}
              重置密码
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function DeleteConfirmModal({
  isOpen,
  onClose,
  onConfirm,
  isLoading
}: {
  isOpen: boolean
  onClose: () => void
  onConfirm: () => void
  isLoading: boolean
}) {
  if (!isOpen) return null
  
  return (
    <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="bg-slate-800 rounded-2xl border border-slate-700/50 shadow-2xl max-w-sm w-full p-6 text-center">
        <div className="w-12 h-12 bg-red-500/20 rounded-full flex items-center justify-center mx-auto mb-4">
          <Trash2 className="w-6 h-6 text-red-400" />
        </div>
        <h3 className="text-lg font-bold text-slate-100 mb-2">确认删除用户?</h3>
        <p className="text-slate-400 text-sm mb-6">此操作无法撤销，用户数据将被永久删除。</p>
        <div className="flex gap-3 justify-center">
          <button
            onClick={onClose}
            className="px-4 py-2 bg-slate-700/50 text-slate-300 rounded-lg hover:bg-slate-700 font-medium"
          >
            取消
          </button>
          <button
            onClick={onConfirm}
            disabled={isLoading}
            className="px-4 py-2 bg-red-500/20 text-red-400 border border-red-500/50 rounded-lg hover:bg-red-500/30 font-medium flex items-center gap-2"
          >
            {isLoading && <Loader2 className="w-4 h-4 animate-spin" />}
            确认删除
          </button>
        </div>
      </div>
    </div>
  )
}
