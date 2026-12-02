/**
 * 场景编辑器统一状态管理
 * 通过 React Context 在所有 Step 组件间共享状态和操作
 */
/* eslint-disable react-refresh/only-export-components */
import { createContext, useContext, useState, useMemo, useCallback, useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import scenarioService from '@/services/scenarioService'
import equipmentService, { type AircraftOption } from '@/services/equipmentService'
import {
  type YamlConfig,
  type AircraftInfo,
  type TaskType,
  type ScenarioCategory,
  type WeaponCategory,
  type TrainingMode,
  type ControlStructure,
  type BattleMode,
  DEFAULT_YAML_CONFIG,
  ADVANCED_FEATURES_DEFAULTS,
  AIRCRAFT_MODEL_OPTIONS,
  inferTaskType,
  generateAircraftId,
  getScenarioPath,
  getTrainingMode,
  isMissileTask,
  isControlTask,
} from '@/types/scenarioConfig'
import { buildStandardAircraftOptions, getAirframeCruiseSpeedMps, resolveAirframeModel } from '@/utils/airframeUtils'
import {
  type ValidationResult,
  parseYaml,
  loadAircraftListFromConfig,
  inferScenarioSettings,
  generateYaml,
  validateStep,
  validateAll,
} from './editorUtils'

// ============================================================
//                    Context 类型
// ============================================================

export interface EditorContextValue {
  // --- 基本状态 ---
  currentStep: number
  setCurrentStep: (step: number) => void
  isLoading: boolean
  editPath: string | null

  // --- 场景配置状态---
  scenarioCategory: ScenarioCategory
  setScenarioCategory: (v: ScenarioCategory) => void
  weaponCategory: WeaponCategory
  setWeaponCategory: (v: WeaponCategory) => void
  controlStructure: ControlStructure
  setControlStructure: (v: ControlStructure) => void
  battleMode: BattleMode
  setBattleMode: (v: BattleMode) => void
  singleTaskType: TaskType
  setSingleTaskType: (v: TaskType) => void

  // --- YAML 配置 ---
  config: YamlConfig
  setConfig: (v: YamlConfig | ((prev: YamlConfig) => YamlConfig)) => void
  enableAdvancedFeatures: boolean
  setEnableAdvancedFeatures: (v: boolean) => void

  // --- 飞机 ---
  aircraftList: AircraftInfo[]
  selectedAircraftId: string | null
  setSelectedAircraftId: (id: string | null) => void
  addAircraft: (coalition: 'Red' | 'Blue') => void
  removeAircraft: (id: string) => void
  updateAircraft: (id: string, updates: Partial<AircraftInfo>) => void
  applyAircraftModelDefaults: (aircraftId: string, newModel: string) => void
  aircraftOptions: AircraftOption[]
  isLoadingOptions: boolean

  // --- 派生值 ---
  taskType: TaskType
  trainingMode: TrainingMode
  filePath: string
  needsMissileConfig: boolean
  isControlTaskType: boolean
  needsBaseline: boolean
  actualRedCount: number
  actualBlueCount: number
  expectedCounts: { red: number | null; blue: number | null; unlimited: boolean }
  defaultFileName: string
  customFileName: string
  setCustomFileName: (name: string) => void

  // --- 验证 ---
  validateCurrentStep: () => ValidationResult
  validateAllSteps: () => ValidationResult

  // --- 操作 ---
  handleNext: () => void
  handlePrevious: () => void
  generateYamlContent: () => string
  saveMutation: ReturnType<typeof useMutation<any, any, void>>
  showSaveSuccessModal: boolean
  setShowSaveSuccessModal: (v: boolean) => void
}

const EditorContext = createContext<EditorContextValue | null>(null)

export function useEditor(): EditorContextValue {
  const ctx = useContext(EditorContext)
  if (!ctx) throw new Error('useEditor must be used within EditorProvider')
  return ctx
}

function sanitizeNonFiniteNumbers(next: unknown, prev: unknown): unknown {
  if (typeof next === 'number') {
    return Number.isFinite(next) ? next : prev
  }
  if (Array.isArray(next)) {
    const prevArray = Array.isArray(prev) ? prev : []
    return next.map((item, index) => sanitizeNonFiniteNumbers(item, prevArray[index]))
  }
  if (next && typeof next === 'object') {
    const prevObj = (prev && typeof prev === 'object') ? (prev as Record<string, unknown>) : {}
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(next as Record<string, unknown>)) {
      out[k] = sanitizeNonFiniteNumbers(v, prevObj[k])
    }
    return out
  }
  return next
}

function remapFormationsAfterReindex(
  formations: YamlConfig['formations'],
  idMap: Map<string, string>,
): YamlConfig['formations'] {
  if (!formations) return formations

  const next: NonNullable<YamlConfig['formations']> = {}
  for (const [formationId, formation] of Object.entries(formations)) {
    const leader = idMap.get(formation.leader)
    if (!leader) continue

    const wingmen = Array.from(new Set(
      (formation.wingmen || [])
        .map(id => idMap.get(id))
        .filter((id): id is string => Boolean(id) && id !== leader),
    ))

    // Drop empty/invalid formations after aircraft removal and ID reindex.
    if (wingmen.length === 0) continue

    next[formationId] = { ...formation, leader, wingmen }
  }

  return Object.keys(next).length > 0 ? next : undefined
}

// ============================================================
//                    Provider
// ============================================================

export function EditorProvider({ children }: { children: React.ReactNode }) {
  const [searchParams] = useSearchParams()
  const editPath = searchParams.get('path')
  const queryClient = useQueryClient()

  // ==================== 基本状态====================
  const [currentStep, setCurrentStep] = useState(1)
  const [isLoading, setIsLoading] = useState(false)
  const [customFileName, setCustomFileNameState] = useState('')

  // ==================== 场景配置状态====================
  const [scenarioCategory, setScenarioCategory] = useState<ScenarioCategory>('custom')
  const [weaponCategory, setWeaponCategory] = useState<WeaponCategory>('ShootMissile')
  const [controlStructure, setControlStructure] = useState<ControlStructure>('hierarchical')
  const [battleMode, setBattleMode] = useState<BattleMode>('selfplay')
  const [singleTaskType, setSingleTaskType] = useState<TaskType>('heading')
  // 特殊任务类型覆盖（如 HumanSingleCombat），无法由维度组合推断时保留原始值
  const [overrideTaskType, setOverrideTaskType] = useState<TaskType | null>(null)

  const trainingMode: TrainingMode = useMemo(
    () => getTrainingMode(controlStructure, battleMode),
    [controlStructure, battleMode]
  )

  // ==================== YAML 配置 ===================
  const [config, setConfigState] = useState<YamlConfig>(() => ({
    ...DEFAULT_YAML_CONFIG,
    ...ADVANCED_FEATURES_DEFAULTS,
  }))
  const setConfig = useCallback((v: YamlConfig | ((prev: YamlConfig) => YamlConfig)) => {
    setConfigState(prev => {
      const next = typeof v === 'function'
        ? (v as (p: YamlConfig) => YamlConfig)(prev)
        : v
      return sanitizeNonFiniteNumbers(next, prev) as YamlConfig
    })
  }, [])
  const [aircraftList, setAircraftList] = useState<AircraftInfo[]>([])
  const [selectedAircraftId, setSelectedAircraftId] = useState<string | null>(null)
  const [enableAdvancedFeatures, setEnableAdvancedFeatures] = useState(true)

  // ==================== 飞机选项（后端） ====================
  const [aircraftOptions, setAircraftOptions] = useState<AircraftOption[]>([])
  const [isLoadingOptions, setIsLoadingOptions] = useState(true)

  const hasAnyAdvancedFlag = useCallback((cfg: YamlConfig): boolean => {
    return Boolean(
      cfg.enable_sensor_system ||
      cfg.enable_comm_system ||
      cfg.enable_situation_awareness ||
      cfg.enable_command_decision ||
      cfg.use_comm_obs ||
      cfg.enable_tactics_module ||
      cfg.use_formation_rewards ||
      cfg.use_mission_obs ||
      cfg.enable_path_planning ||
      cfg.enable_coordination ||
      cfg.enable_action_blender ||
      cfg.enable_hierarchy_feedback ||
      cfg.enable_decision_explainer
    )
  }, [])

  const withAdvancedDefaults = useCallback((cfg: YamlConfig): YamlConfig => {
    if (!hasAnyAdvancedFlag(cfg)) return cfg
    return {
      ...ADVANCED_FEATURES_DEFAULTS,
      ...cfg,
    } as YamlConfig
  }, [hasAnyAdvancedFlag])

  useEffect(() => {
    const loadAircraftOptions = async () => {
      setIsLoadingOptions(true)
      try {
        const data = await equipmentService.getAircraftOptions()
        setAircraftOptions(buildStandardAircraftOptions(data.items || []))
      } catch {
        setAircraftOptions(buildStandardAircraftOptions())
      } finally {
        setIsLoadingOptions(false)
      }
    }
    loadAircraftOptions()
  }, [])

  const normalizeFileName = useCallback((value: string): string => {
    const trimmed = value.trim()
    if (!trimmed) return ''
    const withoutExt = trimmed.replace(/\.ya?ml$/i, '')
    return withoutExt.replace(/[\\/:*?"<>|]/g, '_').replace(/\s+/g, '_')
  }, [])

  const setCustomFileName = useCallback((value: string) => {
    setCustomFileNameState(normalizeFileName(value))
  }, [normalizeFileName])

  useEffect(() => {
    setCustomFileNameState('')
  }, [editPath])

  // ==================== 派生值 ====================
  const taskType = useMemo(() => {
    // 特殊任务类型（如 HumanSingleCombat），优先使用原始值
    if (overrideTaskType) return overrideTaskType
    return inferTaskType(scenarioCategory, weaponCategory, controlStructure, singleTaskType)
  }, [scenarioCategory, weaponCategory, controlStructure, singleTaskType, overrideTaskType])

  const actualRedCount = useMemo(() => aircraftList.filter(a => a.coalition === 'Red').length, [aircraftList])
  const actualBlueCount = useMemo(() => aircraftList.filter(a => a.coalition === 'Blue').length, [aircraftList])

  const defaultFilePath = useMemo(() => {
    if (editPath) return editPath
    const rc = actualRedCount || (scenarioCategory === '1' ? 1 : scenarioCategory === '1v1' ? 1 : 2)
    const bc = actualBlueCount || (scenarioCategory === '1' ? 0 : scenarioCategory === '1v1' ? 1 : 2)
    return getScenarioPath(rc, bc, weaponCategory, controlStructure, battleMode, singleTaskType)
  }, [editPath, actualRedCount, actualBlueCount, scenarioCategory, weaponCategory, controlStructure, battleMode, singleTaskType])

  const defaultFileName = useMemo(() => {
    const name = defaultFilePath.split('/').pop() || ''
    return name.replace(/\.ya?ml$/i, '') || 'scenario'
  }, [defaultFilePath])

  const filePath = useMemo(() => {
    if (editPath) return editPath
    if (!customFileName) return defaultFilePath
    const safeName = normalizeFileName(customFileName)
    if (!safeName) return defaultFilePath
    const parts = defaultFilePath.split('/')
    parts[parts.length - 1] = `${safeName}.yaml`
    return parts.join('/')
  }, [editPath, customFileName, defaultFilePath, normalizeFileName])

  const needsMissileConfig = useMemo(() => isMissileTask(taskType), [taskType])
  const isControlTaskType = useMemo(() => isControlTask(taskType), [taskType])
  const needsBaseline = useMemo(() => battleMode === 'baseline', [battleMode])

  const expectedCounts = useMemo(() => {
    if (scenarioCategory === '1') return { red: 1, blue: 0, unlimited: false }
    if (scenarioCategory === '1v1') return { red: 1, blue: 1, unlimited: false }
    return { red: null, blue: null, unlimited: true }
  }, [scenarioCategory])

  useEffect(() => {
    if (editPath) return
    if (scenarioCategory === '1') {
      if (controlStructure !== 'direct') setControlStructure('direct')
      if (battleMode !== 'selfplay') setBattleMode('selfplay')
      setConfig(prev => (prev.use_baseline ? { ...prev, use_baseline: false } : prev))
      return
    }
    if (scenarioCategory === '1v1' && battleMode === 'shared') {
      setBattleMode('selfplay')
    }
  }, [scenarioCategory, battleMode, controlStructure, editPath, setBattleMode, setControlStructure, setConfig])

  useEffect(() => {
    setConfig(prev => {
      if (battleMode === 'baseline') {
        if (prev.use_baseline) return prev
        return { ...prev, use_baseline: true, baseline_type: prev.baseline_type || 'pursue' }
      }
      if (prev.use_baseline) {
        return { ...prev, use_baseline: false }
      }
      return prev
    })
  }, [battleMode, setConfig])

  // ==================== 飞机操作 ====================
  const getAircraftDefaultMissiles = useCallback((model: string): number => {
    const apiConfig = aircraftOptions.find(opt => opt.id === model || opt.model === model)
    if (apiConfig?.default_missiles !== undefined) return apiConfig.default_missiles
    return 2
  }, [aircraftOptions])

  const getAircraftDefaultMissileType = useCallback((model: string): string | undefined => {
    const apiConfig = aircraftOptions.find(opt => opt.id === model || opt.model === model)
    if (apiConfig?.default_missile_type) return apiConfig.default_missile_type
    return AIRCRAFT_MODEL_OPTIONS.find(opt => opt.value === model)?.defaultMissile
  }, [aircraftOptions])

  /** ``index`` is 1-based (first aircraft = 1); IDs are YAML-style A0100 / B0100. */
  const createDefaultAircraft = useCallback((
    coalition: 'Red' | 'Blue', index: number,
    baseLong: number, baseLat: number, model = 'fixed_wing'
  ): AircraftInfo => {
    const normalizedModel = resolveAirframeModel(model)
    const id = generateAircraftId(coalition, Math.max(0, index - 1))
    const longitudeOffset = (index - 1) * 0.01
    const latitudeOffset = coalition === 'Blue' ? 0.1 : 0
    const defaultMissiles = getAircraftDefaultMissiles(normalizedModel)
    const defaultMissileType = getAircraftDefaultMissileType(normalizedModel)

    return {
      id, name: id, coalition, model: normalizedModel,
      position: {
        longitude: baseLong + longitudeOffset,
        latitude: baseLat + latitudeOffset,
        altitude: 6096,
      },
      heading: coalition === 'Red' ? 0 : 180,
      speed: getAirframeCruiseSpeedMps(normalizedModel),
      missiles: needsMissileConfig ? defaultMissiles : 0,
      missileType: needsMissileConfig ? defaultMissileType : undefined,
    }
  }, [getAircraftDefaultMissiles, getAircraftDefaultMissileType, needsMissileConfig])

  const addAircraft = useCallback((coalition: 'Red' | 'Blue') => {
    const nextIndex = aircraftList.filter(a => a.coalition === coalition).length
    const newAc = createDefaultAircraft(coalition, nextIndex + 1, config.battle_field_center[0], config.battle_field_center[1])
    setAircraftList(prev => [...prev, newAc])
    setSelectedAircraftId(newAc.id)
  }, [aircraftList, createDefaultAircraft, config.battle_field_center])

  const removeAircraft = useCallback((id: string) => {
    const filtered = aircraftList.filter(a => a.id !== id)
    let redIdx = 0
    let blueIdx = 0
    const idMap = new Map<string, string>()

    const reindexed = filtered.map(a => {
      if (a.coalition === 'Red') {
        const newId = generateAircraftId('Red', redIdx++)
        idMap.set(a.id, newId)
        return { ...a, id: newId, name: newId }
      }
      const newId = generateAircraftId('Blue', blueIdx++)
      idMap.set(a.id, newId)
      return { ...a, id: newId, name: newId }
    })

    setAircraftList(reindexed)
    setConfig(prev => ({
      ...prev,
      formations: remapFormationsAfterReindex(prev.formations, idMap),
    }))
    setSelectedAircraftId(prev => {
      if (!prev || prev === id) return null
      return idMap.get(prev) ?? null
    })
  }, [aircraftList, setConfig])

  const updateAircraft = useCallback((id: string, updates: Partial<AircraftInfo>) => {
    setAircraftList(prev => prev.map(a => {
      if (a.id !== id) return a
      const merged = { ...a, ...updates }
      return sanitizeNonFiniteNumbers(merged, a) as AircraftInfo
    }))
  }, [])

  const applyAircraftModelDefaults = useCallback((aircraftId: string, newModel: string) => {
    const normalizedModel = resolveAirframeModel(newModel)
    const defaultMissiles = getAircraftDefaultMissiles(normalizedModel)
    const defaultMissileType = getAircraftDefaultMissileType(normalizedModel)
    const modelConfig = AIRCRAFT_MODEL_OPTIONS.find(m => m.value === normalizedModel)
    const aircraftType = modelConfig?.defaultAircraftType ?? normalizedModel
    updateAircraft(aircraftId, {
      model: normalizedModel,
      missiles: needsMissileConfig ? defaultMissiles : 0,
      missileType: needsMissileConfig ? defaultMissileType : undefined,
      missileLoadout: undefined,
      aircraftType,
    })
  }, [getAircraftDefaultMissiles, getAircraftDefaultMissileType, needsMissileConfig, updateAircraft])

  // ==================== 加载已有场景 ====================
  useEffect(() => {
    if (!editPath) return
    const load = async () => {
      setIsLoading(true)
      try {
        const data = await scenarioService.getFileContent(editPath)
        const parsed = parseYaml(data.content)
        const hydratedConfig = withAdvancedDefaults(parsed)
        setConfig(hydratedConfig)

        const aircrafts = loadAircraftListFromConfig(hydratedConfig)
        setAircraftList(aircrafts.map((aircraft) => ({
          ...aircraft,
          model: resolveAirframeModel(aircraft.model),
        })))

        const rc = aircrafts.filter(a => a.coalition === 'Red').length
        const bc = aircrafts.filter(a => a.coalition === 'Blue').length
        const settings = inferScenarioSettings(rc, bc, hydratedConfig.task, hydratedConfig.use_baseline)
        setScenarioCategory(settings.scenarioCategory)
        setWeaponCategory(settings.weaponCategory)
        setControlStructure(settings.controlStructure)
        setBattleMode(settings.battleMode)
        setSingleTaskType(settings.singleTaskType)
        setOverrideTaskType(settings.overrideTaskType)

        setEnableAdvancedFeatures(hasAnyAdvancedFlag(hydratedConfig))
        toast.success('场景加载成功', { id: 'scenario-load-success' })
      } catch (error: any) {
        toast.error('加载场景失败: ' + (error?.message || '未知错误'))
      } finally {
        setIsLoading(false)
      }
    }
    load()
  }, [editPath, hasAnyAdvancedFlag, withAdvancedDefaults, setConfig])

  // ==================== 场景类型变化时清除特殊 task 覆盖并调整飞机数量====================
  useEffect(() => {
    if (editPath) return
    // 用户主动修改了场景配置，清除特殊任务类型覆盖
    setOverrideTaskType(null)

    if (scenarioCategory !== 'custom') {
      setConfig(prev => (prev.formations ? { ...prev, formations: undefined } : prev))
    }
    if (scenarioCategory === 'custom') {
      if (aircraftList.length === 0) {
        const newList: AircraftInfo[] = []
        const bLat = config.battle_field_center[1]
        const bLon = config.battle_field_center[0]
        for (let i = 1; i <= 2; i++) newList.push(createDefaultAircraft('Red', i, bLon, bLat))
        for (let i = 1; i <= 2; i++) newList.push(createDefaultAircraft('Blue', i, bLon, bLat))
        setAircraftList(newList)
      }
      return
    }

    let targetRed = 1, targetBlue = 0
    if (scenarioCategory === '1v1') { targetRed = 1; targetBlue = 1 }

    const curRed = aircraftList.filter(a => a.coalition === 'Red').length
    const curBlue = aircraftList.filter(a => a.coalition === 'Blue').length
    if (curRed === targetRed && curBlue === targetBlue) return

    const newList: AircraftInfo[] = []
    const bLat = config.battle_field_center[1]
    const bLon = config.battle_field_center[0]
    for (let i = 1; i <= targetRed; i++) newList.push(createDefaultAircraft('Red', i, bLon, bLat))
    for (let i = 1; i <= targetBlue; i++) newList.push(createDefaultAircraft('Blue', i, bLon, bLat))
    setAircraftList(newList)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenarioCategory, editPath])

  // ==================== 验证 ====================
  const getValidateParams = useCallback(() => ({
    scenarioCategory, weaponCategory, controlStructure, battleMode, singleTaskType,
    config, aircraftList, enableAdvancedFeatures, taskType,
  }), [scenarioCategory, weaponCategory, controlStructure, battleMode, singleTaskType, config, aircraftList, enableAdvancedFeatures, taskType])

  const validateCurrentStep = useCallback((): ValidationResult => {
    return validateStep(currentStep, getValidateParams())
  }, [currentStep, getValidateParams])

  const validateAllSteps = useCallback((): ValidationResult => {
    return validateAll(getValidateParams())
  }, [getValidateParams])

  // ==================== 步骤导航 ====================
  const handleNext = useCallback(() => {
    const { isValid, errors, warnings } = validateStep(currentStep, getValidateParams())
    if (!isValid) {
      Array.from(new Set(errors)).forEach(err => {
        toast.error(err, { id: `step-${currentStep}-error-${err}` })
      })
      return
    }
    if (warnings.length > 0) {
      Array.from(new Set(warnings)).slice(0, 3).forEach(warn => {
        toast(warn, { id: `step-${currentStep}-warn-${warn}`, icon: '!', duration: 4000 })
      })
    }
    if (currentStep < 6) setCurrentStep(currentStep + 1)
  }, [currentStep, getValidateParams])

  const handlePrevious = useCallback(() => {
    if (currentStep > 1) setCurrentStep(currentStep - 1)
  }, [currentStep])

  // ==================== YAML 生成 ====================
  const generateYamlContent = useCallback((): string => {
    return generateYaml({
      aircraftList, config, taskType, weaponCategory,
      controlStructure, battleMode, enableAdvancedFeatures,
    })
  }, [aircraftList, config, taskType, weaponCategory, controlStructure, battleMode, enableAdvancedFeatures])

  // ==================== 保存 ====================
  const [showSaveSuccessModal, setShowSaveSuccessModal] = useState(false)

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!filePath) throw new Error('无法确定保存路径')
      const validation = validateAll(getValidateParams())
      if (validation.errors.length > 0) {
        throw new Error(validation.errors[0])
      }
      if (validation.warnings.length > 0) {
        validation.warnings.slice(0, 3).forEach(warn => toast(warn, { icon: '!', duration: 4000 }))
      }
      const content = generateYamlContent()
      const backendValidation = await scenarioService.validateScenario(content)
      if (!backendValidation.is_valid) {
        const msg = backendValidation.errors?.[0] || '场景校验未通过'
        throw new Error(msg)
      }
      return scenarioService.updateFileContent(filePath, content, {
        failIfExists: !editPath,
      })
    },
    onSuccess: () => {
      toast.success('场景保存成功')
      queryClient.invalidateQueries({ queryKey: ['scenario-files'] })
      queryClient.invalidateQueries({ queryKey: ['scenario-stats'] })
      setShowSaveSuccessModal(true)
    },
    onError: (error: any) => {
      toast.error('保存失败: ' + (error?.response?.data?.detail || error?.message || '未知错误'))
    },
  })

  // ==================== Context Value ====================
  const value: EditorContextValue = {
    currentStep, setCurrentStep, isLoading, editPath,
    scenarioCategory, setScenarioCategory, weaponCategory, setWeaponCategory,
    controlStructure, setControlStructure, battleMode, setBattleMode,
    singleTaskType, setSingleTaskType,
    config, setConfig, enableAdvancedFeatures, setEnableAdvancedFeatures,
    aircraftList, selectedAircraftId, setSelectedAircraftId,
    addAircraft, removeAircraft, updateAircraft, applyAircraftModelDefaults,
    aircraftOptions, isLoadingOptions,
    taskType, trainingMode, filePath, needsMissileConfig, isControlTaskType, needsBaseline,
    actualRedCount, actualBlueCount, expectedCounts,
    defaultFileName, customFileName, setCustomFileName,
    validateCurrentStep, validateAllSteps,
    handleNext, handlePrevious, generateYamlContent,
    saveMutation, showSaveSuccessModal, setShowSaveSuccessModal,
  }

  return <EditorContext.Provider value={value}>{children}</EditorContext.Provider>
}

