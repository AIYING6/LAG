# 子系统配置速查（`combat_config` / 场景 yaml）

> 唯一配置源：`envs/JSBSim/system_configs/`。新增字段须同时更新 `combat_config.py` 与 `scenario_loader.py` 白名单。

---

## 1. 主开关（`enable_*`）

| 字段 | 默认 | 模块 | 输出 `info` 键 |
|------|------|------|----------------|
| `enable_sensor_system` | false | 感知 / 雷达 | `sensors` |
| `enable_sensor_fusion` | true | 航迹融合 | `unified_picture` |
| `enable_communication` | false | 通信 | `comm_network`, `comm_messages`, `comm_events` |
| `enable_situation_awareness` | false | 态势摘要 | `situation` |
| `enable_measurement_noise` | false | 测量误差 | 融合航迹误差字段 |
| `enable_formation_system` | false | 编队 | `formation`, `formations`, `formation_store` |
| `enable_command_decision` | false | 指挥决策 | `command_decision`, `commands` |
| `enable_task_plan_output` | true | 任务方案 | `command_plans`, `execution_metrics` |
| `enable_auto_command_execution` | false | 任务执行 | `task_assignment` |
| `enable_action_blender` | false | RL 混合 | （动作层，无独立 info） |
| `enable_path_planning` | false | 路径规划 | `path_planning` |
| `enable_threat_assessment` | false | E1 威胁 | 增强 `situation[uid]` |
| `enable_battlefield_assessment` | false | E2 战场 | `battlefield` |
| `enable_effectiveness_eval` | false | E3 效能 | `effectiveness` |
| `enable_cluster_snapshot` | false | 数据面聚合 | `cluster_snapshot` |
| `enable_fuel_termination` | false | 燃料终止 | task done 条件 |

**基线原则：** 以上开关默认 false（`enable_sensor_fusion` / `enable_task_plan_output` 除外），全关时与 LAG 原版行为一致。

---

## 2. 感知

| 字段 | 默认 | 说明 |
|------|------|------|
| `radar_on_at_start` | true | 开局雷达开 |
| `max_air_tracks` | 10 | 同时跟踪目标数（▲ 10 目标） |
| `detection_min_range_m` | 10000 | 探测距离对标（▲ 10 km） |
| `position_error_horizontal_m` | 1.0 | 水平误差界 |
| `position_error_vertical_m` | 0.5 | 垂直误差界 |
| `velocity_error_mps` | 0.5 | 速度误差界 |
| `recognition_enabled` | false | EO 识别 |
| `eo_identification_range_m` | 30000 | EO 识别距离 |
| `use_sensor_obs` | false | 场景 yaml：obs 扩展（不改默认维度） |

---

## 3. 通信

| 字段 | 默认 | 说明 |
|------|------|------|
| `comm_max_range_m` | 200000 | 链路最大距离（验收 yaml 常用 2000） |
| `comm_latency_mode` | low | `low` / `high` |
| `comm_low_latency_ms` | 50 | 低时延 |
| `comm_high_latency_ms` | 500 | 高时延 |
| `comm_packet_loss` | 0.0 | 丢包率 |
| `comm_jamming` | false | 干扰 |
| `enable_comm_mesh` | true | 多跳 mesh |
| `enable_ground_station_link` | true | 地面站链路 |
| `ground_station_link_down` | false | 地面站受限 |
| `comm_rtb_on_link_down_s` | 0.0 | 断链 N 秒后 RTB（0=禁用） |
| `comm_udp_enabled` | false | UDP JSON 导出 |
| `comm_udp_host` | 127.0.0.1 | UDP 目标 |
| `comm_udp_port` | 17777 | UDP 端口 |

---

## 4. 编队

| 字段 | 默认 | 说明 |
|------|------|------|
| `formation_target_spacing_m` | 1000 | 目标间距 |
| `formation_spacing_tolerance_m` | 500 | 容差 |
| `enable_dynamic_formation` | false | 动态换队形 |
| `enable_formation_split_merge` | true | 拆分/合并 |
| `enable_formation_datalink` | true | 编队数据链 |

场景 yaml：`formations:` 块定义队形与成员。

---

## 5. 指挥与协同

| 字段 | 默认 | 说明 |
|------|------|------|
| `command_decision_interval` | 1.0 | 决策周期（秒） |
| `command_tracking_mode` | preset_route | `preset_route` / `proportional_nav` / `periodic_loop` |
| `command_path_planning_linkage` | false | 指挥驱动路径算法 |
| `engagement_rule` | WEAPONS_FREE | `WEAPONS_HOLD` 等 |
| `auto_reposition_enabled` | false | 自动补位 |
| `action_high_level_weight` | 0.4 | RL blend 权重 |
| `command_use_battlefield_assessment` | false | 战场分 → RTB/交战 |
| `command_battlefield_withdraw_score` | -0.3 | 撤退阈值 |
| `use_command_obs` | false | 场景 yaml：obs 扩展 |

协同流水线：`enable_action_blender` 或 `enable_auto_command_execution` 为 true 时启用 `COORDINATED_PHASE_ORDER`。

---

## 6. 路径规划

| 字段 | 默认 | 说明 |
|------|------|------|
| `path_planning_mode` | threat_avoidance | `straight` / `patrol` / `threat_avoidance` / `grid_astar` |
| `path_use_situation_threats` | true | 读态势威胁绕障 |
| `path_replan_interval` | 1.0 | 重规划间隔 |

---

## 7. 评估（E1–E3）

| 字段 | 默认 | 说明 |
|------|------|------|
| `enable_threat_assessment` | false | E1 |
| `threat_*_distance_m` | 5k/15k/30k/50k | 距离档 |
| `threat_w_*` | 0.15–0.25 | 加权系数 |
| `enable_battlefield_assessment` | false | E2 |
| `battlefield_update_interval_s` | 1.0 | 战场更新节流 |
| `bf_*_weight` | — | 兵力/位置/威胁/资源权重 |
| `enable_effectiveness_eval` | false | E3 |
| `effectiveness_report_interval` | 0 | 0=仅 episode 结束 |
| `effectiveness_track_sa` | true | SA 分统计 |

**推荐验收组合：** `3v3/NoWeapon/AssessmentAcceptance`、`3v3/ShootMissile/AssessmentAcceptance`。

---

## 8. 数据面（只读聚合，非集群编排）

| 字段 | 默认 | 说明 |
|------|------|------|
| `enable_cluster_snapshot` | false | 写入 `info["cluster_snapshot"]` |
| `comm_udp_enabled` | false | 步末 UDP 广播 snapshot |

实现：`systems/cluster/snapshot.py`（无 `ClusterCoordinator`）。

---

## 9. 常用验收场景

| 场景 | 验证域 |
|------|--------|
| `3v3/NoWeapon/SensorSelfplay` | 感知 |
| `3v3/NoWeapon/CommAcceptance` | 通信 2 km |
| `5v5/NoWeapon/CommandAcceptance` | 指挥 5 架 |
| `3v3/NoWeapon/FormationSelfplay` | 编队 |
| `2v2/NoWeapon/PatrolPathPlanning` | 路径 |
| `3v3/NoWeapon/AssessmentAcceptance` | 评估 E1–E3 |
| `3v3/ShootMissile/CommandSelfplay` | 全栈 + 导弹 |
