/**
 * 场景编辑器工具函数
 * 包含 YAML 解析、生成与校验等核心逻辑
 */
import yaml from 'js-yaml'
import { metersToFeet, feetToMeters } from '@/utils/coordinateConverter'
import {
  type YamlConfig,
  type AircraftConfig,
  type AircraftInfo,
  type TaskType,
  type ScenarioCategory,
  type WeaponCategory,
  type ControlStructure,
  type BattleMode,
  DEFAULT_YAML_CONFIG,
  mpsToFps,
  fpsToMps,
  isMissileTask,
  isControlTask,
  isMultiTask,
  isRadarGuidedMissileModel,
  getAircraftModelConfig,
  AIRCRAFT_TYPE_DEFAULTS,
} from '@/types/scenarioConfig'

// ============================================================
//                    验证结果类型
// ============================================================

export interface ValidationResult {
  isValid: boolean
  errors: string[]
  warnings: string[]
}

function shouldEmit(value: unknown): boolean {
  if (value === undefined || value === null) return false
  if (typeof value === 'number') return Number.isFinite(value)
  if (typeof value === 'string') return value.length > 0
  return Boolean(value)
}

function hasRadarGuidedMissilesConfigured(config: YamlConfig, aircraftList: AircraftInfo[]): boolean {
  const defaultModel = (config.default_missile_model || '').trim()

  return aircraftList.some(aircraft => {
    const missileLoadout = Array.isArray(aircraft.missileLoadout) ? aircraft.missileLoadout : []
    if (missileLoadout.some(model => isRadarGuidedMissileModel(model))) {
      return true
    }

    const missileCount = Number(aircraft.missiles ?? 0)
    if (!Number.isFinite(missileCount) || missileCount <= 0) {
      return false
    }

    const model = (aircraft.missileType || defaultModel || '').trim()
    return isRadarGuidedMissileModel(model)
  })
}

function shouldEnableCommSystem(config: YamlConfig): boolean {
  return Boolean(
    shouldEmit(config.enable_comm_system) ||
    shouldEmit(config.enable_command_decision) ||
    shouldEmit(config.use_comm_obs) ||
    shouldEmit(config.use_comm_filtered_obs) ||
    shouldEmit(config.use_formation_rewards)
  )
}

// ============================================================
//                    YAML 解析
// ============================================================

export function parseYaml(content: string): YamlConfig {
  try {
    const parsed = yaml.load(content) as Record<string, any> | null
    if (!parsed || typeof parsed !== 'object') {
      console.warn('YAML 解析结果为空，使用默认配置')
      return { ...DEFAULT_YAML_CONFIG }
    }

    // 将 js-yaml 解析结果合并到默认配置，缺失字段保留默认值
    const result: any = { ...DEFAULT_YAML_CONFIG }
    for (const [key, value] of Object.entries(parsed)) {
      if (value !== null && value !== undefined) {
        result[key] = value
      }
    }

    // 确保 aircraft_configs 内部 init_state 存在
    if (result.aircraft_configs && typeof result.aircraft_configs === 'object') {
      for (const [, cfg] of Object.entries(result.aircraft_configs)) {
        const acCfg = cfg as any
        if (!acCfg.init_state) {
          acCfg.init_state = {}
        }
      }
    }

    return result
  } catch (error) {
    console.error('YAML解析错:', error)
    return { ...DEFAULT_YAML_CONFIG }
  }
}

/**
 * 从 YAML 配置加载飞机列表
 */
export function loadAircraftListFromConfig(parsed: YamlConfig): AircraftInfo[] {
  return Object.entries(parsed.aircraft_configs || {}).map(([id, cfg]) => {
    const ac = cfg as AircraftConfig
    const acAny = cfg as any
    return {
      id,
      name: id,
      coalition: ac.color,
      model: ac.model,
      position: {
        longitude: ac.init_state.ic_long_gc_deg,
        latitude: ac.init_state.ic_lat_geod_deg,
        altitude: feetToMeters(ac.init_state.ic_h_sl_ft),
      },
      heading: ac.init_state.ic_psi_true_deg,
      speed: fpsToMps(ac.init_state.ic_u_fps),
      missiles: ac.missile || 0,
      aircraftType: ac.aircraft_type,
      formationRole: ac.formation_role,
      formationId: ac.formation_id,
      datalinkType: ac.datalink_type,
      autonomyLevel: ac.autonomy_level,
      maxHeadingIncrement: ac.max_heading_increment,
      maxAltitudeIncrement: ac.max_altitude_increment,
      maxVelocitiesIncrement: ac.max_velocities_u_increment,
      checkInterval: ac.check_interval,
      missileType: ac.missile_type,
      missileLoadout: ac.missile_loadout,
      cannonAmmo: ac.cannon_ammo,
      chaffCount: ac.chaff_count,
      flareCount: ac.flare_count,
      flareAdvanced: ac.flare_advanced,
      maxFuelLbs: ac.max_fuel_lbs,
      initFuelLbs: ac.init_fuel_lbs,
      initFuelFraction: ac.init_fuel_fraction ?? ac.fuel_fraction,
      radarModel: ac.radar_model,
      irstModel: ac.irst_model ?? ac.default_irst ?? acAny.default_irst,
      rwrModel: ac.rwr_model ?? ac.default_rwr ?? acAny.default_rwr,
      mawsModel: ac.maws_model ?? ac.default_maws ?? acAny.default_maws,
      eoModel: ac.eo_model ?? ac.default_eo ?? acAny.default_eo,
      assignedTask: ac.assigned_task,
    } as AircraftInfo
  })
}

/**
 * 从任务类型推断前端编辑器设置
 */
/**
 * 无法由 inferTaskType 推断出的特殊任务类型
 * 这些 task 在编辑时要保留原始值，不能覆盖
 */
const SPECIAL_TASK_TYPES: Set<string> = new Set(['HumanSingleCombat', 'HumanFreeFly'])

export function inferScenarioSettings(
  redCount: number,
  blueCount: number,
  task: TaskType,
  useBaseline?: boolean
): {
  scenarioCategory: ScenarioCategory
  weaponCategory: WeaponCategory
  controlStructure: ControlStructure
  battleMode: BattleMode
  singleTaskType: TaskType
  /** 如果 task 是特殊类型（无法由 inferTaskType 推断），则保存原始 task */
  overrideTaskType: TaskType | null
} {
  let scenarioCategory: ScenarioCategory = '1v1'
  let singleTaskType: TaskType = 'heading'
  let overrideTaskType: TaskType | null = null

  if (redCount === 1 && blueCount === 0) {
    scenarioCategory = '1'
    singleTaskType = task
  } else if (redCount === 1 && blueCount === 1) {
    scenarioCategory = '1v1'
  } else {
    scenarioCategory = 'custom'
  }

  // 特殊任务类型：无法由维度组合推断，需要保留原始值
if (SPECIAL_TASK_TYPES.has(task)) {
    overrideTaskType = task
  }

  let weaponCategory: WeaponCategory = 'NoWeapon'
  if (task.includes('shoot')) {
    weaponCategory = 'ShootMissile'
  } else if (task.includes('dodge')) {
    weaponCategory = 'DodgeMissile'
  }

  const controlStructure: ControlStructure = task.startsWith('hierarchical_') ? 'hierarchical' : 'direct'
  const battleMode: BattleMode = useBaseline ? 'baseline' : 'selfplay'

  return { scenarioCategory, weaponCategory, controlStructure, battleMode, singleTaskType, overrideTaskType }
}

// ============================================================
//                    步验证
// ============================================================

interface ValidateStepParams {
  scenarioCategory: ScenarioCategory
  weaponCategory: WeaponCategory
  controlStructure: ControlStructure
  battleMode: BattleMode
  singleTaskType: TaskType
  config: YamlConfig
  aircraftList: AircraftInfo[]
  enableAdvancedFeatures: boolean
  taskType: TaskType
}

export function validateStep(step: number, params: ValidateStepParams): ValidationResult {
  switch (step) {
    case 1: return validateStep1(params)
    case 2: return validateStep2(params)
    case 3: return validateStep3(params)
    case 4: return validateStep4(params)
    case 5: return validateStep5(params)
    case 6: return validateAll(params)
    default: return { isValid: true, errors: [], warnings: [] }
  }
}

function validateStep1(params: ValidateStepParams): ValidationResult {
  const errors: string[] = []
  const { scenarioCategory, battleMode } = params

  // Step 1 主要验证组合是否合理
  if (!scenarioCategory) {
    errors.push('请选择场景类型')
  }
  if (scenarioCategory === '1' && battleMode !== 'selfplay') {
    errors.push('单机控制任务仅支持 selfplay 模式')
  }
  if (scenarioCategory === '1v1' && battleMode === 'shared') {
    errors.push('1v1 场景不支持 shared 模式')
  }

  return { isValid: errors.length === 0, errors, warnings: [] }
}

function validateStep2(params: ValidateStepParams): ValidationResult {
  const errors: string[] = []
  const warnings: string[] = []
  const { config } = params

  if (!Number.isFinite(config.sim_freq) || config.sim_freq <= 0) {
    errors.push('仿真频率必须大于 0')
  }
  if (!Number.isFinite(config.agent_interaction_steps) || config.agent_interaction_steps <= 0) {
    errors.push('交互步数必须大于 0')
  }
  if (!Number.isFinite(config.max_steps) || config.max_steps <= 0) {
    errors.push('最大步数必须大于 0')
  } else {
    if (config.max_steps < 100) {
      warnings.push('最大步数过小（< 100），回合可能过短')
    }
    if (config.max_steps > 5000) {
      warnings.push('最大步数过大（> 5000），可能影响训练效率')
    }
  }
  const [lon, lat, alt] = config.battle_field_center
  if (!Number.isFinite(lon) || lon < -180 || lon > 180) {
    errors.push('战场中心经度必须在 -180 到 180 之间')
  }
  if (!Number.isFinite(lat) || lat < -90 || lat > 90) {
    errors.push('战场中心纬度必须在 -90 到 90 之间')
  }
  if (!Number.isFinite(alt)) {
    errors.push('战场中心高度必须为有效数字')
  }

  return { isValid: errors.length === 0, errors, warnings }
}

function validateStep3(params: ValidateStepParams): ValidationResult {
  const errors: string[] = []
  const warnings: string[] = []
  const { scenarioCategory, weaponCategory, aircraftList, taskType, enableAdvancedFeatures, config } = params
  const needsMissile = isMissileTask(taskType)
  const formations = Object.values(config.formations || {})
  const leaderIdsFromFormations = new Set(
    formations
      .map(f => f?.leader)
      .filter((id): id is string => typeof id === 'string' && id.length > 0)
  )

  const redCount = aircraftList.filter(a => a.coalition === 'Red').length
  const blueCount = aircraftList.filter(a => a.coalition === 'Blue').length

  // === 飞机数量严格约束 ===
  if (aircraftList.length === 0) {
    errors.push('请至少添加一架飞机')
  } else {
    if (scenarioCategory === '1') {
      if (redCount !== 1 || blueCount !== 0) {
        errors.push(`单机模式需要 1 架红方、0 架蓝方，当前 ${redCount} 红方 vs ${blueCount} 蓝方`)
      }
    } else if (scenarioCategory === '1v1') {
      if (redCount !== 1 || blueCount !== 1) {
        errors.push(`1v1 模式需要红蓝各 1 架，当前 ${redCount} 红方 vs ${blueCount} 蓝方`)
      }
    } else {
      if (redCount < 1 || blueCount < 1) {
        errors.push(`多机模式要求红蓝双方至少各 1 架，当前 ${redCount} 红方 vs ${blueCount} 蓝方`)
      }
      if (redCount + blueCount > 10) {
        warnings.push(`飞机总数较多（${redCount + blueCount} 架），可能影响训练效率`)
      }
    }
  }

  // === 飞机基本参数验证 ===
  aircraftList.forEach(ac => {
    if (ac.position.altitude < 500) {
      warnings.push(`飞机 ${ac.id} 初始高度过低（${Math.round(ac.position.altitude)}m），建议 > 2000m`)
    }
    if (ac.position.altitude > 25000) {
      warnings.push(`飞机 ${ac.id} 初始高度很高（${Math.round(ac.position.altitude)}m），请注意飞机性能限制`)
    }
    if (ac.speed < 100) {
      warnings.push(`飞机 ${ac.id} 初始速度过低（${Math.round(ac.speed)}m/s），建议 > 150m/s`)
    }
    if (ac.speed > 500) {
      warnings.push(`飞机 ${ac.id} 初始速度很高（${Math.round(ac.speed)}m/s），请注意超音速飞行影响`)
    }
    if (ac.heading < 0 || ac.heading >= 360) {
      warnings.push(`飞机 ${ac.id} 航向 ${ac.heading}° 不在 [0, 360) 范围内`)
    }
  })

  // === 导弹任务武器验证 ===
  if (needsMissile) {
    const redMissiles = aircraftList.filter(a => a.coalition === 'Red').reduce((sum, ac) => sum + (ac.missiles || 0), 0)
    const blueMissiles = aircraftList.filter(a => a.coalition === 'Blue').reduce((sum, ac) => sum + (ac.missiles || 0), 0)
    const totalMissiles = redMissiles + blueMissiles

    if (weaponCategory === 'ShootMissile') {
      // 射击任务：双方都应有导弹
      if (totalMissiles === 0) {
        errors.push('射击任务未配置导弹，飞机将无法发射')
      } else {
        if (redMissiles === 0) warnings.push('红方没有配置导弹，红方机将无法发射')
        if (blueMissiles === 0) warnings.push('蓝方没有配置导弹，蓝方机将无法发射')
      }
    } else if (weaponCategory === 'DodgeMissile') {
      // 躲弹任务：至少一方有导弹（常见是蓝方有弹，红方规避）
      if (totalMissiles === 0) {
        errors.push('躲弹任务未配置导弹，至少需要一方有导弹')
      }
      if (redMissiles > 0 && blueMissiles === 0) {
        warnings.push('躲弹任务仅红方有导弹，通常应由蓝方携弹以训练红方规避')
      }
    }
  }

  // === 编队角色一致性验证（多机场景 + 高级功能） ===
  if (enableAdvancedFeatures && aircraftList.length > 2) {
    const redAircrafts = aircraftList.filter(a => a.coalition === 'Red')
    const blueAircrafts = aircraftList.filter(a => a.coalition === 'Blue')

    const validateCoalitionRoles = (side: string, list: typeof aircraftList) => {
      if (list.length <= 1) return
      const sideIdSet = new Set(list.map(a => a.id))
      const sideFormations = formations.filter(f =>
        sideIdSet.has(f?.leader || '') ||
        (f?.wingmen || []).some((id: string) => sideIdSet.has(id))
      )
      const leaders = new Set([
        ...list.filter(a => a.formationRole === 'leader').map(a => a.id),
        ...sideFormations
          .map(f => f?.leader)
          .filter((id): id is string => typeof id === 'string' && sideIdSet.has(id)),
      ])
      const wingmen = new Set([
        ...list.filter(a => a.formationRole === 'wingman').map(a => a.id),
        ...sideFormations.flatMap(f => (f?.wingmen || []).filter((id: string) => sideIdSet.has(id))),
      ])
      const hasRoles = list.some(a => a.formationRole) || sideFormations.length > 0

      if (hasRoles) {
        if (leaders.size === 0) {
          warnings.push(`${side}已设置编队角色但没有长机，建议指定一架为 leader`)
        }
        if (leaders.size > 1) {
          warnings.push(`${side}有 ${leaders.size} 架长机，通常每个编队建议 1 架`)
        }
        if (leaders.size > 0 && wingmen.size === 0 && list.length > 1) {
          warnings.push(`${side}有长机但没有僚机，建议补齐编队`)
        }
      }
    }

    validateCoalitionRoles('红方', redAircrafts)
    validateCoalitionRoles('蓝方', blueAircrafts)

    // 启用编队指挥时建议至少有一架长机
    if (shouldEmit(config.enable_command_decision)) {
      const hasAnyLeader = aircraftList.some(a => a.formationRole === 'leader' || leaderIdsFromFormations.has(a.id))
      if (!hasAnyLeader) {
        warnings.push('已启用编队指挥决策但未设置长机，建议至少指定一架为 leader')
      }
    }
  }

  // 启用编队奖励时，建议至少通过 aircraft 角色或 formations 二选一完成编队定义
  if (enableAdvancedFeatures && shouldEmit(config.use_formation_rewards) && aircraftList.length > 1) {
    const hasFormations = Boolean(config.formations && Object.keys(config.formations).length > 0)
    const hasRoleConfig = aircraftList.some(a => a.formationRole === 'leader' || a.formationRole === 'wingman')
    if (!hasFormations && !hasRoleConfig) {
      warnings.push('已启用编队奖励，但未配置 formation_role/formation_id 或 formations，保存时将自动按阵营分配默认编队')
    }
  }

  // === 燃料配置一致性 ===
  if (shouldEmit(config.use_fuel_termination)) {
    const hasFuel = aircraftList.some(
      a => (a.initFuelLbs !== undefined && a.initFuelLbs > 0) || (a.initFuelFraction !== undefined && a.initFuelFraction < 1)
    )
    if (!hasFuel) {
      warnings.push('已启用燃料终止，但未配置初始燃油（lbs 或比例），终止条件可能不易触发')
    }
  }

  return { isValid: errors.length === 0, errors, warnings }
}

function validateStep4(params: ValidateStepParams): ValidationResult {
  const errors: string[] = []
  const warnings: string[] = []
  const { config, scenarioCategory, enableAdvancedFeatures, aircraftList } = params
  const hasRadarGuidedMissiles = hasRadarGuidedMissilesConfigured(config, aircraftList)
  const enable_sa = Boolean(config.enable_situation_awareness)
  const enable_cmd = Boolean(config.enable_command_decision)
  const enable_path = Boolean(config.enable_path_planning)

  if (!enableAdvancedFeatures) {
    if (hasRadarGuidedMissiles) {
      warnings.push('当前场景包含雷达制导导弹（ARH/SARH），但高级功能未启用：请开启传感器系统（雷达）')
    }
    return { isValid: true, errors, warnings }
  }

  // ===== 场景类型与编队/通信相关开关 =====
  if (scenarioCategory === '1' && (config.use_formation_rewards || config.enable_command_decision || config.use_formation_obs)) {
    warnings.push('单机场景启用编队相关能力通常无效，建议关闭')
  }
  if (scenarioCategory === '1v1' && config.use_formation_rewards) {
    warnings.push('1v1 场景启用编队奖励通常无效，编队奖励更适用于多机协同')
  }
  if (scenarioCategory === '1v1' && config.enable_command_decision) {
    warnings.push('1v1 场景无需编队指挥决策，功能面向多机编队')
  }
  if (scenarioCategory === '1' && config.use_comm_obs) {
    warnings.push('单机控制任务通常不需要通信观测')
  }
  if (config.enable_situation_awareness && !config.enable_sensor_system) {
    warnings.push('已启用态势感知但未启用传感器系统，建议同时启用')
  }
  if (config.use_tactical_obs && !enable_sa) {
    warnings.push('use_tactical_obs=true 但 enable_situation_awareness=false，战术观测将退化为简化信息')
  }
  if (config.use_situation_obs && !enable_sa) {
    warnings.push('use_situation_obs=true 但 enable_situation_awareness=false，态势观测可能为空')
  }
  if (config.use_mission_obs && !enable_cmd) {
    warnings.push('use_mission_obs=true 但 enable_command_decision=false，任务观测可能为空')
  }
  if (config.use_path_obs && !enable_path) {
    warnings.push('use_path_obs=true 但 enable_path_planning=false，路径观测可能为空')
  }
  if (config.use_comm_filtered_obs && !config.use_comm_obs) {
    warnings.push('已启用通信过滤；建议同时启用“通信(+6维)”以让策略显式感知数据链状态')
  }
  if (config.use_formation_rewards && !config.use_formation_obs) {
    warnings.push('use_formation_rewards=true 但 use_formation_obs=false，编队奖励效果可能受限')
  }
  if (config.use_formation_rewards && !config.use_comm_obs) {
    warnings.push('use_formation_rewards=true 但 use_comm_obs=false，编队奖励效果可能受限')
  }
  if (hasRadarGuidedMissiles && !config.enable_sensor_system) {
    warnings.push('当前场景包含雷达制导导弹（ARH/SARH），但未开启传感器系统（雷达）')
  }

  // ===== 传感器系统 =====
  if (shouldEmit(config.enable_sensor_system)) {
    const radarRange = config.radar_detection_range ?? 80000
    const azFov = config.radar_azimuth_fov ?? 120
    const elFov = config.radar_elevation_fov ?? 60

    if (!Number.isFinite(radarRange) || radarRange <= 0) {
      errors.push('雷达探测距离必须为大于 0 的有效数字')
    }
    if (!Number.isFinite(azFov) || azFov <= 0 || azFov > 360) {
      errors.push('雷达方位视场角必须在 (0, 360] 范围内')
    }
    if (!Number.isFinite(elFov) || elFov <= 0 || elFov > 180) {
      errors.push('雷达俯仰视场角必须在 (0, 180] 范围内')
    }
  }

  // ===== 态势感知 =====
  if (shouldEmit(config.enable_situation_awareness)) {
    const situationUpdateInterval = config.situation_update_interval ?? 0.5
    const situationMaxTargets = config.situation_max_targets ?? 8
    if (!Number.isFinite(situationUpdateInterval) || situationUpdateInterval <= 0) {
      errors.push('态势感知更新间隔必须大于 0')
    }
    if (!Number.isFinite(situationMaxTargets) || situationMaxTargets < 1) {
      errors.push('态势感知最大目标数必须大于等于 1')
    }

    const critical = config.threat_critical_distance
    const high = config.threat_high_distance
    const max = config.threat_max_distance
    if (
      Number.isFinite(critical ?? NaN) &&
      Number.isFinite(high ?? NaN) &&
      Number.isFinite(max ?? NaN) &&
      !((critical as number) < (high as number) && (high as number) < (max as number))
    ) {
      warnings.push('威胁距离建议满足：critical < high < max')
    }
  }

  // ===== 编队指挥 =====
  if (shouldEmit(config.enable_command_decision)) {
    const commandDecisionInterval = config.command_decision_interval ?? 1.0
    const commandAssignMinThreat = config.command_assign_min_threat ?? 0.3
    if (!Number.isFinite(commandDecisionInterval) || commandDecisionInterval <= 0) {
      errors.push('编队指挥决策间隔必须大于 0')
    }
    if (
      !Number.isFinite(commandAssignMinThreat) ||
      commandAssignMinThreat < 0 ||
      commandAssignMinThreat > 1
    ) {
      errors.push('最小威胁分配阈值必须在 [0, 1] 范围内')
    }
    if (!config.use_formation_obs) {
      warnings.push('已启用编队指挥但未启用编队观测，效果可能受限')
    }
  }

  // ===== 任务规划 =====
  if (shouldEmit(config.use_mission_obs)) {
    const taskMaxAssignments = config.task_allocator_max_assignments ?? 4
    const taskMinScore = config.task_allocator_min_score ?? 0.2
    if (!Number.isFinite(taskMaxAssignments) || taskMaxAssignments < 1) {
      errors.push('任务规划最大分配数必须大于等于 1')
    }
    if (
      !Number.isFinite(taskMinScore) ||
      taskMinScore < 0 ||
      taskMinScore > 1
    ) {
      errors.push('任务规划最小分数阈值必须在 [0, 1] 范围内')
    }
    if (!['GREEDY', 'HUNGARIAN', 'AUCTION'].includes(config.task_allocator_method || 'HUNGARIAN')) {
      warnings.push('任务规划分配算法建议使用 GREEDY / HUNGARIAN / AUCTION')
    }
  }

  // ===== 路径规划 =====
  if (shouldEmit(config.enable_path_planning)) {
    const replanInterval = config.path_replan_interval ?? 5.0
    const gridResolution = config.path_grid_resolution ?? 2000
    const threatMargin = config.path_threat_margin ?? 1000

    if (!Number.isFinite(replanInterval) || replanInterval <= 0) {
      errors.push('路径重规划间隔必须大于 0')
    }
    if (!Number.isFinite(gridResolution) || gridResolution <= 0) {
      errors.push('路径网格分辨率必须大于 0')
    }
    if (!Number.isFinite(threatMargin) || threatMargin < 0) {
      errors.push('路径威胁裕度必须大于等于 0')
    }
    if (
      config.path_planning_mode === 'terrain_following' &&
      Number.isFinite(config.terrain_following_altitude ?? NaN) &&
      Number.isFinite(config.terrain_max_altitude ?? NaN) &&
      (config.terrain_following_altitude as number) > (config.terrain_max_altitude as number)
    ) {
      warnings.push('地形跟随高度大于地形最大高度，建议调整')
    }
  }

  // ===== 全局协调 =====
  if (shouldEmit(config.enable_coordination)) {
    const collisionDistance = config.collision_distance ?? 500
    const maxAircraftPerTarget = config.max_aircraft_per_target ?? 2
    if (!Number.isFinite(collisionDistance) || collisionDistance <= 0) {
      errors.push('碰撞检测距离必须大于 0')
    }
    if (!Number.isFinite(maxAircraftPerTarget) || maxAircraftPerTarget < 1) {
      errors.push('每目标最大飞机数必须大于等于 1')
    }
  }

  // ===== 动作融合 =====
  if (shouldEmit(config.enable_action_blender)) {
    const actionHighLevelWeight = config.action_high_level_weight ?? 0.7
    const actionTransitionDuration = config.action_transition_duration ?? 1.0
    if (
      !Number.isFinite(actionHighLevelWeight) ||
      actionHighLevelWeight < 0 ||
      actionHighLevelWeight > 1
    ) {
      errors.push('动作融合高层权重必须在 [0, 1] 范围内')
    }
    if (!Number.isFinite(actionTransitionDuration) || actionTransitionDuration < 0) {
      errors.push('动作融合过渡时长必须大于等于 0')
    }
  }

  // ===== 决策解释 / Shapley =====
  if (shouldEmit(config.enable_decision_explainer)) {
    const explanationLevel = config.explanation_level ?? 1
    const maxExplanationHistory = config.max_explanation_history ?? 50
    if (
      !Number.isFinite(explanationLevel) ||
      ![0, 1, 2].includes(explanationLevel as number)
    ) {
      warnings.push('解释等级建议使用 0/1/2')
    }
    if (!Number.isFinite(maxExplanationHistory) || maxExplanationHistory < 1) {
      errors.push('解释历史长度必须大于等于 1')
    }

    if (shouldEmit(config.enable_shapley_analysis)) {
      const shapleyNumSamples = config.shapley_num_samples ?? 100
      const shapleyObsDim = config.shapley_obs_dim ?? 21
      if (!Number.isFinite(shapleyNumSamples) || shapleyNumSamples < 1) {
        errors.push('Shapley 采样次数必须大于等于 1')
      }
      if (!Number.isFinite(shapleyObsDim) || shapleyObsDim < 1) {
        errors.push('Shapley 观测维度必须大于等于 1')
      }
    }
  }

  return { isValid: errors.length === 0, errors, warnings }
}

function validateStep5(params: ValidateStepParams): ValidationResult {
  const errors: string[] = []
  const warnings: string[] = []
  const { config, taskType } = params
  const isControl = isControlTask(taskType)
  const needsMissile = isMissileTask(taskType)

  if (!isControl && config.AltitudeReward_safe_altitude && config.AltitudeReward_danger_altitude) {
    if (config.AltitudeReward_safe_altitude <= config.AltitudeReward_danger_altitude) {
      warnings.push('安全高度应大于危险高度')
    }
  }

  if (needsMissile) {
    const maxAttackAngle = config.max_attack_angle
    const maxAttackDistance = config.max_attack_distance
    const minAttackInterval = config.min_attack_interval

    if (!Number.isFinite(maxAttackAngle ?? NaN) || maxAttackAngle === undefined) {
      errors.push('最大攻击角必须为有效数字')
    } else if (maxAttackAngle <= 0 || maxAttackAngle > 180) {
      errors.push('最大攻击角必须在 0 到 180 之间')
    }

    if (!Number.isFinite(maxAttackDistance ?? NaN) || maxAttackDistance === undefined) {
      errors.push('最大攻击距离必须为有效数字')
    } else if (maxAttackDistance <= 0) {
      errors.push('最大攻击距离必须大于 0')
    }

    if (!Number.isFinite(minAttackInterval ?? NaN) || minAttackInterval === undefined) {
      errors.push('最小攻击间隔必须为有效数字')
    } else if (minAttackInterval < 0) {
      errors.push('最小攻击间隔不能小于 0')
    } else if (minAttackInterval < 10) {
      warnings.push('最小攻击间隔过小，可能导致连续发射')
    }
  }

  return { isValid: errors.length === 0, errors, warnings }
}

function collectNonFiniteNumbers(value: unknown, path: string, issues: string[], max = 8) {
  if (issues.length >= max) return
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) {
      issues.push(path)
    }
    return
  }
  if (Array.isArray(value)) {
    value.forEach((item, index) => collectNonFiniteNumbers(item, `${path}[${index}]`, issues, max))
    return
  }
  if (value && typeof value === 'object') {
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      collectNonFiniteNumbers(v, `${path}.${k}`, issues, max)
      if (issues.length >= max) break
    }
  }
}

export function validateAll(params: ValidateStepParams): ValidationResult {
  const allErrors: string[] = []
  const allWarnings: string[] = []

  for (let step = 1; step <= 5; step++) {
    const result = validateStep(step, params)
    allErrors.push(...result.errors)
    allWarnings.push(...result.warnings)
  }

  const { config, scenarioCategory, enableAdvancedFeatures, battleMode, weaponCategory, controlStructure, taskType } = params

  const nonFiniteIssues: string[] = []
  collectNonFiniteNumbers(config, 'config', nonFiniteIssues)
  collectNonFiniteNumbers(params.aircraftList, 'aircraftList', nonFiniteIssues)
  if (nonFiniteIssues.length > 0) {
    allErrors.push(`存在无效数（NaN/Infinity）：${nonFiniteIssues.join(', ')}`)
  }

  // === 高级功能与场景类型交叉校验 ===
  if (enableAdvancedFeatures) {
    // 1v1 场景不应启用编队相关功能
    if (scenarioCategory === '1v1') {
      if (shouldEmit(config.use_formation_rewards)) {
        allWarnings.push('1v1 场景启用编队奖励通常无效，编队奖励更适用于多机协同')
      }
      if (shouldEmit(config.enable_command_decision)) {
        allWarnings.push('1v1 场景无需编队指挥决策，功能面向多机编队')
      }
      if (shouldEmit(config.use_formation_obs)) {
        allWarnings.push('1v1 场景启用编队观测意义不大')
      }
    }

    // 传感器系统参数合理性
    if (shouldEmit(config.enable_sensor_system)) {
      if (config.radar_detection_range && config.radar_detection_range < 10000) {
        allWarnings.push('雷达探测距离过短（< 10km），可能影响态势感知')
      }
      if (config.radar_azimuth_fov && config.radar_azimuth_fov > 360) {
        allWarnings.push('雷达方位角超出 360 度，请检查配置')
      }
    }

    // 态势感知依赖传感器
    if (config.enable_situation_awareness && !config.enable_sensor_system) {
      allWarnings.push('已启用态势感知但未启用传感器系统，建议同时启用以获得更真实观测')
    }

    // 战术库依赖态势感知
    if (config.enable_tactics_module && !config.enable_situation_awareness) {
      allWarnings.push('已启用战术模块但未启用态势感知，战术推荐效果可能受限')
    }

    // 通信观测在单机无意义
    if (config.use_comm_obs && scenarioCategory === '1') {
      allWarnings.push('单机控制任务通常不需要通信观测')
    }
  }

  // === 对战模式与基线配置一致性 ===
  if (battleMode === 'baseline' && !config.use_baseline) {
    allErrors.push('battleMode 为 baseline 时必须启用基线智能体')
  }
  if (battleMode !== 'baseline' && config.use_baseline) {
    allErrors.push('已启用基线智能体，但 battleMode 不是 baseline，请调整其一')
  }

  // === 控制结构与任务类型一致性 ===
  if (controlStructure === 'hierarchical' && isControlTask(taskType)) {
    allWarnings.push('单机控制任务通常使用直接控制，分层控制更适合作战场景')
  }

  // === 武器配置与时长一致性 ===
  if (weaponCategory === 'DodgeMissile' && config.max_steps && config.max_steps < 200) {
    allWarnings.push('躲弹任务步数过短（< 200），可能来不及展开规避机动')
  }

  // === 燃料终止参数一致性 ===
  if (shouldEmit(config.use_fuel_termination)) {
    const ft = config.fuel_threshold ?? 0.05
    const lfw = config.low_fuel_warning_threshold ?? 0.2
    const cft = config.critical_fuel_threshold ?? 0.1
    if (ft >= cft) {
      allWarnings.push('燃料耗尽阈值应小于危险阈值')
    }
    if (cft >= lfw) {
      allWarnings.push('危险燃料阈值应小于低燃油告警阈值')
    }
  }

  // === 奖励配置一致性 ===
  if (!isControlTask(taskType)) {
    if (config.AltitudeReward_safe_altitude && config.AltitudeReward_danger_altitude) {
      if (config.AltitudeReward_safe_altitude <= config.AltitudeReward_danger_altitude) {
        allWarnings.push('安全高度应大于危险高度（单位 km）')
      }
    }
  }

  const dedupedErrors = Array.from(new Set(allErrors))
  const dedupedWarnings = Array.from(new Set(allWarnings))
  return { isValid: dedupedErrors.length === 0, errors: dedupedErrors, warnings: dedupedWarnings }
}

// ============================================================
//                    YAML 生成
// ============================================================

interface GenerateYamlParams {
  aircraftList: AircraftInfo[]
  config: YamlConfig
  taskType: TaskType
  weaponCategory: WeaponCategory
  controlStructure: ControlStructure
  battleMode: BattleMode
  enableAdvancedFeatures: boolean
}

export function generateYaml(params: GenerateYamlParams): string {
  const {
    aircraftList, config, taskType, weaponCategory,
    controlStructure, battleMode, enableAdvancedFeatures,
  } = params

  const needsMissile = isMissileTask(taskType)
  const isControl = isControlTask(taskType)
  const needsBaseline = battleMode === 'baseline'
  const enableCommSystem = enableAdvancedFeatures && shouldEnableCommSystem(config)
  const emitSensorModelOverrides = enableAdvancedFeatures && shouldEmit(config.enable_sensor_system)

  // 构建飞机配置
  const aircraftConfigs: Record<string, AircraftConfig> = {}
  const shouldAutoAssignFormation = Boolean(
    enableAdvancedFeatures &&
    shouldEmit(config.use_formation_rewards) &&
    (!config.formations || Object.keys(config.formations).length === 0)
  )
  const sideOrderCounter: Record<'Red' | 'Blue', number> = { Red: 0, Blue: 0 }
  aircraftList.forEach(ac => {
    const modelDefaults = getAircraftModelConfig(ac.model)
    const inferredAircraftType = ac.aircraftType || modelDefaults?.defaultAircraftType || 'fixed_wing'
    const typeDefaults = AIRCRAFT_TYPE_DEFAULTS[inferredAircraftType] ?? AIRCRAFT_TYPE_DEFAULTS.fixed_wing

    sideOrderCounter[ac.coalition] += 1
    const sideOrder = sideOrderCounter[ac.coalition]
    const normalizedRole =
      ac.formationRole && ac.formationRole !== 'free' ? ac.formationRole : undefined
    const inferredRole = shouldAutoAssignFormation
      ? (sideOrder === 1 ? 'leader' : 'wingman')
      : undefined
    const inferredFormationId = shouldAutoAssignFormation
      ? (ac.coalition === 'Red' ? 'red_a' : 'blue_a')
      : undefined
    const effectiveFormationRole = normalizedRole ?? inferredRole
    const effectiveFormationId = ac.formationId || inferredFormationId

    const cfg: AircraftConfig = {
      color: ac.coalition,
      model: ac.model,
      init_state: {
        ic_long_gc_deg: ac.position.longitude,
        ic_lat_geod_deg: ac.position.latitude,
        ic_h_sl_ft: Math.round(metersToFeet(ac.position.altitude)),
        ic_psi_true_deg: ac.heading,
        ic_u_fps: Math.round(mpsToFps(ac.speed)),
      },
    }

    if (ac.missiles > 0) cfg.missile = ac.missiles

    // 单机控制任务专用
    if (isControl) {
      if (ac.maxHeadingIncrement !== undefined) cfg.max_heading_increment = ac.maxHeadingIncrement
      if (ac.maxAltitudeIncrement !== undefined) cfg.max_altitude_increment = ac.maxAltitudeIncrement
      if (ac.maxVelocitiesIncrement !== undefined) cfg.max_velocities_u_increment = ac.maxVelocitiesIncrement
      if (ac.checkInterval !== undefined) cfg.check_interval = ac.checkInterval
    }

    // 高级配置
    if (enableAdvancedFeatures) {
      cfg.aircraft_type = inferredAircraftType
      if (effectiveFormationRole) cfg.formation_role = effectiveFormationRole
      if (effectiveFormationId) cfg.formation_id = effectiveFormationId
      cfg.datalink_type = ac.datalinkType || typeDefaults.datalinkType
      cfg.autonomy_level = ac.autonomyLevel ?? typeDefaults.autonomyLevel
    }

    // 装备覆盖配置
    if (needsMissile) {
      const rawMissileCount = Number(ac.missiles ?? 0)
      const missileCount = Number.isFinite(rawMissileCount) ? Math.max(0, Math.trunc(rawMissileCount)) : 0
      const preferredMissileModel = (
        ac.missileType ||
        modelDefaults?.defaultMissile ||
        config.default_missile_model ||
        DEFAULT_YAML_CONFIG.default_missile_model ||
        'AIM-120C'
      ).trim()
      const explicitLoadout = Array.isArray(ac.missileLoadout)
        ? ac.missileLoadout.map(model => String(model || '').trim()).filter(model => model.length > 0)
        : []

      let normalizedLoadout = explicitLoadout.length > 0
        ? [...explicitLoadout]
        : (missileCount > 0 ? Array(missileCount).fill(preferredMissileModel) : [])

      if (missileCount > 0) {
        if (normalizedLoadout.length > missileCount) {
          normalizedLoadout = normalizedLoadout.slice(0, missileCount)
        } else if (normalizedLoadout.length < missileCount) {
          const fillModel = normalizedLoadout[normalizedLoadout.length - 1] || preferredMissileModel
          normalizedLoadout = [...normalizedLoadout, ...Array(missileCount - normalizedLoadout.length).fill(fillModel)]
        }
      }

      cfg.missile = missileCount
      if (missileCount > 0) {
        cfg.missile_loadout = normalizedLoadout
        const isUniformLoadout = normalizedLoadout.every(model => model === normalizedLoadout[0])
        cfg.missile_type = ac.missileType || (isUniformLoadout ? normalizedLoadout[0] : undefined)
      }
      cfg.cannon_ammo = ac.cannonAmmo ?? modelDefaults?.maxCannonAmmo
      cfg.chaff_count = ac.chaffCount ?? modelDefaults?.maxChaff
      cfg.flare_count = ac.flareCount ?? modelDefaults?.maxFlare
      cfg.flare_advanced = ac.flareAdvanced ?? false
      cfg.init_fuel_fraction = ac.initFuelFraction ?? 1.0
    }

    if (ac.maxFuelLbs !== undefined && ac.maxFuelLbs > 0) cfg.max_fuel_lbs = ac.maxFuelLbs
    if (ac.initFuelLbs !== undefined && ac.initFuelLbs > 0) cfg.init_fuel_lbs = ac.initFuelLbs
    if (ac.initFuelFraction !== undefined && ac.initFuelFraction < 1) cfg.init_fuel_fraction = ac.initFuelFraction

    if (emitSensorModelOverrides) {
      const resolvedRadarModel = ac.radarModel || modelDefaults?.defaultRadar
      const resolvedIrstModel = ac.irstModel || modelDefaults?.defaultIrst
      const resolvedRwrModel = ac.rwrModel || modelDefaults?.defaultRwr
      const resolvedMawsModel = ac.mawsModel || modelDefaults?.defaultMaws
      if (resolvedRadarModel) cfg.radar_model = resolvedRadarModel
      if (resolvedIrstModel) cfg.irst_model = resolvedIrstModel
      if (resolvedRwrModel) cfg.rwr_model = resolvedRwrModel
      if (resolvedMawsModel) cfg.maws_model = resolvedMawsModel
      if (ac.eoModel) cfg.eo_model = ac.eoModel
    }
    if (enableAdvancedFeatures && ac.assignedTask) cfg.assigned_task = ac.assignedTask

    aircraftConfigs[ac.id] = cfg
  })

  // 生成头部
  const redCount = aircraftList.filter(a => a.coalition === 'Red').length
  const blueCount = aircraftList.filter(a => a.coalition === 'Blue').length
  const weaponDesc = weaponCategory === 'ShootMissile' ? '导弹' : weaponCategory === 'DodgeMissile' ? '躲弹' : '无武器'
  const scenarioDesc = redCount === 1 && blueCount === 0
    ? '单机控制任务'
    : `${redCount}v${blueCount} ${weaponDesc}${controlStructure === 'hierarchical' ? '分层控制' : '直接控制'}`

  let yaml = '# ============================================================\n'
  yaml += `#  ${scenarioDesc} - ${battleMode === 'selfplay' ? 'selfplay' : battleMode === 'baseline' ? 'baseline' : 'shared'}\n`
  yaml += '# ============================================================\n\n'

  yaml += '# 任务类型\n'
  yaml += `task: ${taskType}\n\n`

  yaml += '# ==================== 仿真参数 ====================\n'
  yaml += `sim_freq: ${config.sim_freq}                    # 仿真频率 (Hz)\n`
  yaml += `agent_interaction_steps: ${config.agent_interaction_steps}     # interaction steps\n`
  yaml += `max_steps: ${config.max_steps}                 # episode ~${Math.round(config.max_steps * config.agent_interaction_steps / config.sim_freq)}s\n\n`

  yaml += '# ==================== 终止条件 ====================\n'
  yaml += `altitude_limit: ${config.altitude_limit}            # 最低高度限制 (m)\n`
  yaml += `acceleration_limit_x: ${config.acceleration_limit_x}      # 最大加速度限制 (G)\n`
  yaml += `acceleration_limit_y: ${config.acceleration_limit_y}\n`
  yaml += `acceleration_limit_z: ${config.acceleration_limit_z}\n`
  if (shouldEmit(config.use_aircraft_g_limits)) yaml += `use_aircraft_g_limits: true     # 使用飞机配置的过载限制\n`

  if (shouldEmit(config.use_fuel_termination)) {
    yaml += '\n# ----- 燃料终止条件 -----\n'
    yaml += `use_fuel_termination: true\n`
    if (shouldEmit(config.fuel_threshold)) yaml += `fuel_threshold: ${config.fuel_threshold}\n`
    if (shouldEmit(config.fuel_exhausted_penalty)) yaml += `fuel_exhausted_penalty: true\n`
    if (shouldEmit(config.low_fuel_warning_threshold)) yaml += `low_fuel_warning_threshold: ${config.low_fuel_warning_threshold}\n`
    if (shouldEmit(config.critical_fuel_threshold)) yaml += `critical_fuel_threshold: ${config.critical_fuel_threshold}\n`
  }

  const [defaultLon, defaultLat, defaultAlt] = DEFAULT_YAML_CONFIG.battle_field_center
  const [centerLon, centerLat, centerAlt] = config.battle_field_center
  const safeLon = Number.isFinite(centerLon) ? centerLon : defaultLon
  const safeLat = Number.isFinite(centerLat) ? centerLat : defaultLat
  const safeAlt = Number.isFinite(centerAlt) ? centerAlt : defaultAlt

  yaml += '\n# ==================== 战场设置 ====================\n'
  yaml += `battle_field_center: [${safeLon}, ${safeLat}, ${safeAlt}]  # (经度, 纬度, 高度)\n`

  // 武器参数
  if (needsMissile) {
    const maxAttackAngle = Number.isFinite(config.max_attack_angle) ? config.max_attack_angle : 45
    const maxAttackDistance = Number.isFinite(config.max_attack_distance) ? config.max_attack_distance : 14000
    const minAttackInterval = Number.isFinite(config.min_attack_interval) ? config.min_attack_interval : 125

    yaml += '\n# ==================== 武器参数 ====================\n'
    yaml += `max_attack_angle: ${maxAttackAngle}            # degrees\n`
    yaml += `max_attack_distance: ${maxAttackDistance}      # meters\n`
    yaml += `min_attack_interval: ${minAttackInterval}        # steps\n`
    if (shouldEmit(config.default_missile_model)) yaml += `default_missile_model: "${config.default_missile_model}"  # 默认导弹型号\n`

    if (config.use_countermeasures || config.use_artillery) {
      yaml += '\n# ----- countermeasure and artillery -----\n'
      if (shouldEmit(config.use_countermeasures)) yaml += `use_countermeasures: true\n`
      if (shouldEmit(config.use_artillery)) yaml += `use_artillery: true\n`
      if (shouldEmit(config.chaff_release_count)) yaml += `chaff_release_count: ${config.chaff_release_count}\n`
      if (shouldEmit(config.flare_release_count)) yaml += `flare_release_count: ${config.flare_release_count}\n`
      if (shouldEmit(config.cannon_ammo_per_step)) yaml += `cannon_ammo_per_step: ${config.cannon_ammo_per_step}\n`
    }
  }

  // 基线配置
  if (needsBaseline && config.use_baseline) {
    yaml += '\n# ==================== 基线智能体配置 ====================\n'
    yaml += `use_baseline: true\n`
    yaml += `baseline_type: ${config.baseline_type || 'pursue'}\n`
  }

  // 飞机配置
  yaml += '\n# ==================== 飞机配置 ====================\n'
  yaml += 'aircraft_configs: {\n'

  const entries = Object.entries(aircraftConfigs)
  entries.forEach(([id, cfg], index) => {
    const coalition = cfg.color === 'Red' ? '红方' : '蓝方'
    yaml += `  # ${coalition}飞机\n`
    yaml += `  ${id}: {\n`
    yaml += `    color: ${cfg.color},\n`
    yaml += `    model: ${cfg.model},\n`

    if (enableAdvancedFeatures) {
      yaml += `    aircraft_type: ${cfg.aircraft_type},\n`
      if (cfg.formation_role) yaml += `    formation_role: ${cfg.formation_role},\n`
      if (cfg.formation_id) yaml += `    formation_id: "${cfg.formation_id}",\n`
      yaml += `    datalink_type: ${cfg.datalink_type},\n`
      yaml += `    autonomy_level: ${cfg.autonomy_level},\n`
    }

    if (isControl) {
      if (cfg.max_heading_increment !== undefined) yaml += `    max_heading_increment: ${cfg.max_heading_increment},       # degree\n`
      if (cfg.max_altitude_increment !== undefined) yaml += `    max_altitude_increment: ${cfg.max_altitude_increment},     # feet\n`
      if (cfg.max_velocities_u_increment !== undefined) yaml += `    max_velocities_u_increment: ${cfg.max_velocities_u_increment},  # meter\n`
      if (cfg.check_interval !== undefined) yaml += `    check_interval: ${cfg.check_interval},               # second\n`
    }

    yaml += `    init_state: {\n`
    yaml += `      ic_long_gc_deg: ${cfg.init_state.ic_long_gc_deg},\n`
    yaml += `      ic_lat_geod_deg: ${cfg.init_state.ic_lat_geod_deg},\n`
    yaml += `      ic_h_sl_ft: ${cfg.init_state.ic_h_sl_ft},\n`
    yaml += `      ic_psi_true_deg: ${cfg.init_state.ic_psi_true_deg},\n`
    yaml += `      ic_u_fps: ${cfg.init_state.ic_u_fps},\n`
    yaml += `    },\n`

    if (cfg.missile && cfg.missile > 0) yaml += `    missile: ${cfg.missile},\n`

    if (cfg.missile_type) yaml += `    missile_type: "${cfg.missile_type}",  # 覆盖默认导弹型号\n`
    if (cfg.missile_loadout && cfg.missile_loadout.length > 0) yaml += `    missile_loadout: [${cfg.missile_loadout.map(m => `"${m}"`).join(', ')}],\n`
    if (cfg.cannon_ammo !== undefined) yaml += `    cannon_ammo: ${cfg.cannon_ammo},\n`
    if (cfg.chaff_count !== undefined) yaml += `    chaff_count: ${cfg.chaff_count},\n`
    if (cfg.flare_count !== undefined) yaml += `    flare_count: ${cfg.flare_count},\n`
    if (cfg.flare_advanced !== undefined) yaml += `    flare_advanced: ${cfg.flare_advanced},  # ${cfg.flare_advanced ? 'MJU-10/B advanced' : 'MJU-7/B standard'}\n`
    if (cfg.max_fuel_lbs !== undefined) yaml += `    max_fuel_lbs: ${cfg.max_fuel_lbs},\n`
    if (cfg.init_fuel_lbs !== undefined) yaml += `    init_fuel_lbs: ${cfg.init_fuel_lbs},\n`
    if (cfg.init_fuel_fraction !== undefined) yaml += `    init_fuel_fraction: ${cfg.init_fuel_fraction},\n`
    if (emitSensorModelOverrides) {
      if (cfg.radar_model) yaml += `    radar_model: "${cfg.radar_model}",\n`
      if (cfg.irst_model) yaml += `    irst_model: "${cfg.irst_model}",\n`
      if (cfg.rwr_model) yaml += `    rwr_model: "${cfg.rwr_model}",\n`
      if (cfg.maws_model) yaml += `    maws_model: "${cfg.maws_model}",\n`
      if (cfg.eo_model) yaml += `    eo_model: "${cfg.eo_model}",\n`
    }
    if (enableAdvancedFeatures && cfg.assigned_task) yaml += `    assigned_task: "${cfg.assigned_task}",\n`

    yaml += `  }${index < entries.length - 1 ? ',' : ''}\n`
  })

  yaml += '}\n'

  // 编队配置（如有）
  if (enableAdvancedFeatures && config.formations && Object.keys(config.formations).length > 0) {
    yaml += '\n# ==================== 编队配置 ====================\n'
    yaml += 'formations: {\n'
    const fEntries = Object.entries(config.formations)
    fEntries.forEach(([fid, formation], fIndex) => {
      yaml += `  ${fid}: {\n`
      yaml += `    leader: ${formation.leader},\n`
      if (formation.wingmen && formation.wingmen.length > 0) {
        yaml += `    wingmen: [${formation.wingmen.join(', ')}],\n`
      }
      yaml += `    formation_type: ${formation.formation_type},\n`
      yaml += `    spacing: ${formation.spacing},\n`
      yaml += `  }${fIndex < fEntries.length - 1 ? ',' : ''}\n`
    })
    yaml += '}\n'
  }

  // 奖励配置
  yaml += '\n# ==================== 奖励配置 ====================\n'

  // 动态奖励权重
  if (enableAdvancedFeatures && shouldEmit(config.enable_adaptive_reward_weights)) {
    yaml += '\n# ----- 动态奖励权重（态势感知自适应） -----\n'
    yaml += `enable_adaptive_reward_weights: true\n`
    yaml += `adaptive_reward_mode: ${config.adaptive_reward_mode || 'situation'}\n`
    yaml += `adaptive_reward_strength: ${config.adaptive_reward_strength ?? 0.5}\n`
    yaml += `adaptive_reward_update_interval: ${config.adaptive_reward_update_interval ?? 5}\n`
  }

  if (!isControl) {
    yaml += '\n# ----- 核心奖励 -----\n'
    yaml += `PostureReward_scale: ${config.PostureReward_scale ?? 15.0}           # 姿态奖励\n`
    yaml += `PostureReward_potential: ${config.PostureReward_potential ?? true}\n`
    yaml += `PostureReward_orientation_version: ${config.PostureReward_orientation_version || 'v2'}\n`
    yaml += `PostureReward_range_version: ${config.PostureReward_range_version || 'v3'}\n`
    if (config.PostureReward_target_dist !== undefined) yaml += `PostureReward_target_dist: ${config.PostureReward_target_dist}      # 目标距离 (km)\n`
  }

  yaml += '\n# ----- 高度奖励 -----\n'
  if (config.AltitudeReward_scale !== undefined) yaml += `AltitudeReward_scale: ${config.AltitudeReward_scale}           # 高度奖励缩放\n`
  yaml += `AltitudeReward_safe_altitude: ${config.AltitudeReward_safe_altitude ?? 4.0}   # 安全高度 (km)\n`
  yaml += `AltitudeReward_danger_altitude: ${config.AltitudeReward_danger_altitude ?? 3.5} # 危险高度 (km)\n`
  yaml += `AltitudeReward_Kv: ${config.AltitudeReward_Kv ?? 0.2}\n`
  if (config.AltitudeReward_potential !== undefined) yaml += `AltitudeReward_potential: ${config.AltitudeReward_potential}\n`

  if (isMultiTask(taskType) && shouldEmit(config.RelativeAltitudeReward_KH)) {
    yaml += `RelativeAltitudeReward_KH: ${config.RelativeAltitudeReward_KH}\n`
  }

  if (needsMissile) {
    yaml += '\n# ----- 导弹姿态奖励 -----\n'
    yaml += `MissilePostureReward_scale: ${config.MissilePostureReward_scale ?? 10.0}\n`
    if (shouldEmit(config.MissilePostureReward_hit_range)) yaml += `MissilePostureReward_hit_range: ${config.MissilePostureReward_hit_range}\n`
    if (config.MissilePostureReward_potential !== undefined) {
      yaml += `MissilePostureReward_potential: ${config.MissilePostureReward_potential}\n`
    }
  }

  if (!isControl) {
    yaml += '\n# ----- 事件驱动奖励 -----\n'
    yaml += `EventDrivenReward_scale: ${config.EventDrivenReward_scale ?? 1.0}\n`
    yaml += `EventDrivenReward_potential: ${config.EventDrivenReward_potential ?? true}\n`
  }

  if (enableAdvancedFeatures && config.use_tactical_reward && shouldEmit(config.TacticalReward_scale)) {
    yaml += '\n# ----- 战术奖励 -----\n'
    yaml += `use_tactical_reward: true\n`
    yaml += `TacticalReward_scale: ${config.TacticalReward_scale}\n`
  }

  // 射击惩罚奖励
  if (shouldEmit(config.ShootPenaltyReward_scale)) {
    yaml += `ShootPenaltyReward_scale: ${config.ShootPenaltyReward_scale}\n`
    if (shouldEmit(config.ShootPenaltyReward_potential)) yaml += `ShootPenaltyReward_potential: true\n`
  }

  // 航向奖励（heading 任务）
  if (isControl && shouldEmit(config.HeadingReward_scale)) {
    yaml += `HeadingReward_scale: ${config.HeadingReward_scale}\n`
    if (shouldEmit(config.HeadingReward_potential)) yaml += `HeadingReward_potential: true\n`
  }

  // 高级功能配置
  if (enableAdvancedFeatures) {
    yaml += '\n# ============================================================\n'
    yaml += '#                   高级功能配置\n'
    yaml += '# ============================================================\n'

    if (enableCommSystem) {
      yaml += '\n# ----- 通信链路系统 -----\n'
      yaml += `enable_comm_system: true\n`
    }

    // 传感器系统
    if (shouldEmit(config.enable_sensor_system)) {
      yaml += '\n# ----- 传感器系统 -----\n'
      yaml += `enable_sensor_system: true\n`
      yaml += `use_sensor_obs: ${config.use_sensor_obs ?? true}\n`
      if (shouldEmit(config.sensor_obs_noise)) yaml += `sensor_obs_noise: true\n`
      if (shouldEmit(config.sensor_fusion_enabled)) yaml += `sensor_fusion_enabled: true\n`
      yaml += `radar_detection_range: ${config.radar_detection_range ?? 80000}\n`
      yaml += `radar_azimuth_fov: ${config.radar_azimuth_fov ?? 120}\n`
      yaml += `radar_elevation_fov: ${config.radar_elevation_fov ?? 60}\n`
    }

    // 态势感知
    if (shouldEmit(config.enable_situation_awareness)) {
      yaml += '\n# ----- 态势感知系统 -----\n'
      yaml += `enable_situation_awareness: true\n`
      yaml += `use_situation_obs: ${config.use_situation_obs ?? true}\n`
      if (shouldEmit(config.situation_enable_profiling)) yaml += `situation_enable_profiling: true\n`
      if (shouldEmit(config.situation_enable_intent)) yaml += `situation_enable_intent: true\n`
      if (shouldEmit(config.situation_enable_prediction)) yaml += `situation_enable_prediction: true\n`
      if (shouldEmit(config.situation_enable_cooperative)) yaml += `situation_enable_cooperative: true\n`
      if (shouldEmit(config.situation_enable_attack_window)) yaml += `situation_enable_attack_window: true\n`
      if (shouldEmit(config.situation_use_ground_truth)) yaml += `situation_use_ground_truth: true\n`
      if (shouldEmit(config.situation_update_interval)) yaml += `situation_update_interval: ${config.situation_update_interval}\n`
      if (shouldEmit(config.situation_max_targets)) yaml += `situation_max_targets: ${config.situation_max_targets}\n`

      if (config.enable_situation_awareness) {
        yaml += '\n# ----- 威胁评估参数 -----\n'
        yaml += `threat_w_distance: ${config.threat_w_distance ?? 0.25}\n`
        yaml += `threat_w_angle: ${config.threat_w_angle ?? 0.2}\n`
        yaml += `threat_w_velocity: ${config.threat_w_velocity ?? 0.15}\n`
        yaml += `threat_w_weapon: ${config.threat_w_weapon ?? 0.2}\n`
        yaml += `threat_w_situation: ${config.threat_w_situation ?? 0.2}\n`
        yaml += `threat_critical_distance: ${config.threat_critical_distance ?? 5000.0}\n`
        yaml += `threat_high_distance: ${config.threat_high_distance ?? 15000.0}\n`
        yaml += `threat_medium_distance: ${config.threat_medium_distance ?? 30000.0}\n`
        yaml += `threat_max_distance: ${config.threat_max_distance ?? 50000.0}\n`
        yaml += `threat_min_target_speed: ${config.threat_min_target_speed ?? 10.0}\n`
        yaml += `threat_max_closing_speed: ${config.threat_max_closing_speed ?? 500.0}\n`
        yaml += `crossfire_bonus: ${config.crossfire_bonus ?? 0.2}\n`
        yaml += `encirclement_bonus: ${config.encirclement_bonus ?? 0.3}\n`
        yaml += `sun_advantage_factor: ${config.sun_advantage_factor ?? 0.15}\n`
        yaml += `cloud_advantage_factor: ${config.cloud_advantage_factor ?? 0.1}\n`
        yaml += `terrain_advantage_factor: ${config.terrain_advantage_factor ?? 0.1}\n`
      }

      if (config.situation_enable_intent ?? true) {
        yaml += '\n# ----- 意图识别参数 -----\n'
        yaml += `intent_update_interval: ${config.intent_update_interval ?? 0.5}\n`
        yaml += `intent_prior_weight: ${config.intent_prior_weight ?? 0.3}\n`
        yaml += `intent_temporal_decay: ${config.intent_temporal_decay ?? 0.95}\n`
        yaml += `intent_attack_distance: ${config.intent_attack_distance ?? 30000.0}\n`
        yaml += `intent_lock_angle: ${config.intent_lock_angle ?? 30.0}\n`
        yaml += `intent_likelihood_smoothing: ${config.intent_likelihood_smoothing ?? 0.1}\n`
        yaml += `intent_prediction_horizon: ${config.intent_prediction_horizon ?? 30.0}\n`
        yaml += `intent_prediction_steps: ${config.intent_prediction_steps ?? 6}\n`
        yaml += `intent_intercept_closing: ${config.intent_intercept_closing ?? 100.0}\n`
        yaml += `intent_feature_window: ${config.intent_feature_window ?? 10.0}\n`
        yaml += `intent_history_length: ${config.intent_history_length ?? 50}\n`
      }

      if (config.situation_enable_prediction ?? true) {
        yaml += '\n# ----- 态势预测参数 -----\n'
        yaml += `prediction_update_interval: ${config.prediction_update_interval ?? 1.0}\n`
        yaml += `prediction_short_horizon: ${config.prediction_short_horizon ?? 10.0}\n`
        yaml += `prediction_medium_horizon: ${config.prediction_medium_horizon ?? 30.0}\n`
        yaml += `prediction_long_horizon: ${config.prediction_long_horizon ?? 60.0}\n`
        yaml += `prediction_history_length: ${config.prediction_history_length ?? 50}\n`
        yaml += `prediction_detection_range: ${config.prediction_detection_range ?? 80000.0}\n`
        yaml += `prediction_approach_range: ${config.prediction_approach_range ?? 50000.0}\n`
        yaml += `prediction_merge_range: ${config.prediction_merge_range ?? 20000.0}\n`
        yaml += `prediction_engagement_range: ${config.prediction_engagement_range ?? 10000.0}\n`
      }

      if (config.situation_enable_attack_window ?? true) {
        yaml += '\n# ----- 攻击窗口参数 -----\n'
        yaml += `attack_update_interval: ${config.attack_update_interval ?? 0.2}\n`
        yaml += `attack_prediction_horizon: ${config.attack_prediction_horizon ?? 30.0}\n`
        yaml += `attack_window_threshold: ${config.attack_window_threshold ?? 0.3}\n`
        yaml += `attack_optimal_threshold: ${config.attack_optimal_threshold ?? 0.7}\n`
        yaml += `attack_history_length: ${config.attack_history_length ?? 50}\n`
      }

      if (config.situation_enable_cooperative ?? true) {
        yaml += '\n# ----- 协同感知参数 -----\n'
        yaml += `coop_update_interval: ${config.coop_update_interval ?? 0.5}\n`
        yaml += `coop_track_timeout: ${config.coop_track_timeout ?? 10.0}\n`
        yaml += `coop_teammate_timeout: ${config.coop_teammate_timeout ?? 5.0}\n`
        yaml += `coop_max_teammates: ${config.coop_max_teammates ?? 8}\n`
        yaml += `coop_fusion_window: ${config.coop_fusion_window ?? 2.0}\n`
      }

      // 态势感知管理器扩展参数
      yaml += `situation_min_track_quality: ${config.situation_min_track_quality ?? 2}\n`

      // 目标画像参数
      if (config.situation_enable_profiling ?? true) {
        yaml += '\n# ----- 目标画像参数 -----\n'
        yaml += `profile_update_interval: ${config.profile_update_interval ?? 0.5}\n`
        yaml += `profile_history_length: ${config.profile_history_length ?? 100}\n`
        yaml += `profile_behavior_window: ${config.profile_behavior_window ?? 10.0}\n`
      }
    }

    // 编队指挥
    if (shouldEmit(config.enable_command_decision)) {
      yaml += '\n# ----- 编队指挥决策 -----\n'
      yaml += `enable_command_decision: true\n`
      yaml += `enable_auto_command_execution: ${config.enable_auto_command_execution ?? true}\n`
      yaml += `enable_task_formation_policy: ${config.enable_task_formation_policy ?? true}\n`
      if (config.command_decision_interval !== undefined) yaml += `command_decision_interval: ${config.command_decision_interval}\n`
      if (config.command_assign_min_threat !== undefined) yaml += `command_assign_min_threat: ${config.command_assign_min_threat}\n`
      if (shouldEmit(config.command_send_threat_warning)) yaml += `command_send_threat_warning: true\n`
      if (config.command_warning_interval !== undefined) yaml += `command_warning_interval: ${config.command_warning_interval}\n`
      if (shouldEmit(config.command_auto_formation)) yaml += `command_auto_formation: true\n`
      if (config.command_execution_interval !== undefined) yaml += `command_execution_interval: ${config.command_execution_interval}\n`
      if (config.formation_change_interval !== undefined) yaml += `formation_change_interval: ${config.formation_change_interval}\n`
      if (config.command_min_threat_engage !== undefined) yaml += `command_min_threat_engage: ${config.command_min_threat_engage}\n`
      if (config.command_critical_threat !== undefined) yaml += `command_critical_threat: ${config.command_critical_threat}\n`
      if (config.command_low_fuel_threshold !== undefined) yaml += `command_low_fuel_threshold: ${config.command_low_fuel_threshold}\n`
      if (config.command_low_health_threshold !== undefined) yaml += `command_low_health_threshold: ${config.command_low_health_threshold}\n`
    }

    // 任务引
    if (shouldEmit(config.enable_mission_guidance)) {
      yaml += '\n# ----- 任务引 -----\n'
      yaml += `enable_mission_guidance: true\n`
      yaml += `mission_guidance_mode: ${config.mission_guidance_mode || 'blend'}\n`
      if (shouldEmit(config.mission_guidance_weight)) yaml += `mission_guidance_weight: ${config.mission_guidance_weight}\n`
      if (shouldEmit(config.mission_guidance_heading_gain)) yaml += `mission_guidance_heading_gain: ${config.mission_guidance_heading_gain}\n`
      if (shouldEmit(config.mission_guidance_altitude_gain)) yaml += `mission_guidance_altitude_gain: ${config.mission_guidance_altitude_gain}\n`
      if (shouldEmit(config.mission_guidance_altitude_scale)) yaml += `mission_guidance_altitude_scale: ${config.mission_guidance_altitude_scale}\n`
      if (shouldEmit(config.mission_guidance_unmanned_only)) yaml += `mission_guidance_unmanned_only: true\n`
      if (config.mission_guidance_min_autonomy !== undefined) yaml += `mission_guidance_min_autonomy: ${config.mission_guidance_min_autonomy}\n`
    }

    // 任务规划
    if (config.use_mission_obs || config.use_task_execution_reward || config.enable_effectiveness_eval) {
      yaml += '\n# ----- 任务规划 -----\n'
      if (shouldEmit(config.use_mission_obs)) yaml += `use_mission_obs: true\n`
      if (shouldEmit(config.use_task_execution_reward)) yaml += `use_task_execution_reward: true\n`
      if (shouldEmit(config.enable_effectiveness_eval)) {
        yaml += `enable_effectiveness_eval: true\n`
        if (shouldEmit(config.effectiveness_report_interval)) yaml += `effectiveness_report_interval: ${config.effectiveness_report_interval}\n`
      }
    }

    // 战术模块
    if (shouldEmit(config.enable_tactics_module)) {
      yaml += '\n# ----- 战术库配置 -----\n'
      yaml += `enable_tactics_module: true\n`
      if (shouldEmit(config.tactics_config)) yaml += `tactics_config: ${config.tactics_config}\n`
      yaml += `tactics_mode: ${config.tactics_mode || 'recommend'}\n`
      if (shouldEmit(config.tactics_recommend_top_k)) yaml += `tactics_recommend_top_k: ${config.tactics_recommend_top_k}\n`
      yaml += `tactics_update_interval: ${config.tactics_update_interval ?? 1.0}\n`
      if (shouldEmit(config.tactics_skip_when_assigned)) yaml += `tactics_skip_when_assigned: true\n`
      if (shouldEmit(config.enable_battlefield_assessment)) yaml += `enable_battlefield_assessment: true\n`
      if (shouldEmit(config.enable_tactic_discovery)) yaml += `enable_tactic_discovery: true\n`
      if (config.tactic_success_threshold !== undefined) yaml += `tactic_success_threshold: ${config.tactic_success_threshold}\n`
      if (shouldEmit(config.tactics_update_elo)) yaml += `tactics_update_elo: true\n`
      if (shouldEmit(config.tactic_switch_cooldown)) yaml += `tactic_switch_cooldown: ${config.tactic_switch_cooldown}\n`
      if (shouldEmit(config.force_switch_on_threat)) yaml += `force_switch_on_threat: true\n`
      if (shouldEmit(config.tactics_fixed)) yaml += `tactics_fixed: ${config.tactics_fixed}\n`
      if (shouldEmit(config.tactics_elo_baseline)) yaml += `tactics_elo_baseline: ${config.tactics_elo_baseline}\n`
      if (config.rec_eval_weight !== undefined) {
        yaml += `rec_eval_weight: ${config.rec_eval_weight}\n`
        yaml += `rec_elo_weight: ${config.rec_elo_weight}\n`
        yaml += `rec_situation_weight: ${config.rec_situation_weight}\n`
        yaml += `rec_diversity: ${config.rec_diversity}\n`
      }
      if (config.bf_force_weight !== undefined) {
        yaml += `bf_force_weight: ${config.bf_force_weight}\n`
        yaml += `bf_position_weight: ${config.bf_position_weight}\n`
        yaml += `bf_threat_weight: ${config.bf_threat_weight}\n`
        yaml += `bf_resource_weight: ${config.bf_resource_weight}\n`
      }
      const hasEvalWeightConfig = (
        config.eval_weight_applicability !== undefined ||
        config.eval_weight_success_rate !== undefined ||
        config.eval_weight_risk !== undefined ||
        config.eval_weight_resource_cost !== undefined ||
        config.eval_weight_confidence !== undefined
      )
      if (hasEvalWeightConfig || config.eval_enable_prediction !== undefined || config.eval_max_history !== undefined) {
        yaml += '\n# ----- 战术评估权重 -----\n'
        if (config.eval_weight_applicability !== undefined) yaml += `eval_weight_applicability: ${config.eval_weight_applicability}\n`
        if (config.eval_weight_success_rate !== undefined) yaml += `eval_weight_success_rate: ${config.eval_weight_success_rate}\n`
        if (config.eval_weight_risk !== undefined) yaml += `eval_weight_risk: ${config.eval_weight_risk}\n`
        if (config.eval_weight_resource_cost !== undefined) yaml += `eval_weight_resource_cost: ${config.eval_weight_resource_cost}\n`
        if (config.eval_weight_confidence !== undefined) yaml += `eval_weight_confidence: ${config.eval_weight_confidence}\n`
        if (config.eval_enable_prediction !== undefined) yaml += `eval_enable_prediction: ${config.eval_enable_prediction}\n`
        if (config.eval_max_history !== undefined) yaml += `eval_max_history: ${config.eval_max_history}\n`
      }
      const hasDiscoveryConfig = (
        config.discovery_auto_run_interval !== undefined ||
        config.discovery_report_interval !== undefined ||
        config.discovery_min_cluster_size !== undefined ||
        config.discovery_similarity_threshold !== undefined ||
        config.discovery_reward_threshold !== undefined ||
        config.discovery_min_confidence !== undefined ||
        config.discovery_min_pattern_length !== undefined ||
        config.discovery_min_occurrence !== undefined ||
        config.discovery_tactic_name_prefix !== undefined
      )
      if (config.enable_tactic_discovery && (config.enable_behavior_recording !== undefined || hasDiscoveryConfig)) {
        yaml += '\n# ----- 战术发现参数 -----\n'
        yaml += `enable_behavior_recording: ${config.enable_behavior_recording ?? true}\n`
        if (shouldEmit(config.discovery_auto_run_interval)) yaml += `discovery_auto_run_interval: ${config.discovery_auto_run_interval}\n`
        if (shouldEmit(config.discovery_report_interval)) yaml += `discovery_report_interval: ${config.discovery_report_interval}\n`
        if (shouldEmit(config.discovery_min_cluster_size)) yaml += `discovery_min_cluster_size: ${config.discovery_min_cluster_size}\n`
        if (shouldEmit(config.discovery_similarity_threshold)) yaml += `discovery_similarity_threshold: ${config.discovery_similarity_threshold}\n`
        if (shouldEmit(config.discovery_reward_threshold)) yaml += `discovery_reward_threshold: ${config.discovery_reward_threshold}\n`
        if (shouldEmit(config.discovery_min_confidence)) yaml += `discovery_min_confidence: ${config.discovery_min_confidence}\n`
        if (shouldEmit(config.discovery_min_pattern_length)) yaml += `discovery_min_pattern_length: ${config.discovery_min_pattern_length}\n`
        if (shouldEmit(config.discovery_min_occurrence)) yaml += `discovery_min_occurrence: ${config.discovery_min_occurrence}\n`
        if (shouldEmit(config.discovery_tactic_name_prefix)) yaml += `discovery_tactic_name_prefix: ${config.discovery_tactic_name_prefix}\n`
      }
      if (config.tactic_base_elo !== undefined) {
        yaml += '\n# ----- 战术ELO排名 -----\n'
        yaml += `tactic_base_elo: ${config.tactic_base_elo}\n`
        if (config.tactic_k_factor !== undefined) yaml += `tactic_k_factor: ${config.tactic_k_factor}\n`
        if (config.tactic_win_threshold !== undefined) yaml += `tactic_win_threshold: ${config.tactic_win_threshold}\n`
      }
      if (shouldEmit(config.enable_auto_tactics)) yaml += `enable_auto_tactics: true\n`

      // 战术监控/验证
      if (config.monitor_enabled !== undefined) {
        yaml += '\n# ----- 战术监控/验证 -----\n'
        yaml += `monitor_enabled: ${config.monitor_enabled}\n`
        if (config.monitor_detailed !== undefined) yaml += `monitor_detailed: ${config.monitor_detailed}\n`
        if (config.monitor_max_records !== undefined) yaml += `monitor_max_records: ${config.monitor_max_records}\n`
      }
      if (shouldEmit(config.validator_strict_mode)) yaml += `validator_strict_mode: true\n`
    }

    // 任务规划参数
    if (config.task_allocator_max_assignments !== undefined) {
      yaml += '\n# ----- 任务规划参数 -----\n'
      yaml += `task_allocator_max_assignments: ${config.task_allocator_max_assignments}\n`
      yaml += `task_allocator_min_score: ${config.task_allocator_min_score}\n`
      if (shouldEmit(config.task_allocator_allow_shared)) yaml += `task_allocator_allow_shared: true\n`
      if (shouldEmit(config.task_allocator_method)) yaml += `task_allocator_method: ${config.task_allocator_method}\n`
      if (config.task_distance_weight !== undefined) {
        yaml += `task_distance_weight: ${config.task_distance_weight}\n`
        yaml += `task_threat_weight: ${config.task_threat_weight}\n`
        yaml += `task_angle_weight: ${config.task_angle_weight}\n`
        yaml += `task_capability_weight: ${config.task_capability_weight}\n`
        if (config.task_max_distance !== undefined) yaml += `task_max_distance: ${config.task_max_distance}\n`
      }
      if (config.auction_epsilon !== undefined) yaml += `auction_epsilon: ${config.auction_epsilon}\n`
      if (config.auction_max_iterations !== undefined) yaml += `auction_max_iterations: ${config.auction_max_iterations}\n`
      if (config.max_concurrent_missions !== undefined) {
        yaml += `max_concurrent_missions: ${config.max_concurrent_missions}\n`
        if (shouldEmit(config.mission_timeout)) yaml += `mission_timeout: ${config.mission_timeout}\n`
        if (shouldEmit(config.mission_auto_phase_advance)) yaml += `mission_auto_phase_advance: true\n`
      }
    }

    // 路径规划
    if (shouldEmit(config.enable_path_planning)) {
      yaml += '\n# ----- 路径规划 -----\n'
      yaml += `enable_path_planning: true\n`
      yaml += `path_planning_mode: ${config.path_planning_mode || 'threat_avoidance'}\n`
      if (shouldEmit(config.path_apply_guidance)) yaml += `path_apply_guidance: true\n`
      if (shouldEmit(config.path_replan_interval)) yaml += `path_replan_interval: ${config.path_replan_interval}\n`
      if (shouldEmit(config.path_grid_resolution)) yaml += `path_grid_resolution: ${config.path_grid_resolution}\n`
      if (shouldEmit(config.path_threat_margin)) yaml += `path_threat_margin: ${config.path_threat_margin}\n`
      if (shouldEmit(config.path_max_iterations)) yaml += `path_max_iterations: ${config.path_max_iterations}\n`
      if (shouldEmit(config.path_distance_weight)) yaml += `path_distance_weight: ${config.path_distance_weight}\n`
      if (shouldEmit(config.path_threat_weight)) yaml += `path_threat_weight: ${config.path_threat_weight}\n`
      if (shouldEmit(config.path_altitude_weight)) yaml += `path_altitude_weight: ${config.path_altitude_weight}\n`
      if (shouldEmit(config.path_heading_weight)) yaml += `path_heading_weight: ${config.path_heading_weight}\n`
      if (shouldEmit(config.use_path_obs)) yaml += `use_path_obs: true\n`
      if (shouldEmit(config.use_path_action)) yaml += `use_path_action: true\n`
      if (shouldEmit(config.path_smooth_iterations)) yaml += `path_smooth_iterations: ${config.path_smooth_iterations}\n`
      if (shouldEmit(config.path_smooth_factor)) yaml += `path_smooth_factor: ${config.path_smooth_factor}\n`
      if (shouldEmit(config.path_replan_threat_threshold)) yaml += `path_replan_threat_threshold: ${config.path_replan_threat_threshold}\n`
      if (shouldEmit(config.path_altitude_layers)) yaml += `path_altitude_layers: ${config.path_altitude_layers}\n`
      if (shouldEmit(config.path_altitude_step)) yaml += `path_altitude_step: ${config.path_altitude_step}\n`
      if (shouldEmit(config.path_replan_distance_threshold)) yaml += `path_replan_distance_threshold: ${config.path_replan_distance_threshold}\n`
      if (shouldEmit(config.terrain_following_altitude)) yaml += `terrain_following_altitude: ${config.terrain_following_altitude}\n`
      if (shouldEmit(config.terrain_max_altitude)) yaml += `terrain_max_altitude: ${config.terrain_max_altitude}\n`
    }

    // 全局协调
    if (shouldEmit(config.enable_coordination)) {
      yaml += '\n# ----- 全局协调系统 -----\n'
      yaml += `enable_coordination: true\n`
      if (config.conflict_resolution_strategy !== undefined) yaml += `conflict_resolution_strategy: ${config.conflict_resolution_strategy}\n`
      if (shouldEmit(config.collision_distance)) yaml += `collision_distance: ${config.collision_distance}\n`
      if (shouldEmit(config.max_aircraft_per_target)) yaml += `max_aircraft_per_target: ${config.max_aircraft_per_target}\n`
      if (shouldEmit(config.enable_load_balance)) yaml += `enable_load_balance: true\n`
    }

    // 动作融合
    if (shouldEmit(config.enable_action_blender)) {
      yaml += '\n# ----- 动作融合 -----\n'
      yaml += `enable_action_blender: true\n`
      if (shouldEmit(config.action_blend_mode)) yaml += `action_blend_mode: ${config.action_blend_mode}\n`
      if (shouldEmit(config.action_high_level_weight)) yaml += `action_high_level_weight: ${config.action_high_level_weight}\n`
      if (shouldEmit(config.action_transition_duration)) yaml += `action_transition_duration: ${config.action_transition_duration}\n`
      if (shouldEmit(config.action_dynamic_weight)) yaml += `action_dynamic_weight: true\n`
      if (config.blend_weight_throttle !== undefined) yaml += `blend_weight_throttle: ${config.blend_weight_throttle}\n`
      if (config.blend_weight_aileron !== undefined) yaml += `blend_weight_aileron: ${config.blend_weight_aileron}\n`
      if (config.blend_weight_elevator !== undefined) yaml += `blend_weight_elevator: ${config.blend_weight_elevator}\n`
      if (config.blend_weight_rudder !== undefined) yaml += `blend_weight_rudder: ${config.blend_weight_rudder}\n`
    }

    // 层级反馈
    if (shouldEmit(config.enable_hierarchy_feedback)) {
      yaml += '\n# ----- 层级反馈 -----\n'
      yaml += `enable_hierarchy_feedback: true\n`
      if (shouldEmit(config.hierarchy_reward_scale)) yaml += `hierarchy_reward_scale: ${config.hierarchy_reward_scale}\n`
      if (shouldEmit(config.enable_reward_shaping)) yaml += `enable_reward_shaping: true\n`
      if (config.feedback_max_history !== undefined) yaml += `feedback_max_history: ${config.feedback_max_history}\n`
    }

    // 决策解释器
    if (shouldEmit(config.enable_decision_explainer)) {
      yaml += '\n# ----- 决策解释器 -----\n'
      yaml += `enable_decision_explainer: true\n`
      if (config.explanation_level !== undefined) yaml += `explanation_level: ${config.explanation_level}\n`
      if (config.max_explanation_history !== undefined) yaml += `max_explanation_history: ${config.max_explanation_history}\n`
      if (config.enable_decision_explanation !== undefined) yaml += `enable_decision_explanation: ${config.enable_decision_explanation}\n`
      
      // Shapley 特征归因分析（依赖决策解释器）
      if (shouldEmit(config.enable_shapley_analysis)) {
        yaml += '\n# ----- Shapley 特征归因分析 -----\n'
        yaml += `enable_shapley_analysis: true\n`
        if (config.shapley_num_samples !== undefined) yaml += `shapley_num_samples: ${config.shapley_num_samples}\n`
        if (config.shapley_obs_dim !== undefined) yaml += `shapley_obs_dim: ${config.shapley_obs_dim}\n`
        if (config.shapley_use_running_baseline !== undefined) yaml += `shapley_use_running_baseline: ${config.shapley_use_running_baseline}\n`
        if (config.shapley_max_history !== undefined) yaml += `shapley_max_history: ${config.shapley_max_history}\n`
        if (config.shapley_batch_size !== undefined) yaml += `shapley_batch_size: ${config.shapley_batch_size}\n`
        if (config.enable_shapley_explainer !== undefined) yaml += `enable_shapley_explainer: ${config.enable_shapley_explainer}\n`
      }
    }

    // 任务完成判定
    const hasMissionCompletionConfig = (
      config.mission_complete_hold_steps !== undefined ||
      shouldEmit(config.attack_complete_distance) ||
      shouldEmit(config.defend_safe_distance) ||
      shouldEmit(config.escort_complete_distance) ||
      config.mission_waypoint_defend_offset !== undefined ||
      config.mission_waypoint_escort_offset !== undefined
    )
    if (hasMissionCompletionConfig) {
      yaml += '\n# ----- 任务完成判定 -----\n'
      yaml += `mission_complete_hold_steps: ${config.mission_complete_hold_steps ?? 20}\n`
      if (shouldEmit(config.attack_complete_distance)) yaml += `attack_complete_distance: ${config.attack_complete_distance}\n`
      if (shouldEmit(config.defend_safe_distance)) yaml += `defend_safe_distance: ${config.defend_safe_distance}\n`
      if (shouldEmit(config.escort_complete_distance)) yaml += `escort_complete_distance: ${config.escort_complete_distance}\n`
      if (config.mission_waypoint_defend_offset !== undefined) yaml += `mission_waypoint_defend_offset: ${config.mission_waypoint_defend_offset}\n`
      if (config.mission_waypoint_escort_offset !== undefined) yaml += `mission_waypoint_escort_offset: ${config.mission_waypoint_escort_offset}\n`
    }

    // 观察空间扩展
    if (config.use_tactical_obs || config.use_formation_obs || config.use_comm_obs) {
      yaml += '\n# ----- 观察空间扩展 -----\n'
      if (shouldEmit(config.use_tactical_obs)) yaml += `use_tactical_obs: true\n`
      if (shouldEmit(config.use_formation_obs)) yaml += `use_formation_obs: true\n`
      if (shouldEmit(config.use_comm_obs)) yaml += `use_comm_obs: true\n`
      if (shouldEmit(config.use_comm_filtered_obs)) yaml += `use_comm_filtered_obs: true\n`
    }

    // 编队奖励
    if (shouldEmit(config.use_formation_rewards)) {
      yaml += '\n# ----- 编队奖励 -----\n'
      yaml += `use_formation_rewards: true\n`
      if (shouldEmit(config.FormationKeepingReward_scale)) yaml += `FormationKeepingReward_scale: ${config.FormationKeepingReward_scale}\n`
      if (shouldEmit(config.FormationKeepingReward_tolerance)) yaml += `FormationKeepingReward_tolerance: ${config.FormationKeepingReward_tolerance}\n`
      if (shouldEmit(config.LeadershipReward_scale)) yaml += `LeadershipReward_scale: ${config.LeadershipReward_scale}\n`
      if (shouldEmit(config.CoordinatedAttackReward_scale)) yaml += `CoordinatedAttackReward_scale: ${config.CoordinatedAttackReward_scale}\n`
      if (shouldEmit(config.CoordinatedAttackReward_timeout)) yaml += `CoordinatedAttackReward_timeout: ${config.CoordinatedAttackReward_timeout}\n`
      if (shouldEmit(config.CommunicationReward_scale)) yaml += `CommunicationReward_scale: ${config.CommunicationReward_scale}\n`
      if (shouldEmit(config.DataLinkDependencyReward_scale)) yaml += `DataLinkDependencyReward_scale: ${config.DataLinkDependencyReward_scale}\n`

      if (config.formation_desired_distance !== undefined) {
        yaml += `formation_desired_distance: ${config.formation_desired_distance}\n`
        if (shouldEmit(config.formation_max_deviation)) yaml += `formation_max_deviation: ${config.formation_max_deviation}\n`
        if (shouldEmit(config.formation_deviation_penalty)) yaml += `formation_deviation_penalty: ${config.formation_deviation_penalty}\n`
        if (shouldEmit(config.formation_keeping_bonus)) yaml += `formation_keeping_bonus: ${config.formation_keeping_bonus}\n`
      }
      if (config.wingman_alive_bonus !== undefined) {
        yaml += `wingman_alive_bonus: ${config.wingman_alive_bonus}\n`
        yaml += `wingman_lost_penalty: ${config.wingman_lost_penalty}\n`
        yaml += `wingman_damaged_penalty: ${config.wingman_damaged_penalty}\n`
      }
      if (config.coordinated_kill_bonus !== undefined) {
        yaml += `coordinated_kill_bonus: ${config.coordinated_kill_bonus}\n`
        yaml += `same_target_bonus: ${config.same_target_bonus}\n`
      }
      if (config.command_execution_bonus !== undefined) {
        yaml += `command_execution_bonus: ${config.command_execution_bonus}\n`
        yaml += `track_share_bonus: ${config.track_share_bonus}\n`
        yaml += `threat_warning_bonus: ${config.threat_warning_bonus}\n`
      }
      if (config.datalink_lost_penalty !== undefined) {
        yaml += `datalink_lost_penalty: ${config.datalink_lost_penalty}\n`
        yaml += `autonomous_action_penalty: ${config.autonomous_action_penalty}\n`
      }
    }

    // 无人机消耗奖励
    if (shouldEmit(config.use_expendable_reward)) {
      yaml += '\n# ----- 无人机消耗奖励 -----\n'
      yaml += `use_expendable_reward: true\n`
      if (shouldEmit(config.decoy_success_bonus)) yaml += `decoy_success_bonus: ${config.decoy_success_bonus}\n`
      if (shouldEmit(config.protect_leader_bonus)) yaml += `protect_leader_bonus: ${config.protect_leader_bonus}\n`
      if (shouldEmit(config.manned_survival_weight)) yaml += `manned_survival_weight: ${config.manned_survival_weight}\n`
      if (shouldEmit(config.uav_survival_weight)) yaml += `uav_survival_weight: ${config.uav_survival_weight}\n`
    }

    // 资源管理奖励
    if (shouldEmit(config.use_resource_management_reward)) {
      yaml += '\n# ----- 资源管理奖励 -----\n'
      yaml += `use_resource_management_reward: true\n`
      if (config.missile_waste_penalty !== undefined) yaml += `missile_waste_penalty: ${config.missile_waste_penalty}\n`
      if (config.countermeasure_waste_penalty !== undefined) yaml += `countermeasure_waste_penalty: ${config.countermeasure_waste_penalty}\n`
    }

    // 战术奖励详细参数
    if (config.tactical_health_weight !== undefined) {
      yaml += '\n# ----- 战术奖励详细参数 -----\n'
      yaml += `tactical_health_weight: ${config.tactical_health_weight}\n`
      yaml += `tactical_fuel_weight: ${config.tactical_fuel_weight}\n`
      yaml += `tactical_weapon_weight: ${config.tactical_weapon_weight}\n`
      if (shouldEmit(config.tactical_missile_warning_penalty)) yaml += `tactical_missile_warning_penalty: ${config.tactical_missile_warning_penalty}\n`
      if (shouldEmit(config.tactical_damage_penalty)) yaml += `tactical_damage_penalty: ${config.tactical_damage_penalty}\n`
      if (shouldEmit(config.tactical_locked_penalty)) yaml += `tactical_locked_penalty: ${config.tactical_locked_penalty}\n`
      if (shouldEmit(config.tactical_combat_ready_bonus)) yaml += `tactical_combat_ready_bonus: ${config.tactical_combat_ready_bonus}\n`
    }

    // 任务执行奖励
    if (config.attack_progress_scale !== undefined) {
      yaml += '\n# ----- 任务执行奖励参数 -----\n'
      yaml += `attack_progress_scale: ${config.attack_progress_scale}\n`
      yaml += `defend_progress_scale: ${config.defend_progress_scale}\n`
      yaml += `escort_progress_scale: ${config.escort_progress_scale}\n`
      if (shouldEmit(config.escort_desired_distance)) yaml += `escort_desired_distance: ${config.escort_desired_distance}\n`
      if (shouldEmit(config.task_progress_clip)) yaml += `task_progress_clip: ${config.task_progress_clip}\n`
    }
  }

  // 尾部说明
  yaml += '\n# ============================================================\n'
  yaml += '#  配置说明\n'
  yaml += '# ============================================================\n'
  yaml += '#\n'
  yaml += '# 飞机装备配置说明:\n'
  yaml += '#   - missile: 导弹数量，必须配置\n'
  yaml += '#   - 其他装备（机炮、箔条、热焰弹、雷达/传感器）默认由模型库自动加载\n'
  yaml += '#   - 如需覆盖默认值，可在飞机配置中增加：\n'
  yaml += '#     cannon_ammo, chaff_count, flare_count, max_fuel_lbs, init_fuel_lbs,\n'
  yaml += '#     init_fuel_fraction, radar_model, irst_model, rwr_model, maws_model, eo_model 等\n'
  yaml += '#\n'
  yaml += '# ============================================================\n'

  return yaml
}
