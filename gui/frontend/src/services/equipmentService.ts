import api from '@/lib/api'
import type { PaginatedResponse } from '@/lib/api'

// ========== 类型定义 ==========

// 飞机模型
export interface AircraftModel {
  id: number
  name: string
  display_name?: string
  description?: string
  country?: string
  aircraft_type?: string
  airframe_type?: string
  is_fixed_wing?: boolean
  is_rotary_wing?: boolean
  hover_capable?: boolean
  jsbsim_model?: string
  max_speed?: number  // m/s
  max_altitude?: number  // m
  max_g?: number
  max_turn_rate?: number  // deg/s
  max_missiles?: number
  default_missiles?: number  // 默认导弹数量
  default_missile_type?: string  // 默认导弹型号
  missile_types?: string[]
  max_chaff?: number
  default_chaff_type?: string
  max_flare?: number  // 最大热焰弹数量
  default_flare_type?: string
  radar_range?: number  // km
  radar_fov?: number  // degrees
  image_url?: string
  is_active?: boolean
  created_at: string
  updated_at?: string
}

export interface AircraftModelCreate {
  name: string
  display_name?: string
  description?: string
  country?: string
  aircraft_type?: string
  generation?: string
  jsbsim_model?: string
  max_speed?: number
  max_altitude?: number
  max_g?: number
  max_turn_rate?: number
  max_missiles?: number
  missile_types?: string[]
  radar_range?: number
  radar_fov?: number
  image_url?: string
}

export interface AircraftModelUpdate {
  display_name?: string
  description?: string
  country?: string
  aircraft_type?: string
  generation?: string
  jsbsim_model?: string
  max_speed?: number
  max_altitude?: number
  max_g?: number
  max_turn_rate?: number
  max_missiles?: number
  missile_types?: string[]
  radar_range?: number
  radar_fov?: number
  image_url?: string
  is_active?: boolean
}

// 导弹模型
export interface MissileModel {
  id: number
  name: string
  display_name?: string
  description?: string
  missile_type?: string  // aam, agm, sam
  guidance?: string  // active, semi-active, infrared
  max_speed?: number  // m/s
  max_range?: number  // km
  min_range?: number  // km
  max_g?: number
  seeker_fov?: number
  seeker_range?: number
  warhead_weight?: number  // kg
  kill_radius?: number  // m
  is_active?: boolean
  created_at: string
  updated_at?: string
}

export interface MissileModelCreate {
  name: string
  display_name?: string
  description?: string
  missile_type?: string
  guidance?: string
  max_speed?: number
  max_range?: number
  min_range?: number
  max_g?: number
  seeker_fov?: number
  seeker_range?: number
  warhead_weight?: number
  kill_radius?: number
}

export interface MissileModelUpdate {
  display_name?: string
  description?: string
  missile_type?: string
  guidance?: string
  max_speed?: number
  max_range?: number
  min_range?: number
  max_g?: number
  seeker_fov?: number
  seeker_range?: number
  warhead_weight?: number
  kill_radius?: number
  is_active?: boolean
}

// 雷达模型
export interface RadarModel {
  id: number
  name: string
  display_name?: string
  description?: string
  radar_type?: string  // airborne, ground, naval
  detection_range?: number  // km
  tracking_range?: number  // km
  azimuth_fov?: number
  elevation_fov?: number
  max_tracked_targets?: number
  max_engaged_targets?: number
  scan_rate?: number
  is_active?: boolean
  created_at: string
  updated_at?: string
}

export interface RadarModelCreate {
  name: string
  display_name?: string
  description?: string
  radar_type?: string
  detection_range?: number
  tracking_range?: number
  azimuth_fov?: number
  elevation_fov?: number
  max_tracked_targets?: number
  max_engaged_targets?: number
  scan_rate?: number
}

export interface RadarModelUpdate {
  display_name?: string
  description?: string
  radar_type?: string
  detection_range?: number
  tracking_range?: number
  azimuth_fov?: number
  elevation_fov?: number
  max_tracked_targets?: number
  max_engaged_targets?: number
  scan_rate?: number
  is_active?: boolean
}

// 传感器模型（占位）
export interface SensorModel {
  id: number | string
  name: string
  display_name?: string
  model?: string
  description?: string
  sensor_type?: string        // irst, rwr, maws, eo
  sensor_type_name?: string   // 类型显示名称
  // 通用参数
  max_range?: number
  min_range?: number
  // 视场参数
  azimuth_fov?: number
  elevation_fov?: number
  // IRST 特有
  scan_rate?: number
  max_tracks?: number
  detection_threshold?: number
  lock_time?: number
  // RWR 特有
  azimuth_coverage?: number
  elevation_coverage?: number
  bearing_accuracy?: number
  sensitivity?: number
  max_contacts?: number
  // MAWS 特有
  coverage?: number
  update_rate?: number
  imminent_distance?: number
  imminent_time?: number
  // EO 特有
  wide_fov?: number
  narrow_fov?: number
  das_coverage?: number
  angular_resolution?: number
  identification_range?: number
  laser_range?: number
  is_active?: boolean
  source?: string
  created_at?: string
  updated_at?: string
}

export interface MapModel {
  id: number | string
  name: string
  display_name?: string
  description?: string
  map_type?: string
  source?: string
  is_active?: boolean
  created_at?: string
  updated_at?: string
}

export interface CountermeasureModel {
  id: string
  name: string
  model: string
  model_name: string  // 具体型号，如 MJU-7/B, RR-170
  cm_type: 'flare' | 'chaff'
  variant: string
  targets: string
  capacity: number
  cooldown_steps: number
  cooldown_seconds: number
  salvo_size: number
  intensity: number
  effective_duration_steps: number
  effective_duration_seconds: number
  dispersion_radius: number
  source?: string
}

// ========== 服务实现 ==========

export const equipmentService = {
  // ========== 飞机模型 ==========
  async getAircraftModels(params?: {
    page?: number
    page_size?: number
    search?: string
    country?: string
    type?: string
    is_active?: boolean
  }): Promise<PaginatedResponse<AircraftModel>> {
    const response = await api.get('/api/v1/equipment/aircraft', { params })
    return response.data
  },

  async getAircraftModel(id: number): Promise<AircraftModel> {
    const response = await api.get(`/api/v1/equipment/aircraft/${id}`)
    return response.data
  },

  async createAircraftModel(data: AircraftModelCreate): Promise<AircraftModel> {
    const response = await api.post('/api/v1/equipment/aircraft', data)
    return response.data
  },

  async updateAircraftModel(id: number, data: AircraftModelUpdate): Promise<AircraftModel> {
    const response = await api.patch(`/api/v1/equipment/aircraft/${id}`, data)
    return response.data
  },

  async deleteAircraftModel(id: number): Promise<void> {
    await api.delete(`/api/v1/equipment/aircraft/${id}`)
  },

  // ========== 导弹模型 ==========
  async getMissileModels(params?: {
    page?: number
    page_size?: number
    search?: string
    type?: string
    is_active?: boolean
  }): Promise<PaginatedResponse<MissileModel>> {
    const response = await api.get('/api/v1/equipment/missiles', { params })
    return response.data
  },

  async getMissileModel(id: number): Promise<MissileModel> {
    const response = await api.get(`/api/v1/equipment/missiles/${id}`)
    return response.data
  },

  async createMissileModel(data: MissileModelCreate): Promise<MissileModel> {
    const response = await api.post('/api/v1/equipment/missiles', data)
    return response.data
  },

  async updateMissileModel(id: number, data: MissileModelUpdate): Promise<MissileModel> {
    const response = await api.patch(`/api/v1/equipment/missiles/${id}`, data)
    return response.data
  },

  async deleteMissileModel(id: number): Promise<void> {
    await api.delete(`/api/v1/equipment/missiles/${id}`)
  },

  // ========== 雷达模型 ==========
  async getRadarModels(params?: {
    page?: number
    page_size?: number
    search?: string
    is_active?: boolean
  }): Promise<PaginatedResponse<RadarModel>> {
    const response = await api.get('/api/v1/equipment/radars', { params })
    return response.data
  },

  async getRadarModel(id: number): Promise<RadarModel> {
    const response = await api.get(`/api/v1/equipment/radars/${id}`)
    return response.data
  },

  async createRadarModel(data: RadarModelCreate): Promise<RadarModel> {
    const response = await api.post('/api/v1/equipment/radars', data)
    return response.data
  },

  async updateRadarModel(id: number, data: RadarModelUpdate): Promise<RadarModel> {
    const response = await api.patch(`/api/v1/equipment/radars/${id}`, data)
    return response.data
  },

  async deleteRadarModel(id: number): Promise<void> {
    await api.delete(`/api/v1/equipment/radars/${id}`)
  },

  // ========== 传感器模型（占位） ==========
  async getSensorModels(params?: {
    page?: number
    page_size?: number
    search?: string
    sensor_type?: string
  }): Promise<PaginatedResponse<SensorModel>> {
    const response = await api.get('/api/v1/equipment/sensors', { params })
    return response.data
  },

  async deleteSensorModel(id: number | string): Promise<void> {
    await api.delete(`/api/v1/equipment/sensors/${id}`)
  },

  // ========== 地图模型 ==========
  async getMapModels(params?: {
    page?: number
    page_size?: number
    search?: string
  }): Promise<PaginatedResponse<MapModel>> {
    const response = await api.get('/api/v1/equipment/maps', { params })
    return response.data
  },

  async createMapModel(data: Record<string, unknown>): Promise<MapModel> {
    const response = await api.post('/api/v1/equipment/maps', data)
    return response.data
  },

  async deleteMapModel(id: number | string): Promise<void> {
    await api.delete(`/api/v1/equipment/maps/${id}`)
  },

  // ========== 批量操作 ==========
  async batchDeleteAircraft(ids: number[]): Promise<{ message: string; deleted_count: number }> {
    const response = await api.post('/api/v1/equipment/aircraft/batch-delete', { aircraft_ids: ids })
    return response.data
  },

  async batchDeleteMissiles(ids: number[]): Promise<{ message: string; deleted_count: number }> {
    const response = await api.post('/api/v1/equipment/missiles/batch-delete', { ids })
    return response.data
  },

  async batchDeleteRadars(ids: number[]): Promise<{ message: string; deleted_count: number }> {
    const response = await api.post('/api/v1/equipment/radars/batch-delete', { ids })
    return response.data
  },

  // ========== 统计信息 ==========
  async getEquipmentStats(): Promise<{
    aircraft: { total: number; active: number; inactive: number }
    missiles: { total: number; active: number; inactive: number }
    radars: { total: number; active: number; inactive: number }
    sensors: { total: number; active: number; inactive: number }
    maps: { total: number; active: number; inactive: number }
    summary: { total: number; active: number; inactive: number }
  }> {
    const response = await api.get('/api/v1/equipment/stats')
    return response.data
  },

  // ========== 仿真模型 API（从仿真代码读取） ==========
  async getSimAircraftModels(params?: {
    page?: number
    page_size?: number
    search?: string
    country?: string
    generation?: string
    airframe_type?: string
    is_manned?: string  // 兼容旧参数
    sort_field?: string
    sort_order?: string
  }): Promise<PaginatedResponse<AircraftModel>> {
    const response = await api.get('/api/v1/sim-models/aircraft', { params })
    return response.data
  },

  async getSimMissileModels(params?: {
    page?: number
    page_size?: number
    search?: string
    guidance_type?: string
  }): Promise<PaginatedResponse<MissileModel>> {
    const response = await api.get('/api/v1/sim-models/missiles', { params })
    return response.data
  },

  async getSimRadarModels(params?: {
    page?: number
    page_size?: number
    search?: string
  }): Promise<PaginatedResponse<RadarModel>> {
    const response = await api.get('/api/v1/sim-models/radars', { params })
    return response.data
  },

  async getSimSensorModels(params?: {
    page?: number
    page_size?: number
    search?: string
    sensor_type?: string  // irst, rwr, maws, eo
  }): Promise<PaginatedResponse<SensorModel>> {
    const response = await api.get('/api/v1/sim-models/sensors', { params })
    return response.data
  },

  async getSimCountermeasureModels(params?: {
    page?: number
    page_size?: number
    search?: string
    cm_type?: string
  }): Promise<PaginatedResponse<CountermeasureModel>> {
    const response = await api.get('/api/v1/sim-models/countermeasures', { params })
    return response.data
  },

  async getSimStats(): Promise<{
    aircraft: { total: number; active: number; inactive: number }
    missiles: { total: number; active: number; inactive: number; by_type?: { IR: number; SARH: number; ARH: number } }
    radars: { total: number; active: number; inactive: number }
    sensors: { total: number; active: number; inactive: number; by_type?: { IRST: number; RWR: number; MAWS: number; EO: number } }
    countermeasures?: { total: number; active: number; inactive: number; by_type?: { flare: number; chaff: number } }
    maps?: { total: number; active: number; inactive: number }
    summary: { total: number; active: number; inactive: number }
    source: string
  }> {
    const response = await api.get('/api/v1/sim-models/stats')
    return response.data
  },

  async getAvailableSimModels(): Promise<{
    aircraft: string[]
    missiles: string[]
    radars: string[]
    sensors?: Record<string, string[]>
    countermeasures?: string[]
  }> {
    const response = await api.get('/api/v1/sim-models/available')
    return response.data
  },

  // ========== 场景编辑器配置选项 API ==========
  // 这些 API 从 system_configs 获取预定义配置
  /**
   * 获取飞机型号选项（用于场景编辑器）
   */
  async getAircraftOptions(): Promise<{ items: AircraftOption[] }> {
    const response = await api.get('/api/v1/equipment/options/aircraft')
    return response.data
  },

  /**
   * 获取导弹型号选项（用于场景编辑器）
   */
  async getMissileOptions(guidanceType?: string): Promise<{ items: MissileOption[] }> {
    const params = guidanceType ? { guidance_type: guidanceType } : undefined
    const response = await api.get('/api/v1/equipment/options/missiles', { params })
    return response.data
  },

  /**
   * 获取雷达型号选项（用于场景编辑器）
   */
  async getRadarOptions(): Promise<{ items: RadarOption[] }> {
    const response = await api.get('/api/v1/equipment/options/radars')
    return response.data
  },

  /**
   * 获取传感器型号选项（用于场景编辑器）
   */
  async getSensorOptions(sensorType?: string): Promise<{ items: SensorOption[] }> {
    const params = sensorType ? { sensor_type: sensorType } : undefined
    const response = await api.get('/api/v1/equipment/options/sensors', { params })
    return response.data
  },

  /**
   * 一次性获取所有装备配置选项
   */
  async getAllEquipmentOptions(): Promise<AllEquipmentOptions> {
    const response = await api.get('/api/v1/equipment/options/all')
    return response.data
  },

  /**
   * 获取飞机型号详细配置
   */
  async getAircraftOptionDetail(model: string): Promise<AircraftOptionDetail> {
    const response = await api.get(`/api/v1/equipment/options/aircraft/${model}`)
    return response.data
  },

  /**
   * 获取导弹型号详细配置
   */
  async getMissileOptionDetail(model: string): Promise<MissileOptionDetail> {
    const response = await api.get(`/api/v1/equipment/options/missiles/${model}`)
    return response.data
  },

  /**
   * 获取雷达型号详细配置
   */
  async getRadarOptionDetail(model: string): Promise<RadarOptionDetail> {
    const response = await api.get(`/api/v1/equipment/options/radars/${model}`)
    return response.data
  },

  /**
   * 获取传感器型号详细配置
   */
  async getSensorOptionDetail(model: string): Promise<SensorOptionDetail> {
    const response = await api.get(`/api/v1/equipment/options/sensors/${model}`)
    return response.data
  },
}

// ========== 场景编辑器配置选项类型 ==========

/** 飞机型号选项 */
export interface AircraftOption {
  id: string
  name: string
  model: string
  aircraft_type?: string
  country?: string
  generation?: string
  default_missile_type?: string
  default_radar?: string
  default_irst?: string
  default_rwr?: string
  default_maws?: string
  default_eo?: string
  max_missiles?: number
  default_missiles?: number
  max_cannon_ammo?: number
  max_chaff?: number
  default_chaff_type?: string
  max_flare?: number
  default_flare_type?: string
}

/** 导弹型号选项 */
export interface MissileOption {
  id: string
  name: string
  model: string
  guidance_type?: 'IR' | 'SARH' | 'ARH'
  max_range?: number
}

/** 雷达型号选项 */
export interface RadarOption {
  id: string
  name: string
  model: string
  max_range?: number
  eccm_capability?: number
}

/** 传感器型号选项 */
export interface SensorOption {
  id: string
  name: string
  model: string
  sensor_type?: 'IRST' | 'RWR' | 'MAWS' | 'EO'
  max_range?: number
  country?: string
}

/** 所有装备选项 */
export interface AllEquipmentOptions {
  aircraft: AircraftOption[]
  missiles: MissileOption[]
  radars: RadarOption[]
  sensors: SensorOption[]
}

/** 飞机详细配置 */
export interface AircraftOptionDetail {
  name: string
  model: string
  aircraft_type?: string
  country?: string
  generation?: string
  max_health?: number
  armor_factor?: number
  max_missiles?: number
  max_cannon_ammo?: number
  cannon_damage_per_hit?: number
  max_chaff?: number
  default_chaff_type?: string
  max_flare?: number
  default_flare_type?: string
  rcs_front?: number
  rcs_side?: number
  rcs_rear?: number
  default_radar?: string
  default_irst?: string
  default_rwr?: string
  default_maws?: string
  vulnerability?: number
  is_expendable?: boolean
}

/** 导弹详细配置 */
export interface MissileOptionDetail {
  name: string
  model: string
  guidance_type?: string
  max_range?: number
  min_range?: number
  max_speed?: number
  max_overload?: number
  seeker_fov?: number
  seeker_range?: number
  lock_angle?: number
  kill_radius?: number
  ecm_resistance?: number
  flare_resistance?: number
  chaff_resistance?: number
}

/** 雷达详细配置 */
export interface RadarOptionDetail {
  name: string
  model: string
  max_range?: number
  azimuth_fov?: number
  elevation_fov?: number
  scan_rate?: number
  track_capacity?: number
  eccm_capability?: number
}

/** 传感器详细配置 */
export interface SensorOptionDetail {
  name: string
  model: string
  sensor_type?: string
  country?: string
  max_range?: number
  min_range?: number
  azimuth_fov?: number
  elevation_fov?: number
  scan_rate?: number
  track_capacity?: number
  detection_probability?: number
  ecm_resistance?: number
}

export default equipmentService
