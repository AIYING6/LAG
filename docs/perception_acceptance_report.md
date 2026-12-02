# LAG 感知模块仿真验收报告

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **验收日期** | 2026-06-24 |
| **验收范围** | Phase 0–3 仿真后端（雷达 / 融合 / 态势 / EO 识别） |
| **验收场景** | `3v3/NoWeapon/SensorSelfplay` |
| **参考计划** | [perception_cac_migration_plan.md](./perception_cac_migration_plan.md) |
| **对标依据** | 《技术指标要求》▲ 指标 4/5、节点面板；CAC `03_sensor_communication_situation.md` |

---

## 1. 验收结论

**仿真后端阶段验收通过。**

LAG 仓库内感知模块已完成 Phase 0–3 全部交付物，专项测试 **17 passed**（感知集成 + 测量 + Phase3 + 融合），传感器系统回归 **19 passed**。  
《技术指标要求》中与**前端节点面板、视频回传 UI、IRST/RWR/MAWS 扩展、实飞外场**相关的条款不在本次验收范围内，列入 Phase 4 后续工作。

| 验收层级 | 结论 |
|----------|------|
| Phase 0–3 仿真代码与文档 | **通过** |
| ▲ 10 km 探测 + 10 目标容量 + 测量误差 | **通过**（数据面） |
| 统一态势图 `unified_picture` | **通过** |
| EO 识别 + `video_feed_id` 占位 | **通过**（仿真字段） |
| 整体验收（含 UI / 扩展传感器 / 实飞） | **部分通过**，见 §7 |

---

## 2. 验收范围

### 2.1 纳入本次验收

- 扫描雷达：ON/OFF、飞机/导弹探测、航迹衰减
- 测量误差模型：`measurement.py`（水平/垂直/速度误差界）
- 航迹容量裁剪：`max_air_tracks` / `radar.max_tracks` ≤ 10
- 传感器融合：`fusion/sensor_fusion.py`（雷达 + 数据链）
- 统一态势：`situation/manager.py` → `ctx.info["unified_picture"]`
- EO 识别：`eo_sensor.py` → `recognized` / `target_type` / `video_feed_id`
- 感知协调器：`PerceptionCoordinator` 集成通信与态势
- 通信链路快照消费：`comm_network`（与通信模块联动）
- 验收文档、自动化测试

### 2.2 不纳入本次验收

- 前端节点面板（探测范围/误差/识别状态可视化）
- 视频回传 UI（`video_feed_id` 仅占位）
- IRST / RWR / MAWS 多源传感器（Phase 4 可选）
- ▲ 实飞探测精度外场报告
- 独立 `perception_config.py`（字段已并入 `combat_config`）

---

## 3. 交付物清单

### 3.1 核心代码

| 模块 | 路径 | 说明 |
|------|------|------|
| 感知协调器 | `envs/JSBSim/systems/perception/coordinator.py` | 传感器 + 融合 + 态势 + 通信 |
| 测量误差 | `envs/JSBSim/systems/perception/measurement.py` | 误差界 + 容量裁剪 |
| 传感器融合 | `envs/JSBSim/systems/perception/fusion/sensor_fusion.py` | 雷达/数据链航迹合并 |
| 态势管理 | `envs/JSBSim/systems/perception/situation/manager.py` | `unified_picture` |
| 威胁评估 | `envs/JSBSim/systems/perception/assessment.py` | 态势摘要（兼容层） |
| 雷达 | `envs/JSBSim/systems/perception/sensors/radar.py` | 扫描、航迹、容量 |
| 传感器系统 | `envs/JSBSim/systems/perception/sensors/sensor_system.py` | 多传感器编排 |
| EO 传感器 | `envs/JSBSim/systems/perception/sensors/eo_sensor.py` | 目标识别 |
| 配置 | `envs/JSBSim/system_configs/radar_config.py` | `max_tracks`、探测参数 |

### 3.2 配置与场景

| 文件 | 说明 |
|------|------|
| `envs/JSBSim/configs/3v3/NoWeapon/SensorSelfplay.yaml` | Phase 1–3 全开验收场景 |
| `envs/JSBSim/system_configs/combat_config.py` | `enable_sensor_system`、`max_air_tracks`、识别开关等 |

### 3.3 文档

| 文档 | 说明 |
|------|------|
| [perception_cac_migration_plan.md](./perception_cac_migration_plan.md) | 迁移计划与 Phase 对照 |
| 本文档 | 仿真验收报告 |

### 3.4 测试

| 文件 | 说明 |
|------|------|
| `tests/test_perception_measurement.py` | Phase 1 测量误差 + 容量 |
| `tests/test_sensor_fusion.py` | Phase 2 融合 + unified_picture |
| `tests/test_perception_phase3.py` | Phase 3 EO 识别 + 通信联动 |
| `tests/test_perception_integration.py` | SensorSelfplay 集成 |
| `tests/test_sensor_system.py` | 雷达/数据链/态势回归 |

---

## 4. 功能验收对照

### 4.1 Phase 1 — 测量误差 + 10 目标容量

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 1.1 | 误差在配置界内 | position/velocity error ≤ combat 配置 | **通过** | `test_errors_within_combat_bounds` |
| 1.2 | 零误差直通 | 噪声关闭时误差为 0 | **通过** | `test_zero_errors_passthrough` |
| 1.3 | 容量裁剪 | 超限时保留最近 10 条 | **通过** | `test_air_track_capacity_keeps_closest` |
| 1.4 | 快照含规格 | sensors 含 capacity/range | **通过** | `test_snapshot_includes_capacity_and_specs` |
| 1.5 | 噪声开关 | `enable_measurement_noise=false` 回归 | **通过** | `test_noise_disabled_zeros_errors` |

### 4.2 Phase 2 — 融合 + unified_picture

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 2.1 | 雷达+数据链合并 | 同目标去重融合 | **通过** | `test_radar_and_datalink_merge_same_target` |
| 2.2 | 融合容量 | 航迹数 ≤ 10 | **通过** | `test_air_track_capacity` |
| 2.3 | 测量输入 | SensorSystem → fusion measurements | **通过** | `test_build_fusion_measurements_from_sensor_system` |
| 2.4 | unified_picture | 含 tracks + situation | **通过** | `test_unified_picture_includes_tracks_and_situation` |
| 2.5 | 场景集成 | reset/step 产出 perception info | **通过** | `test_reset_and_step_produces_perception_info` |
| 2.6 | 数据链共享 | 队友航迹经通信共享 | **通过** | `test_shared_tracks_via_communication` |

### 4.3 Phase 3 — EO 识别 + 通信联动

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 3.1 | 识别距离内 | `recognized=true` | **通过** | `test_recognized_within_identification_range` |
| 3.2 | 识别距离外 | `recognized=false` | **通过** | `test_not_recognized_beyond_identification_range` |
| 3.3 | 识别字段 | `target_type` / `video_feed_id` | **通过** | `test_snapshot_includes_recognition_fields` |
| 3.4 | 干扰衰减 | jamming 时共享航迹衰减 | **通过** | `test_jamming_stops_shared_track_updates_and_decays` |
| 3.5 | 断链衰减 | link down 时共享航迹衰减 | **通过** | `test_shared_tracks_decay_when_link_down` |
| 3.6 | comm_network | 链路快照可读 | **通过** | `test_comm_network_snapshot` |

### 4.4 传感器系统回归（补充）

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 4.1 | 雷达扫描 | 波束内探测飞机/导弹 | **通过** | `test_scan_detects_aircraft_in_beam` 等 |
| 4.2 | 默认关闭 | `enable_sensor_system=false` 与基线一致 | **通过** | `test_disabled_by_default` |
| 4.3 | obs 门控 | `use_sensor_obs` 掩码未探测目标 | **通过** | `test_sensor_obs_masks_undetected_enemy_when_radar_off` |

---

## 5. 测试执行记录

**执行环境：** Windows 10；Python 3.11；项目根目录 `D:\Code\RL\LAG-master`

**执行命令：**

```powershell
pytest tests/test_perception_measurement.py `
       tests/test_sensor_fusion.py `
       tests/test_perception_phase3.py `
       tests/test_perception_integration.py -q

pytest tests/test_sensor_system.py -q
```

**执行结果（2026-06-24）：**

```
17 passed（专项）+ 19 passed（传感器回归）
```

| 说明 | 详情 |
|------|------|
| 集成测试依赖 | `test_perception_integration.py` 需 JSBSim 环境；部分 Windows 环境 torch DLL 异常时不影响感知单元测试结论 |

---

## 6. 数据接口摘要

| 键 | 内容 |
|----|------|
| `sensors[uid]` | 雷达状态、探测范围、`active_tracks`、误差规格 |
| `situation[uid]` | 威胁等级、已知敌机/导弹、攻击窗口 |
| `unified_picture[uid]` | 融合航迹 + 态势（指挥/路径规划优先消费） |
| `comm_network[uid]` | 链路状态（见通信验收报告） |

**`unified_picture` 示例（节选）：**

```json
{
  "A0100": {
    "tracks": [
      {
        "track_id": "t_B0100",
        "target_uid": "B0100",
        "position": [12000.0, 0.0, 6000.0],
        "position_error": 0.8,
        "velocity_error": 0.3,
        "recognized": true,
        "target_type": "aircraft",
        "video_feed_id": "eo_A0100_B0100"
      }
    ],
    "situation": {
      "threat_level": "medium",
      "known_enemy_aircraft": ["B0100"],
      "attack_window_open": false
    }
  }
}
```

### 主要配置键

| 键 | 默认值 | 用途 |
|----|--------|------|
| `enable_sensor_system` | false | 感知总开关 |
| `enable_situation_awareness` | false | 态势评估 |
| `enable_measurement_noise` | false | 测量误差 |
| `max_air_tracks` | 10 | 空中目标容量 |
| `detection_min_range_m` | 10000 | 验收探测下限 |
| `recognition_enabled` | false | EO 识别 |
| `use_sensor_obs` / `use_situation_obs` | false | obs 扩展 |

---

## 7. 指标缺口对照

| # | 缺口项 | 仿真侧 | 本次验收 |
|---|--------|--------|----------|
| 1 | ▲ 探测 ≥10 km + 10 目标 | `detection_range_m` + `max_tracks` | **通过** |
| 2 | 测量误差界 | `measurement.py` | **通过** |
| 3 | 统一态势图 | `unified_picture` | **通过** |
| 4 | EO 识别 + 视频占位 | `eo_sensor.py` | **通过**（数据面） |
| 5 | 通信链路监测 | `comm_network` | **通过**（通信模块） |
| 6 | 节点面板 UI | 数据面完整 | **数据面通过**；UI 待 Phase 4 |
| 7 | IRST/RWR/MAWS | — | **未开始** |
| 8 | 实飞外场 | — | **未开始** |

---

## 8. 遗留项与建议（Phase 4）

| 优先级 | 事项 | 建议负责 |
|--------|------|----------|
| P0 | 节点面板绑定 `sensors` / `unified_picture` | 前端 |
| P1 | 视频回传 UI（`video_feed_id`） | 前端 + EO |
| P2 | IRST / RWR / MAWS 扩展传感器 | 仿真可选 |
| P2 | ▲ 实飞探测精度报告 | 外场 |

---

## 9. 验收签字（模板）

| 角色 | 姓名 | 日期 | 意见 |
|------|------|------|------|
| 开发负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |
| 测试负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |
| 项目负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |

**备注：** 本次验收仅覆盖 LAG 仓库 Phase 0–3 仿真后端。

---

## 附录 A：快速回归命令

```powershell
pytest tests/test_perception_measurement.py tests/test_sensor_fusion.py `
       tests/test_perception_phase3.py tests/test_perception_integration.py -q

pytest tests/test_sensor_system.py -q
```

## 附录 B：相关文档索引

- 迁移计划：[perception_cac_migration_plan.md](./perception_cac_migration_plan.md)
- 通信验收：[communication_acceptance_report.md](./communication_acceptance_report.md)
- 指挥验收：[command_acceptance_report.md](./command_acceptance_report.md)
- 仿真总验收：[simulation_acceptance_report.md](./simulation_acceptance_report.md)
