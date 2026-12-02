import toast from 'react-hot-toast'
import { Download } from 'lucide-react'

import { formatFormationTypeLabel } from '@/components/battlefield/utils/clusterControlConstants'
import { getAirframeDisplayLabel } from '@/utils/airframeUtils'

export type FormationStoreEntry = {
  sub_id?: string
  formation_id?: string
  formation_type?: string
  leader_id?: string
  member_ids?: string[]
  member_count?: number
  spacing_m?: number
  max_slot_deviation_m?: number
  patrol_index?: number
  [key: string]: unknown
}

export type AircraftCoord = {
  id?: string
  model?: string
  lat?: number | string | null
  lon?: number | string | null
  alt?: number | string | null
  coalition?: string | null
  [key: string]: unknown
}

function normalizeEntries(
  store?: Array<Record<string, unknown>> | Record<string, unknown> | null,
): FormationStoreEntry[] {
  if (!store) return []
  if (Array.isArray(store)) {
    return store.map((item) => item as FormationStoreEntry)
  }
  return Object.entries(store).map(([key, value]) => {
    const entry = (value && typeof value === 'object'
      ? value
      : {}) as FormationStoreEntry
    return {
      ...entry,
      sub_id: entry.sub_id || entry.formation_id || key,
      leader_id: entry.leader_id || (entry as { leader_uid?: string }).leader_uid,
      member_ids: Array.isArray(entry.member_ids)
        ? entry.member_ids
        : Array.isArray((entry as { wingmen_uids?: string[] }).wingmen_uids)
          ? [
              ...((entry.leader_id || (entry as { leader_uid?: string }).leader_uid)
                ? [String(entry.leader_id || (entry as { leader_uid?: string }).leader_uid)]
                : []),
              ...((entry as { wingmen_uids?: string[] }).wingmen_uids || []).map(String),
            ]
          : [],
      spacing_m: entry.spacing_m ?? (entry as { spacing?: number }).spacing,
    }
  })
}

function spacingFromPlan(
  entry: FormationStoreEntry,
  plan?: Array<Record<string, unknown>> | null,
): number | undefined {
  if (entry.spacing_m != null && Number.isFinite(Number(entry.spacing_m))) {
    return Number(entry.spacing_m)
  }
  if (!Array.isArray(plan)) return undefined
  const id = String(entry.sub_id || entry.formation_id || '')
  const hit = plan.find((item) => {
    const planId = String(item.sub_id || item.formation_id || '')
    return planId && planId === id
  })
  if (!hit) return undefined
  const spacing = hit.spacing_m ?? hit.spacing
  const n = Number(spacing)
  return Number.isFinite(n) ? n : undefined
}

function entryId(entry: FormationStoreEntry, index: number): string {
  return String(entry.sub_id || entry.formation_id || `formation_${index + 1}`)
}

function memberIds(entry: FormationStoreEntry): string[] {
  return Array.isArray(entry.member_ids) ? entry.member_ids.map(String) : []
}

function memberCount(entry: FormationStoreEntry): number {
  const ids = memberIds(entry)
  if (ids.length) return ids.length
  const count = Number(entry.member_count)
  return Number.isFinite(count) ? count : 0
}

function fmtNum(value: unknown, digits = 4): string {
  if (value == null || value === '') return '—'
  const n = Number(value)
  if (!Number.isFinite(n)) return '—'
  return n.toFixed(digits)
}

function pickCoord(value: unknown): number | null {
  if (value == null || value === '') return null
  const n = Number(value)
  return Number.isFinite(n) ? n : null
}

function inferCoalition(aircraftId: string, value?: string | null): string | null {
  const raw = String(value || '').toLowerCase()
  if (raw === 'red' || raw === 'r') return 'red'
  if (raw === 'blue' || raw === 'b') return 'blue'
  const id = String(aircraftId || '').toUpperCase()
  if (id.startsWith('A')) return 'red'
  if (id.startsWith('B')) return 'blue'
  return null
}

function coalitionLabel(value?: string | null): string {
  const raw = String(value || '').toLowerCase()
  if (raw === 'red') return '红'
  if (raw === 'blue') return '蓝'
  return value ? String(value) : '—'
}

export type MeFormationStorePanelProps = {
  taskId: number
  formationStore?: Array<Record<string, unknown>> | Record<string, unknown> | null
  aircraftCoordinates?: AircraftCoord[] | null
  formationsPlan?: Array<Record<string, unknown>> | null
}

export function MeFormationStorePanel({
  taskId,
  formationStore,
  aircraftCoordinates = null,
  formationsPlan = null,
}: MeFormationStorePanelProps) {
  const entries = normalizeEntries(formationStore)
  const aircraftById = new Map(
    (aircraftCoordinates || [])
      .filter((item) => item?.id)
      .map((item) => [String(item.id), item]),
  )

  const handleExport = () => {
    if (!entries.length) {
      toast.error('当前没有可导出的编队存储')
      return
    }
    const payload = entries.map((entry, index) => {
      const ids = memberIds(entry)
      const spacing = spacingFromPlan(entry, formationsPlan)
      return {
        sub_id: entryId(entry, index),
        formation_type: entry.formation_type || null,
        leader_id: entry.leader_id || null,
        member_ids: ids,
        member_count: memberCount(entry),
        spacing_m: spacing ?? null,
        max_slot_deviation_m: entry.max_slot_deviation_m ?? null,
        patrol_index: entry.patrol_index ?? null,
        members: ids.map((uid) => {
          const ac = aircraftById.get(uid)
          return {
            id: uid,
            role: uid === entry.leader_id ? 'leader' : 'wingman',
            model: ac?.model ? getAirframeDisplayLabel(String(ac.model)) : null,
            coalition: inferCoalition(uid, ac?.coalition as string | null),
            lat: pickCoord(ac?.lat),
            lon: pickCoord(ac?.lon),
            alt: pickCoord(ac?.alt),
          }
        }),
      }
    })
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `task_${taskId}_formation_store.json`
    a.click()
    URL.revokeObjectURL(url)
    toast.success(`已导出 ${entries.length} 个编队`)
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-2xl text-sm leading-relaxed text-slate-400">
          本次任务的编队快照（只读），含成员机型、阵营与坐标。队形快速设置请在集群控制页操作。
        </p>
        <button
          type="button"
          disabled={!entries.length}
          onClick={handleExport}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-300 hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Download className="h-4 w-4" />
          导出 JSON
        </button>
      </div>

      {entries.length ? (
        <div className="space-y-4">
          {entries.map((entry, index) => {
            const id = entryId(entry, index)
            const ids = memberIds(entry)
            const count = memberCount(entry)
            const spacing = spacingFromPlan(entry, formationsPlan)
            return (
              <div
                key={`${id}-${index}`}
                className="overflow-hidden rounded-xl border border-slate-700/50 bg-slate-950/40"
              >
                <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-slate-800/80 px-4 py-3">
                  <span className="font-mono text-base font-semibold text-slate-50">{id}</span>
                  <span className="rounded-md bg-cyan-500/10 px-2 py-0.5 text-xs font-medium text-cyan-300 ring-1 ring-cyan-500/25">
                    {formatFormationTypeLabel(String(entry.formation_type || ''))}
                  </span>
                  <span className="text-sm tabular-nums text-slate-400">{count} 架</span>
                  {spacing != null && (
                    <span className="text-sm tabular-nums text-slate-400">间距 {spacing} m</span>
                  )}
                  {entry.max_slot_deviation_m != null && (
                    <span className="text-sm tabular-nums text-slate-400">
                      最大槽位偏差 {fmtNum(entry.max_slot_deviation_m, 1)} m
                    </span>
                  )}
                  {entry.patrol_index != null && (
                    <span className="text-sm tabular-nums text-slate-400">
                      巡逻点 #{String(entry.patrol_index)}
                    </span>
                  )}
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full min-w-[40rem] table-fixed text-left text-sm">
                    <colgroup>
                      <col className="w-[18%]" />
                      <col className="w-[12%]" />
                      <col className="w-[16%]" />
                      <col className="w-[10%]" />
                      <col className="w-[15%]" />
                      <col className="w-[15%]" />
                      <col className="w-[14%]" />
                    </colgroup>
                    <thead className="bg-slate-900/70 text-slate-400">
                      <tr>
                        <th className="px-4 py-2.5 font-medium">成员</th>
                        <th className="px-4 py-2.5 font-medium">角色</th>
                        <th className="px-4 py-2.5 font-medium">机型</th>
                        <th className="px-4 py-2.5 font-medium">阵营</th>
                        <th className="px-4 py-2.5 font-medium">纬度</th>
                        <th className="px-4 py-2.5 font-medium">经度</th>
                        <th className="px-4 py-2.5 font-medium">高度</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/80 text-slate-300">
                      {ids.length ? (
                        ids.map((uid) => {
                          const ac = aircraftById.get(uid)
                          const isLeader = uid === String(entry.leader_id || '')
                          const coalition = inferCoalition(uid, ac?.coalition as string | null)
                          return (
                            <tr key={uid} className="hover:bg-slate-900/50">
                              <td className="whitespace-nowrap px-4 py-3 font-mono text-slate-100">
                                {uid}
                              </td>
                              <td className="px-4 py-3">
                                {isLeader ? (
                                  <span className="rounded-md bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-300 ring-1 ring-amber-500/20">
                                    长机
                                  </span>
                                ) : (
                                  <span className="text-slate-500">僚机</span>
                                )}
                              </td>
                              <td className="px-4 py-3">
                                {ac?.model ? getAirframeDisplayLabel(String(ac.model)) : '—'}
                              </td>
                              <td className="px-4 py-3">{coalitionLabel(coalition)}</td>
                              <td className="px-4 py-3 font-mono tabular-nums text-slate-300">
                                {fmtNum(ac?.lat)}
                              </td>
                              <td className="px-4 py-3 font-mono tabular-nums text-slate-300">
                                {fmtNum(ac?.lon)}
                              </td>
                              <td className="px-4 py-3 font-mono tabular-nums text-slate-300">
                                {ac?.alt == null || ac?.alt === '' ? '—' : `${fmtNum(ac.alt, 0)} m`}
                              </td>
                            </tr>
                          )
                        })
                      ) : (
                        <tr>
                          <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                            无成员数据
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            )
          })}
        </div>
      ) : (
        <p className="py-6 text-center text-sm text-slate-500">暂无编队存储数据</p>
      )}
    </div>
  )
}

export default MeFormationStorePanel
