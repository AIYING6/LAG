# LAG 感知模块 CAC 借鉴迁移计划

> 目标：对标《技术指标要求》与 CAC `03_sensor_communication_situation.md`，在 LAG 现有六模块架构下补齐感知能力。  
> 原则：**先满足 ▲/★ 验收指标，再逐步扩展**；优先移植 CAC 已验证逻辑，避免全量复制 90 个 systems 文件。

> **完成度快照（2025-06）：** Phase 1–3 仿真后端已完成；Phase 4 未开始；UI/实飞不在本仓库范围。  
> **验收场景：** `envs/JSBSim/configs/3v3/NoWeapon/SensorSelfplay.yaml`

---

### 1.1 LAG 现状（`systems/perception/`）

| 能力 | 状态 |
|------|------|
| 扫描雷达 ON/OFF、飞机+导弹探测 | ✅ |
| 空间索引加速 | ✅ |
| 队友共享航迹（`communication/datalink`） | ✅ |
| 态势摘要（`assessment.py`） | ✅ 保留；融合开启时由 `situation/manager.py` 派生 |
| obs 门控（`use_sensor_obs` / `use_situation_obs`） | ✅ |
| 测量误差模型（`measurement.py`） | ✅ 需 `enable_measurement_noise: true` |
| 10 目标并发跟踪容量（`max_air_tracks` / `radar.max_tracks`） | ✅ |
| 雷达 + 数据链融合（`fusion/sensor_fusion.py`） | ✅ |
| 统一态势图（`ctx.info["unified_picture"]`） | ✅ |
| EO 识别 + `video_feed_id` 占位 | ✅ 需 `recognition_enabled` + `eo_enabled` |
| 通信链路质量/中断（`communication/link_quality.py`） | ✅ 输出 `comm_network` |
| IRST / RWR / MAWS 多源融合 | ❌ Phase 4 |
| 前端节点面板 / 视频 UI | ❌ 待前端对接 |
| 独立 `perception_config.py` / `sensor_config.py` | ⏸ 字段已并入 `combat_config` + `aircraft_config` |

### 1.2 CAC 可借鉴源（`D:\CAC\envs\JSBSim\`）

| CAC 路径 | 借鉴价值 |
|----------|----------|
| `system_configs/sensor_config.py` | IRST/RWR/MAWS/EO 配置、`track_capacity=10` |
| `system_configs/radar_config.py` | `max_tws_tracks`、精度/噪声参数 |
| `system_configs/cluster_control_config.py` | **指标文档误差范围**、识别窗口开关 |
| `systems/sensors/sensor_fusion.py` | 多源航迹融合（核心） |
| `systems/sensors/base_sensor.py` | 传感器基类 |
| `systems/sensors/eo_sensor.py` | 目标识别 / 分类 |
| `systems/sensors/irst.py`, `rwr.py`, `maws.py` | 可选扩展传感器 |
| `systems/sensor_system.py` | 多传感器编排 + 融合入口 |
| `systems/situation_awareness/situation_manager.py` | 统一态势管理器 |
| `systems/situation_awareness/threat_assessment.py` | 威胁评估增强 |
| `systems/situation_awareness/attack_window.py` | 攻击窗口（已有简化版） |
| `systems/communication/comm_manager.py` | 链路时延/中断/质量 |
| `docs/jsbsim_subsystems/03_sensor_communication_situation.md` | 规格与验收对照 |

### 1.3 指标文档硬性要求（感知相关）

| 条款 | 要求 | 迁移优先级 | 当前状态 |
|------|------|------------|----------|
| ▲ 指标 4 | 探测 ≥10 km，同时识别 ≥10 空中目标 | P0 | ✅ 数据面（跟踪 10 目标 + EO 识别）；UI 未做 |
| 指标 5 | 水平 ±1 m、垂直 ±0.5 m、速度 ±0.5 m/s | P0 | ✅ `measurement.py` |
| 节点面板 | 探测范围/容量/每目标误差显示 | P0（数据面） | ✅ `sensors` snapshot；❌ 前端 |
| 识别开关 | 有效识别 + 视频回传窗口 | P1 | ✅ 仿真字段；❌ 视频 UI |
| 融合多源 | 统一任务态势图 | P1 | ✅ 雷达+数据链 → `unified_picture` |
| 通信监测 | 链路状态/时延/中断 | P1 | ✅ `comm_network` |

---

## 2. 目标架构（LAG 六模块内落地）

```
systems/
├── perception/
│   ├── coordinator.py          # PerceptionCoordinator（扩展）
│   ├── measurement.py          # 【新】测量误差 + 容量裁剪
│   ├── assessment.py           # 保留，逐步委托给 situation/
│   ├── fusion/
│   │   ├── sensor_fusion.py    # 【迁】CAC sensor_fusion 精简版
│   │   └── fused_track.py      # FusedTrack / TrackQuality
│   ├── situation/
│   │   ├── manager.py          # 【迁】SituationAwarenessManager 精简版
│   │   └── threat.py           # ThreatAssessment 精简版
│   └── sensors/
│       ├── radar.py            # 扩展：容量、噪声、估计输出
│       ├── sensor_system.py    # 扩展：可选 EO/MAWS
│       └── eo_sensor.py        # 【迁】P1 识别
├── communication/
│   ├── datalink.py             # 保留
│   └── link_quality.py         # 【新/迁】链路质量模型
└── ...

system_configs/
├── radar_config.py             # 扩展 max_tracks、误差参数
├── sensor_config.py            # 【迁】EO/MAWS 最小配置
├── perception_config.py        # 【新】误差范围、容量、识别开关
└── scenario_loader.py          # 注册新 combat/perception 键
```

**设计约束（继承 CAC 文档）：**

- 上层（指挥/路径规划/obs）**只消费融合航迹或 `unified_picture`**，不直接读雷达私有 contact。
- RL 训练路径保持可关闭：`enable_sensor_system=false` 时行为与现 LAG 一致。

---

## 3. 分阶段实施

### Phase 0：基线与接口冻结（0.5 天）

**目的：** 避免迁移期间破坏现有测试与 RL 场景。

- [x] 在 `docs/perception_cac_migration_plan.md` 旁补充验收用例列表（见 §6）
- [x] 确认 `PerceptionCoordinator.update()` 输出 schema 版本字段：`perception_schema_version: 1`
- [ ] 跑通现有 `test_sensor_system.py`、`test_obs_extensions.py`（PyTorch 环境 DLL 问题待本地修复）

**不改行为**，只文档化当前 `ctx.info["sensors"]` / `ctx.info["situation"]` 字段。

---

### Phase 1：测量误差 + 跟踪容量（P0，2–3 天）

**对标：** ▲ 指标 4、指标 5、节点面板「探测范围/容量/误差」

#### 1.1 配置层

**借鉴：** `CAC/system_configs/cluster_control_config.py`、`radar_config.py`

新增 `system_configs/perception_config.py`（或扩展 `combat_config.py`）：

```python
# 默认值对齐指标文档
detection_min_range_m: 10000          # 显示/验收用下限
max_air_tracks: 10                    # 同时跟踪空中目标上限
position_error_horizontal_m: [-1, 1]  # 水平 NE/NW 或 E/N
position_error_vertical_m: [-0.5, 0.5]
velocity_error_mps: [-0.5, 0.5]
enable_measurement_noise: true
radar_max_tracks: 10                  # 写入 radar_config
```

扩展 `radar_config.py`：

- `max_tracks`（默认 10，对应 CAC `max_tws_tracks`）
- `range_accuracy_m`、`angle_accuracy_deg`（可选，用于误差推导）

`scenario_loader.py` 增加对应 YAML 键。

#### 1.2 运行时

**借鉴：** CAC `base_radar.py` 中 `lateral_noise` 思路；`cluster_control` 的 `DetectedTargetInfo` 结构

新增 `perception/measurement.py`：

```python
def apply_measurement_noise(true_pos, true_vel, combat/perception_cfg, rng) -> (est_pos, est_vel, errors)
def clip_track_capacity(contacts, max_tracks) -> list  # 按距离/威胁排序截断
```

扩展 `sensors/radar.py` / `sensor_system.py`：

- contact 增加 `estimated_position`、`estimated_velocity`
- 增加 `position_error`（horizontal/vertical）、`velocity_error` 字典
- `get_state_dict()` 输出 `max_range_m`、`track_capacity`、`active_tracks`

扩展 `coordinator.py`：

```python
ctx.info["sensors"][uid] = {
    ...,
    "detection_range_m": radar.config.max_range,
    "track_capacity": perception_cfg.max_air_tracks,
    "active_tracks": len(...),
    "contacts": [{ "target_uid", "position_error", "fine_position_error", "velocity_error", ... }],
}
```

#### 1.3 测试

- [x] `test_perception_measurement.py`：误差落在配置区间内；超 10 目标时截断
- [ ] `test_sensor_system.py` 更新：检查 capacity 字段
- [x] 验收：`max_range >= 10000`，`active_tracks <= 10`

**本阶段不迁** IRST/EO/融合，仅雷达 + 误差 + 容量。

---

### Phase 2：传感器融合 + 统一态势（P1，3–4 天）

**对标：** 「融合多源信息，生成统一任务态势图」、指标 9 识别基础

#### 2.1 融合层

**借鉴：** `CAC/systems/sensors/sensor_fusion.py`（~800 行，精简移植）

迁入 `perception/fusion/sensor_fusion.py`：

- 保留：`FusedTrack`、`TrackQuality`、`SensorFusion.update()`、航迹关联、超时清理
- 删减：scipy 全局关联不可用时的降级（LAG 已有 numpy-only 约束时可保留贪心关联）
- 输入：雷达 contact + datalink shared tracks（Phase 1 已带误差）
- 输出：`reliable_tracks` 列表

改造 `sensor_system.py`：

- 内部持有 `SensorFusion` 实例（参考 CAC `sensor_system.py:135`）
- `update()` 末尾调用 fusion，对外 `get_fused_tracks()`

#### 2.2 态势层

**借鉴：** `CAC/systems/situation_awareness/situation_manager.py`（精简）

迁入 `perception/situation/manager.py`：

| CAC 子模块 | LAG 第一阶段 | 说明 |
|------------|--------------|------|
| `ThreatAssessment` | ✅ 迁入精简版 | 替换现有 `assessment.py` 逻辑 |
| `AttackWindowRecognizer` | ✅ 迁入 | 已有 `attack_window_open` 字段对齐 |
| `TargetProfiler` | ⏸ 可选 | P2 |
| `IntentRecognizer` | ❌ 暂不迁 | RL 场景非必须 |
| `SituationPredictor` | ❌ 暂不迁 | P2 |
| `CooperativeAwareness` | ⏸ 部分 | 与 datalink 合并 |

`coordinator.py` 输出：

```python
ctx.info["unified_picture"] = {
    uid: {
        "tracks": [...],           # FusedTrack 序列化
        "threat_summary": {...},
        "nearest_threat": {...},
        "attack_windows": [...],
    }
}
ctx.info["situation"] = ...       # 保留兼容，从 unified_picture 派生
```

#### 2.3 obs / 下游

- `obs_extensions.fill_situation_obs` 改为读 `unified_picture`（fallback 旧 `situation`）
- `command/decision.py` 的 `_build_context` 读 `unified_picture`
- `path_planning/coordinator.py` 威胁区从 fusion tracks 生成（可选）

#### 2.4 测试

- [x] `test_sensor_fusion.py`：多源去重、质量分级、10 航迹上限
- [x] `test_situation_manager.py`（合并在 `test_sensor_fusion.py::TestSituationPictureBuilder`）
- [x] 集成：`SensorSelfplay.yaml` step 后 `unified_picture` 非空（`tests/test_perception_integration.py`）

---

### Phase 3：识别 + EO + 通信链路（P1，2–3 天）

**对标：** 识别开关、视频回传窗口、通信网络状态监测

#### 3.1 EO 识别（最小集）

**借鉴：** `CAC/systems/sensors/eo_sensor.py`、`sensor_config.py` EO 段

- 迁入 `eo_sensor.py`（精简：距离内 `TargetCategory` 分类 + `confidence`）
- `AircraftConfig` 增加 `eo_enabled: bool`（默认 false）
- `recognition_enabled` 开关（来自 `perception_config`）

输出：

```python
contact["recognized"] = True/False
contact["target_type"] = "fighter" | "missile" | "unknown"
contact["video_feed_id"] = uid   # 仿真占位，供 UI 绑定
```

#### 3.2 通信链路质量

**借鉴：** `CAC/systems/communication/comm_manager.py`、`datalink.py` 概率/延迟模型

扩展 `communication/link_quality.py`：

- 链路状态：`up | degraded | down`
- 参数：`latency_ms`、`packet_loss`、`comm_max_range_m`
- 通信中断时：`shared_tracks` 停止更新，已有共享航迹按 TTL decay

`coordinator.py` 追加：

```python
ctx.info["comm_network"] = { uid: { "link_state", "latency_ms", "partners_reachable" } }
```

#### 3.3 测试

- [x] 识别距离内 `recognized=true`；超距 false（`test_perception_phase3.py`）
- [x] 通信中断后共享航迹不再增加 / TTL 衰减（`test_perception_phase3.py`）

---

### Phase 4：可选扩展（P2，按需）

| 模块 | CAC 源 | 说明 |
|------|--------|------|
| IRST | `sensors/irst.py` | 被动探测、抗干扰 |
| RWR | `sensors/rwr.py` | 威胁方向、制导雷达告警 |
| MAWS | `sensors/maws.py` | 替代纯雷达导弹探测 |
| 雷达多模式 | `radar/base_radar.py` | SEARCH/TWS/STT，非 RL 必需 |
| 意图识别 | `intent_recognition.py` | 指挥决策增强 |
| cluster_control 对接 | `cluster_control/controller.py` | 若 LAG 后续做集群 UI |

---

## 4. CAC → LAG 文件映射表

| 优先级 | CAC 源文件 | LAG 目标 | 迁移策略 |
|--------|-----------|----------|----------|
| P0 | `cluster_control_config` 误差字段 | `perception_config.py` | 抄字段定义 + 默认值 |
| P0 | `radar_config.max_tws_tracks` | `radar_config.max_tracks` | 字段重命名 |
| P0 | `base_radar` 噪声逻辑 | `measurement.py` | 抽函数，单元测试 |
| P1 | `sensor_fusion.py` | `perception/fusion/` | 精简 ~40%，去 scipy 硬依赖 |
| P1 | `situation_manager.py` | `perception/situation/manager.py` | 仅 Threat + AttackWindow |
| P1 | `threat_assessment.py` | `perception/situation/threat.py` | 替换 assessment.py |
| P1 | `eo_sensor.py` | `perception/sensors/eo_sensor.py` | 最小识别 |
| P1 | `communication/comm_manager.py` | `communication/link_quality.py` | 链路模型片段 |
| P2 | `irst/rwr/maws` | `perception/sensors/` | 整文件适配 import |
| P2 | `sensor_config.py` 全量 | `system_configs/sensor_config.py` | 与 scenario_loader 集成 |

**不建议迁入 LAG：**

- CAC `tactics/`、`cluster_control/` 全量（与 RL 训练无关）
- CAC 全局 `ConfigAPI` / 单例 `get_config_manager()`（LAG 用 `SystemConfigBundle`  per-env）
- CAC 多型导弹 / 干扰弹（属武器模块，非感知）

---

## 5. 配置与 YAML 示例（验收态）

**正式验收场景：** `envs/JSBSim/configs/3v3/NoWeapon/SensorSelfplay.yaml`

```yaml
# 感知验收 — Phase 1–3 全开
enable_sensor_system: true
enable_communication: true
enable_situation_awareness: true
enable_measurement_noise: true
enable_sensor_fusion: true
recognition_enabled: true
use_sensor_obs: true
use_situation_obs: true

# ▲指标4 / 指标5
max_air_tracks: 10
detection_min_range_m: 10000
position_error_horizontal_m: 1.0    # 半幅 ±1 m
position_error_vertical_m: 0.5      # 半幅 ±0.5 m
velocity_error_mps: 0.5             # 半幅 ±0.5 m/s

# EO + 通信
eo_identification_range_m: 30000
comm_max_range_m: 50000
comm_latency_ms: 50
comm_packet_loss: 0.0
comm_shared_track_ttl_s: 10.0
comm_jamming: false

aircraft_configs:
  A0100:
    radar_enabled: true
    radar_model: GENERIC
    eo_enabled: true
```

---

## 6. 验收标准

### Phase 1 完成定义

- [x] `RadarConfig.max_tracks == 10`，超限时只保留 10 条航迹
- [x] 每个 contact 含 `position_error` / `fine_position_error` / `velocity_error`，数值在配置范围内
- [x] `ctx.info["sensors"][uid]["detection_range_m"] >= 10000`
- [x] `enable_measurement_noise=false` 时与现 LAG 行为一致（回归）
- [x] 新增测试全绿（`test_perception_measurement.py`）

### Phase 2 完成定义

- [x] `ctx.info["unified_picture"]` 存在且与 `situation` 一致
- [x] obs 可读 unified_picture（`obs_extensions._get_situation` fallback）
- [ ] 指挥决策 / path_planning 改读 unified_picture（仍读 `situation`，字段兼容）
- [x] 融合航迹数 ≤ 10；本地+共享去重正确

### Phase 3 完成定义

- [x] `recognition_enabled=true` 且 `eo_enabled=true` 时 contact 含 `recognized`、`target_type`、`video_feed_id`
- [x] `ctx.info["comm_network"]` 反映链路状态
- [x] 通信中断场景测试通过（`test_perception_phase3.py`）

### 整体验收（仍缺项）

- [ ] 前端节点面板绑定 `sensors` / `unified_picture` / `comm_network`
- [ ] 视频回传 UI 绑定 `video_feed_id`
- [ ] Phase 4 可选传感器（IRST/RWR/MAWS）
- [ ] 实飞通信 ≥2 km（实飞环节，非仿真）
- [x] [perception_acceptance_report.md](./perception_acceptance_report.md)（Phase 0–3 仿真验收 ✅）

---

## 7. 风险与对策

| 风险 | 对策 |
|------|------|
| CAC 依赖 scipy / 重型逻辑 | 融合关联提供 numpy 贪心 fallback |
| 全量迁移破坏 RL 训练 | 全部能力默认 **关闭**，仅 SensorSelfplay 等场景显式开启 |
| CAC 与 LAG 仿真器 API 差异（`simulatior.py`） | 适配层：只依赖 `get_position()` / `get_velocity()` / `uid` / `is_alive` |
| 观测维度变化 | Phase 1 不改 obs 维；Phase 2 可选 `use_unified_obs` 开关 |
| 性能（11 架集群） | 继续用 `SpatialIndex`；融合 O(n²) 限制在 10 航迹内 |

---

## 8. 工期估算

| 阶段 | 工作量 | 依赖 |
|------|--------|------|
| Phase 0 基线 | 0.5 天 | — |
| Phase 1 误差+容量 | 2–3 天 | Phase 0 |
| Phase 2 融合+态势 | 3–4 天 | Phase 1 |
| Phase 3 识别+通信 | 2–3 天 | Phase 2 |
| Phase 4 可选 | 按需 | — |

**建议迭代顺序：** Phase 1 → 验收 ▲ 指标 → Phase 2 → Phase 3。

---

## 9. 参考文档

- CAC：`D:\CAC\docs\jsbsim_subsystems\03_sensor_communication_situation.md`
- CAC：`D:\CAC\docs\jsbsim_integration_matrix.md`
- LAG：`docs/simulation_rebuild_plan.md` 阶段 4
- 指标：《技术指标要求》▲ 指标 4/5、节点行为面板探测项

---

## 10. 下一步行动

1. ~~**Phase 1–3 仿真后端**~~ ✅ 已完成（见 §6 勾选）。
2. **前端对接**：节点面板读 `sensors`；态势图读 `unified_picture`；通信面板读 `comm_network`；视频窗口绑 `video_feed_id`。
3. ~~**集成回归**~~ ✅ `tests/test_perception_integration.py`（3v3 SensorSelfplay reset+step）
4. **按需 Phase 4**：IRST/RWR/MAWS、雷达多模式。
5. ~~**验收报告**~~ ✅ [perception_acceptance_report.md](./perception_acceptance_report.md)
