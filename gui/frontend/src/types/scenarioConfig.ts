/**
 * 场景编辑器配置类型定义
 * 涵盖项目中所有YAML配置文件的完整配置项
 */

// ============================================================
//                        基础类型
// ============================================================

/**
 * 任务类型
 */
export type TaskType =
  // 单机控制任务
  | 'heading'
  | 'HumanFreeFly'
  // 1v1对抗
  | 'singlecombat'
  | 'singlecombat_shoot'
  | 'singlecombat_dodge_missile'
  | 'hierarchical_singlecombat'
  | 'hierarchical_singlecombat_shoot'
  | 'hierarchical_singlecombat_dodge_missile'
  // 多机对抗
  | 'multiplecombat'
  | 'multiplecombat_shoot'
  | 'multiplecombat_dodge'
  | 'hierarchical_multiplecombat'
  | 'hierarchical_multiplecombat_shoot'
  | 'hierarchical_multiplecombat_dodge'
  // 人机交互
  | 'HumanSingleCombat'

/**
 * 基线智能体类型
 */
export type BaselineType = 'pursue' | 'maneuver' | 'dodge' | 'straight'

/**
 * 飞机类型
 */
export type AircraftType = 
  | 'fixed_wing'        // 固定翼
  | 'rotary_wing'       // 旋翼

/**
 * 编队角色
 */
export type FormationRole = 'leader' | 'wingman' | 'free'

/**
 * 数据链类型
 */
export type DataLinkType = 'standard' | 'enhanced' | 'stealth'

/**
 * 战术模式
 */
export type TacticsMode = 'recommend' | 'fixed' | 'phase'

/**
 * 路径规划模式
 */
export type PathPlanningMode = 
  | 'direct' 
  | 'threat_avoidance' 
  | 'terrain_following' 
  | 'optimal_time' 
  | 'optimal_fuel'

// ============================================================
//                       飞机配置
// ============================================================

/**
 * 飞机初始状态
 */
export interface AircraftInitState {
  ic_long_gc_deg: number    // 经度
  ic_lat_geod_deg: number   // 纬度
  ic_h_sl_ft: number        // 高度（英尺）
  ic_psi_true_deg: number   // 航向（度）
  ic_u_fps: number          // 速度（英尺/秒）
}

/**
 * 飞机配置（YAML格式中的aircraft_configs）
 */
export interface AircraftConfig {
  color: 'Red' | 'Blue'
  model: string
  init_state: AircraftInitState
  
  // 导弹数量（仅用于导弹任务）- 其他装备由模型库自动加载
  missile?: number
  
  // 单机控制任务专用配置
  max_heading_increment?: number      // 最大航向增量（度）
  max_altitude_increment?: number     // 最大高度增量（英尺）
  max_velocities_u_increment?: number // 最大速度增量（米）
  check_interval?: number             // 检查间隔（秒）
  
  // 高级配置（协同作战）
  aircraft_type?: AircraftType        // 飞机类型
  formation_role?: FormationRole      // 编队角色
  formation_id?: string               // 编队标识
  datalink_type?: DataLinkType        // 数据链类型
  autonomy_level?: number             // 自主等级 (0-5)
  
  // 装备覆盖配置（可选，不配置则使用模型默认值）
  missile_type?: string               // 指定导弹型号（覆盖默认）
  missile_loadout?: string[]          // 详细导弹挂载列表
  cannon_ammo?: number                // 机炮弹药数量
  chaff_count?: number                // 箔条数量
  flare_count?: number                // 热焰弹数量
  flare_advanced?: boolean            // 使用高级热焰弹（MJU-10/B，双发齐射+更强干扰）
  max_fuel_lbs?: number               // 最大燃油量（lbs）
  init_fuel_lbs?: number              // 初始燃油量（lbs）
  init_fuel_fraction?: number         // 初始燃油比例 (0-1)
  fuel_fraction?: number              // 初始燃油比例别名（兼容）
  radar_model?: string                // 雷达型号（覆盖默认）
  irst_model?: string                 // IRST 型号（覆盖默认）
  rwr_model?: string                  // RWR 型号（覆盖默认）
  maws_model?: string                 // MAWS 型号（覆盖默认）
  eo_model?: string                   // EO 型号（覆盖默认）
  default_irst?: string               // 兼容旧字段
  default_rwr?: string                // 兼容旧字段
  default_maws?: string               // 兼容旧字段
  default_eo?: string                 // 兼容旧字段
  assigned_task?: string              // 预分配任务 (ATTACK/DEFEND/ESCORT/PATROL等)
}

// ============================================================
//                     完整YAML配置
// ============================================================

/**
 * 完整的YAML配置
 */
export interface YamlConfig {
  // ==================== 任务配置 ====================
  task: TaskType
  
  // ==================== 仿真参数 ====================
  sim_freq: number                    // 仿真频率 (Hz)
  agent_interaction_steps: number     // 智能体交互步长
  max_steps: number                   // 最大步数
  
  // ==================== 终止条件 ====================
  altitude_limit: number              // 最低高度限制
  acceleration_limit_x: number        // X轴加速度限制 (G)
  acceleration_limit_y: number        // Y轴加速度限制 (G)
  acceleration_limit_z: number        // Z轴加速度限制 (G)
  use_aircraft_g_limits?: boolean     // 使用飞机配置的过载限制
  
  // ----- 燃料终止条件 -----
  use_fuel_termination?: boolean      // 燃料耗尽终止
  fuel_threshold?: number             // 燃料耗尽阈值 (比例)
  fuel_exhausted_penalty?: boolean    // 燃料耗尽惩罚
  low_fuel_warning_threshold?: number // 低燃料警告阈值
  critical_fuel_threshold?: number    // 危急燃料阈值
  
  // ==================== 基线智能体配置 ====================
  use_baseline?: boolean              // 是否使用基线智能体
  baseline_type?: BaselineType        // 基线智能体类型
  
  // ==================== 飞机配置 ====================
  aircraft_configs: Record<string, AircraftConfig>
  
  // ==================== 编队配置（可选） ====================
  formations?: Record<string, {
    leader: string                        // 长机ID
    wingmen: string[]                     // 僚机ID列表
    formation_type: string                // 编队类型
    spacing: number                       // 编队间距 (m)
  }>
  
  // ==================== 武器参数（导弹任务） ====================
  max_attack_angle?: number           // 最大攻击角度（度）
  max_attack_distance?: number        // 最大攻击距离（米）
  min_attack_interval?: number        // 最小攻击间隔（步）
  default_missile_model?: string      // 默认导弹型号
  
  // ----- 干扰弹/航炮（可选）-----
  use_countermeasures?: boolean       // 启用干扰弹动作
  use_artillery?: boolean             // 启用航炮
  chaff_release_count?: number        // 箔条释放数量
  flare_release_count?: number        // 热焰弹释放数量
  cannon_ammo_per_step?: number       // 航炮每步弹药消耗
  
  // ==================== 战场设置 ====================
  battle_field_center: [number, number, number]  // [经度, 纬度, 高度]
  
  // ==================== 奖励配置 ====================
  // 动态奖励权重（态势感知自适应）
  enable_adaptive_reward_weights?: boolean  // 启用动态奖励权重
  adaptive_reward_mode?: 'situation'        // 动态奖励模式
  adaptive_reward_strength?: number         // 调整强度 (0=纯固定, 1=纯动态)
  adaptive_reward_update_interval?: number  // 权重更新间隔（步数）
  
  // 姿态奖励
  PostureReward_scale?: number
  PostureReward_potential?: boolean
  PostureReward_orientation_version?: string
  PostureReward_range_version?: string
  PostureReward_target_dist?: number
  
  // 高度奖励
  AltitudeReward_scale?: number
  AltitudeReward_potential?: boolean
  AltitudeReward_safe_altitude?: number
  AltitudeReward_danger_altitude?: number
  AltitudeReward_Kv?: number
  
  // 相对高度奖励
  RelativeAltitudeReward_KH?: number
  
  // 航向奖励（heading任务）
  HeadingReward_scale?: number
  HeadingReward_potential?: boolean
  
  // 导弹姿态奖励
  MissilePostureReward_scale?: number
  MissilePostureReward_potential?: boolean
  MissilePostureReward_hit_range?: number
  
  // 射击惩罚奖励
  ShootPenaltyReward_scale?: number
  ShootPenaltyReward_potential?: boolean
  
  // 事件驱动奖励
  EventDrivenReward_scale?: number
  EventDrivenReward_potential?: boolean
  
  // 战术奖励
  TacticalReward_scale?: number
  use_tactical_reward?: boolean
  
  // ==================== 高级功能开关 ====================
  // 传感器系统
  enable_sensor_system?: boolean
  enable_comm_system?: boolean
  use_sensor_obs?: boolean
  sensor_obs_noise?: boolean             // 传感器观测噪声
  sensor_fusion_enabled?: boolean
  radar_detection_range?: number
  radar_azimuth_fov?: number
  radar_elevation_fov?: number
  
  // 态势感知
  enable_situation_awareness?: boolean
  use_situation_obs?: boolean
  
  // 态势感知子模块开关
  situation_enable_profiling?: boolean    // 目标建模
  situation_enable_intent?: boolean       // 意图识别
  situation_enable_prediction?: boolean   // 态势预测
  situation_enable_cooperative?: boolean  // 协同感知
  situation_enable_attack_window?: boolean // 攻击窗口分析
  situation_use_ground_truth?: boolean    // 使用真值
  situation_update_interval?: number      // 更新间隔
  situation_max_targets?: number          // 最大目标数
  
  // 威胁评估参数
  threat_w_distance?: number              // 距离因子权重
  threat_w_angle?: number                 // 角度因子权重
  threat_w_velocity?: number              // 速度因子权重
  threat_w_weapon?: number                // 武器因子权重
  threat_w_situation?: number             // 态势因子权重
  threat_critical_distance?: number       // 危急距离 (m)
  threat_high_distance?: number           // 高威胁距离 (m)
  threat_medium_distance?: number         // 中等威胁距离 (m)
  threat_max_distance?: number            // 最大评估距离 (m)
  threat_min_target_speed?: number        // 最小目标速度 (m/s)
  threat_max_closing_speed?: number       // 最大接近速度 (m/s)
  crossfire_bonus?: number                // 交叉火力加成
  encirclement_bonus?: number             // 包围加成
  sun_advantage_factor?: number           // 太阳优势因子
  cloud_advantage_factor?: number         // 云层优势因子
  terrain_advantage_factor?: number       // 地形优势因子
  
  // 意图识别参数
  intent_update_interval?: number         // 更新间隔（秒）
  intent_prior_weight?: number            // 先验权重
  intent_temporal_decay?: number          // 时间衰减
  intent_attack_distance?: number         // 攻击意图距离阈值 (m)
  intent_lock_angle?: number              // 锁定角度阈值 (度)
  intent_likelihood_smoothing?: number    // 似然平滑系数
  intent_prediction_horizon?: number      // 意图预测时域 (秒)
  intent_prediction_steps?: number        // 意图预测步数
  intent_intercept_closing?: number       // 拦截接近速度阈值 (m/s)
  intent_feature_window?: number          // 特征窗口长度 (秒)
  intent_history_length?: number          // 历史记录长度
  
  // 态势预测参数
  prediction_update_interval?: number     // 预测更新间隔（秒）
  prediction_short_horizon?: number       // 短期预测时域（秒）
  prediction_medium_horizon?: number      // 中期预测时域（秒）
  prediction_long_horizon?: number        // 长期预测时域（秒）
  prediction_history_length?: number      // 预测历史长度
  prediction_detection_range?: number     // 探测阶段距离 (m)
  prediction_approach_range?: number      // 接近阶段距离 (m)
  prediction_merge_range?: number         // 合并阶段距离 (m)
  prediction_engagement_range?: number    // 交战阶段距离 (m)
  
  // 攻击窗口参数
  attack_update_interval?: number         // 更新间隔（秒）
  attack_prediction_horizon?: number      // 预测时域（秒）
  attack_window_threshold?: number        // 窗口阈值
  attack_optimal_threshold?: number       // 最优阈值
  attack_history_length?: number          // 攻击窗口历史长度
  
  // 协同感知参数
  coop_update_interval?: number           // 更新间隔（秒）
  coop_track_timeout?: number             // 航迹超时（秒）
  coop_teammate_timeout?: number          // 队友超时（秒）
  coop_max_teammates?: number             // 最大队友数
  coop_fusion_window?: number             // 融合时间窗口（秒）
  
  // 态势感知管理器
  situation_min_track_quality?: number    // 最小航迹质量
  
  // 目标画像参数
  profile_update_interval?: number        // 画像更新间隔（秒）
  profile_history_length?: number         // 画像历史长度
  profile_behavior_window?: number        // 行为分析窗口（秒）
  
  // 编队指挥决策
  enable_command_decision?: boolean
  enable_auto_command_execution?: boolean
  enable_task_formation_policy?: boolean
  
  // 指挥决策详细参数
  command_decision_interval?: number      // 决策间隔（秒）
  command_assign_min_threat?: number      // 分配任务的最小威胁值
  command_send_threat_warning?: boolean   // 发送威胁告警
  command_warning_interval?: number       // 告警间隔（秒）
  command_auto_formation?: boolean        // 自动调整编队
  command_execution_interval?: number     // 命令执行间隔（秒）
  formation_change_interval?: number      // 队形变换间隔（秒）
  
  // 指挥决策阈值
  command_min_threat_engage?: number      // 交战最小威胁
  command_critical_threat?: number        // 危急威胁等级
  command_low_fuel_threshold?: number     // 低燃油阈值
  command_low_health_threshold?: number   // 低生命阈值
  
  // 任务规划
  use_mission_obs?: boolean
  use_task_execution_reward?: boolean
  enable_effectiveness_eval?: boolean
  effectiveness_report_interval?: number
  
  // 任务引导
  enable_mission_guidance?: boolean
  mission_guidance_mode?: string          // blend / override
  mission_guidance_weight?: number
  mission_guidance_heading_gain?: number
  mission_guidance_altitude_gain?: number
  mission_guidance_altitude_scale?: number // 高度增益缩放
  mission_guidance_unmanned_only?: boolean
  mission_guidance_min_autonomy?: number  // 最低自主等级要求
  
  // 战术库
  enable_tactics_module?: boolean
  tactics_config?: string
  tactics_mode?: TacticsMode
  tactics_recommend_top_k?: number
  tactics_update_interval?: number
  tactics_skip_when_assigned?: boolean
  enable_battlefield_assessment?: boolean
  enable_tactic_discovery?: boolean
  tactic_success_threshold?: number
  tactics_update_elo?: boolean
  enable_auto_tactics?: boolean
  
  // 战术切换控制
  tactic_switch_cooldown?: number         // 战术切换冷却（秒）
  force_switch_on_threat?: boolean        // 威胁时强制切换
  tactics_fixed?: string                  // 固定战术ID（fixed模式用）
  tactics_elo_baseline?: string           // ELO基线战术ID
  
  // 战术推荐权重
  rec_eval_weight?: number                // 评估得分权重
  rec_elo_weight?: number                 // ELO排名权重
  rec_situation_weight?: number           // 态势匹配权重
  rec_diversity?: number                  // 多样性惩罚因子
  
  // 战术评估权重
  eval_weight_applicability?: number      // 适用性权重
  eval_weight_success_rate?: number       // 成功率权重
  eval_weight_risk?: number               // 风险权重
  eval_weight_resource_cost?: number      // 资源消耗权重
  eval_weight_confidence?: number         // 置信度权重
  eval_enable_prediction?: boolean        // 评估启用预测
  eval_max_history?: number               // 评估最大历史记录
  
  // 战场评估权重
  bf_force_weight?: number                // 兵力因子权重
  bf_position_weight?: number             // 位置因子权重
  bf_threat_weight?: number               // 威胁因子权重
  bf_resource_weight?: number             // 资源因子权重
  
  // 战术发现参数
  enable_behavior_recording?: boolean     // 启用行为记录
  discovery_auto_run_interval?: number    // 自动运行间隔
  discovery_report_interval?: number      // 报告生成间隔
  discovery_min_cluster_size?: number     // 最小聚类大小
  discovery_similarity_threshold?: number // 相似度阈值
  discovery_reward_threshold?: number     // 高奖励阈值
  discovery_min_confidence?: number       // 最小置信度
  discovery_min_pattern_length?: number   // 最小模式长度
  discovery_min_occurrence?: number       // 最小出现次数
  discovery_tactic_name_prefix?: string   // 发现战术名称前缀
  
  // 战术ELO排名
  tactic_base_elo?: number                // 基础ELO值
  tactic_k_factor?: number                // K因子
  tactic_win_threshold?: number           // 胜负判定阈值
  
  // 战术监控/验证/可视化
  monitor_max_records?: number            // 监控最大记录数
  monitor_enabled?: boolean               // 启用战术监控
  monitor_detailed?: boolean              // 详细监控
  validator_strict_mode?: boolean         // 验证严格模式
  
  // 任务规划参数
  task_allocator_max_assignments?: number
  task_allocator_min_score?: number
  task_allocator_allow_shared?: boolean
  task_allocator_method?: string          // GREEDY/HUNGARIAN/AUCTION
  
  // 任务分配权重
  task_distance_weight?: number           // 距离权重
  task_threat_weight?: number             // 威胁权重
  task_angle_weight?: number              // 角度权重
  task_capability_weight?: number         // 能力权重
  task_max_distance?: number              // 最大任务分配距离 (m)
  
  // 拍卖算法参数
  auction_epsilon?: number                // 拍卖 epsilon
  auction_max_iterations?: number         // 拍卖最大迭代次数
  
  // 任务规划器参数
  max_concurrent_missions?: number        // 最大并发任务
  mission_timeout?: number                // 任务超时（秒）
  mission_auto_phase_advance?: boolean    // 自动推进阶段
  
  // 路径规划
  enable_path_planning?: boolean
  path_planning_mode?: PathPlanningMode
  path_apply_guidance?: boolean
  path_replan_interval?: number
  path_grid_resolution?: number
  path_threat_margin?: number
  path_max_iterations?: number
  path_distance_weight?: number
  path_threat_weight?: number
  path_altitude_weight?: number
  path_heading_weight?: number
  use_path_obs?: boolean
  use_path_action?: boolean
  
  // 路径规划详细参数
  path_smooth_iterations?: number         // 平滑迭代次数
  path_smooth_factor?: number             // 平滑因子
  path_replan_threat_threshold?: number   // 重规划威胁阈值
  path_replan_distance_threshold?: number // 重规划距离阈值 (m)
  path_altitude_layers?: number           // 高度层数
  path_altitude_step?: number             // 高度步长 (m)
  terrain_following_altitude?: number     // 地形跟随高度 (m)
  terrain_max_altitude?: number           // 地形跟随最大高度 (m)
  
  // 全局协调系统
  enable_coordination?: boolean           // 全局协调开关
  conflict_resolution_strategy?: number   // 0=优先级，1=协商
  collision_distance?: number             // 碰撞检测距离 (m)
  max_aircraft_per_target?: number        // 每目标最大飞机数
  enable_load_balance?: boolean           // 负载均衡
  
  // 动作融合
  enable_action_blender?: boolean         // 动作融合开关
  action_blend_mode?: string              // override/blend/conditional/hierarchy/smooth
  action_high_level_weight?: number       // 高层权重
  action_transition_duration?: number     // 转换持续时间（秒）
  action_dynamic_weight?: boolean         // 动态权重
  blend_weight_throttle?: number          // 油门融合权重
  blend_weight_aileron?: number           // 副翼融合权重
  blend_weight_elevator?: number          // 升降舵融合权重
  blend_weight_rudder?: number            // 方向舵融合权重
  
  // 层级反馈
  enable_hierarchy_feedback?: boolean     // 层级反馈开关
  hierarchy_reward_scale?: number         // 层级奖励缩放
  enable_reward_shaping?: boolean         // 奖励塑形
  feedback_max_history?: number           // 反馈最大历史
  
  // 决策解释器
  enable_decision_explainer?: boolean     // 决策解释开关
  explanation_level?: number              // 0=无，1=简要，2=详细
  max_explanation_history?: number        // 解释最大历史
  enable_decision_explanation?: boolean   // 决策解释启用
  
  // Shapley 特征归因分析
  enable_shapley_analysis?: boolean       // Shapley 分析开关
  shapley_num_samples?: number            // 蒙特卡洛采样次数
  shapley_obs_dim?: number                // 观测空间维度
  shapley_use_running_baseline?: boolean  // 使用运行均值基线
  shapley_max_history?: number            // 分析历史上限
  shapley_batch_size?: number             // Shapley 批大小
  enable_shapley_explainer?: boolean      // Shapley 解释器启用
  
  // 任务完成判定
  mission_complete_hold_steps?: number
  attack_complete_distance?: number
  defend_safe_distance?: number
  escort_complete_distance?: number
  mission_waypoint_defend_offset?: number
  mission_waypoint_escort_offset?: number
  
  // 观察空间扩展
  use_tactical_obs?: boolean
  use_formation_obs?: boolean
  use_comm_obs?: boolean
  use_comm_filtered_obs?: boolean         // 通信过滤队友观测
  
  // 编队奖励
  use_formation_rewards?: boolean
  use_expendable_reward?: boolean
  FormationKeepingReward_scale?: number
  FormationKeepingReward_tolerance?: number
  LeadershipReward_scale?: number
  CoordinatedAttackReward_scale?: number
  CoordinatedAttackReward_timeout?: number
  CommunicationReward_scale?: number
  DataLinkDependencyReward_scale?: number
  
  // 编队奖励详细参数
  formation_desired_distance?: number     // 期望编队间距 (m)
  formation_max_deviation?: number        // 最大偏离距离 (m)
  formation_deviation_penalty?: number    // 偏离惩罚系数
  formation_keeping_bonus?: number        // 保持编队奖励
  
  // 长机指挥详细参数
  wingman_alive_bonus?: number            // 僚机存活奖励
  wingman_lost_penalty?: number           // 僚机损失惩罚
  wingman_damaged_penalty?: number        // 僚机受损惩罚
  
  // 协同攻击详细参数
  coordinated_kill_bonus?: number         // 协同击杀奖励
  same_target_bonus?: number              // 同一目标奖励
  
  // 通信奖励详细参数
  command_execution_bonus?: number        // 命令执行奖励
  track_share_bonus?: number              // 航迹共享奖励
  threat_warning_bonus?: number           // 威胁告警奖励
  
  // 数据链奖励详细参数
  datalink_lost_penalty?: number          // 数据链丢失惩罚
  autonomous_action_penalty?: number      // 无授权行动惩罚
  
  // 无人机消耗奖励详细参数
  decoy_success_bonus?: number            // 诱饵成功奖励
  protect_leader_bonus?: number           // 保护长机奖励
  manned_survival_weight?: number         // 有人机生存权重
  uav_survival_weight?: number            // 无人机生存权重
  
  // 资源管理奖励参数
  use_resource_management_reward?: boolean // 启用资源管理奖励
  missile_waste_penalty?: number          // 导弹浪费惩罚
  countermeasure_waste_penalty?: number   // 干扰弹浪费惩罚
  
  // 战术奖励详细参数
  tactical_health_weight?: number         // 生命值权重
  tactical_fuel_weight?: number           // 燃料权重
  tactical_weapon_weight?: number         // 武器权重
  tactical_missile_warning_penalty?: number // 导弹来袭惩罚
  tactical_damage_penalty?: number        // 受损惩罚
  tactical_locked_penalty?: number        // 被雷达锁定惩罚
  tactical_combat_ready_bonus?: number    // 战斗就绪奖励
  
  // 任务执行奖励参数
  attack_progress_scale?: number          // 攻击进度奖励缩放
  defend_progress_scale?: number          // 防御进度奖励缩放
  escort_progress_scale?: number          // 护航进度奖励缩放
  escort_desired_distance?: number        // 护航期望距离 (m)
  task_progress_clip?: number             // 进度裁剪值
}

// ============================================================
//                     UI辅助类型
// ============================================================

/**
 * 飞机信息（用于UI编辑）
 */
export interface AircraftInfo {
  id: string
  name: string
  coalition: 'Red' | 'Blue'
  model: string
  position: {
    longitude: number
    latitude: number
    altitude: number  // 米
  }
  heading: number     // 度
  speed: number       // 米/秒
  missiles: number    // 导弹数量（用于显示，其他装备由模型库自动加载）
  
  // 高级配置（协同作战）
  aircraftType?: AircraftType
  formationRole?: FormationRole
  formationId?: string
  datalinkType?: DataLinkType
  autonomyLevel?: number

  /** 集群控制：仿真 / 实飞部署模式 */
  deploymentMode?: 'simulation' | 'real_flight'

  // 单机控制任务配置
  maxHeadingIncrement?: number
  maxAltitudeIncrement?: number
  maxVelocitiesIncrement?: number
  checkInterval?: number
  
  // 装备覆盖配置（可选，不配置则使用模型默认值）
  missileType?: string                // 指定导弹型号（覆盖全局默认）
  missileLoadout?: string[]           // 详细导弹挂载列表
  cannonAmmo?: number                 // 机炮弹药数量（覆盖默认）
  chaffCount?: number                 // 箔条数量（覆盖默认）
  flareCount?: number                 // 热焰弹数量（覆盖默认）
  flareAdvanced?: boolean             // 使用高级热焰弹（MJU-10/B）
  maxFuelLbs?: number                 // 最大燃油量（lbs）
  initFuelLbs?: number                // 初始燃油量（lbs）
  initFuelFraction?: number           // 初始燃油比例 (0-1)
  radarModel?: string                 // 雷达型号（覆盖默认）
  irstModel?: string                  // IRST 型号
  rwrModel?: string                   // RWR 型号
  mawsModel?: string                  // MAWS 型号
  eoModel?: string                    // EO 型号
  assignedTask?: string               // 预分配任务
}

/**
 * 场景类型
 */
export type ScenarioCategory = '1' | '1v1' | '2v2' | '3v2' | '3v3' | '4v4' | '3v5' | 'custom'

/**
 * 武器类型
 */
export type WeaponCategory = 'NoWeapon' | 'ShootMissile' | 'DodgeMissile'

/**
 * 控制结构类型
 */
export type ControlStructure = 'direct' | 'hierarchical'

/**
 * 对战模式类型
 */
export type BattleMode = 'selfplay' | 'baseline' | 'shared'

/**
 * 训练模式（组合类型，用于兼容旧代码）
 */
export type TrainingMode = 
  | 'Selfplay'           // 自对弈
  | 'vsBaseline'         // 对抗基线
  | 'HierarchySelfplay'  // 分层自对弈
  | 'HierarchyVsBaseline'// 分层对抗基线
  | 'Cooperative'        // 协同作战
  | 'FullFeature'        // 全功能

// ============================================================
//                     默认配置
// ============================================================

/**
 * 默认YAML配置
 */
export const DEFAULT_YAML_CONFIG: YamlConfig = {
  // 任务配置
  task: 'hierarchical_singlecombat_shoot',
  
  // 仿真参数
  sim_freq: 60,
  agent_interaction_steps: 12,
  max_steps: 1000,
  
  // 终止条件
  altitude_limit: 2500,
  acceleration_limit_x: 10.0,
  acceleration_limit_y: 10.0,
  acceleration_limit_z: 10.0,
  use_aircraft_g_limits: true,
  
  // 飞机配置
  aircraft_configs: {},
  
  // 武器参数
  max_attack_angle: 45,
  max_attack_distance: 14000,
  min_attack_interval: 125, // 多机任务使用更长间隔
  default_missile_model: 'AIM-120C',
  
  // 战场设置
  battle_field_center: [120.0, 60.0, 0.0],
  
  // 姿态奖励
  PostureReward_scale: 15.0,
  PostureReward_potential: true,
  PostureReward_orientation_version: 'v2',
  PostureReward_range_version: 'v3',
  
  // 高度奖励
  AltitudeReward_safe_altitude: 4.0,
  AltitudeReward_danger_altitude: 3.5,
  AltitudeReward_Kv: 0.2,
  
  // 导弹姿态奖励
  MissilePostureReward_scale: 10.0,
  MissilePostureReward_hit_range: 3000,
  
  // 事件驱动奖励
  EventDrivenReward_scale: 1.0,
  EventDrivenReward_potential: true,
  
  // 战术奖励
  TacticalReward_scale: 5.0,
  use_tactical_reward: true,
}

/**
 * 高级功能默认配置（用于启用高级功能时的默认值）
 */
export const ADVANCED_FEATURES_DEFAULTS = {
  // 动态奖励权重
  enable_adaptive_reward_weights: true,
  adaptive_reward_mode: 'situation' as const,
  adaptive_reward_strength: 0.5,
  adaptive_reward_update_interval: 5,
  
  // 传感器系统
  enable_sensor_system: true,
  enable_comm_system: true,
  use_sensor_obs: true,
  sensor_fusion_enabled: true,
  radar_detection_range: 80000,
  radar_azimuth_fov: 120,
  radar_elevation_fov: 60,
  
  // 态势感知系统
  enable_situation_awareness: true,
  use_situation_obs: true,
  situation_enable_profiling: true,
  situation_enable_intent: true,
  situation_enable_prediction: true,
  situation_enable_cooperative: true,
  situation_enable_attack_window: true,
  situation_use_ground_truth: true,
  situation_update_interval: 0.5,
  situation_max_targets: 8,
  
  // 威胁评估
  threat_w_distance: 0.25,
  threat_w_angle: 0.20,
  threat_w_velocity: 0.15,
  threat_w_weapon: 0.20,
  threat_w_situation: 0.20,
  threat_critical_distance: 5000.0,
  threat_high_distance: 15000.0,
  threat_medium_distance: 30000.0,
  threat_max_distance: 50000.0,
  threat_min_target_speed: 10.0,
  threat_max_closing_speed: 500.0,
  crossfire_bonus: 0.2,
  encirclement_bonus: 0.3,
  sun_advantage_factor: 0.15,
  cloud_advantage_factor: 0.1,
  terrain_advantage_factor: 0.1,
  
  // 意图识别
  intent_update_interval: 0.5,
  intent_prior_weight: 0.3,
  intent_temporal_decay: 0.95,
  intent_attack_distance: 30000.0,
  intent_lock_angle: 30.0,
  intent_likelihood_smoothing: 0.1,
  intent_prediction_horizon: 30.0,
  intent_prediction_steps: 6,
  intent_intercept_closing: 100.0,
  intent_feature_window: 10.0,
  intent_history_length: 50,
  
  // 态势预测
  prediction_update_interval: 1.0,
  prediction_short_horizon: 10.0,
  prediction_medium_horizon: 30.0,
  prediction_long_horizon: 60.0,
  prediction_history_length: 50,
  prediction_detection_range: 80000.0,
  prediction_approach_range: 50000.0,
  prediction_merge_range: 20000.0,
  prediction_engagement_range: 10000.0,
  
  // 攻击窗口
  attack_update_interval: 0.2,
  attack_prediction_horizon: 30.0,
  attack_window_threshold: 0.3,
  attack_optimal_threshold: 0.7,
  attack_history_length: 50,
  
  // 协同感知
  coop_update_interval: 0.5,
  coop_track_timeout: 10.0,
  coop_teammate_timeout: 5.0,
  coop_max_teammates: 8,
  coop_fusion_window: 2.0,
  
  // 态势感知管理器
  situation_min_track_quality: 2,
  
  // 目标画像
  profile_update_interval: 0.5,
  profile_history_length: 100,
  profile_behavior_window: 10.0,
  
  // 编队指挥决策
  enable_command_decision: true,
  enable_auto_command_execution: true,
  enable_task_formation_policy: true,
  command_decision_interval: 1.0,
  command_assign_min_threat: 0.3,
  command_send_threat_warning: true,
  command_warning_interval: 2.0,
  command_auto_formation: false,
  command_execution_interval: 1.0,
  formation_change_interval: 3.0,
  command_min_threat_engage: 0.3,
  command_critical_threat: 4,
  command_low_fuel_threshold: 0.2,
  command_low_health_threshold: 0.3,
  
  // 任务规划
  use_mission_obs: true,
  use_task_execution_reward: true,
  enable_effectiveness_eval: true,
  effectiveness_report_interval: 50,
  
  // 战术库
  enable_tactics_module: true,
  tactics_config: 'default_tactics',
  tactics_mode: 'recommend' as TacticsMode,
  tactics_recommend_top_k: 1,
  tactics_update_interval: 1.0,
  tactics_skip_when_assigned: true,
  enable_battlefield_assessment: true,
  enable_tactic_discovery: true,
  tactic_success_threshold: 0.0,
  tactics_update_elo: false,
  
  // 任务规划参数
  task_allocator_max_assignments: 4,
  task_allocator_min_score: 0.2,
  task_allocator_allow_shared: false,
  task_allocator_method: 'HUNGARIAN',
  task_distance_weight: 0.4,
  task_threat_weight: 0.3,
  task_angle_weight: 0.2,
  task_capability_weight: 0.1,
  task_max_distance: 50000.0,
  auction_epsilon: 0.1,
  auction_max_iterations: 100,
  max_concurrent_missions: 3,
  mission_timeout: 3600.0,
  mission_auto_phase_advance: true,
  
  // 战术 ELO 排名
  tactic_base_elo: 1000.0,
  tactic_k_factor: 32.0,
  tactic_win_threshold: 100.0,

  // 战术切换控制
  tactic_switch_cooldown: 3.0,
  force_switch_on_threat: true,
  
  // 战术推荐权重
  rec_eval_weight: 0.4,
  rec_elo_weight: 0.3,
  rec_situation_weight: 0.3,
  rec_diversity: 0.1,
  
  // 战术评估权重
  eval_weight_applicability: 0.3,
  eval_weight_success_rate: 0.3,
  eval_weight_risk: 0.2,
  eval_weight_resource_cost: 0.1,
  eval_weight_confidence: 0.1,
  
  // 战场评估权重
  bf_force_weight: 0.3,
  bf_position_weight: 0.3,
  bf_threat_weight: 0.2,
  bf_resource_weight: 0.2,
  
  // 战术评估扩展
  eval_enable_prediction: true,
  eval_max_history: 1000,
  
  // 战术发现参数
  enable_behavior_recording: true,
  discovery_auto_run_interval: 100,
  discovery_report_interval: 100,
  discovery_min_cluster_size: 5,
  discovery_similarity_threshold: 0.8,
  discovery_reward_threshold: 100.0,
  discovery_min_confidence: 0.3,
  discovery_min_pattern_length: 3,
  discovery_min_occurrence: 3,
  discovery_tactic_name_prefix: 'discovered',
  
  // 战术监控/验证
  monitor_max_records: 10000,
  monitor_enabled: true,
  monitor_detailed: true,
  validator_strict_mode: false,
  
  // 任务引导
  enable_mission_guidance: false,
  mission_guidance_mode: 'blend',
  mission_guidance_weight: 0.4,
  mission_guidance_heading_gain: 1.2,
  mission_guidance_altitude_gain: 0.8,
  mission_guidance_altitude_scale: 1000.0,
  mission_guidance_unmanned_only: false,
  mission_guidance_min_autonomy: 1,
  
  // 全局协调
  enable_coordination: false,
  conflict_resolution_strategy: 0,
  collision_distance: 500.0,
  max_aircraft_per_target: 2,
  enable_load_balance: true,
  
  // 路径规划扩展
  path_replan_distance_threshold: 5000.0,
  terrain_following_altitude: 500.0,
  terrain_max_altitude: 2000.0,
  
  // 动作融合
  enable_action_blender: false,
  action_blend_mode: 'blend',
  action_high_level_weight: 0.7,
  action_transition_duration: 1.0,
  action_dynamic_weight: true,
  blend_weight_throttle: 0.5,
  blend_weight_aileron: 0.7,
  blend_weight_elevator: 0.7,
  blend_weight_rudder: 0.6,
  
  // 层级反馈
  enable_hierarchy_feedback: false,
  hierarchy_reward_scale: 1.0,
  enable_reward_shaping: true,
  feedback_max_history: 1000,
  
  // 决策解释器
  enable_decision_explainer: false,
  explanation_level: 1,
  max_explanation_history: 50,
  enable_decision_explanation: true,
  
  // Shapley 分析
  enable_shapley_analysis: false,
  shapley_num_samples: 100,
  shapley_obs_dim: 21,
  shapley_use_running_baseline: true,
  shapley_max_history: 100,
  shapley_batch_size: 32,
  enable_shapley_explainer: true,
  
  // 资源管理奖励
  use_resource_management_reward: true,
  missile_waste_penalty: -2.0,
  countermeasure_waste_penalty: -0.5,
  
  // 无人机消耗奖励详细参数
  decoy_success_bonus: 3.0,
  protect_leader_bonus: 5.0,
  manned_survival_weight: 1.0,
  uav_survival_weight: 0.3,
  
  // 任务完成判定
  mission_complete_hold_steps: 20,
  attack_complete_distance: 1500.0,
  defend_safe_distance: 15000.0,
  escort_complete_distance: 1200.0,
  
  // 观察空间扩展
  use_tactical_obs: true,
  use_formation_obs: true,
  use_comm_obs: true,
  
  // 编队奖励
  use_formation_rewards: true,
  FormationKeepingReward_scale: 0.1,
  FormationKeepingReward_tolerance: 500,
  LeadershipReward_scale: 0.15,
  CoordinatedAttackReward_scale: 0.2,
  CoordinatedAttackReward_timeout: 100,
  CommunicationReward_scale: 0.1,
  DataLinkDependencyReward_scale: 0.15,
  
  // 编队奖励详细参数
  formation_desired_distance: 500.0,
  formation_max_deviation: 1000.0,
  formation_deviation_penalty: -0.001,
  formation_keeping_bonus: 0.05,
  wingman_alive_bonus: 0.1,
  wingman_lost_penalty: -5.0,
  wingman_damaged_penalty: -0.5,
  coordinated_kill_bonus: 5.0,
  same_target_bonus: 1.0,
  command_execution_bonus: 1.0,
  track_share_bonus: 0.1,
  threat_warning_bonus: 0.5,
  datalink_lost_penalty: -2.0,
  autonomous_action_penalty: -1.0,
  
  // 战术奖励详细参数
  tactical_health_weight: 0.3,
  tactical_fuel_weight: 0.1,
  tactical_weapon_weight: 0.2,
  tactical_missile_warning_penalty: -0.5,
  tactical_damage_penalty: -1.0,
  tactical_locked_penalty: -0.3,
  tactical_combat_ready_bonus: 0.1,
  
  // 任务执行奖励参数
  attack_progress_scale: 0.2,
  defend_progress_scale: 0.1,
  escort_progress_scale: 0.1,
  escort_desired_distance: 1000.0,
  task_progress_clip: 0.05,
}

// ============================================================
//                     配置选项
// ============================================================

/**
 * 场景类型选项（简化版）
 */
export const SCENARIO_CATEGORY_OPTIONS: Array<{
  value: ScenarioCategory
  label: string
  description: string
  redCount: number
  blueCount: number
  icon: string
}> = [
  { value: '1', label: '单机控制', description: '单架飞机控制任务，无对抗', redCount: 1, blueCount: 0, icon: '🎯' },
  { value: '1v1', label: '1v1 对抗', description: '一对一空战对抗', redCount: 1, blueCount: 1, icon: '⚔️' },
  { value: 'custom', label: 'N vs M 多机', description: '多机编队对抗，自定义数量', redCount: 2, blueCount: 2, icon: '👥' },
]

/**
 * 武器类型选项（简化版）
 */
export const WEAPON_CATEGORY_OPTIONS: Array<{
  value: WeaponCategory
  label: string
  description: string
  hasMissile: boolean
  icon: string
}> = [
  { value: 'NoWeapon', label: '无武器', description: '纯机动对抗，不携带武器', hasMissile: false, icon: '🛩️' },
  { value: 'ShootMissile', label: '有武器', description: '携带全套武器（导弹、机炮、干扰弹）', hasMissile: true, icon: '🚀' },
  { value: 'DodgeMissile', label: '躲避导弹', description: '敌方自动发射导弹，训练规避/生存', hasMissile: true, icon: '🛡️' },
]

/**
 * 训练模式选项
 */
/**
 * 控制结构选项
 */
export const CONTROL_STRUCTURE_OPTIONS: Array<{
  value: ControlStructure
  label: string
  description: string
  icon: string
}> = [
  { value: 'direct', label: '直接控制', description: '直接输出底层控制量（油门、副翼、升降舵、方向舵）', icon: '🎮' },
  { value: 'hierarchical', label: '分层控制', description: '高层决策输出航向/高度/速度指令，底层自动执行', icon: '🏗️' },
]

/**
 * 对手类型选项
 * 
 * 对 YAML 配置文件的影响：
 * - "baseline" → 写入 use_baseline: true + baseline_type，蓝方由规则 AI 控制
 * - "selfplay" / "shared" → 不写入任何对手配置，双方均为 RL 智能体
 * 
 * 训练时的命令行参数（与 YAML 无关）：
 * - --use-selfplay：开启自对弈机制（对手池、ELO），不指定则不开启
 * - --selfplay-algorithm sp/fsp/pfsp：自对弈算法
 * - --algorithm-name mappo：多智能体协同算法
 * 
 * 这三个选项对 YAML 内容的区别仅在于是否包含基线配置，
 * 其余区别只是文件命名约定（Selfplay.yaml / vsBaseline.yaml / CooperativeCombat.yaml）
 */
export const BATTLE_MODE_OPTIONS: Array<{
  value: BattleMode
  label: string
  description: string
  icon: string
}> = [
  { value: 'selfplay', label: '自对弈', description: '文件命名为 Selfplay，训练时需 --use-selfplay 开启', icon: '🔄' },
  { value: 'baseline', label: '对战基线', description: '文件命名为 vsBaseline，建议在下一步启用基线智能体', icon: '🤖' },
  { value: 'shared', label: '协同作战', description: '文件命名为 CooperativeCombat，侧重多机协同配合', icon: '🤝' },
]

/**
 * 从控制结构和对战模式推断训练模式
 */
export function getTrainingMode(controlStructure: ControlStructure, battleMode: BattleMode): TrainingMode {
  if (controlStructure === 'hierarchical') {
    if (battleMode === 'baseline') return 'HierarchyVsBaseline'
    return 'HierarchySelfplay'
  } else {
    if (battleMode === 'baseline') return 'vsBaseline'
    if (battleMode === 'shared') return 'Cooperative'
    return 'Selfplay'
  }
}

/**
 * 单机任务类型选项
 */
export const SINGLE_TASK_OPTIONS: Array<{
  value: TaskType
  label: string
  description: string
}> = [
  { value: 'heading', label: '航向控制', description: '航向、高度、速度控制' },
  { value: 'HumanFreeFly', label: '自由飞行', description: '人机交互自由飞行' },
]

/**
 * 完整任务类型选项（分组）- 用于新建场景下拉选择
 */
export interface TaskTypeOption {
  value: TaskType
  label: string
  description?: string
}

export interface TaskTypeGroup {
  group: string
  options: TaskTypeOption[]
}

/**
 * 基线智能体类型选项
 */
export const BASELINE_TYPE_OPTIONS: Array<{
  value: BaselineType
  label: string
  description: string
}> = [
  { value: 'pursue', label: '追踪', description: '追踪目标' },
  { value: 'maneuver', label: '机动', description: '随机机动' },
  { value: 'dodge', label: '规避', description: '规避攻击' },
  { value: 'straight', label: '直线', description: '直线飞行' },
]

/**
 * 导弹型号选项
 */
export const MISSILE_MODEL_OPTIONS: Array<{
  value: string
  label: string
  type: 'IR' | 'SARH' | 'ARH'
  description: string
}> = [
  // 红外制导 (IR)
  { value: 'AIM-9L', label: 'AIM-9L', type: 'IR', description: '近距红外制导，18km射程' },
  { value: 'AIM-9M', label: 'AIM-9M', type: 'IR', description: '改进型红外，抗干扰增强' },
  { value: 'AIM-9X', label: 'AIM-9X', type: 'IR', description: '先进红外，离轴90°发射' },
  { value: 'PL-5E', label: 'PL-5E', type: 'IR', description: '近距红外制导，16km射程' },
  { value: 'PL-8', label: 'PL-8', type: 'IR', description: '中距红外制导，20km射程' },
  // 半主动雷达 (SARH)
  { value: 'AIM-7M', label: 'AIM-7M', type: 'SARH', description: '中距半主动雷达，70km射程' },
  { value: 'PL-11', label: 'PL-11', type: 'SARH', description: '中距半主动雷达，60km射程' },
  // 主动雷达 (ARH)
  { value: 'AIM-120A', label: 'AIM-120A', type: 'ARH', description: '中距主动雷达，75km射程' },
  { value: 'AIM-120C', label: 'AIM-120C', type: 'ARH', description: '改进型AMRAAM，105km射程' },
  { value: 'AIM-120D', label: 'AIM-120D', type: 'ARH', description: '最新型AMRAAM，160km射程' },
  { value: 'PL-12', label: 'PL-12', type: 'ARH', description: '中距主动雷达，100km射程' },
  { value: 'PL-15', label: 'PL-15', type: 'ARH', description: '远距主动雷达，200km射程' },
]

const RADAR_GUIDED_MISSILE_TYPES = new Set(['SARH', 'ARH'])
const MISSILE_TYPE_BY_MODEL = new Map(
  MISSILE_MODEL_OPTIONS.map(option => [option.value.toUpperCase(), option.type] as const)
)

export function isRadarGuidedMissileModel(model?: string | null): boolean {
  if (!model) return false
  const missileType = MISSILE_TYPE_BY_MODEL.get(model.trim().toUpperCase())
  return missileType ? RADAR_GUIDED_MISSILE_TYPES.has(missileType) : false
}

/**
 * 雷达型号选项
 */
export const RADAR_MODEL_OPTIONS: Array<{
  value: string
  label: string
  type: 'Mech' | 'PESA' | 'AESA'
  description: string
}> = [
  // 机械扫描
  { value: 'APG-68', label: 'APG-68', type: 'Mech', description: 'F-16C/D，80km探测' },
  { value: 'APG-63', label: 'APG-63', type: 'Mech', description: 'F-15A-D，160km探测' },
  { value: 'N001', label: 'N001', type: 'Mech', description: 'Su-27，120km探测' },
  // 相控阵 PESA
  { value: 'N011M', label: 'N011M Bars', type: 'PESA', description: 'Su-30MKI，200km探测' },
  { value: 'N035', label: 'N035 Irbis', type: 'PESA', description: 'Su-35，350km探测' },
  // 有源相控阵 AESA
  { value: 'APG-77', label: 'APG-77', type: 'AESA', description: 'F-22，250km探测' },
  { value: 'APG-81', label: 'APG-81', type: 'AESA', description: 'F-35，200km探测' },
  { value: 'Type1475', label: 'Type 1475', type: 'AESA', description: 'J-10C，180km探测' },
  { value: 'Type1493', label: 'Type 1493', type: 'AESA', description: 'J-20，230km探测' },
  { value: 'KLJ-7A', label: 'KLJ-7A', type: 'AESA', description: 'JF-17 Block3，130km探测' },
]

/**
 * 飞机型号配置（与后端 AIRCRAFT_DEFAULTS 对应）
 */
export interface AircraftModelConfig {
  value: string           // JSBSim 模型名
  label: string           // 显示名称
  description: string
  country: string
  generation: string
  defaultAircraftType: AircraftType  // 该机型对应的默认飞机类型
  // 默认装备
  maxMissiles: number
  maxCannonAmmo: number
  maxChaff: number
  maxFlare: number
  defaultRadar: string | null
  defaultMissile: string  // 根据国家分配默认导弹
  defaultSensors: string[]  // 默认传感器列表（如 ['IRST', 'RWR', 'MAWS']）
  defaultIrst: string | null  // 默认IRST
  defaultRwr: string | null  // 默认RWR
  defaultMaws: string | null  // 默认MAWS
  defaultEo: string | null  // 默认EO光电传感器
}

export const AIRCRAFT_MODEL_OPTIONS: AircraftModelConfig[] = [
  {
    value: 'fixed_wing', label: '翼龙-1', description: '翼龙-1 固定翼作战平台',
    country: 'CN', generation: 'standard', defaultAircraftType: 'fixed_wing',
    maxMissiles: 6, maxCannonAmmo: 500, maxChaff: 40, maxFlare: 40,
    defaultRadar: 'APG-68', defaultMissile: 'AIM-9X',
    defaultSensors: ['IRST', 'RWR', 'MAWS'],
    defaultIrst: 'Generic', defaultRwr: 'ALR-56M', defaultMaws: 'AAR-57', defaultEo: null,
  },
  {
    value: 'rotary_wing', label: '彩虹-811', description: '彩虹-811 旋翼作战平台',
    country: 'CN', generation: 'standard', defaultAircraftType: 'rotary_wing',
    maxMissiles: 4, maxCannonAmmo: 1200, maxChaff: 30, maxFlare: 30,
    defaultRadar: 'APG-68', defaultMissile: 'AIM-9L',
    defaultSensors: ['RWR', 'MAWS', 'EO'],
    defaultIrst: null, defaultRwr: 'Generic', defaultMaws: 'AAR-57', defaultEo: 'Generic',
  },
]

/**
 * 获取飞机型号配置
 */
export function getAircraftModelConfig(model: string): AircraftModelConfig | undefined {
  return AIRCRAFT_MODEL_OPTIONS.find(m => m.value === model)
}

/**
 * 飞机类型选项（高级配置）
 */
export const AIRCRAFT_TYPE_OPTIONS: Array<{
  value: AircraftType
  label: string
  description: string
}> = [
  { value: 'fixed_wing', label: '翼龙-1', description: '翼龙-1 固定翼作战平台' },
  { value: 'rotary_wing', label: '彩虹-811', description: '彩虹-811 旋翼作战平台' },
]

/**
 * 飞机类型默认配置
 */
export const AIRCRAFT_TYPE_DEFAULTS: Record<AircraftType, {
  autonomyLevel: number
  datalinkType: DataLinkType
}> = {
  fixed_wing: { autonomyLevel: 5, datalinkType: 'standard' },
  rotary_wing: { autonomyLevel: 5, datalinkType: 'standard' },
}

/**
 * 编队角色选项
 */
export const FORMATION_ROLE_OPTIONS: Array<{
  value: FormationRole
  label: string
  description: string
}> = [
  { value: 'leader', label: '长机', description: '指挥僚机' },
  { value: 'wingman', label: '僚机', description: '跟随长机' },
  { value: 'free', label: '自由', description: '无编队约束' },
]

/**
 * 数据链类型选项
 */
export const DATALINK_TYPE_OPTIONS: Array<{
  value: DataLinkType
  label: string
  description: string
}> = [
  { value: 'standard', label: '标准数据链', description: '100km, 50ms延迟' },
  { value: 'enhanced', label: '增强数据链', description: '200km, 20ms延迟' },
  { value: 'stealth', label: '隐身数据链', description: '50km, 100ms延迟, 低截获' },
]

// ============================================================
//                     工具函数
// ============================================================
/**
 * 英尺/秒转米/秒
 */
export const fpsToMps = (fps: number): number => fps * 0.3048

/**
 * 米/秒转英尺/秒
 */
export const mpsToFps = (mps: number): number => mps / 0.3048

/**
 * 根据场景配置推断任务类型
 * 
 * 参数说明：
 * - scenarioCategory: 场景规模（'1' / '1v1' / 'custom'）
 * - weaponCategory: 武器配置（NoWeapon / ShootMissile / DodgeMissile）
 * - controlStructure: 控制结构（direct / hierarchical），直接决定 task 前缀
 * - singleTaskType: 单机模式下的具体任务类型（heading / HumanFreeFly）
 * 
 * 返回值必须是 Python 后端 load_task() 能识别的合法 task 字符串（共 15 种）
 */
export const inferTaskType = (
  scenarioCategory: ScenarioCategory,
  weaponCategory: WeaponCategory,
  controlStructure: ControlStructure,
  singleTaskType?: TaskType
): TaskType => {
  // 单机控制任务：直接使用指定的任务类型
  if (scenarioCategory === '1') {
    return singleTaskType || 'heading'
  }
  
  const isHierarchical = controlStructure === 'hierarchical'
  const isMulti = scenarioCategory !== '1v1'
  
  // 确定基础任务类型
  let baseTask = isMulti ? 'multiplecombat' : 'singlecombat'
  
  // 添加分层前缀
  if (isHierarchical) {
    baseTask = 'hierarchical_' + baseTask
  }
  
  // 添加武器后缀
  if (weaponCategory === 'ShootMissile') {
    baseTask += '_shoot'
  } else if (weaponCategory === 'DodgeMissile') {
    // Python 后端约定：
    // - 1v1 躲弹：singlecombat_dodge_missile（带 _missile 后缀）
    // - 多机躲弹：multiplecombat_dodge（不带 _missile 后缀）
    if (isMulti) baseTask += '_dodge'
    else baseTask += '_dodge_missile'
  }
  
  return baseTask as TaskType
}

/**
 * 生成飞机 ID（与 YAML / overlay 一致）。
 * ``index`` 为 0-based：0 → A0100 / B0100，1 → A0200 / B0200。
 */
export const generateAircraftId = (coalition: 'Red' | 'Blue', index: number): string => {
  const prefix = coalition === 'Red' ? 'A' : 'B'
  return `${prefix}${(index + 1).toString().padStart(2, '0')}00`
}

/**
 * 根据飞机数量生成场景类型字符串
 */
export const getScenarioCategoryFromCounts = (
  redCount: number,
  blueCount: number
): string => {
  // 单机控制任务
  if (redCount === 1 && blueCount === 0) {
    return '1'
  }
  // NvM 对抗任务
  return `${redCount}v${blueCount}`
}

/**
 * 根据配置自动生成场景文件名
 */
export const generateScenarioFileName = (
  redCount: number,
  blueCount: number,
  controlStructure: ControlStructure,
  battleMode: BattleMode,
  singleTaskType?: TaskType
): string => {
  const isBaseline = battleMode === 'baseline'
  // 单机控制任务：使用任务类型作为文件名
  if (redCount === 1 && blueCount === 0) {
    return singleTaskType || 'heading'
  }
  
  // 1v1 任务
  if (redCount === 1 && blueCount === 1) {
    if (controlStructure === 'hierarchical') {
      if (isBaseline) {
        return 'HierarchyVsBaseline'
      }
      return 'HierarchySelfplay'
    }
    if (isBaseline) {
      return 'vsBaseline'
    }
    return 'Selfplay'
  }
  
  // NvM 多机任务 - 共享学习/协同作战
  if (battleMode === 'shared') {
    return 'CooperativeCombat'
  }
  
  // 分层控制
  if (controlStructure === 'hierarchical') {
    if (isBaseline) {
      return 'HierarchyVsBaseline'
    }
    return 'HierarchySelfplay'
  }
  
  // 扁平控制
  if (isBaseline) {
    return 'vsBaseline'
  }
  return 'Selfplay'
}

/**
 * 获取场景保存路径（根据飞机数量自动生成）
 */
export const getScenarioPath = (
  redCount: number,
  blueCount: number,
  weaponCategory: WeaponCategory,
  controlStructure: ControlStructure,
  battleMode: BattleMode,
  singleTaskType?: TaskType
): string => {
  const scenarioType = getScenarioCategoryFromCounts(redCount, blueCount)
  const fileName = generateScenarioFileName(redCount, blueCount, controlStructure, battleMode, singleTaskType)
  const name = `${fileName}.yaml`
  
  // 单机控制任务
  if (redCount === 1 && blueCount === 0) {
    return `1/${name}`
  }
  
  // 对抗任务
  return `${scenarioType}/${weaponCategory}/${name}`
}

/**
 * 判断是否为导弹任务
 */
export const isMissileTask = (task: TaskType): boolean => {
  // 注意：多机躲弹任务为 multiplecombat_dodge（不包含 dodge_missile 子串）
  return task.includes('shoot') || task.includes('dodge')
}

/**
 * 判断是否为控制任务
 */
export const isControlTask = (task: TaskType): boolean => {
  return task === 'heading' || task === 'HumanFreeFly'
}
/**
 * 判断是否为多机任务
 */
export const isMultiTask = (task: TaskType): boolean => {
  return task.includes('multiple')
}

/**
 * 根据任务类型推断训练所需的 env_name 参数
 * 
 * 训练入口 (train_jsbsim.py) 需要 --env-name 来选择正确的环境类：
 *   - heading / HumanFreeFly → SingleControl
 *   - singlecombat* / HumanSingleCombat → SingleCombat
 *   - multiplecombat* → MultipleCombat
 */
export type EnvName = 'SingleControl' | 'SingleCombat' | 'MultipleCombat'
