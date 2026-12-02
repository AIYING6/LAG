# LAG 仿真系统验收报告（总册）

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **验收日期** | 2026-06-24 |
| **验收范围** | 仿真重建阶段 1–5 + 5f 评估层 + CAC 迁移模块 Phase 0–3 + 指标 Phase 1 数据面 |
| **对标依据** | 《技术指标要求》；[simulation_rebuild_plan.md](./simulation_rebuild_plan.md) Gate G1–G5 |
| **维护说明** | 各子模块细节见分册验收报告；本文档为投标/收口总览 |

---

## 1. 验收结论

**LAG 仿真后端主线验收通过。**

仓库已完成仿真骨架重建（阶段 1–5）、评估层（5f）、感知/通信/指挥 CAC 迁移 Phase 0–3，以及《技术指标要求》Phase 1 统一数据面。子系统专项测试 **80+ passed**（评估 18 + 子系统 62）；quick 回归 **~35 passed**；全量回归历史基线 **214 passed**（2026-06-24，`pytest tests/`）。

| 验收层级 | 结论 |
|----------|------|
| 阶段 1–5 仿真重建（G1–G5） | **通过** |
| 感知模块 Phase 0–3 | **通过** → [perception_acceptance_report.md](./perception_acceptance_report.md) |
| 通信模块 Phase 0–3 | **通过** → [communication_acceptance_report.md](./communication_acceptance_report.md) |
| 指挥模块 Phase 0–3 | **通过** → [command_acceptance_report.md](./command_acceptance_report.md) |
| 编队 / 路径 / 武器子系统 | **通过**（阶段 5 交付物） |
| 评估层 E1–E3（5f） | **通过** → [assessment_acceptance_report.md](./assessment_acceptance_report.md) |
| 统一数据面 ClusterSnapshot（指标 P1） | **通过** → [cluster_snapshot_schema.md](./cluster_snapshot_schema.md) |
| 整体验收（前端 UI / 实飞 / 11 架 / 集群编排 P2） | **部分通过**，见 §6、§9 |

---

## 2. 验收范围

### 2.1 纳入本次验收

| 域 | 内容 |
|----|------|
| **仿真内核** | JSBSim 步进、调度器、统一配置、武器/导弹生命周期 |
| **感知** | 雷达、融合、`unified_picture`、EO 识别、测量误差 |
| **通信** | 2 km 对标、38 种消息、mesh、断链 RTB、UDP 导出 |
| **指挥** | 规则决策、task_plan、5v5 集群、补位、追踪模式、路径联动 |
| **编队** | 4 种队形、补位事件、`formation_store` |
| **路径规划** | 4 算法、指挥联动 |
| **场景** | 2v2–5v5、CommandSelfplay、CommAcceptance、SensorSelfplay 等 |
| **训练链路** | PPO/MAPPO、vec env、CLI 训练冒烟（未改维度假设） |
| **评估** | E1 威胁 / E2 战场 / E3 效能、指挥联动、benchmark CSV |
| **数据面** | `ClusterSnapshot` 导出、UDP 广播、≥20 信息条目 |

### 2.2 不纳入本次验收

- 集群编排 `ClusterCoordinator`、3 任务 × 3 决策模式（指标 Phase 2）
- Web 前端（实时地图、节点面板、通信/指挥控制面板）
- 双机型图形化导入 UI（数据面已就绪，见指挥验收 §9）
- 11 架集群场景（5v5 已验收）
- ▲ 实飞外场检测报告
- 阶段 6 训练增强 / Web 平台

---

## 3. 分模块验收索引

| 模块 | 分册报告 | 验收场景 | 专项测试 | 演示脚本 |
|------|----------|----------|----------|----------|
| 感知 | [perception_acceptance_report.md](./perception_acceptance_report.md) | `3v3/NoWeapon/SensorSelfplay` | 17 + 19（sensor） | — |
| 通信 | [communication_acceptance_report.md](./communication_acceptance_report.md) | `3v3/NoWeapon/CommAcceptance` | 21 passed, 1 skipped | `scripts/demo/comm_acceptance_demo.py` |
| 指挥 | [command_acceptance_report.md](./command_acceptance_report.md) | `5v5/NoWeapon/CommandAcceptance` | 24 passed | `scripts/demo/command_acceptance_demo.py` |
| 编队 | 本文 §4.4 | `3v3/NoWeapon/FormationSelfplay` 等 | `test_formation_system.py` | — |
| 路径规划 | 本文 §4.5 | `2v2/NoWeapon/PatrolPathPlanning` | `test_path_planning.py` 8 passed | — |
| 武器 | 本文 §4.6 | ShootMissile 系列 | `test_weapon_system.py` | — |
| 评估 | [assessment_acceptance_report.md](./assessment_acceptance_report.md) | `3v3/NoWeapon/AssessmentAcceptance` | 18 passed | `scripts/demo/assessment_acceptance_demo.py` |
| 数据面 | [cluster_snapshot_schema.md](./cluster_snapshot_schema.md) | 任意 CommandSelfplay 等 | `test_cluster_snapshot.py` | UDP 见通信演示 |

**迁移计划（设计依据）：**

- [perception_cac_migration_plan.md](./perception_cac_migration_plan.md)
- [communication_cac_migration_plan.md](./communication_cac_migration_plan.md)
- [command_cac_migration_plan.md](./command_cac_migration_plan.md)
- [simulation_rebuild_plan.md](./simulation_rebuild_plan.md)

---

## 4. 功能验收对照（总览）

### 4.1 仿真重建 Gate G1–G5

| Gate | 门槛 | 结果 | 证据 |
|------|------|------|------|
| G1 | JSBSim 步进、reset/step 稳定 | **通过** | `test_jsbsim.py` |
| G2 | 统一配置加载与隔离 | **通过** | `test_system_configs.py` |
| G3 | 武器许可链、导弹生命周期 | **通过** | `test_weapon_system.py` |
| G4 | 雷达/通信/态势、obs 门控 | **通过** | `test_sensor_system.py` |
| G5 | 3v3/4v4、编队、指挥、协同流水线 | **通过** | `test_command_decision.py`、`test_coordination.py` |

### 4.2 感知（摘要）

| 关键指标 | 结果 |
|----------|------|
| 探测 ≥10 km、10 目标容量 | **通过** |
| 测量误差界（±1 m / ±0.5 m / ±0.5 m/s） | **通过** |
| `unified_picture` 融合输出 | **通过** |
| EO 识别 + `video_feed_id` | **通过**（占位） |

详见分册 §4。

### 4.3 通信（摘要）

| 关键指标 | 结果 |
|----------|------|
| 2 km 链路 up/down | **通过** |
| 消息标准 ≥20 种（实际 38 种） | **通过** |
| mesh 多跳 + 地面站模型 | **通过** |
| 断链自动 RTB | **通过** |
| UDP JSON 导出 | **通过** |

详见分册 §4。

### 4.4 指挥（摘要）

| 关键指标 | 结果 |
|----------|------|
| 结构化 `task_plan` + `execution_metrics` | **通过** |
| ≥5 架集群（5v5） | **通过** |
| ≥2 机型数据面（`aircraft_catalog`） | **通过** |
| 追踪模式 ≥2 种（实际 3 种） | **通过** |
| 自动补位 + 路径联动 | **通过** |

详见分册 §4。

### 4.5 编队与路径（摘要）

| 验收项 | 结果 | 证据 |
|--------|------|------|
| 4 种队形加载与维持 | **通过** | `test_formation_system.py` |
| 补位 / 晋升事件 | **通过** | `test_command_phase3.py`、`formation_manager` |
| 4 种路径算法 | **通过** | `test_path_planning.py` |
| 指挥驱动算法选择 | **通过** | `test_path_mode_follows_task_plan` |

### 4.6 武器（摘要）

| 验收项 | 结果 | 证据 |
|--------|------|------|
| 发射许可链 | **通过** | `test_weapon_system.py` |
| 导弹追踪与命中 | **通过** | `test_subsystems_integration.py` |

### 4.7 评估层（5f，摘要）

| 关键指标 | 结果 |
|----------|------|
| E1 威胁评分 + imminent + top_threats | **通过** |
| E2 战场得分 + 阶段推荐 + 趋势 | **通过** |
| E3 导弹/探测/杀伤效能统计 | **通过** |
| 指挥读取战场分（RTB/交战） | **通过** |
| benchmark `episodes.csv` 列导出 | **通过** |

详见 [assessment_acceptance_report.md](./assessment_acceptance_report.md)。

### 4.8 统一数据面（指标 Phase 1，摘要）

| 关键指标 | 结果 |
|----------|------|
| `get_cluster_snapshot()` 每步导出 | **通过** |
| 顶层字段 ≥20 条目 | **通过** |
| 三类信息分类（感知/指挥/通信） | **通过** |
| UDP 广播（可选） | **通过** |
| 默认关闭对 step 无副作用 | **通过** |

详见 [cluster_snapshot_schema.md](./cluster_snapshot_schema.md)。

---

## 5. 测试执行记录

**执行环境：** Windows 10；Python 3.11（`.venv`）；`D:\Code\RL\LAG-master`；`PYTHONNOUSERSITE=1`

### 5.1 三层回归脚本（2026-06-24 复验）

```powershell
# quick 层（日常维护，~12 s）
.\scripts\smoke_regression.ps1
# → 59 passed, 26 skipped in 11.85s

# subsystems 层（子系统专项，~5 s）
.\scripts\smoke_regression.ps1 -Tier subsystems
# → 93 passed, 1 deselected in 5.00s
```

| 层级 | 命令 | 结果 | 耗时 |
|------|------|------|------|
| quick | `smoke_regression.ps1` | **59 passed**, 26 skipped | ~12 s |
| subsystems | `smoke_regression.ps1 -Tier subsystems` | **93 passed**, 1 deselected | ~5 s |
| full | `smoke_regression.ps1 -Tier full` | 历史基线 **214 passed** | ~1 h+ |

**26 skipped 说明：** 分层 RL / torch 集成用例在 venv 下因 torch DLL 或依赖缺失 skip，属预期行为（见 `conftest.py`），不影响仿真后端验收结论。

### 5.2 子系统专项拆分（2026-06-24）

```powershell
# 通信（排除 torch 集成用例）
pytest tests/test_communication_phase1.py tests/test_communication_phase2.py `
       tests/test_communication_phase3.py tests/test_communication_message_events.py `
       -q -k "not test_3v3_comm_acceptance_reset_step"
# → 21 passed

# 指挥
pytest tests/test_command_phase1.py tests/test_command_phase2.py `
       tests/test_command_phase3.py tests/test_command_decision.py `
       tests/test_path_planning.py -q
# → 24 passed

# 感知
pytest tests/test_perception_measurement.py tests/test_sensor_fusion.py `
       tests/test_perception_phase3.py tests/test_perception_integration.py -q
# → 17 passed

# 评估
pytest tests/test_threat_assessment.py tests/test_battlefield_assessment.py `
       tests/test_combat_effectiveness.py tests/test_assessment_integration.py `
       tests/test_benchmark_metrics.py -q
# → 18 passed
```

### 5.3 演示脚本冒烟（2026-06-24）

```powershell
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --steps 10
# → 6 机 link=up，comm_max_range_m=2000，message_types: LINK_STATUS, TRACK_SHARE

python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandAcceptance --steps 20
python scripts/demo/assessment_acceptance_demo.py --steps 20
```

### 5.4 全量回归（历史基线）

```powershell
pytest tests/ -v
# 214 passed in ~4695 s（2026-06-24，Python 3.8.20）
```

| 说明 | 详情 |
|------|------|
| torch DLL | 部分 Windows 环境 `test_3v3_comm_acceptance_reset_step` 因 torch 加载失败 skip；非模块逻辑缺陷 |
| 编队事件 | `leader_lost` + `leader_promoted` 取代旧 `leader_changed`；`test_formation_system.py` 已对齐 |

---

## 6. 跨模块数据流（验收态）

```
感知 PerceptionCoordinator
  → sensors / situation / unified_picture
通信 CommunicationCoordinator
  → comm_network / comm_messages / comm_events
编队 FormationManager
  → formation / formation_store / formation_events
指挥 CommandCoordinator
  → command_decision / task_assignment / command_tracking
路径 PathPlanningCoordinator
  → path_planning（可选 selected_by_command）
```

**调度顺序（不变）：** `perception → formation → command → path_planning`

各模块 `ctx.info` 键名与 JSON 示例见各分册 §6。

---

## 7. 《技术指标要求》缺口总表

| # | 条款域 | 仿真侧状态 | UI/实飞 |
|---|--------|------------|---------|
| 1 | ▲ 探测 10 km / 10 目标 | ✅ | 面板待做 |
| 2 | 通信 ≥2 km / 自组网 | ✅ | 面板待做 |
| 3 | ★ 集群指挥 ≥5 架 | ✅（5v5） | 地图待做 |
| 4 | 任务方案 + 执行时间 | ✅ | 时间轴待做 |
| 5 | 追踪模式 ≥2 种 | ✅（3 种） | 开关待做 |
| 6 | 双机型数据 | ✅ | 导入 UI 待做 |
| 7 | 信息标准 ≥20 种 | ✅（38 种） | — |
| 8 | 11 架集群 | ❌ | 可选 yaml |
| 9 | 视频回传 | 占位 | UI 待做 |
| 10 | ▲ 实飞 | — | 外场 |

---

## 8. 演示命令（投标材料）

```powershell
# 通信 2 km
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --steps 50

# 指挥 5v5 Phase 3 全开
python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandAcceptance --steps 20

# 双机型
python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandMixedFleet --steps 10

# 评估 E1–E3
python scripts/demo/assessment_acceptance_demo.py --steps 20
python scripts/demo/assessment_acceptance_demo.py --scenario 3v3/ShootMissile/AssessmentAcceptance --steps 50

# benchmark 批量指标
python scripts/benchmark/run_episodes.py --scenario 3v3/NoWeapon/AssessmentAcceptance --episodes 3 --experiment-id closure_smoke

# UDP 通信联调（可选）
python scripts/demo/comm_udp_listener.py
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --udp --steps 10
```

---

## 9. 遗留项（已冻结，不继续开发）

> **2026-06-24 项目收尾决定：** 仿真后端按当前交付物冻结；以下项保留为后续可选工作，**不在本阶段实施**。

| 优先级 | 事项 | 参考 | 状态 |
|--------|------|------|------|
| — | 集群编排 Phase 2（3 任务 × 3 决策） | [technical_requirements_implementation_plan.md](./technical_requirements_implementation_plan.md) | **冻结** |
| — | RL 双轨 `flight_mode` Phase 3 | 同上 | **冻结** |
| P0 | 实时电子地图 + 任务设定 | command 验收 §8 | 待前端 |
| P0 | 节点面板（感知/通信/指挥） | 各分册 §8 | 待前端 |
| P0 | 双机型导入 UI + yaml/json 上传 | command 验收 §9 | 待前端 |
| P1 | 11v11 指挥验收场景 | command 迁移计划 | 可选 |
| P1 | 通信/指挥 UDP 快照扩展 | comm `udp_bridge` | 部分已有 |
| P2 | IRST/RWR/MAWS | perception 迁移计划 | 可选 |
| P2 | ▲ 实飞检测报告 | 外场 | 承诺函 |

---

## 10. 验收签字（模板）

| 角色 | 姓名 | 日期 | 意见 |
|------|------|------|------|
| 仿真开发负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |
| 子系统负责人（感知/通信/指挥） | | | □ 同意收工 □ 有条件通过 □ 不通过 |
| 测试负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |
| 项目负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |

**备注：** 本总册覆盖 LAG 仓库仿真后端；前端与实飞完成后组织第二轮整体验收。

---

## 附录 A：文档清单

| 类型 | 文件 |
|------|------|
| **交付** | [项目验收报告.md](./项目验收报告.md)（正式收口） |
| **总册** | [simulation_acceptance_report.md](./simulation_acceptance_report.md)（本文） |
| **分册** | [perception_acceptance_report.md](./perception_acceptance_report.md) |
| | [communication_acceptance_report.md](./communication_acceptance_report.md) |
| | [command_acceptance_report.md](./command_acceptance_report.md) |
| | [assessment_acceptance_report.md](./assessment_acceptance_report.md) |
| **计划** | [simulation_rebuild_plan.md](./simulation_rebuild_plan.md) |
| | [technical_requirements_implementation_plan.md](./technical_requirements_implementation_plan.md)（Phase 2+ 已冻结） |
| | [maintenance_runbook.md](./maintenance_runbook.md) |
| | [delivery_closure.md](./delivery_closure.md)（收尾清单） |
| | `*_cac_migration_plan.md` |
| **接口** | [comm_network_schema.md](./comm_network_schema.md) |
| | [comm_message_catalog.md](./comm_message_catalog.md) |
| | [cluster_snapshot_schema.md](./cluster_snapshot_schema.md) |
| | [experiment_data_schema.md](./experiment_data_schema.md) |
| | [subsystem_config_cheatsheet.md](./subsystem_config_cheatsheet.md) |

## 附录 B：一键子系统回归

```powershell
# 感知 + 通信 + 指挥专项
pytest tests/test_perception_measurement.py tests/test_sensor_fusion.py `
       tests/test_perception_phase3.py tests/test_perception_integration.py `
       tests/test_communication_phase1.py tests/test_communication_phase2.py `
       tests/test_communication_phase3.py tests/test_communication_message_events.py `
       tests/test_command_phase1.py tests/test_command_phase2.py `
       tests/test_command_phase3.py tests/test_command_decision.py `
       tests/test_path_planning.py -q `
       -k "not test_3v3_comm_acceptance_reset_step"
```
