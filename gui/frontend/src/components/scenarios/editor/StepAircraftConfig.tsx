/**

 * Step 3: 飞机与对手配置 * 极简主义设计 + 高交互卡片 */

import { useEffect, useRef, useState } from 'react'

import { createPortal } from 'react-dom'

import {

  Plane, Plus, Trash2, Users, Zap, Navigation, Gauge, Target,

  X, MapPin, Rocket, Settings2,

  Crosshair, Fuel, Edit3, AlertCircle, Radio

} from 'lucide-react'

import { useEditor } from './EditorContext'

import { ToggleCheckbox } from './SharedWidgets'

import { clusterSidebarUi } from '@/components/battlefield/utils/clusterSidebarStyles'

import type { AircraftOption } from '@/services/equipmentService'

import {

  AIRCRAFT_MODEL_OPTIONS,

  AIRCRAFT_TYPE_DEFAULTS,

  AIRCRAFT_TYPE_OPTIONS,

  DATALINK_TYPE_OPTIONS,

  type AircraftInfo,

  type DataLinkType,

  type AircraftModelConfig as ScenarioAircraftModelConfig,

  isRadarGuidedMissileModel,

  MISSILE_MODEL_OPTIONS,

  RADAR_MODEL_OPTIONS,

  BASELINE_TYPE_OPTIONS,

} from '@/types/scenarioConfig'

import {
  buildStandardAircraftOptions,
  findStandardAircraftOption,
  getAirframeDisplayLabel,
  resolveAircraftAirframe,
  resolveAirframeModel,
} from '@/utils/airframeUtils'
import { CLUSTER_FLEET_SIDE_MAX } from '@/utils/clusterSearchFleet'



type SharedAircraftModelOption = AircraftOption | ScenarioAircraftModelConfig



function isEquipmentAircraftOption(option: SharedAircraftModelOption): option is AircraftOption {

  return 'id' in option

}



function isScenarioAircraftModelConfig(option: SharedAircraftModelOption): option is ScenarioAircraftModelConfig {

  return 'value' in option

}



const FORMATION_TYPE_OPTIONS = [
  { value: 'line', label: '线形' },
  { value: 'column', label: '纵队' },
  { value: 'diamond', label: '菱形' },
  { value: 'square', label: '方形' },
]



// ============================================================

//                     主组件



const parseOptionalInt = (value: string): number | undefined => {

  const parsed = Number.parseInt(value, 10)

  return Number.isFinite(parsed) ? parsed : undefined

}



export default function StepAircraftConfig() {

  const {

    scenarioCategory, battleMode, config, setConfig,

    aircraftList,

    addAircraft, removeAircraft, updateAircraft, applyAircraftModelDefaults,

    aircraftOptions, isLoadingOptions,

    needsMissileConfig, isControlTaskType, enableAdvancedFeatures,

    expectedCounts, actualRedCount, actualBlueCount,

  } = useEditor()



  const [editingId, setEditingId] = useState<string | null>(null)

  const editingAc = editingId ? aircraftList.find(a => a.id === editingId) : null



  // 编队数量上限：与集群控制单方兵力上限一致，超出后不允许继续添加
  const canAddRed = expectedCounts.unlimited
    ? actualRedCount < CLUSTER_FLEET_SIDE_MAX
    : actualRedCount < Math.min(expectedCounts.red ?? 0, CLUSTER_FLEET_SIDE_MAX)

  const canAddBlue = expectedCounts.unlimited
    ? actualBlueCount < CLUSTER_FLEET_SIDE_MAX
    : actualBlueCount < Math.min(expectedCounts.blue ?? 0, CLUSTER_FLEET_SIDE_MAX)

  const canDeleteRed = expectedCounts.unlimited ? actualRedCount > 1 : actualRedCount > (expectedCounts.red ?? 0)

  const canDeleteBlue = expectedCounts.unlimited ? actualBlueCount > 1 : actualBlueCount > (expectedCounts.blue ?? 0)



  return (

    <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-500">

      {/* ===== 基线智能体控制栏 ===== */}

      {!isControlTaskType && battleMode === 'baseline' && (

        <div className="relative overflow-hidden rounded-2xl bg-slate-800 border border-amber-500/30 shadow-sm transition-all hover:shadow-md group">

          <div className="absolute inset-0 bg-gradient-to-r from-amber-500/10 to-transparent opacity-0 group-hover:opacity-100 transition-opacity duration-500" />

          <div className="relative p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">

            <div className="flex items-start gap-4">

              <div className="p-2.5 bg-amber-500/20 rounded-xl text-amber-400 shadow-sm ring-4 ring-amber-500/10">

                <Zap className="w-5 h-5" />

              </div>

              <div>

                <h3 className="text-base font-bold text-slate-200 flex items-center gap-2">

                  基线智能体                  {config.use_baseline && <span className="px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-400 text-[10px] font-bold">已启用</span>}

                </h3>

                <p className="text-sm text-slate-400 mt-1">启用后，蓝方飞机将由预设的基线 AI 自动控制</p>

              </div>

            </div>

            

            <div className="flex items-center gap-4">

               {config.use_baseline && (

                <div className="flex bg-slate-700/50 p-1 rounded-lg">

                  {BASELINE_TYPE_OPTIONS.map(opt => (

                    <button key={opt.value}

                      onClick={() => setConfig({ ...config, baseline_type: opt.value })}

                      className={`px-3 py-1.5 rounded-md text-xs font-medium transition-all duration-200 ${

                        config.baseline_type === opt.value

                          ? 'bg-slate-600 text-amber-400 shadow-sm'

                          : 'text-slate-400 hover:text-slate-200 hover:bg-slate-600/50'}`}>

                      {opt.label}

                    </button>

                  ))}

                </div>

              )}

              <div className="h-8 w-px bg-slate-700 mx-2 hidden sm:block" />

              <ToggleCheckbox checked={config.use_baseline || false} color="amber"

                onChange={v => setConfig({ ...config, use_baseline: v, baseline_type: v ? (config.baseline_type || 'pursue') : config.baseline_type })} 

                label={config.use_baseline ? '已开启' : '已关闭'} />

            </div>

          </div>

        </div>

      )}



      {/* ===== 红蓝双方分栏 ===== */}

      <div className={`grid gap-6 ${scenarioCategory === '1' ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-2'}`}>

        {/* 红方 */}

        <CoalitionPanel

          coalition="Red"

          label="红方"

          count={actualRedCount}

          expectedCount={expectedCounts.unlimited ? null : expectedCounts.red}

          isMatched={expectedCounts.unlimited ? actualRedCount >= 1 : actualRedCount === expectedCounts.red}

          canAdd={canAddRed}

          onAdd={() => addAircraft('Red')}

          aircrafts={aircraftList.filter(a => a.coalition === 'Red')}

          canDelete={canDeleteRed}

          isBaselineControlled={false}

          baselineType=""

          onEdit={setEditingId}

          onRemove={removeAircraft}

          onModelChange={(id, model) => applyAircraftModelDefaults(id, model)}

        />



        {/* 蓝方 */}

        {scenarioCategory !== '1' && (

          <CoalitionPanel

            coalition="Blue"

            label="蓝方"

            subLabel={config.use_baseline ? `基线 AI 托管 (${config.baseline_type || 'pursue'})` : undefined}

            count={actualBlueCount}

            expectedCount={expectedCounts.unlimited ? null : expectedCounts.blue}

            isMatched={expectedCounts.unlimited ? actualBlueCount >= 1 : actualBlueCount === expectedCounts.blue}

            canAdd={canAddBlue}

            onAdd={() => addAircraft('Blue')}

            aircrafts={aircraftList.filter(a => a.coalition === 'Blue')}

            canDelete={canDeleteBlue}

            isBaselineControlled={config.use_baseline || false}

            baselineType={config.baseline_type || 'pursue'}

            onEdit={setEditingId}

            onRemove={removeAircraft}

            onModelChange={(id, model) => applyAircraftModelDefaults(id, model)}

          />

        )}

      </div>



      {/* ===== 编队结构（多机高级功能）===== */}

      {enableAdvancedFeatures && scenarioCategory === 'custom' && aircraftList.length > 2 && (

        <FormationStructurePanel />

      )}



      {/* ===== 飞机编辑模框 ===== */}

      {editingAc && (

        <AircraftEditModal

          ac={editingAc}

          isBaselineControlled={editingAc.coalition === 'Blue' && (config.use_baseline || false)}

          needsMissileConfig={needsMissileConfig}

          isControlTaskType={isControlTaskType}

          enableAdvancedFeatures={enableAdvancedFeatures}

          sensorSystemEnabled={Boolean(config.enable_sensor_system)}

          defaultMissileModel={String(config.default_missile_model || 'AIM-120C')}

          aircraftOptions={aircraftOptions}

          isLoadingOptions={isLoadingOptions}

          onUpdate={(updates) => updateAircraft(editingAc.id, updates)}

          onModelChange={(model) => applyAircraftModelDefaults(editingAc.id, model)}

          onClose={() => setEditingId(null)}

        />

      )}

    </div>

  )

}



// ============================================================

//              阵营面板（重构版）



export function CoalitionPanel({ coalition, label, subLabel, count, expectedCount, isMatched, canAdd, onAdd, aircrafts, canDelete, isBaselineControlled, baselineType, onEdit, onRemove, onModelChange, compact = false, flat = false, splitColumn = false }: {

  coalition: 'Red' | 'Blue'

  label: string

  subLabel?: string

  count: number

  expectedCount: number | null

  isMatched: boolean

  canAdd: boolean

  onAdd: () => void

  aircrafts: AircraftInfo[]

  canDelete: boolean

  isBaselineControlled: boolean

  baselineType: string

  onEdit: (id: string) => void

  onRemove: (id: string) => void

  onModelChange?: (id: string, model: string) => void

  compact?: boolean

  flat?: boolean

  /** Side-by-side column layout in cluster sidebar force config. */
  splitColumn?: boolean

}) {

  const isRed = coalition === 'Red'

  if (flat) {
    const ui = clusterSidebarUi;

    return (
      <div className={splitColumn ? 'min-w-0' : undefined}>
        <div className={`flex items-center justify-between gap-1 ${splitColumn ? 'mb-1' : 'mb-1.5'}`}>
          <div className={`${ui.label} min-w-0 truncate`}>
            <span className={isRed ? 'text-rose-400/90' : 'text-sky-400/90'}>{label}</span>
            <span className="ml-1 tabular-nums text-slate-600">{count}</span>
          </div>
          <button
            type="button"
            onClick={onAdd}
            disabled={!canAdd}
            className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md transition-all duration-200 ${
              canAdd
                ? 'text-sky-400/90 hover:bg-sky-500/10 hover:text-sky-300'
                : 'cursor-not-allowed text-slate-600'
            }`}
          >
            <Plus className="h-3 w-3" />
          </button>
        </div>

        {!isMatched && (
          <p className={`text-[9px] text-amber-400/85 ${splitColumn ? 'mb-1' : 'mb-1.5'}`}>
            {expectedCount === null ? '至少 1 架' : `需 ${expectedCount} 架`}
          </p>
        )}

        {aircrafts.length === 0 ? (
          <button
            type="button"
            onClick={canAdd ? onAdd : undefined}
            disabled={!canAdd}
            className={`w-full rounded-lg border border-dashed border-slate-700/45 py-1.5 text-[9px] transition-colors ${
              canAdd ? 'text-slate-500 hover:border-slate-600/60 hover:bg-slate-800/30 hover:text-slate-400' : 'cursor-not-allowed text-slate-700'
            }`}
          >
            添加
          </button>
        ) : (
          <div className={`${ui.listDivide} rounded-lg ${ui.surface} px-0.5 ${
            splitColumn
              ? 'max-h-[148px] overflow-y-auto'
              : aircrafts.length > 6
                ? 'max-h-[200px] overflow-y-auto'
                : ''
          }`}>
            {aircrafts.map((ac) => {
              const airframeModel = resolveAircraftAirframe({
                model: ac.model,
                aircraft_type: ac.aircraftType,
              });

              return (
                <div
                  key={ac.id}
                  className="group flex items-center gap-1 rounded-md px-0.5 py-0.5 transition-colors hover:bg-slate-800/35"
                >
                  <span className="min-w-0 flex-1 truncate font-mono text-[9px] text-slate-200">{ac.id}</span>
                  {isBaselineControlled && (
                    <span className="shrink-0 text-[8px] text-slate-600">AI</span>
                  )}
                  {onModelChange ? (
                    <div className={`${ui.segmentRow} shrink-0 !inline-flex w-auto !gap-0 !p-0`}>
                      <button
                        type="button"
                        title="固定翼"
                        onClick={() => onModelChange(ac.id, 'fixed_wing')}
                        className={`${ui.segmentBtnSm} !flex-none px-1 ${
                          airframeModel === 'fixed_wing' ? ui.segmentActive : ui.segmentIdle
                        }`}
                      >
                        固
                      </button>
                      <button
                        type="button"
                        title="旋翼"
                        onClick={() => onModelChange(ac.id, 'rotary_wing')}
                        className={`${ui.segmentBtnSm} !flex-none px-1 ${
                          airframeModel === 'rotary_wing' ? ui.segmentActive : ui.segmentIdle
                        }`}
                      >
                        旋
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onEdit(ac.id)}
                      className="shrink-0 text-slate-600 opacity-0 transition-opacity group-hover:opacity-100 hover:text-slate-300"
                      title="编辑"
                    >
                      <Edit3 className="h-3 w-3" />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => onRemove(ac.id)}
                    disabled={!canDelete}
                    className={`shrink-0 transition-all ${
                      canDelete
                        ? 'text-slate-700/40 group-hover:text-red-400/90 hover:text-red-400/90'
                        : 'cursor-not-allowed opacity-0'
                    }`}
                    title="删除"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>
              )
            })}
          </div>
        )}
      </div>
    )
  }

  // 动样式类

  const bgGradient = isRed 

    ? 'from-red-500 to-rose-600 shadow-red-500/20' 

    : 'from-cyan-500 to-blue-600 shadow-cyan-500/20'

    

  const lightBg = isRed ? 'bg-red-500/20' : 'bg-cyan-500/20'

  const lightText = isRed ? 'text-red-400' : 'text-cyan-400'

  const borderHover = isRed ? 'hover:border-red-500/30' : 'hover:border-cyan-500/30'



  return (

    <div className={`flex flex-col overflow-hidden rounded-2xl border border-slate-700 bg-slate-800 shadow-sm transition-all hover:shadow-lg ${compact ? '' : 'h-full'}`}>

      {/* 头部区域 */}

      <div className={`relative bg-gradient-to-r ${bgGradient} ${compact ? 'px-3 py-3' : 'px-5 py-5 sm:px-6 sm:py-6'}`}>

        {/* 背景装饰 */}

        {!compact && (

          <>

            <div className="absolute top-0 right-0 -mt-4 -mr-4 w-24 h-24 bg-white/10 rounded-full blur-xl" />

            <div className="absolute bottom-0 left-0 -mb-4 -ml-4 w-20 h-20 bg-black/5 rounded-full blur-lg" />

          </>

        )}



        <div className={`relative flex items-start justify-between ${compact ? 'gap-2' : 'flex-col gap-4 sm:flex-row sm:items-start'}`}>

          <div className={`flex items-start ${compact ? 'gap-2' : 'gap-3 sm:gap-4'}`}>

            <div className={`rounded-xl bg-white/20 backdrop-blur-sm flex items-center justify-center shadow-inner border border-white/10 ${compact ? 'w-8 h-8' : 'w-10 h-10'}`}>

              <Plane className={`text-white ${compact ? 'w-4 h-4' : 'w-5 h-5'}`} />

            </div>

            <div className="min-w-0">

              <div className="flex flex-wrap items-center gap-2">

                <h3 className={`font-bold text-white tracking-tight ${compact ? 'text-sm' : 'text-lg'}`}>{label}</h3>

                <div className={`flex items-center rounded-md bg-black/20 text-white/90 font-mono font-medium backdrop-blur-sm border border-white/10 ${compact ? 'px-1.5 py-0 text-[10px]' : 'px-2 py-0.5 text-xs'}`}>

                  {count} {expectedCount !== null && <span className="opacity-60">/ {expectedCount}</span>}

                </div>

              </div>

              {subLabel && <p className={`font-medium leading-relaxed text-white/70 ${compact ? 'mt-0 text-[10px]' : 'mt-1 text-xs'}`}>{subLabel}</p>}

              {!isMatched && !subLabel && (

                <p className={`text-amber-200 font-medium flex items-center gap-1 ${compact ? 'mt-0 text-[10px]' : 'mt-0.5 text-xs'}`}>

                  <AlertCircle className={`${compact ? 'w-2.5 h-2.5' : 'w-3 h-3'}`} />

                  {expectedCount === null ? '至少配置 1 架飞机' : `需配置 ${expectedCount} 架飞机`}

                </p>

              )}

            </div>

          </div>



          <button

            onClick={onAdd}

            disabled={!canAdd}

            className={`group relative inline-flex items-center gap-1.5 rounded-xl font-bold transition-all duration-200 overflow-hidden shrink-0

              ${compact ? 'px-2.5 py-1.5 text-[10px]' : 'px-4 py-2 text-xs'}

              ${canAdd

                ? 'bg-slate-700 text-slate-200 hover:bg-slate-600 shadow-lg shadow-black/10 active:scale-95'

                : 'bg-slate-700/50 text-slate-500 cursor-not-allowed'}`}

          >

            <Plus className={`${compact ? 'w-3 h-3' : 'w-3.5 h-3.5'} ${canAdd ? (isRed ? 'text-red-400' : 'text-cyan-400') : ''}`} />

            添加

          </button>

        </div>

      </div>



      {/* 列表区域 */}

      <div className={`flex-1 space-y-3 bg-slate-900/50 ${compact ? 'p-3 min-h-0' : 'p-5 sm:p-6 min-h-[220px]'}`}>

        {aircrafts.length === 0 ? (

          <div

            onClick={canAdd ? onAdd : undefined}

            className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-700 transition-all duration-300 ${canAdd ? 'cursor-pointer hover:border-slate-600 hover:bg-slate-800/50' : 'opacity-60'} ${compact ? 'min-h-[80px] py-4' : 'min-h-[180px] h-full'}`}

          >

            <div className={`rounded-full flex items-center justify-center mb-3 transition-colors ${compact ? 'w-8 h-8' : 'w-12 h-12'} ${canAdd ? 'bg-slate-800 shadow-sm' : 'bg-slate-800/50'}`}>

              <Plus className={`text-slate-500 ${compact ? 'w-4 h-4' : 'w-5 h-5'}`} />

            </div>

            <p className={`font-medium text-slate-400 ${compact ? 'text-xs' : 'text-sm'}`}>暂无飞机</p>

            {canAdd && !compact && <p className="text-xs text-slate-500 mt-1">点击添加一架新飞机</p>}

          </div>

        ) : (

          <div className={`space-y-2 ${aircrafts.length > 4 ? (compact ? 'max-h-[200px] overflow-y-auto pr-1' : 'max-h-[320px] overflow-y-auto pr-1') : ''}`}>

            {aircrafts.map((ac, idx) => {

              const airframeLabel = getAirframeDisplayLabel(ac.model)
              const roleLabel = ac.formationRole === 'leader' ? '长机' : ac.formationRole === 'wingman' ? '僚机' : undefined

              return (

                <div key={ac.id} onClick={() => { if (!compact) onEdit(ac.id) }}

                  className={`group grid ${compact ? '' : 'cursor-pointer'} rounded-xl border border-slate-700 bg-slate-800 transition-all hover:shadow-sm ${borderHover} ${compact ? 'gap-1.5 px-2 py-2 grid-cols-[auto_1fr_auto]' : 'gap-2 px-3 py-3 grid-cols-1 sm:grid-cols-[auto_minmax(0,1fr)_auto_auto] sm:items-center sm:gap-3'}`}>

                  {/* 序号 */}

                  <div className={`rounded-full flex items-center justify-center font-bold text-white shrink-0 ${compact ? 'w-5 h-5 text-[8px]' : 'w-6 h-6 text-[9px]'} ${isRed ? 'bg-red-500' : 'bg-cyan-500'}`}>

                    {idx + 1}

                  </div>

                  {/* ID + 型号 */}

                  <div className={`min-w-0 ${compact ? 'space-y-0' : 'space-y-1 sm:flex-1'}`}>

                    <div className="flex flex-wrap items-center gap-1">

                      <span className={`font-bold text-slate-100 ${compact ? 'text-[11px]' : 'text-xs'}`}>{ac.id}</span>

                      {!onModelChange && (
                        <span className={`rounded font-bold ${lightBg} ${lightText} ${compact ? 'px-1 py-0 text-[8px]' : 'px-1.5 py-0.5 text-[9px]'}`}>{airframeLabel}</span>
                      )}

                      {isBaselineControlled && <span className={`rounded font-bold bg-amber-500/20 text-amber-400 ${compact ? 'px-1 py-0 text-[8px]' : 'px-1.5 py-0.5 text-[9px]'}`}>AI-{baselineType || 'pursue'}</span>}

                      {roleLabel && <span className={`rounded text-amber-400 bg-amber-500/20 ${compact ? 'px-1 py-0 text-[8px]' : 'px-1.5 py-0.5 text-[9px]'}`}>{roleLabel}</span>}

                    </div>

                    {!compact && (

                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-slate-400">

                        <span className="whitespace-nowrap" title="经度, 纬度">{ac.position.longitude.toFixed(2)}°, {ac.position.latitude.toFixed(2)}°</span>

                        <span className="whitespace-nowrap" title="航向">{ac.heading}°</span>

                        {ac.missiles > 0 && <span className="whitespace-nowrap font-semibold text-orange-400" title="导弹">{ac.missiles} 枚</span>}

                      </div>

                    )}

                  </div>

                  {/* 操作 */}

                  <div className={`flex items-center gap-0.5 ${compact ? '' : 'opacity-0 transition-opacity group-hover:opacity-100 sm:justify-self-end sm:shrink-0'}`}>

                    {onModelChange ? (
                      <select
                        value={resolveAirframeModel(ac.model)}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => {
                          e.stopPropagation()
                          onModelChange(ac.id, e.target.value)
                        }}
                        title="选择构型"
                        className={`rounded border border-slate-600 bg-slate-900 font-medium text-slate-200 outline-none focus:border-cyan-500 ${isRed ? 'focus:border-red-400' : 'focus:border-cyan-500'} ${compact ? 'max-w-[4.5rem] px-1 py-0.5 text-[8px]' : 'px-1.5 py-1 text-[10px]'}`}
                      >
                        <option value="fixed_wing">翼龙-1</option>
                        <option value="rotary_wing">彩虹-811</option>
                      </select>
                    ) : (
                      <button onClick={e => { e.stopPropagation(); onEdit(ac.id) }} className="rounded p-1 text-slate-400 hover:bg-slate-700 hover:text-slate-200" title="编辑">
                        <Edit3 className={`${compact ? 'w-2.5 h-2.5' : 'w-3 h-3'}`} />
                      </button>
                    )}

                    <button onClick={e => { e.stopPropagation(); onRemove(ac.id) }} disabled={!canDelete}

                      className={`rounded p-1 ${canDelete ? 'text-slate-400 hover:bg-red-500/20 hover:text-red-400' : 'cursor-not-allowed opacity-30'}`} title="删除">

                      <Trash2 className={`${compact ? 'w-2.5 h-2.5' : 'w-3 h-3'}`} />

                    </button>

                  </div>

                </div>

              )

            })}

          </div>

        )}

      </div>

    </div>

  )

}





// ============================================================

//              辅助函数：机型模糊匹配

// ============================================================



/** 标准化机型名称：去除连字符下划线、空格，全部小写 */

function normalizeModelName(s: string): string {

  return s.toLowerCase().replace(/[^a-z0-9]/g, '')

}



/** 在本地 AIRCRAFT_MODEL_OPTIONS 中查找与给定 model 匹配的配置（支持模糊匹配） */

function findLocalModelConfig(model: string) {

  if (!model) return undefined

  const exact = AIRCRAFT_MODEL_OPTIONS.find(m => m.value === model)

  if (exact) return exact

  const norm = normalizeModelName(model)

  if (!norm) return undefined

  return AIRCRAFT_MODEL_OPTIONS.find(m => {

    const vNorm = normalizeModelName(m.value)

    return vNorm === norm || vNorm.includes(norm) || norm.includes(vNorm)

  })

}



function getAircraftOptionId(option: SharedAircraftModelOption | null | undefined): string {

  if (!option) return ''

  return isEquipmentAircraftOption(option) ? option.id : option.value

}



function getAircraftOptionName(option: SharedAircraftModelOption | null | undefined): string {

  if (!option) return ''

  return isEquipmentAircraftOption(option) ? option.name : option.label

}



function getAircraftOptionModel(option: SharedAircraftModelOption | null | undefined): string {

  if (!option) return ''

  if (isScenarioAircraftModelConfig(option)) return option.value

  return option.model

}



function getAircraftOptionDefaultRadar(option: SharedAircraftModelOption | null | undefined): string | null | undefined {

  if (!option) return undefined

  if (isEquipmentAircraftOption(option)) return option.default_radar

  return (option as ScenarioAircraftModelConfig).defaultRadar

}



function getAircraftOptionDefaultIrst(option: SharedAircraftModelOption | null | undefined): string | null | undefined {

  if (!option) return undefined

  if (isEquipmentAircraftOption(option)) return option.default_irst

  return (option as ScenarioAircraftModelConfig).defaultIrst

}



function getAircraftOptionDefaultRwr(option: SharedAircraftModelOption | null | undefined): string | null | undefined {

  if (!option) return undefined

  if (isEquipmentAircraftOption(option)) return option.default_rwr

  return (option as ScenarioAircraftModelConfig).defaultRwr

}



function getAircraftOptionDefaultMaws(option: SharedAircraftModelOption | null | undefined): string | null | undefined {

  if (!option) return undefined

  if (isEquipmentAircraftOption(option)) return option.default_maws

  return (option as ScenarioAircraftModelConfig).defaultMaws

}



function getAircraftOptionDefaultEo(option: SharedAircraftModelOption | null | undefined): string | null | undefined {

  if (!option) return undefined

  if (isEquipmentAircraftOption(option)) return option.default_eo

  return (option as ScenarioAircraftModelConfig).defaultEo

}



function getAircraftOptionMaxMissiles(option: SharedAircraftModelOption | null | undefined): number | undefined {

  if (!option) return undefined

  if (isEquipmentAircraftOption(option)) return option.max_missiles

  return (option as ScenarioAircraftModelConfig).maxMissiles

}



function getAircraftOptionMaxCannonAmmo(option: SharedAircraftModelOption | null | undefined): number | undefined {

  if (!option) return undefined

  if (isEquipmentAircraftOption(option)) return option.max_cannon_ammo

  return (option as ScenarioAircraftModelConfig).maxCannonAmmo

}



function getAircraftOptionMaxChaff(option: SharedAircraftModelOption | null | undefined): number | undefined {

  if (!option) return undefined

  if (isEquipmentAircraftOption(option)) return option.max_chaff

  return (option as ScenarioAircraftModelConfig).maxChaff

}



function getAircraftOptionMaxFlare(option: SharedAircraftModelOption | null | undefined): number | undefined {

  if (!option) return undefined

  if (isEquipmentAircraftOption(option)) return option.max_flare

  return (option as ScenarioAircraftModelConfig).maxFlare

}



function getAircraftOptionDefaultAircraftType(option: SharedAircraftModelOption | null | undefined): string | undefined {

  if (!option) return undefined

  return 'defaultAircraftType' in option ? option.defaultAircraftType : undefined

}



function getAircraftOptionDefaultSensors(option: SharedAircraftModelOption | null | undefined): string[] | undefined {

  if (!option) return undefined

  return 'defaultSensors' in option ? option.defaultSensors : undefined

}



/** 在 aircraftOptions 中查找与给定 model 匹配的选项（支持模糊匹配） */

function findMatchingAircraftOption(model: string, options: SharedAircraftModelOption[]): SharedAircraftModelOption | null {
  const standardOptions = buildStandardAircraftOptions(
    options.filter((opt): opt is AircraftOption => isEquipmentAircraftOption(opt)),
  )
  const matched = findStandardAircraftOption(model, standardOptions)
  if (matched) return matched

  if (!model || options.length === 0) return null

  // 精确匹配

  const exact = options.find((o) => {

    const candidates = [getAircraftOptionId(o), getAircraftOptionModel(o), getAircraftOptionName(o)]

    return candidates.some((candidate) => candidate === model)

  })

  if (exact) return exact

  // 标准化后匹配

  const modelNorm = normalizeModelName(model)

  if (!modelNorm) return null

  return options.find((o) => {

    const candidates = [getAircraftOptionId(o), getAircraftOptionModel(o), getAircraftOptionName(o)]

    return candidates.some((candidate) => {

      const candidateNorm = normalizeModelName(candidate || '')

      return candidateNorm === modelNorm || candidateNorm.startsWith(modelNorm) || modelNorm.startsWith(candidateNorm) || candidateNorm.includes(modelNorm) || modelNorm.includes(candidateNorm)

    })

  }) || null

}



// ============================================================

//              飞机编辑模态框（重构版）



export function AircraftEditModal({ ac, isBaselineControlled, needsMissileConfig, isControlTaskType, enableAdvancedFeatures, sensorSystemEnabled, defaultMissileModel, aircraftOptions, isLoadingOptions, onUpdate, onModelChange, onClose }: {

  ac: AircraftInfo

  isBaselineControlled: boolean

  needsMissileConfig: boolean

  isControlTaskType: boolean

  enableAdvancedFeatures: boolean

  sensorSystemEnabled: boolean

  defaultMissileModel: string

  aircraftOptions: SharedAircraftModelOption[]

  isLoadingOptions: boolean

  onUpdate: (updates: Partial<AircraftInfo>) => void

  onModelChange: (model: string) => void

  onClose: () => void

}) {

  const [activeTab, setActiveTab] = useState<'basic' | 'weapon' | 'sensor' | 'advanced'>('basic')
  const closeGuardRef = useRef(true)

  useEffect(() => {
    closeGuardRef.current = true
    const timer = window.setTimeout(() => {
      closeGuardRef.current = false
    }, 0)
    return () => window.clearTimeout(timer)
  }, [ac.id])

  const isRed = ac.coalition === 'Red'



  const standardAircraftOptions = buildStandardAircraftOptions(
    aircraftOptions.filter((opt): opt is AircraftOption => isEquipmentAircraftOption(opt)),
  )
  const matchedOption = findMatchingAircraftOption(ac.model, standardAircraftOptions)
  // 用于 select 的：优先使用精确匹配 id，否则归一化构型
  const selectValue = matchedOption ? getAircraftOptionId(matchedOption) : resolveAirframeModel(ac.model)



  const tabs = [

    { id: 'basic' as const, label: '基本信息', icon: MapPin },

    ...(needsMissileConfig ? [{ id: 'weapon' as const, label: '武器挂载', icon: Rocket }] : []),

    { id: 'sensor' as const, label: '雷达与传感器', icon: Radio },

    ...(enableAdvancedFeatures && !isBaselineControlled ? [{ id: 'advanced' as const, label: '高级配置', icon: Settings2 }] : []),

  ]



  // 使用 Portal 渲染到 body，避免被父级 backdrop-blur 创建的层叠上下文束缚

  const handleBackdropClose = () => {
    if (closeGuardRef.current) return
    onClose()
  }

  return createPortal(

    <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 sm:p-6" onMouseDown={handleBackdropClose}>

      <div className="absolute inset-0 bg-slate-900/60 backdrop-blur-sm transition-opacity" />

      

      <div 

        className="relative w-full max-w-2xl bg-slate-800 rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[90vh] animate-in zoom-in-95 duration-200 border border-slate-700"

        onMouseDown={e => e.stopPropagation()}
        onClick={e => e.stopPropagation()}

      >

        {/* 顶部导航栏 */}

        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-700 bg-slate-800 sticky top-0 z-10">

          <div className="flex items-center gap-3">

            <div className={`p-2 rounded-lg ${isRed ? 'bg-red-500/20 text-red-400' : 'bg-cyan-500/20 text-cyan-400'}`}>

              <Plane className="w-5 h-5" />

            </div>

            <div>

              <h3 className="text-lg font-bold text-slate-200">编辑飞机配置</h3>

              <p className="text-xs text-slate-400 font-mono">{ac.id} - {isRed ? 'RED' : 'BLUE'} TEAM</p>

            </div>

          </div>

          <button onClick={onClose} className="p-2 text-slate-400 hover:text-slate-200 hover:bg-slate-700 rounded-full transition-all">

            <X className="w-5 h-5" />

          </button>

        </div>



        {/* Tab 切换 */}

        <div className="px-6 pt-4 pb-0 bg-slate-900/50 border-b border-slate-700">

          <div className="flex gap-6">

            {tabs.map(tab => {

              const Icon = tab.icon

              const isActive = activeTab === tab.id

              return (

                <button

                  key={tab.id}

                  onClick={() => setActiveTab(tab.id)}

                  className={`relative pb-3 text-sm font-medium flex items-center gap-2 transition-all ${

                    isActive ? (isRed ? 'text-red-400' : 'text-cyan-400') : 'text-slate-400 hover:text-slate-200'

                  }`}

                >

                  <Icon className="w-4 h-4" />

                  {tab.label}

                  {isActive && (

                    <div className={`absolute bottom-0 left-0 right-0 h-0.5 rounded-t-full ${isRed ? 'bg-red-500' : 'bg-cyan-500'}`} />

                  )}

                </button>

              )

            })}

          </div>

        </div>



        {/* 内容滚动区 */}

        <div className="flex-1 overflow-y-auto p-6 bg-slate-900/30">

          {activeTab === 'basic' && (

            <div className="space-y-6">

              <Section title="机型">

                <div className="bg-slate-800 p-4 rounded-xl border border-slate-700 shadow-sm">

                  <label className="block text-xs font-semibold text-slate-400 mb-2 uppercase tracking-wider">选择机型</label>

                  <select

                    value={selectValue}

                    onChange={e => onModelChange(e.target.value)}

                    disabled={isLoadingOptions}

                    className="w-full px-4 py-3 bg-slate-900 border border-slate-600 rounded-xl text-sm font-medium text-slate-200 focus:ring-2 focus:ring-opacity-50 outline-none transition-all hover:border-slate-500 focus:border-transparent focus:ring-cyan-500"

                  >

                    {standardAircraftOptions.map((opt) => (
                        <option key={opt.id} value={opt.id}>
                          {opt.name}
                        </option>
                      ))}

                  </select>

                  {/* 机型参数信息卡片 */}

                  {(() => {

                    if (isLoadingOptions) return (

                      <div className="mt-3 p-3 bg-slate-800 rounded-lg border border-slate-700 text-center">

                        <p className="text-xs text-slate-500">加载机型参数...</p>

                      </div>

                    )

                    const info = matchedOption

                    if (!info) return null

                    const localModelCfg = findLocalModelConfig(ac.model)

                    const acTypeLabel = localModelCfg?.defaultAircraftType

                      ? AIRCRAFT_TYPE_OPTIONS.find(o => o.value === localModelCfg.defaultAircraftType)?.label

                      : undefined

                    const sensors = localModelCfg?.defaultSensors || getAircraftOptionDefaultSensors(info) || []

                    const sensorLabels: Record<string, string> = { IRST: '红外搜索', RWR: '雷达告警', MAWS: '导弹告警', EO: '光电' }

                    return (

                      <div className="mt-3 p-3 bg-gradient-to-r from-slate-800 to-slate-800/50 rounded-lg border border-slate-700">

                        <div className="flex items-center gap-2 mb-2 flex-wrap">

                          <Plane className="w-3.5 h-3.5 text-slate-500" />

                          <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">机型参数</span>

                          {info.country && <span className="text-[10px] text-slate-500 bg-slate-700 px-1.5 py-0.5 rounded">{info.country}</span>}

                          {info.generation && <span className="text-[10px] text-slate-500 bg-slate-700 px-1.5 py-0.5 rounded">{info.generation}</span>}

                          {acTypeLabel && <span className="text-[10px] text-cyan-400 bg-cyan-500/20 px-1.5 py-0.5 rounded font-medium">{acTypeLabel}</span>}

                        </div>

                        <div className="grid grid-cols-4 gap-2">

                          {getAircraftOptionMaxMissiles(info) !== undefined && (

                            <div className="text-center p-1.5 bg-slate-900 rounded-lg border border-slate-700">

                              <p className="text-xs text-slate-500">最大导弹</p>

                              <p className="text-sm font-bold text-orange-400">{getAircraftOptionMaxMissiles(info)}</p>

                            </div>

                          )}

                          {getAircraftOptionMaxCannonAmmo(info) !== undefined && (

                            <div className="text-center p-1.5 bg-slate-900 rounded-lg border border-slate-700">

                              <p className="text-xs text-slate-500">机炮弹药</p>

                              <p className="text-sm font-bold text-slate-300">{getAircraftOptionMaxCannonAmmo(info)}</p>

                            </div>

                          )}

                          {getAircraftOptionMaxChaff(info) !== undefined && (

                            <div className="text-center p-1.5 bg-slate-900 rounded-lg border border-slate-700">

                              <p className="text-xs text-slate-500">箔条</p>

                              <p className="text-sm font-bold text-slate-300">{getAircraftOptionMaxChaff(info)}</p>

                            </div>

                          )}

                          {getAircraftOptionMaxFlare(info) !== undefined && (

                            <div className="text-center p-1.5 bg-slate-900 rounded-lg border border-slate-700">

                              <p className="text-xs text-slate-500">热焰</p>

                              <p className="text-sm font-bold text-slate-300">{getAircraftOptionMaxFlare(info)}</p>

                            </div>

                          )}

                        </div>

                        <div className="mt-2 flex items-center gap-3 flex-wrap">

                          {getAircraftOptionDefaultRadar(info) && (

                            <div className="flex items-center gap-1 text-xs text-slate-500">

                              <Radio className="w-3 h-3" />

                              <span>雷达: <span className="font-medium text-slate-300">{getAircraftOptionDefaultRadar(info)}</span></span>

                            </div>

                          )}

                          {sensors.length > 0 && (

                            <div className="flex items-center gap-1.5">

                              {sensors.map(s => (

                                <span key={s} className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 font-medium">

                                  {s}{sensorLabels[s] ? ` ${sensorLabels[s]}` : ''}

                                </span>

                              ))}

                            </div>

                          )}

                        </div>

                      </div>

                    )

                  })()}

                </div>

              </Section>



              <Section title="初始状态">

                <div className="grid grid-cols-2 gap-3 mb-3">

                  <InputGroup label="经度" value={ac.position.longitude} onChange={(v: string) => { const lon = Number.parseFloat(v); if (!Number.isFinite(lon)) return; onUpdate({ position: { ...ac.position, longitude: Math.min(180, Math.max(-180, lon)) } }); }} unit="°" icon={MapPin} />

                  <InputGroup label="纬度" value={ac.position.latitude} onChange={(v: string) => { const lat = Number.parseFloat(v); if (!Number.isFinite(lat)) return; onUpdate({ position: { ...ac.position, latitude: Math.min(90, Math.max(-90, lat)) } }); }} unit="°" icon={MapPin} />

                </div>

                <div className="grid grid-cols-3 gap-3">

                  <InputGroup label="高度" value={Math.round(ac.position.altitude)} onChange={(v: string) => onUpdate({ position: { ...ac.position, altitude: parseInt(v) || 0 } })} unit="m" icon={Navigation} />

                  <InputGroup label="速度" value={Math.round(ac.speed)} onChange={(v: string) => onUpdate({ speed: parseInt(v) || 0 })} unit="m/s" icon={Gauge} />

                  <InputGroup label="航向" value={ac.heading} onChange={(v: string) => onUpdate({ heading: parseFloat(v) || 0 })} unit="°" icon={Crosshair} />

                </div>

              </Section>



              {isControlTaskType && (

                <Section title="控制约束">

                   <div className="grid grid-cols-2 gap-4">

                    <InputGroup label="最大航向增量" value={ac.maxHeadingIncrement ?? 180} onChange={(v: string) => onUpdate({ maxHeadingIncrement: parseOptionalInt(v) })} unit="°" />

                    <InputGroup label="最大高度增量" value={ac.maxAltitudeIncrement ?? 7000} onChange={(v: string) => onUpdate({ maxAltitudeIncrement: parseOptionalInt(v) })} unit="ft" />

                    <InputGroup label="最大速度增量" value={ac.maxVelocitiesIncrement ?? 100} onChange={(v: string) => onUpdate({ maxVelocitiesIncrement: parseOptionalInt(v) })} unit="m/s" />

                    <InputGroup label="检查间隔" value={ac.checkInterval ?? 30} onChange={(v: string) => onUpdate({ checkInterval: parseOptionalInt(v) })} unit="s" />

                  </div>

                </Section>

              )}

            </div>

          )}



          {activeTab === 'weapon' && needsMissileConfig && (() => {

            // 获取当前机型的参数限制（使用统一的模糊匹配）

            const modelInfo = matchedOption

            const maxMissiles = getAircraftOptionMaxMissiles(modelInfo) ?? 12

            const maxCannon = getAircraftOptionMaxCannonAmmo(modelInfo)

            const maxChaff = getAircraftOptionMaxChaff(modelInfo)

            const maxFlare = getAircraftOptionMaxFlare(modelInfo)

            const effectiveDefaultMissileModel = defaultMissileModel.trim() || 'AIM-120C'

            const currentLoadout: string[] = ac.missileLoadout && ac.missileLoadout.length > 0

              ? ac.missileLoadout

              : Array(ac.missiles || 0).fill(ac.missileType || effectiveDefaultMissileModel)

            const allSameType = currentLoadout.length > 0 && currentLoadout.every(m => m === currentLoadout[0])

            const hasRadarGuidedMissile = currentLoadout.some(model => isRadarGuidedMissileModel(model))

            const hasSarhMissile = currentLoadout.some(model => {

              const missileInfo = MISSILE_MODEL_OPTIONS.find(option => option.value === model)

              return missileInfo?.type === 'SARH'

            })

            const missileTypes = currentLoadout

              .map(model => MISSILE_MODEL_OPTIONS.find(option => option.value === model)?.type)

              .filter((type): type is 'IR' | 'SARH' | 'ARH' => Boolean(type))

            const radarGuidedCount = missileTypes.filter(type => type === 'ARH' || type === 'SARH').length

            const irCount = missileTypes.filter(type => type === 'IR').length

            const totalMissiles = currentLoadout.length

            const radarGuidedHeavy = totalMissiles > 0 && radarGuidedCount >= Math.ceil(totalMissiles / 2)

            const irHeavy = totalMissiles > 0 && irCount >= Math.ceil(totalMissiles / 2)

            const effectiveChaffCount = Number(ac.chaffCount ?? maxChaff ?? 60)

            const effectiveFlareCount = Number(ac.flareCount ?? maxFlare ?? 60)

            const lacksChaffForRadarThreat = radarGuidedHeavy && (!Number.isFinite(effectiveChaffCount) || effectiveChaffCount <= 0)

            const lacksFlareForIrThreat = irHeavy && (!Number.isFinite(effectiveFlareCount) || effectiveFlareCount <= 0)

            const showNoMissileWarning = totalMissiles === 0

            const localModelCfg = findLocalModelConfig(ac.model)

            const defaultRadarModel = String(getAircraftOptionDefaultRadar(matchedOption) ?? localModelCfg?.defaultRadar ?? '').trim()

            const selectedRadarModel = String(ac.radarModel ?? '').trim()

            const effectiveRadarModel = selectedRadarModel || defaultRadarModel

            const radarModelReady = Boolean(effectiveRadarModel)

            const showSensorDependencyWarning = hasRadarGuidedMissile && !sensorSystemEnabled

            const showRadarModelWarning = hasRadarGuidedMissile && sensorSystemEnabled && !radarModelReady



            // 更新挂载列表并同步 missiles 数量

            const updateLoadout = (newLoadout: string[]) => {

              const clamped = newLoadout.slice(0, maxMissiles)

              // 如果全部同型号，简化为 missileType 模式

              if (clamped.length > 0 && clamped.every(m => m === clamped[0])) {

                const model = clamped[0]

                onUpdate({

                  missiles: clamped.length,

                  missileType: model === effectiveDefaultMissileModel ? undefined : model,

                  missileLoadout: undefined,

                })

              } else {

                onUpdate({

                  missiles: clamped.length,

                  missileType: undefined,

                  missileLoadout: clamped.length > 0 ? clamped : undefined,

                })

              }

            }



            return (

              <div className="space-y-6">

                <Section title="导弹挂载">

                  <div className="bg-orange-500/10 p-5 rounded-xl border border-orange-500/20">

                    {/* 数量控制 */}

                    <div className="flex items-center justify-between mb-4">

                      <div className="flex items-center gap-3">

                        <InputGroup label="挂载数量" value={currentLoadout.length}

                          onChange={(v: string) => {

                            const newCount = Math.min(Math.max(parseInt(v) || 0, 0), maxMissiles)

                            const old = currentLoadout

                            if (newCount > old.length) {

                              // 增加：用最后一个型号或默认型号填充

                              const fillModel = old.length > 0 ? old[old.length - 1] : effectiveDefaultMissileModel

                              updateLoadout([...old, ...Array(newCount - old.length).fill(fillModel)])

                            } else {

                              updateLoadout(old.slice(0, newCount))

                            }

                          }}

                          icon={Target} accent="orange" />

                        <p className="text-xs text-orange-400 self-end pb-2">

                          / {maxMissiles} 挂架

                        </p>

                      </div>

                      {currentLoadout.length > 0 && (

                        <button onClick={() => {

                          // 一键统一型号

                          const model = currentLoadout[0] || effectiveDefaultMissileModel

                          updateLoadout(Array(currentLoadout.length).fill(model))

                        }}

                          className="text-[11px] text-orange-400 hover:text-orange-300 font-medium px-2 py-1 rounded-lg hover:bg-orange-500/20 transition-colors">

                          统一型号

                        </button>

                      )}

                    </div>



                    {/* 挂载列表 - 每个挂架单独选择 */}

                    {currentLoadout.length > 0 ? (

                      <div className="space-y-2">

                        {currentLoadout.map((model, idx) => {

                          const missileInfo = MISSILE_MODEL_OPTIONS.find(m => m.value === model)

                          return (

                            <div key={idx} className="flex items-center gap-2 group">

                              <span className="w-7 h-7 rounded-lg bg-orange-500/20 text-orange-400 text-xs font-bold flex items-center justify-center flex-shrink-0">

                                {idx + 1}

                              </span>

                              <select value={model}

                                onChange={e => {

                                  const newLoadout = [...currentLoadout]

                                  newLoadout[idx] = e.target.value

                                  updateLoadout(newLoadout)

                                }}

                                className="flex-1 px-3 py-2 bg-slate-800 border border-slate-600 rounded-lg text-sm text-slate-200 focus:ring-2 focus:ring-orange-500/20 focus:border-orange-400 transition-all outline-none hover:border-slate-500">

                                {MISSILE_MODEL_OPTIONS.map(opt => (

                                  <option key={opt.value} value={opt.value}>{opt.label} ({opt.type})</option>

                                ))}

                              </select>

                              {missileInfo && (

                                <span className={`text-[10px] px-1.5 py-0.5 rounded font-medium flex-shrink-0 ${

                                  missileInfo.type === 'ARH' ? 'bg-cyan-500/20 text-cyan-400' :

                                  missileInfo.type === 'SARH' ? 'bg-purple-500/20 text-purple-400' :

                                  'bg-red-500/20 text-red-400'

                                }`}>

                                  {missileInfo.type}

                                </span>

                              )}

                              <button onClick={() => {

                                const newLoadout = currentLoadout.filter((_, i) => i !== idx)

                                updateLoadout(newLoadout)

                              }}

                                className="p-1 rounded text-slate-500 hover:text-red-400 hover:bg-red-500/20 opacity-0 group-hover:opacity-100 transition-all flex-shrink-0">

                                <Trash2 className="w-3.5 h-3.5" />

                              </button>

                            </div>

                          )

                        })}

                        {/* 快速添加按钮 */}

                        {currentLoadout.length < maxMissiles && (

                          <button onClick={() => {

                            const fillModel = currentLoadout.length > 0 ? currentLoadout[currentLoadout.length - 1] : effectiveDefaultMissileModel

                            updateLoadout([...currentLoadout, fillModel])

                          }}

                            className="w-full py-2 border-2 border-dashed border-orange-500/30 rounded-lg text-xs text-orange-400 hover:text-orange-300 hover:border-orange-400 hover:bg-orange-500/10 transition-all flex items-center justify-center gap-1">

                            <Plus className="w-3.5 h-3.5" /> 添加挂架

                          </button>

                        )}

                      </div>

                    ) : (

                      <div className="text-center py-6 text-slate-500 text-sm">

                        未配置导弹挂载

                      </div>

                    )}



                    {showNoMissileWarning && (

                      <div className="mt-3 rounded-lg border border-red-500/30 bg-red-500/10 text-red-400 px-3 py-2 text-xs">

                        <p className="font-semibold">当前飞机未挂载导弹</p>

                        <p className="mt-1">在导弹任务中该机将无法发射，可用于伴飞或诱饵角色。</p>

                      </div>

                    )}



                    {hasRadarGuidedMissile && (

                      <div className={`mt-3 rounded-lg border px-3 py-2 text-xs ${

                        showSensorDependencyWarning || showRadarModelWarning

                          ? 'border-amber-500/30 bg-amber-500/10 text-amber-400'

                          : 'border-cyan-500/30 bg-cyan-500/10 text-cyan-400'

                      }`}>

                        <p className="font-semibold">已检测到雷达制导导弹（ARH/SARH）</p>

                        <p className="mt-1">

                          当前状态：

                          传感器系统{sensorSystemEnabled ? '已开启' : '未开启'}，

                          雷达型号{radarModelReady ? `为 ${effectiveRadarModel}` : '未配置'}。

                        </p>

                        {showSensorDependencyWarning && (

                          <p className="mt-1">

                            {enableAdvancedFeatures

                              ? '请在第 4 步"高级功能"开启"传感器系统（雷达）"，否则 ARH/SARH 无法按预期工作。'

                              : '当前未启用高级功能；请先在第 4 步开启高级功能，再开启"传感器系统（雷达）"。'}

                          </p>

                        )}

                        {showRadarModelWarning && (

                          <p className="mt-1">请在"雷达与传感器"页签配置雷达型号；SARH 还需要母机持续照射。</p>

                        )}

                        {!showSensorDependencyWarning && !showRadarModelWarning && (

                          <p className="mt-1">

                            {hasSarhMissile

                              ? '提示：SARH 依赖母机持续照射；ARH 中段依赖雷达/数据链，末段可自主制导。'

                              : '提示：ARH 中段依赖雷达/数据链，末段可自主制导。'}

                          </p>

                        )}

                      </div>

                    )}



                    {(lacksChaffForRadarThreat || lacksFlareForIrThreat) && (

                      <div className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/10 text-amber-400 px-3 py-2 text-xs">

                        <p className="font-semibold">导弹挂载与干扰弹储备不匹配</p>

                        {lacksChaffForRadarThreat && (

                          <p className="mt-1">当前 ARH/SARH 占比 {radarGuidedCount}/{totalMissiles}，建议补充箔条（当前 {Number.isFinite(effectiveChaffCount) ? effectiveChaffCount : 0}）。</p>

                        )}

                        {lacksFlareForIrThreat && (

                          <p className="mt-1">当前 IR 占比 {irCount}/{totalMissiles}，建议补充热焰弹（当前 {Number.isFinite(effectiveFlareCount) ? effectiveFlareCount : 0}）。</p>

                        )}

                      </div>

                    )}



                    {/* 挂载摘要 */}

                    {currentLoadout.length > 0 && !allSameType && (

                      <div className="mt-3 pt-3 border-t border-orange-500/20 flex flex-wrap gap-2">

                        {Object.entries(currentLoadout.reduce<Record<string, number>>((acc, m) => { acc[m] = (acc[m] || 0) + 1; return acc }, {}))

                          .map(([model, count]) => {

                            const info = MISSILE_MODEL_OPTIONS.find(m => m.value === model)

                            return (

                              <span key={model} className="text-[11px] bg-slate-800 border border-slate-600 px-2 py-1 rounded-lg text-slate-400">

                                {info?.label || model} x{count}

                              </span>

                            )

                          })}

                      </div>

                    )}

                  </div>

                </Section>



                <Section title="干扰弹">

                  {/* 箔条 + 热焰弹 紧凑双列 */}

                  <div className="grid grid-cols-2 gap-3">

                    {/* 箔条 */}

                    <div className="space-y-2">

                      <div className="flex items-center gap-1.5">

                        <span className="w-4 h-4 rounded bg-sky-500 text-white text-[10px] flex items-center justify-center font-bold shrink-0">C</span>

                        <span className="text-xs font-semibold text-slate-300">箔条</span>

                        <span className="text-[10px] text-slate-500">对抗雷达</span>

                      </div>

                      <div className="px-2.5 py-1 bg-slate-800 rounded border border-slate-600 text-[11px] text-slate-400">

                        RR-170 <span className="text-slate-500 ml-1">单发 · 持续20步</span>

                      </div>

                      <div>

                        <InputGroup label="数量" value={ac.chaffCount ?? maxChaff ?? 60}

                          onChange={(v: string) => {

                            const val = parseInt(v) || 0

                            onUpdate({ chaffCount: maxChaff ? Math.min(val, maxChaff) : val })

                          }} />

                        {maxChaff !== undefined && <p className="text-[10px] text-slate-500 mt-0.5 ml-1">上限 {maxChaff}</p>}

                      </div>

                    </div>

                    {/* 热焰弹 */}

                    <div className="space-y-2">

                      <div className="flex items-center gap-1.5">

                        <span className="w-4 h-4 rounded bg-orange-500 text-white text-[10px] flex items-center justify-center font-bold shrink-0">F</span>

                        <span className="text-xs font-semibold text-slate-300">热焰</span>

                        <span className="text-[10px] text-slate-500">对抗红外</span>

                      </div>

                      <select

                        value={ac.flareAdvanced ? 'advanced' : 'standard'}

                        onChange={e => onUpdate({ flareAdvanced: e.target.value === 'advanced' })}

                        className="w-full px-2.5 py-1 bg-slate-800 rounded border border-slate-600 text-[11px] text-slate-400 focus:ring-1 focus:ring-orange-400/40 focus:border-orange-400 transition-all cursor-pointer"

                      >

                        <option value="standard">MJU-7/B 标准 - 单发 - 持续12步</option>

                        <option value="advanced">MJU-10/B 高级 - 双发 - 强度1.2 - 持续18步</option>

                      </select>

                      <div>

                        <InputGroup label="数量" value={ac.flareCount ?? maxFlare ?? 60}

                          onChange={(v: string) => {

                            const val = parseInt(v) || 0

                            onUpdate({ flareCount: maxFlare ? Math.min(val, maxFlare) : val })

                          }} />

                        {maxFlare !== undefined && <p className="text-[10px] text-slate-500 mt-0.5 ml-1">上限 {maxFlare}</p>}

                      </div>

                    </div>

                  </div>

                  <p className="text-[10px] text-slate-500 mt-2">需在第 4 步启用"干扰弹动作"后生效，动作空间 +1 维</p>

                </Section>



                <Section title="装备配置">

                  <div className="grid grid-cols-2 gap-4">

                    <div>

                      <InputGroup label="机炮弹药" value={ac.cannonAmmo ?? maxCannon ?? 500}

                        onChange={(v: string) => {

                          const val = parseInt(v) || 0

                          onUpdate({ cannonAmmo: maxCannon ? Math.min(val, maxCannon) : val })

                        }} />

                      {maxCannon !== undefined && <p className="text-[10px] text-slate-500 mt-0.5 ml-1">机型上限: {maxCannon}</p>}

                    </div>

                    <InputGroup label="初始燃油 (0~1)" value={ac.initFuelFraction ?? 1.0}

                      onChange={(v: string) => onUpdate({ initFuelFraction: Math.min(Math.max(parseFloat(v) || 0, 0), 1.0) })} icon={Fuel} />

                  </div>

                </Section>

              </div>

            )

          })()}



          {activeTab === 'sensor' && (() => {

            const localModelCfg = findLocalModelConfig(ac.model)

            const cleanDefault = (value?: string | null): string => {

              const text = (value ?? '').trim()

              return text.length > 0 ? text : ''

            }

            const defaultRadar = cleanDefault(getAircraftOptionDefaultRadar(matchedOption) ?? localModelCfg?.defaultRadar)

            const defaults = {

              irst: cleanDefault(getAircraftOptionDefaultIrst(matchedOption) ?? localModelCfg?.defaultIrst),

              rwr: cleanDefault(getAircraftOptionDefaultRwr(matchedOption) ?? localModelCfg?.defaultRwr),

              maws: cleanDefault(getAircraftOptionDefaultMaws(matchedOption) ?? localModelCfg?.defaultMaws),

              eo: cleanDefault(getAircraftOptionDefaultEo(matchedOption) ?? localModelCfg?.defaultEo),

            }

            const hasSensor = (key: 'IRST' | 'RWR' | 'MAWS' | 'EO') => {

              const fromModel = localModelCfg?.defaultSensors?.includes(key) ?? false

              if (key === 'IRST') return fromModel || Boolean(defaults.irst)

              if (key === 'RWR') return fromModel || Boolean(defaults.rwr)

              if (key === 'EO') return fromModel || Boolean(defaults.eo)

              return fromModel || Boolean(defaults.maws)

            }



            const makeOptions = (defaultModel: string | undefined, allOptions: Array<{ value: string; label: string }>) => {

              if (!defaultModel) return [{ value: '', label: '无' }, ...allOptions]

              const defaultItem = allOptions.find(o => o.value === defaultModel)

              const defaultLabel = defaultItem ? `${defaultItem.label}（默认）` : `${defaultModel}（默认）`

              return [

                { value: defaultModel, label: defaultLabel },

                ...allOptions.filter(o => o.value !== defaultModel),

              ]

            }



            const irstAll = [

              { value: 'OLS-35', label: 'OLS-35 · Su-35 · 90km' },

              { value: 'OLS-27', label: 'OLS-27 · Su-27 · 50km' },

              { value: 'EOTS', label: 'AN/AAQ-40 EOTS · F-35 · 80km' },

              { value: 'EORD-31', label: 'EORD-31 · J-10C/J-16 · 75km' },

              { value: 'EOTS-86', label: 'EOTS-86 · J-20 · 100km' },

            ]

            const rwrAll = [

              { value: 'ALR-56M', label: 'AN/ALR-56M · F-15/F-16 · 250km' },

              { value: 'ALR-94', label: 'AN/ALR-94 · F-22 · 400km' },

              { value: 'SPO-15', label: 'SPO-15 · Su-27 · 200km' },

              { value: 'L-150', label: 'L-150 Pastel · Su-35 · 350km' },

              { value: 'KJ-8602', label: 'KJ-8602 · J-10C/J-16 · 300km' },

              { value: 'RKL-800', label: 'RKL-800 · J-20 · 400km' },

            ]

            const mawsAll = [

              { value: 'AAR-57', label: 'AN/AAR-57 CMWS · 30km' },

              { value: 'AAR-54', label: 'AN/AAR-54 · F-22/F-35 · 50km' },

              { value: 'L-136', label: 'L-136 MAK-UL · 25km' },

            ]

            const eoAll = [

              { value: 'AAQ-37', label: 'AN/AAQ-37 DAS · F-35 · 全向' },

              { value: 'Sniper', label: 'AN/AAQ-33 Sniper · MQ-9 · 光电吊舱' },

              { value: 'Generic', label: 'Generic EO · 通用光电' },

            ]



            const sensorRows: Array<{

              key: string; label: string; abbr: string; color: string

              enabled: boolean; value: string; defaultValue: string

              options: Array<{ value: string; label: string }>

              onChange: (v: string) => void

            }> = [

              {

                key: 'radar', label: '雷达', abbr: 'RAD', color: 'violet',

                enabled: true, value: ac.radarModel || defaultRadar || '', defaultValue: defaultRadar || '',

                options: [

                  ...(defaultRadar ? [{ value: defaultRadar, label: `${defaultRadar}（默认）` }] : [{ value: '', label: '无' }]),

                  ...RADAR_MODEL_OPTIONS.filter(r => r.value !== defaultRadar).map(r => ({ value: r.value, label: `${r.label} · ${r.type} · ${r.description}` })),

                ],

                onChange: (v: string) => onUpdate({ radarModel: v || undefined }),

              },

              {

                key: 'irst', label: '红外搜索跟踪', abbr: 'IRST', color: 'rose',

                enabled: hasSensor('IRST'), value: ac.irstModel || defaults.irst || '', defaultValue: defaults.irst || '',

                options: makeOptions(defaults.irst, irstAll),

                onChange: (v: string) => onUpdate({ irstModel: v || undefined }),

              },

              {

                key: 'rwr', label: '雷达告警接收机', abbr: 'RWR', color: 'amber',

                enabled: hasSensor('RWR'), value: ac.rwrModel || defaults.rwr || '', defaultValue: defaults.rwr || '',

                options: makeOptions(defaults.rwr, rwrAll),

                onChange: (v: string) => onUpdate({ rwrModel: v || undefined }),

              },

              {

                key: 'maws', label: '导弹逼近告警', abbr: 'MAWS', color: 'sky',

                enabled: hasSensor('MAWS'), value: ac.mawsModel || defaults.maws || '', defaultValue: defaults.maws || '',

                options: makeOptions(defaults.maws, mawsAll),

                onChange: (v: string) => onUpdate({ mawsModel: v || undefined }),

              },

              {

                key: 'eo', label: '光电传感器', abbr: 'EO', color: 'purple',

                enabled: hasSensor('EO'), value: ac.eoModel || defaults.eo || '', defaultValue: defaults.eo || '',

                options: makeOptions(defaults.eo, eoAll),

                onChange: (v: string) => onUpdate({ eoModel: v || undefined }),

              },

            ]



            return (

              <div className="space-y-4">

                {/* 雷达（全宽） */}

                {(() => {

                  const radarRow = sensorRows[0]

                  const isCustom = radarRow.value !== radarRow.defaultValue

                  return (

                    <div className="group relative p-3.5 rounded-xl bg-gradient-to-r from-violet-500/10 to-purple-500/10 border border-violet-500/20 hover:border-violet-500/30 hover:shadow-sm transition-all">

                      <div className="flex items-center gap-2.5 mb-2">

                        <span className="px-2 py-0.5 rounded-md bg-violet-500 text-[10px] font-bold text-white tracking-wider">RAD</span>

                        <span className="text-sm font-semibold text-slate-300">雷达</span>

                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0" />

                        {isCustom && <span className="text-[9px] text-violet-400 bg-violet-500/20 px-1.5 py-0.5 rounded-full">已自定义</span>}

                      </div>

                      <select value={radarRow.value} onChange={e => radarRow.onChange(e.target.value)}

                        className="w-full px-3 py-2 bg-slate-800 rounded-lg border border-slate-600 text-xs text-slate-200 focus:ring-2 focus:ring-violet-500/30 focus:border-violet-400 transition-all cursor-pointer hover:border-slate-500">

                        {radarRow.options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}

                      </select>

                    </div>

                  )

                })()}



                {/* 传感器 2x2 网格 */}

                <div className="grid grid-cols-2 gap-2.5">

                  {sensorRows.slice(1).map(row => {

                    const isCustom = row.value !== row.defaultValue

                    const colorStyles: Record<string, { gradient: string; border: string; badge: string }> = {

                      rose:  { gradient: 'from-rose-500/10 to-pink-500/10', border: 'border-rose-500/20 hover:border-rose-500/30', badge: 'bg-rose-500' },

                      amber: { gradient: 'from-amber-500/10 to-yellow-500/10', border: 'border-amber-500/20 hover:border-amber-500/30', badge: 'bg-amber-500' },

                      sky:   { gradient: 'from-sky-500/10 to-cyan-500/10', border: 'border-sky-500/20 hover:border-sky-500/30', badge: 'bg-sky-500' },

                      purple: { gradient: 'from-purple-500/10 to-violet-500/10', border: 'border-purple-500/20 hover:border-purple-500/30', badge: 'bg-purple-500' },

                    }

                    const cs = colorStyles[row.color] || colorStyles.rose

                    return (

                      <div key={row.key} className={`group p-3 rounded-xl bg-gradient-to-br ${cs.gradient} border ${cs.border} hover:shadow-sm transition-all`}>

                        <div className="flex items-center gap-2 mb-2">

                          <span className={`px-1.5 py-0.5 rounded-md text-[9px] font-bold text-white tracking-wider ${cs.badge}`}>{row.abbr}</span>

                          <span className="text-[11px] font-semibold text-slate-300 truncate">{row.label}</span>

                          {row.enabled ? (

                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0" />

                          ) : (

                            <span className="text-[8px] text-slate-500 bg-slate-700 px-1 py-0.5 rounded shrink-0">未装</span>

                          )}

                        </div>

                        <select value={row.value} onChange={e => row.onChange(e.target.value)}

                          className="w-full px-2.5 py-1.5 bg-slate-800 rounded-lg border border-slate-600 text-[10px] text-slate-400 transition-all cursor-pointer hover:border-slate-500">

                          {row.options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}

                        </select>

                        {isCustom && <p className="text-[8px] text-slate-500 mt-1 text-right">已覆盖默认值</p>}

                      </div>

                    )

                  })}

                </div>



                <p className="text-[10px] text-slate-500 text-center">

                  需在第 4 步启用"传感器系统"后生效

                </p>

              </div>

            )

          })()}



          {activeTab === 'advanced' && (() => {

            const acType = ac.aircraftType || findLocalModelConfig(ac.model)?.defaultAircraftType || 'fixed_wing'

            const typeDefaults = AIRCRAFT_TYPE_DEFAULTS[acType as keyof typeof AIRCRAFT_TYPE_DEFAULTS] || AIRCRAFT_TYPE_DEFAULTS.fixed_wing

            const defaults = { autonomy: typeDefaults.autonomyLevel, datalink: typeDefaults.datalinkType }

            const dlLabels: Record<string, string> = { standard: '标准数据链', enhanced: '增强数据链', stealth: '隐身数据链' }



            return (

            <div className="space-y-6">

              <Section title="通信与自主">

                <div className="grid grid-cols-2 gap-4">

                  <SelectGroup label="数据链类型" value={ac.datalinkType || defaults.datalink} onChange={(v: string) => onUpdate({ datalinkType: v ? (v as DataLinkType) : undefined })}

                    options={[

                      { value: defaults.datalink, label: `${dlLabels[defaults.datalink] || defaults.datalink}（默认）` },

                      ...DATALINK_TYPE_OPTIONS.filter(o => o.value !== defaults.datalink).map(o => ({ value: o.value, label: o.label })),

                    ]} />

                  <div>

                    <InputGroup label="自主等级 (0-5)" value={ac.autonomyLevel ?? defaults.autonomy} placeholder={`默认 ${defaults.autonomy}`} type="number"

                      onChange={(v: string) => onUpdate({ autonomyLevel: v ? Math.min(Math.max(parseInt(v), 0), 5) : undefined })} />

                    <p className="text-[10px] text-gray-400 mt-0.5 ml-1">

                      {acType === 'fixed_wing' ? '固定翼默认完全自主' : `${AIRCRAFT_TYPE_OPTIONS.find(t => t.value === acType)?.label || acType} 默认 ${defaults.autonomy}`}

                    </p>

                  </div>

                </div>

                <p className="text-[10px] text-gray-400 mt-2">数据链相关能力依赖通信系统，保存时会自动导出 <code>enable_comm_system: true</code>。</p>

              </Section>



              <Section title="任务预分配">

                <SelectGroup label="预分配任务" value={ac.assignedTask || ""} onChange={(v: string) => onUpdate({ assignedTask: v || undefined })}

                  options={[

                    { value: '', label: '无（由RL策略决定）' },

                    { value: 'ATTACK', label: '攻击 (ATTACK)' },

                    { value: 'DEFEND', label: '防御 (DEFEND)' },

                    { value: 'ESCORT', label: '护航 (ESCORT)' },

                    { value: 'PATROL', label: '巡逻 (PATROL)' },

                  ]} />

                <p className="text-[10px] text-gray-400 mt-2">预分配任务在当前编辑器中按“高级功能”导出；关闭高级功能时不会写入 YAML。</p>

              </Section>

            </div>

            )

          })()}

        </div>



        {/* 底部按钮 */}

        <div className="px-6 py-4 bg-slate-800 border-t border-slate-700 flex justify-end gap-3 flex-shrink-0">

          <button onClick={onClose} className="px-5 py-2.5 rounded-xl text-sm font-medium text-slate-300 hover:bg-slate-700 transition-colors">

            取消

          </button>

          <button onClick={onClose} className={`px-8 py-2.5 rounded-xl text-sm font-bold text-white shadow-lg shadow-cyan-500/20 hover:shadow-xl hover:-translate-y-0.5 transition-all ${isRed ? 'bg-red-600 hover:bg-red-500' : 'bg-cyan-600 hover:bg-cyan-500'}`}>

            保存配置

          </button>

        </div>

      </div>

    </div>,

    document.body

  )

}



// ============================================================

//              辅助组件

// ============================================================



function Section({ title, children }: { title: string, children: React.ReactNode }) {

  return (

    <div>

      <h4 className="text-xs font-bold text-slate-500 uppercase tracking-wider mb-3 px-1">{title}</h4>

      {children}

    </div>

  )

}



function InputGroup({ label, value, onChange, unit, icon: Icon, accent = 'blue', placeholder, type = 'number' }: any) {

  return (

    <div className="relative group">

      <label className="block text-xs font-medium text-slate-400 mb-1.5 ml-1">{label}</label>

      <div className="relative">

        {Icon && (

          <div className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500">

            <Icon className="w-4 h-4" />

          </div>

        )}

        <input

          type={type}

          value={value}

          onChange={e => onChange(e.target.value)}

          placeholder={placeholder}

          className={`w-full ${Icon ? 'pl-10' : 'pl-4'} pr-8 py-2.5 bg-slate-800 border border-slate-600 rounded-xl text-sm font-medium text-slate-200 focus:ring-2 focus:ring-opacity-50 outline-none transition-all hover:border-slate-500 focus:border-transparent ${accent === 'orange' ? 'focus:ring-orange-500' : 'focus:ring-cyan-500'}`}

        />

        {unit && <span className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-slate-500 font-medium pointer-events-none">{unit}</span>}

      </div>

    </div>

  )

}



function SelectGroup({ label, value, onChange, options }: any) {

  return (

    <div>

      <label className="block text-xs font-medium text-slate-400 mb-1.5 ml-1">{label}</label>

      <select 

        value={value} 

        onChange={e => onChange(e.target.value)}

        className="w-full px-3 py-2.5 bg-slate-800 border border-slate-600 rounded-xl text-sm text-slate-200 outline-none focus:ring-2 focus:ring-cyan-500/20 focus:border-cyan-500 transition-all hover:border-slate-500"

      >

        {options.map((o: any) => <option key={o.value} value={o.value}>{o.label}</option>)}

      </select>

    </div>

  )

}



// 不能当长机的飞机类型

const NON_LEADER_TYPES = new Set<string>()



function FormationStructurePanel() {

  const { config, setConfig, aircraftList } = useEditor()

  const redAircrafts = aircraftList.filter(a => a.coalition === 'Red')

  const blueAircrafts = aircraftList.filter(a => a.coalition === 'Blue')

  const formations = config.formations || {}



  const getAcInfo = (ac: typeof aircraftList[0]) => {

    const mcfg = findLocalModelConfig(ac.model)

    let acType = ac.aircraftType || mcfg?.defaultAircraftType

    if (!acType) {
      const modelLower = (ac.model || '').toLowerCase()
      if (modelLower.includes('rotary') || modelLower.includes('helicopter') || modelLower.includes('helo') || modelLower.includes('ah1')) {
        acType = 'rotary_wing'
      } else {
        acType = 'fixed_wing'
      }
    }

    const typeLabel = AIRCRAFT_TYPE_OPTIONS.find(t => t.value === acType)?.label || acType

    const canLead = !NON_LEADER_TYPES.has(acType)

    return { acType, typeLabel, canLead }

  }



  // 收集所有已分配到编队的飞机 ID

  const assignedIds = new Set<string>()

  Object.values(formations).forEach(f => {

    if (f.leader) assignedIds.add(f.leader)

    f.wingmen?.forEach((id: string) => assignedIds.add(id))

  })



  const updateFormation = (fid: string, updates: any) => {

    setConfig(prev => ({

      ...prev,

      formations: { ...prev.formations, [fid]: { ...(prev.formations?.[fid] || { leader: '', wingmen: [], formation_type: 'line', spacing: 500 }), ...updates } }

    }))

  }

  const removeFormation = (fid: string) => {

    setConfig(prev => {

      const nf = { ...prev.formations }; delete nf[fid]

      return { ...prev, formations: Object.keys(nf).length > 0 ? nf : undefined }

    })

  }

  const addFormation = (prefix: string) => {

    const cnt = Object.keys(formations).filter(k => k.startsWith(prefix)).length

    const id = `${prefix}_${String.fromCharCode(97 + cnt)}`

    const list = prefix === 'red' ? redAircrafts : blueAircrafts

    // 自动选择第一个有长机资格且未分配的飞机为长机

    const leader = list.find(a => {

      const info = getAcInfo(a)

      return info.canLead && !assignedIds.has(a.id)

    })

    const wingmen = list.filter(a => a.id !== leader?.id && !assignedIds.has(a.id)).map(a => a.id)

    updateFormation(id, { leader: leader?.id || '', wingmen, formation_type: 'line', spacing: 500 })

  }



  const toggleWingman = (fid: string, acId: string) => {

    const f = formations[fid]

    if (!f) return

    const wm = f.wingmen || []

    if (wm.includes(acId)) {

      updateFormation(fid, { wingmen: wm.filter((id: string) => id !== acId) })

    } else {

      updateFormation(fid, { wingmen: [...wm, acId] })

    }

  }



  const redFormations = Object.entries(formations).filter(([fid]) => fid.startsWith('red'))

  const blueFormations = Object.entries(formations).filter(([fid]) => fid.startsWith('blue'))

  const hasFormations = Object.keys(formations).length > 0



  // 渲染单个编队卡片

  const renderFormationCard = (fid: string, f: typeof formations[string], isRed: boolean) => {

    const list = isRed ? redAircrafts : blueAircrafts

    const leaderAc = list.find(a => a.id === f.leader)

    const leaderInfo = leaderAc ? getAcInfo(leaderAc) : null

    const leaderWarning = leaderInfo && !leaderInfo.canLead

    const wingmenIds = new Set(f.wingmen || [])

    const accent = isRed ? { bg: 'bg-red-500/20', border: 'border-red-500/30', text: 'text-red-400', dot: 'bg-red-500', wingOn: 'bg-red-500/20 border-red-400 text-red-400', check: 'text-red-400' }

      : { bg: 'bg-cyan-500/20', border: 'border-cyan-500/30', text: 'text-cyan-400', dot: 'bg-cyan-500', wingOn: 'bg-cyan-500/20 border-cyan-400 text-cyan-400', check: 'text-cyan-400' }



    return (

      <div key={fid} className={`rounded-xl border ${accent.border} overflow-hidden`}>

        <div className={`flex items-center gap-2 px-3 py-2 ${accent.bg}`}>

          <div className={`w-1.5 h-1.5 rounded-full ${accent.dot}`} />

          <span className={`text-[11px] font-bold ${accent.text} flex-1 uppercase`}>{fid}</span>

          <span className="text-[9px] text-slate-400">{1 + (f.wingmen?.length || 0)} 架</span>

          <button onClick={() => removeFormation(fid)} className="p-0.5 hover:bg-slate-700/50 rounded text-slate-400 hover:text-red-400 transition-colors">

            <Trash2 className="w-3 h-3" />

          </button>

        </div>

        <div className="p-3 space-y-2.5 bg-slate-800">

          {/* 长机 */}

          <select value={f.leader || ''}

            onChange={e => updateFormation(fid, { leader: e.target.value, wingmen: (f.wingmen || []).filter((id: string) => id !== e.target.value) })}

            className={`w-full px-2.5 py-1.5 border rounded-lg text-xs bg-slate-900 text-slate-200 ${leaderWarning ? 'border-amber-500/50 bg-amber-500/10' : 'border-slate-600'}`}>

            <option value="">选择长机...</option>

            {list.map(a => {

              const info = getAcInfo(a)

              const taken = assignedIds.has(a.id) && a.id !== f.leader && !wingmenIds.has(a.id)

              return <option key={a.id} value={a.id} disabled={taken}>{a.id} ({a.model}) {info.typeLabel}{!info.canLead ? ' *' : ''}{taken ? ' [占用]' : ''}</option>

            })}

          </select>

          {leaderWarning && <p className="text-[9px] text-amber-400 flex items-center gap-1"><AlertCircle className="w-3 h-3" />{leaderInfo.typeLabel}不建议担任长机</p>}



          {/* 僚机 */}

          <div className="flex flex-wrap gap-1">

            {list.filter(a => a.id !== f.leader).map(a => {

              const on = wingmenIds.has(a.id)

              const taken = assignedIds.has(a.id) && !on && a.id !== f.leader

              return (

                <button key={a.id} onClick={() => !taken && toggleWingman(fid, a.id)} disabled={taken}

                  className={`px-2 py-1 rounded text-[10px] font-medium border transition-all ${on ? `${accent.wingOn} shadow-sm` : taken ? 'bg-slate-800 border-slate-700 text-slate-600 cursor-not-allowed' : 'bg-slate-800 border-slate-600 text-slate-400 hover:border-slate-500'}`}>

                  {a.id} <span className="opacity-50">{a.model}</span>{on && <span className={`ml-0.5 ${accent.check}`}>✓</span>}

                </button>

              )

            })}

          </div>



          {/* 队形 + 间距 + 预览 */}

          <div className="flex gap-2 pt-1.5 border-t border-slate-700">

            <div className="flex-1 flex gap-2">

              <select value={f.formation_type || 'line'} onChange={e => updateFormation(fid, { formation_type: e.target.value })}

                className="flex-1 px-2 py-1 border border-slate-600 rounded text-[10px] bg-slate-900 text-slate-300">

                {FORMATION_TYPE_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}

              </select>

              <div className="flex items-center gap-1">

                <input type="number" value={f.spacing || 500} onChange={e => updateFormation(fid, { spacing: parseInt(e.target.value) || 500 })}

                  className="w-16 px-2 py-1 border border-slate-600 rounded text-[10px] bg-slate-900 text-slate-300 text-center" />

                <span className="text-[9px] text-slate-500">m</span>

              </div>

            </div>

            {/* 队形预览 */}

            <FormationPreview type={f.formation_type || 'line'} wingmenCount={(f.wingmen || []).length} isRed={isRed} />

          </div>

        </div>

      </div>

    )

  }



  return (

    <div className="p-5 bg-gradient-to-br from-indigo-500/10 to-purple-500/10 rounded-2xl border border-indigo-500/20">

      <div className="flex items-center justify-between mb-4">

        <div className="flex items-center gap-3">

          <div className="p-2 bg-indigo-500/20 rounded-lg text-indigo-400"><Users className="w-4 h-4" /></div>

          <div>

            <h3 className="font-bold text-indigo-400 text-sm">编队结构管理</h3>

            <p className="text-[10px] text-slate-400">指定长机/僚机编组，不配置则系统自动组</p>

          </div>

        </div>

      </div>



      {!hasFormations ? (

        <div className="text-center py-8 border-2 border-dashed border-indigo-500/30 rounded-xl bg-slate-800/50">

          <Users className="w-6 h-6 text-indigo-400 mx-auto mb-2" />

          <p className="text-xs text-indigo-400 font-medium">暂无编队配置</p>

          <p className="text-[10px] text-slate-400 mt-1 mb-3">系统将按飞机顺序自动组队</p>

          <div className="flex gap-2 justify-center">

            {redAircrafts.length > 1 && <button onClick={() => addFormation('red')} className="px-3 py-1.5 text-[10px] font-bold bg-red-500 text-white rounded-lg hover:bg-red-600 transition-colors shadow-sm">+ 红方编队</button>}

            {blueAircrafts.length > 1 && <button onClick={() => addFormation('blue')} className="px-3 py-1.5 text-[10px] font-bold bg-cyan-500 text-white rounded-lg hover:bg-cyan-600 transition-colors shadow-sm">+ 蓝方编队</button>}

          </div>

        </div>

      ) : (

        <div className="space-y-3">

          {/* 红蓝分栏 */}

          <div className="grid grid-cols-2 gap-4">

            {/* 红方列 */}

            <div className="space-y-2">

              <div className="flex items-center justify-between">

                <span className="text-[10px] font-bold text-red-400 uppercase tracking-wider">红方编队</span>

                {redAircrafts.length > 1 && <button onClick={() => addFormation('red')} className="text-[9px] font-bold text-red-400 hover:text-red-300 transition-colors">+ 新建</button>}

              </div>

              {redFormations.length === 0 ? (

                <div className="text-center py-4 border border-dashed border-red-500/30 rounded-lg bg-slate-800/50">

                  <p className="text-[10px] text-slate-500">未配</p>

                </div>

              ) : redFormations.map(([fid, f]) => renderFormationCard(fid, f, true))}

            </div>



            {/* 蓝方列 */}

            <div className="space-y-2">

              <div className="flex items-center justify-between">

                <span className="text-[10px] font-bold text-cyan-400 uppercase tracking-wider">蓝方编队</span>

                {blueAircrafts.length > 1 && <button onClick={() => addFormation('blue')} className="text-[9px] font-bold text-cyan-400 hover:text-cyan-300 transition-colors">+ 新建</button>}

              </div>

              {blueFormations.length === 0 ? (

                <div className="text-center py-4 border border-dashed border-cyan-500/30 rounded-lg bg-slate-800/50">

                  <p className="text-[10px] text-slate-500">未配</p>

                </div>

              ) : blueFormations.map(([fid, f]) => renderFormationCard(fid, f, false))}

            </div>

          </div>



          {/* 未分配飞机提示 */}

          {(() => {

            const unRed = redAircrafts.filter(a => !assignedIds.has(a.id))

            const unBlue = blueAircrafts.filter(a => !assignedIds.has(a.id))

            if (unRed.length === 0 && unBlue.length === 0) return null

            return (

              <div className="flex items-start gap-2 px-3 py-2 bg-amber-500/10 rounded-lg border border-amber-500/20">

                <AlertCircle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />

                <div className="text-[10px] text-amber-400">

                  <span className="font-semibold">未分配编队：</span>

                  {unRed.length > 0 && <span className="text-red-400 mr-2">{unRed.map(a => a.id).join('、')}</span>}

                  {unBlue.length > 0 && <span className="text-cyan-400">{unBlue.map(a => a.id).join('、')}</span>}

                  <span className="text-amber-400/70 ml-1">（自由机动）</span>

                </div>

              </div>

            )

          })()}

        </div>

      )}

    </div>

  )

}



// ============================================================

//              编队队形实时预览

// ============================================================



function getFormationOffsets(type: string, count: number): Array<[number, number]> {
  const pts: Array<[number, number]> = []
  const key = (type || 'line').toLowerCase().replace(/-/g, '_')
  for (let i = 0; i < count; i++) {
    switch (key) {
      case 'line':
      case 'line_abreast':
      case 'abreast':
      case 'spread':
        pts.push([0, i % 2 === 0 ? -(Math.floor(i / 2) + 1) : (Math.floor(i / 2) + 1)]); break
      case 'column':
      case 'line_astern':
      case 'astern':
      case 'trail':
        pts.push([-(i + 1), 0]); break
      case 'diamond': {
        const diamondSlots: Array<[number, number]> = [[-1, -1], [-1, 1], [-2, 0]]
        if (i < diamondSlots.length) { pts.push(diamondSlots[i]); break }
        const extra = i - 2
        const side = extra % 2 === 0 ? -1 : 1
        const rank = Math.floor(extra / 2) + 2
        pts.push([-rank, side]); break
      }
      case 'square':
      case 'box': {
        const fleetIndex = i + 1
        const row = Math.floor(fleetIndex / 2)
        const col = fleetIndex % 2
        pts.push([-row, col]); break
      }
      case 'echelon_left':
        pts.push([-(i + 1) * 0.7, -(i + 1) * 0.7]); break
      case 'echelon_right':
      case 'echelon':
        pts.push([-(i + 1) * 0.7, (i + 1) * 0.7]); break
      case 'wedge':
      case 'combat_spread': {
        const a = (30 + 15 * i) * Math.PI / 180, d = i + 1
        pts.push([-d * Math.cos(a), i % 2 === 0 ? -d * Math.sin(a) : d * Math.sin(a)]); break
      }
      default: pts.push([-(i + 1), 0])
    }
  }
  return pts
}



function FormationPreview({ type, wingmenCount, isRed }: { type: string; wingmenCount: number; isRed: boolean }) {

  const [expanded, setExpanded] = useState(false)

  const offsets = getFormationOffsets(type, Math.max(wingmenCount, 1))

  const all: Array<[number, number]> = [[0, 0], ...offsets]

  const typeName = FORMATION_TYPE_OPTIONS.find(o => o.value === type)?.label || type



  // 边界

  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity

  all.forEach(([x, y]) => { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y) })

  const pad = 1

  x0 -= pad; x1 += pad; y0 -= pad; y1 += pad

  const rX = x1 - x0 || 1, rY = y1 - y0 || 1



  const lc = isRed ? '#ef4444' : '#3b82f6'

  const wc = isRed ? '#fca5a5' : '#93c5fd'

  const lc2 = isRed ? '#dc2626' : '#2563eb'

  const wc2 = isRed ? '#f87171' : '#60a5fa'



  const renderSvg = (size: number, showLabels: boolean) => {

    const m = showLabels ? 16 : 4

    const px = (x: number, y: number): [number, number] => [

      m + ((y - y0) / rY) * (size - m * 2),

      m + ((x1 - x) / rX) * (size - m * 2),

    ]

    const [lcx, lcy] = px(0, 0)

    const r = showLabels ? 6 : 3

    const tr = showLabels ? 8 : 4.5

    return (

      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>

        {offsets.map(([ox, oy], i) => {

          const [wx, wy] = px(ox, oy)

          return <g key={i}>

            <line x1={lcx} y1={lcy} x2={wx} y2={wy} stroke={showLabels ? '#d1d5db' : '#e5e7eb'} strokeWidth={showLabels ? 1 : 0.8} strokeDasharray={showLabels ? '4,3' : '2,1.5'} />

            <circle cx={wx} cy={wy} r={r} fill={showLabels ? wc2 : wc} stroke="white" strokeWidth={showLabels ? 1.5 : 0.8} />

            {showLabels && <text x={wx} y={wy + r + 10} textAnchor="middle" className="text-[9px] fill-gray-400">W{i + 1}</text>}

          </g>

        })}

        <polygon points={`${lcx},${lcy - tr} ${lcx - tr * 0.78},${lcy + tr * 0.55} ${lcx + tr * 0.78},${lcy + tr * 0.55}`}

          fill={showLabels ? lc2 : lc} stroke="white" strokeWidth={showLabels ? 1.5 : 0.8} />

        {showLabels && <text x={lcx} y={lcy + tr + 14} textAnchor="middle" className="text-[10px] fill-gray-600 font-semibold">L</text>}

      </svg>

    )

  }



  return (

    <>

      <div onClick={() => setExpanded(true)}

        className="w-14 h-14 rounded-lg bg-slate-800 border border-slate-700 flex items-center justify-center shrink-0 cursor-pointer hover:border-slate-600 hover:shadow-sm transition-all"

        title="点击放大">

        {renderSvg(56, false)}

      </div>



      {expanded && (

        <div className="fixed inset-0 z-50 flex items-center justify-center p-4" onClick={() => setExpanded(false)}>

          <div className="absolute inset-0 bg-slate-900/60 backdrop-blur-sm" />

          <div className="relative bg-slate-800 rounded-2xl shadow-2xl p-6 max-w-sm w-full border border-slate-700" onClick={e => e.stopPropagation()}>

            <div className="flex items-center justify-between mb-4">

              <div>

                <h3 className="text-sm font-bold text-slate-200">{typeName}</h3>

                <p className="text-[10px] text-slate-400">{1 + wingmenCount} 机编队 · L=长机 W=僚机</p>

              </div>

              <button onClick={() => setExpanded(false)} className="p-1.5 hover:bg-slate-700 rounded-lg text-slate-400 hover:text-slate-200 transition-colors">

                <X className="w-4 h-4" />

              </button>

            </div>

            <div className="flex items-center justify-center bg-slate-900 rounded-xl border border-slate-700 p-2">

              {renderSvg(280, true)}

            </div>

            <div className="mt-3 flex items-center justify-center gap-4 text-[10px] text-slate-400">

              <span className="flex items-center gap-1.5">

                <span className="inline-block w-0 h-0 border-l-[5px] border-r-[5px] border-b-[8px] border-l-transparent border-r-transparent" style={{ borderBottomColor: lc2 }} />

                长机

              </span>

              <span className="flex items-center gap-1.5">

                <span className="inline-block w-3 h-3 rounded-full" style={{ backgroundColor: wc2 }} />

                僚机

              </span>

              <span className="text-slate-600">|</span>

              <span>前方朝上</span>

            </div>

          </div>

        </div>

      )}

    </>

  )

}

