import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Navigate } from 'react-router-dom'
import { FileText, Download, Trash2, Archive, Settings } from 'lucide-react'
import toast from 'react-hot-toast'
import { useAuthStore } from '@/store/authStore'
import { systemLogService } from '@/services/systemLogService'
import { SystemPageHeader } from '@/components/system/SystemPageHeader'

type Tab = 'files' | 'audit' | 'cluster'

export default function SystemLogsPage() {
  const { user, hasPermission } = useAuthStore()
  const canRead = user?.role === 'admin' || hasPermission('system.log.read')
  const canExport = user?.role === 'admin' || hasPermission('system.log.export')
  const canDelete = user?.role === 'admin' || hasPermission('system.log.delete')
  const canManage = user?.role === 'admin' || hasPermission('system.log.manage')
  const [tab, setTab] = useState<Tab>('files')
  const [selectedFile, setSelectedFile] = useState<string | null>(null)
  const [keyword, setKeyword] = useState('')
  const queryClient = useQueryClient()

  const filesQuery = useQuery({
    queryKey: ['system-log-files'],
    queryFn: () => systemLogService.listFiles(),
    enabled: canRead && tab === 'files',
  })

  const fileDetailQuery = useQuery({
    queryKey: ['system-log-file', selectedFile, keyword],
    queryFn: () => systemLogService.getFile(selectedFile!, { keyword, limit: 300 }),
    enabled: canRead && !!selectedFile,
  })

  const auditQuery = useQuery({
    queryKey: ['audit-logs', keyword],
    queryFn: () => systemLogService.listAuditLogs({ keyword: keyword || undefined, limit: 200 }),
    enabled: canRead && tab === 'audit',
  })

  const clusterQuery = useQuery({
    queryKey: ['cluster-task-logs', keyword],
    queryFn: () => systemLogService.listClusterTaskLogs({ keyword: keyword || undefined, limit: 200 }),
    enabled: canRead && tab === 'cluster',
  })

  const settingsQuery = useQuery({
    queryKey: ['log-settings'],
    queryFn: () => systemLogService.getSettings(),
    enabled: canRead,
  })

  const archiveMutation = useMutation({
    mutationFn: () => systemLogService.archiveLogs(),
    onSuccess: () => {
      toast.success('归档完成')
      queryClient.invalidateQueries({ queryKey: ['system-log-files'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || '归档失败'),
  })

  const deleteMutation = useMutation({
    mutationFn: (fileId: string) => systemLogService.deleteFile(fileId),
    onSuccess: () => {
      toast.success('已删除')
      setSelectedFile(null)
      queryClient.invalidateQueries({ queryKey: ['system-log-files'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || '删除失败'),
  })

  const settingsMutation = useMutation({
    mutationFn: (payload: { retention_days: number; archive_enabled: boolean }) =>
      systemLogService.updateSettings(payload),
    onSuccess: () => {
      toast.success('保留策略已更新')
      queryClient.invalidateQueries({ queryKey: ['log-settings'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || '更新失败'),
  })

  const retention = useMemo(() => settingsQuery.data?.retention_days ?? 30, [settingsQuery.data])

  if (!canRead) {
    return <Navigate to="/battlefield?mode=cluster" replace />
  }

  const downloadBlob = (blob: Blob, name: string) => {
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = name
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="px-4 py-8 sm:px-6">
      <SystemPageHeader
        icon={FileText}
        title="日志管理"
        subtitle="运行日志 / 审计日志 / 全站集群任务日志（system.log.*）"
        actions={
          <>
            {canManage && (
              <button
                type="button"
                onClick={() => archiveMutation.mutate()}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-600 px-3 py-1.5 text-sm text-slate-200 hover:bg-slate-800"
              >
                <Archive className="h-4 w-4" /> 归档
              </button>
            )}
            {canExport && tab === 'files' && (
              <button
                type="button"
                onClick={async () => {
                  const blob = await systemLogService.exportLogs({})
                  downloadBlob(blob, 'logs_export.zip')
                }}
                className="inline-flex items-center gap-1 rounded-lg bg-cyan-600 px-3 py-1.5 text-sm text-white hover:bg-cyan-500"
              >
                <Download className="h-4 w-4" /> 导出 ZIP
              </button>
            )}
            {canExport && tab === 'audit' && (
              <button
                type="button"
                onClick={async () => {
                  const blob = await systemLogService.exportAuditLogs({})
                  downloadBlob(blob, 'audit_logs.csv')
                }}
                className="inline-flex items-center gap-1 rounded-lg bg-cyan-600 px-3 py-1.5 text-sm text-white hover:bg-cyan-500"
              >
                <Download className="h-4 w-4" /> 导出审计 CSV
              </button>
            )}
          </>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        {([
          ['files', '运行日志'],
          ['audit', '审计日志'],
          ['cluster', '集群任务日志'],
        ] as const).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={`rounded-lg px-3 py-1.5 text-sm ${
              tab === id ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40' : 'text-slate-400 hover:bg-slate-800'
            }`}
          >
            {label}
          </button>
        ))}
        <input
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          placeholder="关键词 / request_id / correlation_id"
          className="ml-auto w-64 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-sm text-slate-200"
        />
      </div>

      {canManage && (
        <div className="mb-4 flex items-center gap-3 rounded-lg border border-slate-700/60 bg-slate-900/50 px-3 py-2 text-sm text-slate-300">
          <Settings className="h-4 w-4 text-slate-400" />
          保留天数
          <input
            type="number"
            min={1}
            max={3650}
            defaultValue={retention}
            key={retention}
            className="w-24 rounded border border-slate-700 bg-slate-950 px-2 py-1"
            onBlur={(e) => {
              const days = Number(e.target.value)
              if (!Number.isFinite(days)) return
              settingsMutation.mutate({
                retention_days: days,
                archive_enabled: Boolean(settingsQuery.data?.archive_enabled ?? true),
              })
            }}
          />
        </div>
      )}

      {tab === 'files' && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="rounded-xl border border-slate-700/60 bg-slate-900/50 lg:col-span-1">
            <div className="border-b border-slate-800 px-3 py-2 text-xs text-slate-400">日志文件</div>
            <div className="max-h-[60vh] overflow-y-auto">
              {(filesQuery.data || []).map((f: any) => (
                <button
                  key={f.file_id}
                  type="button"
                  onClick={() => setSelectedFile(f.file_id)}
                  className={`flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-slate-800/60 ${
                    selectedFile === f.file_id ? 'bg-slate-800 text-cyan-300' : 'text-slate-300'
                  }`}
                >
                  <span className="truncate">{f.name}</span>
                  <span className="ml-2 shrink-0 text-[10px] text-slate-500">{Math.round((f.size || 0) / 1024)}KB</span>
                </button>
              ))}
            </div>
          </div>
          <div className="rounded-xl border border-slate-700/60 bg-slate-900/50 lg:col-span-2">
            <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2">
              <div className="text-xs text-slate-400">{selectedFile || '选择文件查看'}</div>
              {selectedFile && (
                <div className="flex gap-2">
                  {canExport && (
                    <button
                      type="button"
                      className="text-cyan-400 hover:text-cyan-300"
                      onClick={async () => {
                        const blob = await systemLogService.downloadFile(selectedFile)
                        downloadBlob(blob, selectedFile)
                      }}
                    >
                      <Download className="h-4 w-4" />
                    </button>
                  )}
                  {canDelete && (
                    <button
                      type="button"
                      className="text-red-400 hover:text-red-300"
                      onClick={() => deleteMutation.mutate(selectedFile)}
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
              )}
            </div>
            <pre className="max-h-[60vh] overflow-auto p-3 text-[11px] leading-relaxed text-slate-300">
              {(fileDetailQuery.data?.lines || []).join('\n') || '无内容'}
            </pre>
          </div>
        </div>
      )}

      {tab === 'audit' && (
        <div className="overflow-hidden rounded-xl border border-slate-700/60 bg-slate-900/50">
          <table className="min-w-full divide-y divide-slate-800 text-sm">
            <thead className="bg-slate-800/50 text-left text-xs text-slate-400">
              <tr>
                <th className="px-3 py-2">时间</th>
                <th className="px-3 py-2">用户</th>
                <th className="px-3 py-2">模块</th>
                <th className="px-3 py-2">操作</th>
                <th className="px-3 py-2">结果</th>
                <th className="px-3 py-2">资源</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800 text-slate-300">
              {(auditQuery.data || []).map((row: any) => (
                <tr key={row.id}>
                  <td className="px-3 py-2 text-xs text-slate-500">{row.created_at}</td>
                  <td className="px-3 py-2">{row.username || row.user_id || '—'}</td>
                  <td className="px-3 py-2">{row.module}</td>
                  <td className="px-3 py-2">{row.action}</td>
                  <td className="px-3 py-2">{row.result}</td>
                  <td className="px-3 py-2 text-xs">{row.resource_type}:{row.resource_id}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'cluster' && (
        <div className="overflow-hidden rounded-xl border border-slate-700/60 bg-slate-900/50">
          <table className="min-w-full divide-y divide-slate-800 text-sm">
            <thead className="bg-slate-800/50 text-left text-xs text-slate-400">
              <tr>
                <th className="px-3 py-2">时间</th>
                <th className="px-3 py-2">任务</th>
                <th className="px-3 py-2">动作</th>
                <th className="px-3 py-2">状态</th>
                <th className="px-3 py-2">消息</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800 text-slate-300">
              {(clusterQuery.data || []).map((row: any) => (
                <tr key={row.id}>
                  <td className="px-3 py-2 text-xs text-slate-500">{row.timestamp}</td>
                  <td className="px-3 py-2">{row.task_id}</td>
                  <td className="px-3 py-2">{row.action}</td>
                  <td className="px-3 py-2">{row.status}</td>
                  <td className="px-3 py-2 text-xs text-slate-400">{row.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
