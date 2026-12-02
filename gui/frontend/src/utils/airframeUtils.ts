import type { AircraftOption } from '@/services/equipmentService'
import {
  AIRCRAFT_MODEL_OPTIONS,
  type AircraftType,
} from '@/types/scenarioConfig'

const ROTARY_ALIASES = new Set([
  'rotary_wing',
  'rotarywing',
  'rotary',
  'helicopter',
  'helo',
  'rotor',
  'rotorcraft',
  'ah1s',
  'ah_1s',
  '彩虹_811',
  '彩虹811',
  'caihong_811',
  'caihong811',
  'ch_811',
  'ch811',
])

const FIXED_WING_ALIASES = new Set([
  'fixed_wing',
  'fixedwing',
  'fighter',
  'f16',
  '翼龙_1',
  '翼龙1',
  'yilong_1',
  'yilong1',
  'wing_loong_1',
  'wingloong1',
  'wing_loong',
  'wingloong',
])

/** 将历史/后端机型标识归一化为 fixed_wing | rotary_wing */
export function resolveAirframeModel(model?: string | null): AircraftType {
  const raw = String(model ?? '').trim().toLowerCase().replace(/[\s-]+/g, '_')
  if (!raw) return 'fixed_wing'
  const compact = raw.replace(/_/g, '')
  if (
    ROTARY_ALIASES.has(raw)
    || ROTARY_ALIASES.has(compact)
    || raw.includes('rotary')
    || raw.includes('helicopter')
    || raw.includes('彩虹')
    || raw.includes('caihong')
    || compact.startsWith('ch811')
  ) {
    return 'rotary_wing'
  }
  if (
    FIXED_WING_ALIASES.has(raw)
    || FIXED_WING_ALIASES.has(compact)
    || raw.includes('翼龙')
    || raw.includes('yilong')
    || raw.includes('wing_loong')
    || compact.includes('wingloong')
  ) {
    return 'fixed_wing'
  }
  return 'fixed_wing'
}

export function getAirframeDisplayLabel(model?: string | null): string {
  return resolveAirframeModel(model) === 'rotary_wing' ? '彩虹-811' : '翼龙-1'
}

export function getAirframeConfigKey(airframe: AircraftType): 'FixedWing' | 'RotaryWing' {
  return airframe === 'rotary_wing' ? 'RotaryWing' : 'FixedWing'
}

/** 默认初始/巡航速度（米/秒） */
export const FIXED_WING_INIT_SPEED_MPS = 150
export const ROTARY_INIT_SPEED_MPS = 80

const CLUSTER_JSBSIM_RADAR_MODELS = new Set(['GENERIC', 'UAV_SEARCH_FW', 'UAV_SEARCH_RW'])

/** 集群搜索任务：将装备库/UI 雷达名映射为 JSBSim 预设 */
export function resolveClusterRadarModel(
  radarModel?: string | null,
  airframe?: AircraftType,
): string {
  const frame = airframe ?? 'fixed_wing'
  const canonical = String(radarModel ?? '').trim().toUpperCase()
  if (!canonical || canonical === 'GENERIC' || canonical === 'GENERIC SENSOR') {
    return frame === 'rotary_wing' ? 'UAV_SEARCH_RW' : 'UAV_SEARCH_FW'
  }
  if (CLUSTER_JSBSIM_RADAR_MODELS.has(canonical)) {
    return canonical
  }
  return frame === 'rotary_wing' ? 'UAV_SEARCH_RW' : 'UAV_SEARCH_FW'
}

/** 默认巡航速度（米/秒） */
export function getAirframeCruiseSpeedMps(model?: string | null): number {
  return resolveAirframeModel(model) === 'rotary_wing' ? ROTARY_INIT_SPEED_MPS : FIXED_WING_INIT_SPEED_MPS
}

/** 默认飞行高度（米） */
export function getAirframeDefaultAltitudeM(model?: string | null): number {
  return resolveAirframeModel(model) === 'rotary_wing' ? 800 : 6096
}

export function resolveAircraftAirframe(aircraft: {
  aircraft_type?: string | null
  type?: string | null
  name?: string | null
  model?: string | null
}): AircraftType {
  const candidates = [aircraft.model, aircraft.aircraft_type, aircraft.type, aircraft.name]
  for (const candidate of candidates) {
    if (resolveAirframeModel(candidate) === 'rotary_wing') {
      return 'rotary_wing'
    }
  }
  return resolveAirframeModel(candidates.find((candidate) => candidate != null && String(candidate).trim() !== '') ?? 'fixed_wing')
}

/** 构建仅含固定翼/旋翼两个选项的标准列表 */
export function buildStandardAircraftOptions(apiItems: AircraftOption[] = []): AircraftOption[] {
  return AIRCRAFT_MODEL_OPTIONS.map((local) => {
    const api = apiItems.find((item) => resolveAirframeModel(item.id || item.model || item.name) === local.value)
    const configKey = getAirframeConfigKey(local.value as AircraftType)
    return {
      id: local.value,
      name: local.label,
      model: configKey,
      aircraft_type: local.defaultAircraftType,
      country: local.country,
      generation: local.generation,
      max_missiles: api?.max_missiles ?? local.maxMissiles,
      default_missiles: api?.default_missiles ?? 2,
      default_missile_type: api?.default_missile_type ?? local.defaultMissile,
      default_radar: api?.default_radar ?? local.defaultRadar ?? undefined,
      default_irst: api?.default_irst ?? local.defaultIrst ?? undefined,
      default_rwr: api?.default_rwr ?? local.defaultRwr ?? undefined,
      default_maws: api?.default_maws ?? local.defaultMaws ?? undefined,
      default_eo: api?.default_eo ?? local.defaultEo ?? undefined,
      max_cannon_ammo: api?.max_cannon_ammo ?? local.maxCannonAmmo,
      max_chaff: api?.max_chaff ?? local.maxChaff,
      max_flare: api?.max_flare ?? local.maxFlare,
    }
  })
}

export function findStandardAircraftOption(
  model: string,
  options: AircraftOption[] = buildStandardAircraftOptions(),
): AircraftOption | undefined {
  const airframe = resolveAirframeModel(model)
  return options.find((opt) => opt.id === airframe || resolveAirframeModel(opt.model) === airframe)
}
