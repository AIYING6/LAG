import { useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'framer-motion'
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Database,
  Download,
  FileText,
  FolderOpen,
  LayoutList,
  Map as MapIcon,
  Settings2,
  Upload,
} from 'lucide-react'
import toast from 'react-hot-toast'
import { useAuthStore } from '@/store/authStore'
import {
  meDataService,
  type MeClusterTaskDetail,
  type MeClusterTaskLog,
  type MeClusterTaskSummary,
  type MeTelemetryResponse,
} from '@/services/meDataService'
import { ClusterAirframeInfoPanel } from '@/components/battlefield/ui/ClusterAirframeInfoPanel'
import { MeFormationStorePanel, type AircraftCoord } from '@/components/me/MeFormationStorePanel'

type View = 'tasks' | 'files'

function pickFloat(...values: unknown[]): number | null {
  for (const value of values) {
    if (value == null || value === '') continue
    const n = Number(value)
    if (Number.isFinite(n)) return n
  }
  return null
}

function resolveCoalition(aircraftId: string, raw?: unknown): string | null {
  const text = String(raw ?? '').trim().toLowerCase()
  if (text === 'red' || text === 'r') return 'red'
  if (text === 'blue' || text === 'b') return 'blue'
  const id = String(aircraftId || '').toUpperCase()
  if (id.startsWith('A')) return 'red'
  if (id.startsWith('B')) return 'blue'
  return null
}

/** Flatten aircraft_configs / API coords into lat/lon/alt/coalition for formation store UI. */
function resolveAircraftCoordinates(detail?: MeClusterTaskDetail | null): AircraftCoord[] {
  const byId = new Map<string, AircraftCoord>()

  const upsert = (item: AircraftCoord) => {
    const id = String(item.id || '').trim()
    if (!id) return
    const prev = byId.get(id) || { id }
    byId.set(id, {
      id,
      model: item.model ?? prev.model,
      lat: item.lat ?? prev.lat,
      lon: item.lon ?? prev.lon,
      alt: item.alt ?? prev.alt,
      coalition: item.coalition ?? prev.coalition,
    })
  }

  for (const item of detail?.aircraft_coordinates || []) {
    if (!item || typeof item !== 'object') continue
    const row = item as Record<string, unknown>
    const id = String(row.id || row.uid || '').trim()
    if (!id) continue
    upsert({
      id,
      model: (row.model as string) || (row.aircraft_type as string) || undefined,
      lat: pickFloat(row.lat, row.latitude),
      lon: pickFloat(row.lon, row.longitude),
      alt: pickFloat(row.alt, row.altitude),
      coalition: resolveCoalition(id, row.coalition ?? row.color),
    })
  }

  const configs = detail?.config_snapshot?.aircraft_configs
  if (configs && typeof configs === 'object' && !Array.isArray(configs)) {
    for (const [acid, rawCfg] of Object.entries(configs as Record<string, unknown>)) {
      if (!rawCfg || typeof rawCfg !== 'object') continue
      const cfg = rawCfg as Record<string, unknown>
      const position = (cfg.position && typeof cfg.position === 'object'
        ? cfg.position
        : {}) as Record<string, unknown>
      const initState = (cfg.init_state && typeof cfg.init_state === 'object'
        ? cfg.init_state
        : {}) as Record<string, unknown>
      const altM = pickFloat(cfg.alt, position.alt, position.altitude)
      const altFt = pickFloat(initState.ic_h_sl_ft)
      upsert({
        id: acid,
        model: (cfg.model as string) || (cfg.aircraft_type as string) || undefined,
        lat: pickFloat(cfg.lat, position.lat, position.latitude, initState.ic_lat_geod_deg),
        lon: pickFloat(cfg.lon, position.lon, position.longitude, initState.ic_long_gc_deg),
        alt: altM ?? (altFt == null ? null : altFt * 0.3048),
        coalition: resolveCoalition(acid, cfg.coalition ?? cfg.color ?? cfg.team),
      })
    }
  }

  return Array.from(byId.values())
}

function downloadBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

function fmtTime(iso?: string | null) {
  if (!iso) return '—'
  return iso.replace('T', ' ').slice(0, 16)
}

const PRESET_LABELS: Record<string, string> = {
  search: '集群搜索',
  track_strike: '对抗打击',
  cluster_avoidance: '追踪避障',
}

const ASSET_TYPE_LABELS: Record<string, string> = {
  cluster_template: '模板',
  cluster_mission_package: '完整数据包',
  cluster_result_package: '结果包',
  cluster_replay: '回放',
  cluster_telemetry: '遥测',
  audit_log_export: '日志',
}

const STATE_BADGE: Record<string, string> = {
  running: 'bg-cyan-500/20 text-cyan-300 ring-cyan-400/40',
  completed: 'bg-emerald-500/20 text-emerald-300 ring-emerald-400/40',
  failed: 'bg-rose-500/20 text-rose-300 ring-rose-400/40',
  cancelled: 'bg-amber-500/15 text-amber-300 ring-amber-400/35',
  paused: 'bg-orange-500/20 text-orange-300 ring-orange-400/40',
}

const TYPE_BADGE: Record<string, string> = {
  search: 'bg-cyan-500/20 text-cyan-300 ring-cyan-400/40',
  track_strike: 'bg-rose-500/20 text-rose-300 ring-rose-400/40',
  cluster_avoidance: 'bg-violet-500/20 text-violet-300 ring-violet-400/40',
}

const ASSET_TYPE_BADGE: Record<string, string> = {
  模板: 'bg-sky-500/20 text-sky-300 ring-sky-400/40',
  完整数据包: 'bg-cyan-500/20 text-cyan-300 ring-cyan-400/40',
  结果包: 'bg-emerald-500/20 text-emerald-300 ring-emerald-400/40',
  回放: 'bg-violet-500/20 text-violet-300 ring-violet-400/40',
  遥测: 'bg-teal-500/20 text-teal-300 ring-teal-400/40',
  日志: 'bg-amber-500/20 text-amber-300 ring-amber-400/40',
}

const CARD =
  'overflow-hidden rounded-2xl border border-slate-700/50 bg-slate-800/80 shadow-xl shadow-cyan-500/5 backdrop-blur-sm'

const TASK_PAGE_SIZE = 10

const STATE_LABELS: Record<string, string> = {
  running: '运行中',
  completed: '任务完成',
  failed: '失败',
  cancelled: '任务取消',
  paused: '已暂停',
}

export default function MyDataPage() {
  const { hasPermission } = useAuthStore()
  const canExport = hasPermission('cluster.data.export')
  const canImport = hasPermission('cluster.data.import')
  const canSaveTemplate = hasPermission('cluster.template.save')
  const canReadTask = hasPermission('cluster.task.read') || hasPermission('cluster.read')
  const canReadLog = hasPermission('cluster.log.read')

  const [view, setView] = useState<View>('tasks')
  const [selectedTaskId, setSelectedTaskId] = useState<number | null>(null)
  const [detailSection, setDetailSection] = useState<'overview' | 'tracks' | 'logs' | 'config'>('overview')
  const [trackAircraftId, setTrackAircraftId] = useState<string>('')
  const queryClient = useQueryClient()

  const assetsQuery = useQuery({
    queryKey: ['me-data-assets'],
    queryFn: () => meDataService.listAssets(),
  })

  const tasksQuery = useQuery({
    queryKey: ['me-data-tasks'],
    queryFn: () => meDataService.listTasks({ limit: 100 }),
    enabled: canReadTask,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
  })

  const taskDetailQuery = useQuery({
    queryKey: ['me-data-task', selectedTaskId],
    queryFn: () => meDataService.getTask(selectedTaskId!),
    enabled: canReadTask && selectedTaskId != null,
  })

  const taskLogsQuery = useQuery({
    queryKey: ['me-data-task-logs', selectedTaskId],
    queryFn: () => meDataService.listTaskLogs(selectedTaskId!, { limit: 200 }),
    enabled: canReadLog && selectedTaskId != null,
  })

  const telemetryQuery = useQuery({
    queryKey: ['me-data-telemetry', selectedTaskId, trackAircraftId],
    queryFn: () =>
      meDataService.getTaskTelemetry(selectedTaskId!, {
        limit: 400,
        stride: 1,
        aircraft_id: trackAircraftId || undefined,
      }),
    enabled: canReadTask && selectedTaskId != null,
    refetchInterval: detailSection === 'tracks' ? 3000 : false,
  })

  const templatesQuery = useQuery({
    queryKey: ['me-data-templates'],
    queryFn: () => meDataService.listTemplates(),
    enabled: hasPermission('cluster.template.read') || canSaveTemplate,
  })

  const fileRows = useMemo(() => {
    const fromAssets = (assetsQuery.data || []).map((a: any) => ({
      id: `asset-${a.id}`,
      name: a.name as string,
      typeLabel: ASSET_TYPE_LABELS[a.asset_type] || a.asset_type,
      meta: fmtTime(a.updated_at || a.created_at),
      downloadAssetId: a.id as number | undefined,
      fileName: (a.file_name as string) || undefined,
    }))
    const names = new Set(fromAssets.filter((a) => a.typeLabel === '模板').map((a) => a.name))
    const fromTemplates = (templatesQuery.data || [])
      .filter((t: any) => !names.has(t.name))
      .map((t: any) => ({
        id: `tpl-${t.name}`,
        name: t.name as string,
        typeLabel: '模板',
        meta: fmtTime(t.updated_at),
        downloadAssetId: undefined as number | undefined,
        fileName: undefined as string | undefined,
      }))
    return [...fromAssets, ...fromTemplates]
  }, [assetsQuery.data, templatesQuery.data])

  const importRef = useRef<HTMLInputElement>(null)

  const importMutation = useMutation({
    mutationFn: (file: File) => meDataService.restoreImport(file),
    onSuccess: (record) => {
      const taskId = Number((record as any)?.runtime_task_id)
      toast.success(
        Number.isFinite(taskId)
          ? `数据包已导入为任务 #${taskId}`
          : '数据包已导入',
      )
      queryClient.invalidateQueries({ queryKey: ['me-data-tasks'] })
      queryClient.invalidateQueries({ queryKey: ['me-data-assets'] })
      if (Number.isFinite(taskId) && taskId > 0) {
        setDetailSection('overview')
        setTrackAircraftId('')
        setView('tasks')
        setSelectedTaskId(taskId)
      }
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || '导入失败'),
  })

  const exportMutation = useMutation({
    mutationFn: (runtime_task_id: number) =>
      meDataService.createExport({
        runtime_task_id,
        export_kind: 'full_package',
      }),
    onSuccess: () => {
      toast.success('任务完整数据已导出到「文件」')
      queryClient.invalidateQueries({ queryKey: ['me-data-assets'] })
      queryClient.invalidateQueries({ queryKey: ['me-data-exports'] })
    },
    onError: (e: any) => toast.error(e?.response?.data?.detail || '导出失败'),
  })

  const openTask = (id: number) => {
    setSelectedTaskId(id)
    setDetailSection('overview')
    setTrackAircraftId('')
    setView('tasks')
  }

  return (
    <div className="min-h-full bg-slate-900 px-4 py-6 sm:px-6 lg:px-8">
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        className="mx-auto max-w-6xl space-y-4"
      >
        {view === 'tasks' && selectedTaskId == null && (
          <>
            <div className="mb-2 flex flex-wrap items-end justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-500 to-cyan-600 shadow-lg shadow-cyan-500/30">
                  <Database className="h-5 w-5 text-white" />
                </div>
                <div>
                  <h1 className="text-xl font-semibold text-slate-50">数据管理</h1>
                  <p className="text-sm text-slate-400">
                    查看历史任务，导入或导出任务的全部数据
                  </p>
                </div>
              </div>
              {canImport && (
                <>
                  <input
                    ref={importRef}
                    type="file"
                    accept=".clusterpkg,.zip,.bin"
                    className="hidden"
                    onChange={(e) => {
                      const file = e.target.files?.[0]
                      e.target.value = ''
                      if (file) importMutation.mutate(file)
                    }}
                  />
                  <button
                    type="button"
                    disabled={importMutation.isPending}
                    onClick={() => importRef.current?.click()}
                    title="选择导出的完整数据包（.clusterpkg），还原为一条任务记录"
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-cyan-600 px-3.5 py-2 text-sm font-medium text-white shadow-lg shadow-cyan-500/25 transition-colors hover:bg-cyan-500 disabled:opacity-50"
                  >
                    <Upload className="h-4 w-4" />
                    {importMutation.isPending ? '导入中…' : '导入数据包'}
                  </button>
                </>
              )}
            </div>
            <TaskList
              rows={tasksQuery.data || []}
              loading={tasksQuery.isLoading}
              canRead={canReadTask}
              onOpen={openTask}
            />
          </>
        )}

        {view === 'tasks' && selectedTaskId != null && (
          <TaskWorkbench
            taskId={selectedTaskId}
            detail={taskDetailQuery.data}
            logs={taskLogsQuery.data || []}
            telemetry={telemetryQuery.data}
            telemetryLoading={telemetryQuery.isLoading}
            trackAircraftId={trackAircraftId}
            onTrackAircraftId={setTrackAircraftId}
            loading={taskDetailQuery.isLoading}
            section={detailSection}
            onSection={setDetailSection}
            canExport={canExport}
            busy={exportMutation.isPending}
            onBack={() => setSelectedTaskId(null)}
            onExport={() => exportMutation.mutate(selectedTaskId)}
            onOpenFiles={() => {
              setSelectedTaskId(null)
              setView('files')
            }}
          />
        )}

        {view === 'files' && (
          <div className="space-y-4">
            <button
              type="button"
              onClick={() => setView('tasks')}
              className="inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-sm text-slate-400 transition-colors hover:bg-slate-800/50 hover:text-slate-200"
            >
              <ArrowLeft className="h-4 w-4" />
              返回
            </button>
            <div>
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-500 to-teal-500 shadow-lg shadow-cyan-500/30">
                  <FileText className="h-5 w-5 text-white" />
                </div>
                <div>
                  <h1 className="text-xl font-semibold text-slate-50">已保存文件</h1>
                  <p className="text-sm text-slate-400">从任务详情导出的完整数据包</p>
                </div>
              </div>
            </div>
            <FileList
              rows={fileRows}
              canDownload={canExport}
              loading={assetsQuery.isLoading}
            />
          </div>
        )}
      </motion.div>
    </div>
  )
}

function TaskList({
  rows,
  loading,
  canRead,
  onOpen,
}: {
  rows: MeClusterTaskSummary[]
  loading?: boolean
  canRead: boolean
  onOpen: (id: number) => void
}) {
  const [page, setPage] = useState(1)
  const total = rows.length
  const totalPages = Math.max(1, Math.ceil(total / TASK_PAGE_SIZE))
  const safePage = Math.min(Math.max(1, page), totalPages)

  const pageRows = useMemo(() => {
    const start = (safePage - 1) * TASK_PAGE_SIZE
    return rows.slice(start, start + TASK_PAGE_SIZE)
  }, [rows, safePage])

  if (!canRead) return <EmptyState title="无权限查看任务" />
  if (loading) return <EmptyState title="加载中…" />
  if (!rows.length) {
    return <EmptyState title="暂无任务" hint="在集群控制启动仿真后会出现在这里" />
  }

  const from = (safePage - 1) * TASK_PAGE_SIZE + 1
  const to = Math.min(safePage * TASK_PAGE_SIZE, total)

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      className={CARD}
    >
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead>
            <tr className="border-b border-slate-700/50 bg-slate-900/40 text-left text-xs font-medium uppercase tracking-wide text-cyan-400/70">
              <th className="px-5 py-3.5 normal-case tracking-normal">编号</th>
              <th className="px-5 py-3.5 normal-case tracking-normal">类型</th>
              <th className="px-5 py-3.5 normal-case tracking-normal">状态</th>
              <th className="px-5 py-3.5 normal-case tracking-normal">规模</th>
              <th className="px-5 py-3.5 normal-case tracking-normal">更新时间</th>
              <th className="w-12 px-4 py-3.5" />
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-700/40">
            {pageRows.map((row) => {
              const preset = row.preset_mission_type || ''
              const typeLabel = PRESET_LABELS[preset] || preset || '—'
              const typeTone =
                TYPE_BADGE[preset] || 'bg-sky-500/20 text-sky-300 ring-sky-400/40'
              const stateKey = row.state || ''
              const badgeTone =
                STATE_BADGE[stateKey] || 'bg-slate-500/20 text-slate-300 ring-slate-400/30'
              const stateLabel = STATE_LABELS[stateKey] || stateKey || '—'
              return (
                <tr
                  key={row.runtime_task_id}
                  className="group cursor-pointer transition-colors hover:bg-cyan-500/5"
                  onClick={() => onOpen(row.runtime_task_id)}
                >
                  <td className="px-5 py-3.5">
                    <span className="font-semibold tabular-nums text-cyan-300">
                      #{row.runtime_task_id}
                    </span>
                  </td>
                  <td className="px-5 py-3.5">
                    <span
                      className={`inline-flex rounded-lg px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${typeTone}`}
                    >
                      {typeLabel}
                    </span>
                  </td>
                  <td className="px-5 py-3.5">
                    <span
                      className={`inline-flex items-center rounded-lg px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${badgeTone}`}
                    >
                      {stateLabel}
                    </span>
                  </td>
                  <td className="px-5 py-3.5">
                    <div className="flex items-center gap-2 text-sm">
                      <span className="font-semibold tabular-nums text-cyan-300">
                        {row.formation_count ?? 0}
                      </span>
                      <span className="text-slate-400">编队</span>
                      <span className="font-semibold tabular-nums text-teal-300">
                        {row.aircraft_count ?? 0}
                      </span>
                      <span className="text-slate-400">机</span>
                    </div>
                  </td>
                  <td className="px-5 py-3.5 text-sm text-slate-300">
                    {fmtTime(row.updated_at || row.created_at)}
                  </td>
                  <td className="px-4 py-3.5">
                    <ChevronRight className="h-4 w-4 text-slate-500 transition-colors group-hover:text-cyan-400" />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <div className="flex flex-col gap-3 border-t border-slate-700/50 bg-slate-900/30 px-5 py-3 sm:grid sm:grid-cols-[1fr_auto_1fr] sm:items-center">
        <div className="min-w-0 text-sm text-slate-400">
          显示{' '}
          <span className="font-semibold text-cyan-300">{from}</span>
          {' '}到{' '}
          <span className="font-semibold text-cyan-300">{to}</span>
          {' '}条，共{' '}
          <span className="font-semibold text-teal-300">{total}</span>
          {' '}条
        </div>
        {totalPages > 1 ? (
          <div className="flex h-9 items-center justify-center gap-1.5">
            <button
              type="button"
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              disabled={safePage <= 1}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-cyan-500/20 text-cyan-400/80 transition-colors hover:bg-cyan-500/10 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <div className="flex h-9 items-center gap-1">
              {Array.from({ length: totalPages }, (_, i) => i + 1).map((pageNum) => (
                <button
                  key={pageNum}
                  type="button"
                  onClick={() => setPage(pageNum)}
                  className={`inline-flex h-9 w-9 items-center justify-center rounded-lg text-sm font-medium leading-none transition-colors ${
                    safePage === pageNum
                      ? 'bg-cyan-500 text-white shadow-lg shadow-cyan-500/30'
                      : 'text-slate-400 hover:bg-cyan-500/10 hover:text-cyan-300'
                  }`}
                >
                  {pageNum}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              disabled={safePage >= totalPages}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-cyan-500/20 text-cyan-400/80 transition-colors hover:bg-cyan-500/10 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        ) : null}
      </div>
    </motion.div>
  )
}

function TaskWorkbench({
  taskId,
  detail,
  logs,
  telemetry,
  telemetryLoading,
  trackAircraftId,
  onTrackAircraftId,
  loading,
  section,
  onSection,
  canExport,
  busy,
  onBack,
  onExport,
  onOpenFiles,
}: {
  taskId: number
  detail?: MeClusterTaskDetail
  logs: MeClusterTaskLog[]
  telemetry?: MeTelemetryResponse
  telemetryLoading?: boolean
  trackAircraftId: string
  onTrackAircraftId: (id: string) => void
  loading?: boolean
  section: 'overview' | 'tracks' | 'logs' | 'config'
  onSection: (s: 'overview' | 'tracks' | 'logs' | 'config') => void
  canExport?: boolean
  busy?: boolean
  onBack: () => void
  onExport: () => void
  onOpenFiles: () => void
}) {
  const formations = detail?.formation_store || []
  const coords = useMemo(() => resolveAircraftCoordinates(detail), [detail])
  const typeLabel =
    PRESET_LABELS[detail?.preset_mission_type || ''] || detail?.preset_mission_type || '—'
  const trackCount = telemetry?.sample_count ?? 0
  const typeTone =
    TYPE_BADGE[detail?.preset_mission_type || ''] ||
    'bg-sky-500/20 text-sky-300 ring-sky-400/40'
  const stateBadge =
    STATE_BADGE[detail?.state || ''] || 'bg-slate-500/20 text-slate-300 ring-slate-400/30'

  const tabs = [
    { id: 'overview' as const, label: '概况', icon: LayoutList },
    {
      id: 'tracks' as const,
      label: trackCount ? `轨迹 ${trackCount}` : '轨迹',
      icon: MapIcon,
    },
    {
      id: 'logs' as const,
      label: logs.length ? `日志 ${logs.length}` : '日志',
      icon: FileText,
    },
    { id: 'config' as const, label: '配置', icon: Settings2 },
  ]

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-sm text-cyan-400/80 transition-colors hover:bg-cyan-500/10 hover:text-cyan-300"
          >
            <ArrowLeft className="h-4 w-4" />
            返回
          </button>
          <div className="h-4 w-px bg-slate-700/50" />
          <div className="min-w-0">
            {loading && !detail ? (
              <span className="text-sm text-slate-400">加载中…</span>
            ) : (
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="text-xl font-semibold text-cyan-300">#{taskId}</span>
                <span
                  className={`inline-flex rounded-lg px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${typeTone}`}
                >
                  {typeLabel}
                </span>
                <span
                  className={`inline-flex rounded-lg px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${stateBadge}`}
                >
                  {STATE_LABELS[detail?.state || ''] || detail?.state || '—'}
                </span>
              </div>
            )}
          </div>
        </div>
        {canExport && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onOpenFiles}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-600/60 px-3.5 py-2 text-sm font-medium text-slate-300 transition-colors hover:bg-slate-700/40 hover:text-slate-100"
            >
              <FolderOpen className="h-4 w-4" />
              已保存文件
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={onExport}
              title="导出该任务的全部数据：配置、编队、航线、结果、日志与轨迹"
              className="inline-flex items-center gap-1.5 rounded-xl bg-cyan-600 px-3.5 py-2 text-sm font-medium text-white shadow-lg shadow-cyan-500/25 transition-colors hover:bg-cyan-500 disabled:opacity-50"
            >
              <Download className="h-4 w-4" />
              {busy ? '导出中…' : '导出全部数据'}
            </button>
          </div>
        )}
      </div>

      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3, delay: 0.05 }}
        className={CARD}
      >
        <div className="flex border-b border-slate-700/50">
          {tabs.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => onSection(id)}
              className={`flex flex-1 items-center justify-center gap-2 px-3 py-3 text-sm font-medium transition-all ${
                section === id
                  ? 'border-b-2 border-cyan-400 bg-cyan-500/10 text-cyan-300'
                  : 'text-slate-400 hover:bg-slate-700/30 hover:text-cyan-200'
              }`}
            >
              <Icon className="h-4 w-4" />
              <span className="hidden sm:inline">{label}</span>
              <span className="sm:hidden">
                {id === 'overview' ? '概况' : id === 'tracks' ? '轨迹' : id === 'logs' ? '日志' : '配置'}
              </span>
            </button>
          ))}
        </div>

        <div className="p-5">
          <AnimatePresence mode="wait">
            {section === 'overview' && (
              <motion.div
                key="overview"
                initial={{ opacity: 0, x: -8 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: 8 }}
                transition={{ duration: 0.15 }}
                className="space-y-5"
              >
                <section>
                  <h3 className="mb-4 flex items-center gap-2 text-base font-semibold text-slate-100">
                    <span className="h-4 w-1 rounded-full bg-cyan-400" />
                    机型
                  </h3>
                  <ClusterAirframeInfoPanel />
                </section>
                <section>
                  <h3 className="mb-4 flex items-center gap-2 text-base font-semibold text-slate-100">
                    <span className="h-4 w-1 rounded-full bg-teal-400" />
                    编队存储
                    {formations.length ? (
                      <span className="ml-1 rounded-md bg-cyan-500/20 px-2 py-0.5 text-xs font-medium tabular-nums text-cyan-300 ring-1 ring-cyan-400/30">
                        {formations.length}
                      </span>
                    ) : null}
                  </h3>
                  <MeFormationStorePanel
                    taskId={taskId}
                    formationStore={detail?.formation_store}
                    aircraftCoordinates={coords}
                    formationsPlan={
                      Array.isArray(detail?.config_snapshot?.formations_plan)
                        ? (detail?.config_snapshot?.formations_plan as Array<Record<string, unknown>>)
                        : null
                    }
                  />
                </section>
              </motion.div>
            )}

            {section === 'tracks' && (
              <motion.div
                key="tracks"
                initial={{ opacity: 0, x: -8 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: 8 }}
                transition={{ duration: 0.15 }}
              >
                <TrackPanel
                  telemetry={telemetry}
                  loading={telemetryLoading}
                  aircraftId={trackAircraftId}
                  onAircraftId={onTrackAircraftId}
                />
              </motion.div>
            )}

            {section === 'logs' && (
              <motion.div
                key="logs"
                initial={{ opacity: 0, x: -8 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: 8 }}
                transition={{ duration: 0.15 }}
                className="overflow-hidden rounded-xl border border-cyan-500/15 bg-slate-900/50"
              >
                <div className="max-h-[36rem] overflow-auto">
                  <table className="min-w-full divide-y divide-slate-700/40 text-left text-sm">
                    <thead className="sticky top-0 bg-slate-900/95 text-cyan-400/80 backdrop-blur-sm">
                      <tr>
                        <th className="px-4 py-3 font-medium">时间</th>
                        <th className="px-4 py-3 font-medium">阶段</th>
                        <th className="px-4 py-3 font-medium">动作</th>
                        <th className="px-4 py-3 font-medium">内容</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-700/40 text-slate-300">
                      {logs.map((log) => (
                        <tr key={log.id} className="hover:bg-cyan-500/5">
                          <td className="whitespace-nowrap px-4 py-2.5 text-slate-400">
                            {fmtTime(log.timestamp)}
                          </td>
                          <td className="px-4 py-2.5 font-medium text-cyan-300">{log.phase || '—'}</td>
                          <td className="px-4 py-2.5 text-teal-300/90">
                            {log.action || '—'}
                            {log.status ? `/${log.status}` : ''}
                          </td>
                          <td className="px-4 py-2.5 text-slate-100">{log.message || log.reason || '—'}</td>
                        </tr>
                      ))}
                      {!logs.length && (
                        <tr>
                          <td colSpan={4} className="px-4 py-12 text-center text-cyan-300/70">
                            暂无日志
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </motion.div>
            )}

            {section === 'config' && (
              <motion.div
                key="config"
                initial={{ opacity: 0, x: -8 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: 8 }}
                transition={{ duration: 0.15 }}
              >
                <pre className="max-h-[36rem] overflow-auto rounded-xl border border-cyan-500/15 bg-slate-900/50 p-5 font-mono text-sm leading-relaxed text-cyan-100/80">
                  {detail?.config_snapshot
                    ? JSON.stringify(detail.config_snapshot, null, 2)
                    : '暂无配置快照'}
                </pre>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </motion.div>
    </div>
  )
}

function TrackPanel({
  telemetry,
  loading,
  aircraftId,
  onAircraftId,
}: {
  telemetry?: MeTelemetryResponse
  loading?: boolean
  aircraftId: string
  onAircraftId: (id: string) => void
}) {
  const samples = telemetry?.samples || []
  const ids = telemetry?.aircraft_ids || []
  const rows = useMemo(() => {
    const out: Array<{
      key: string
      t: number
      phase?: string | null
      id: string
      lat: number
      lon: number
      alt?: number
      heading?: number
      speed?: number
    }> = []
    for (const sample of samples) {
      for (const ac of sample.aircraft || []) {
        out.push({
          key: `${sample.step}-${sample.t}-${ac.id}`,
          t: Number(sample.t ?? 0),
          phase: sample.phase,
          id: ac.id,
          lat: ac.lat,
          lon: ac.lon,
          alt: ac.alt,
          heading: ac.heading,
          speed: ac.speed,
        })
      }
    }
    return out
  }, [samples])

  if (loading && !telemetry) return <EmptyState title="加载轨迹…" />
  if (!telemetry?.available) {
    return <EmptyState title="暂无轨迹" hint="重新起飞并运行数秒后再查看" />
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-400">
        <span>
          <span className="font-semibold text-cyan-300">{telemetry.sample_count}</span> 帧
          {telemetry.t_start != null && telemetry.t_end != null && (
            <>
              {' '}
              · <span className="text-teal-300">{telemetry.t_start.toFixed(1)}–{telemetry.t_end.toFixed(1)}s</span>
            </>
          )}
          <>
            {' '}
            · <span className="font-semibold text-sky-300">{ids.length}</span> 机
          </>
        </span>
        <select
          value={aircraftId}
          onChange={(e) => onAircraftId(e.target.value)}
          className="rounded-xl border border-cyan-500/25 bg-slate-900/60 px-2.5 py-1.5 text-sm text-slate-200 outline-none transition-colors focus:border-cyan-400 focus:ring-2 focus:ring-cyan-500/20"
        >
          <option value="">全部飞机</option>
          {ids.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
        </select>
      </div>

      <div className="overflow-hidden rounded-xl border border-cyan-500/15 bg-slate-900/50">
        <div className="max-h-[36rem] overflow-auto">
          <table className="min-w-full divide-y divide-slate-700/40 text-left text-sm">
            <thead className="sticky top-0 bg-slate-900/95 text-cyan-400/80 backdrop-blur-sm">
              <tr>
                <th className="px-4 py-3 font-medium">t</th>
                <th className="px-4 py-3 font-medium">机</th>
                <th className="px-4 py-3 font-medium">lat</th>
                <th className="px-4 py-3 font-medium">lon</th>
                <th className="px-4 py-3 font-medium">alt</th>
                <th className="px-4 py-3 font-medium">ψ</th>
                <th className="px-4 py-3 font-medium">v</th>
                <th className="px-4 py-3 font-medium">阶段</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-700/40 font-mono text-slate-300">
              {rows.map((row) => (
                <tr key={row.key} className="hover:bg-cyan-500/5">
                  <td className="px-4 py-2.5 tabular-nums text-cyan-300/90">{row.t.toFixed(1)}</td>
                  <td className="px-4 py-2.5 font-medium text-teal-300">{row.id}</td>
                  <td className="px-4 py-2.5">{row.lat.toFixed(5)}</td>
                  <td className="px-4 py-2.5">{row.lon.toFixed(5)}</td>
                  <td className="px-4 py-2.5">{row.alt ?? '—'}</td>
                  <td className="px-4 py-2.5">{row.heading ?? '—'}</td>
                  <td className="px-4 py-2.5">{row.speed ?? '—'}</td>
                  <td className="px-4 py-2.5 text-sky-300/80">{row.phase || '—'}</td>
                </tr>
              ))}
              {!rows.length && (
                <tr>
                  <td colSpan={8} className="px-4 py-12 text-center text-cyan-300/70">
                    该飞机暂无采样
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

function FileList({
  rows,
  canDownload,
  loading,
}: {
  rows: Array<{
    id: string
    name: string
    typeLabel: string
    meta?: string
    downloadAssetId?: number
    fileName?: string
  }>
  canDownload?: boolean
  loading?: boolean
}) {
  if (loading) return <EmptyState title="加载中…" />
  if (!rows.length) return <EmptyState title="暂无文件" hint="从任务详情「导出」生成" />

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3 }}
      className={CARD}
    >
      <table className="min-w-full divide-y divide-slate-700/40 text-sm">
        <thead className="bg-slate-900/40 text-left text-xs font-medium text-cyan-400/70">
          <tr>
            <th className="px-5 py-3.5">名称</th>
            <th className="px-5 py-3.5">类型</th>
            <th className="px-5 py-3.5">时间</th>
            <th className="w-24 px-5 py-3.5">操作</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-700/40 text-slate-300">
          {rows.map((row) => {
            const typeTone =
              ASSET_TYPE_BADGE[row.typeLabel] ||
              'bg-sky-500/20 text-sky-300 ring-sky-400/40'
            return (
              <tr key={row.id} className="hover:bg-cyan-500/5">
                <td className="max-w-xs truncate px-5 py-3.5 font-medium text-slate-100">
                  {row.name}
                </td>
                <td className="px-5 py-3.5">
                  <span
                    className={`inline-flex rounded-lg px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${typeTone}`}
                  >
                    {row.typeLabel}
                  </span>
                </td>
                <td className="px-5 py-3.5 text-sm text-slate-300">{row.meta || '—'}</td>
                <td className="px-5 py-3.5">
                  {canDownload && row.downloadAssetId != null && (
                    <button
                      type="button"
                      className="inline-flex items-center gap-1 text-sm font-medium text-cyan-400 transition-colors hover:text-cyan-300"
                      onClick={async () => {
                        const blob = await meDataService.downloadAsset(row.downloadAssetId!)
                        downloadBlob(blob, row.fileName || `${row.name}.clusterpkg`)
                      }}
                    >
                      <Download className="h-3.5 w-3.5" />
                      下载
                    </button>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </motion.div>
  )
}

function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className={`${CARD} border-dashed px-4 py-16 text-center`}>
      <p className="text-sm text-cyan-300/80">{title}</p>
      {hint ? <p className="mt-1 text-sm text-slate-400">{hint}</p> : null}
    </div>
  )
}
