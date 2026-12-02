# LAG 指挥决策模块仿真验收报告

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **验收日期** | 2026-06-24 |
| **验收范围** | Phase 0–3 仿真后端 + 双机型数据面 |
| **验收场景** | `5v5/NoWeapon/CommandAcceptance`（5v5 + Phase 3 全开） |
| **参考计划** | [command_cac_migration_plan.md](./command_cac_migration_plan.md) |
| **对标依据** | 《技术指标要求》★ 软件表 8、节点面板、总体 2/4/8；CAC `command_decision` / `coordination` |

---

## 1. 验收结论

**仿真后端阶段验收通过。**

LAG 仓库内指挥决策模块已完成 Phase 0–3 全部交付物，单元/集成测试 **24 passed**，交互演示脚本可正常运行。  
《技术指标要求》中与**前端实时地图、任务设定 UI、双机型图形化导入、11 架集群、实飞外场**相关的条款不在本次验收范围内，列入 Phase 4 后续工作。

| 验收层级 | 结论 |
|----------|------|
| Phase 0–3 仿真代码与文档 | **通过** |
| 结构化任务方案 + 执行时间指标 | **通过**（`task_plan` + `execution_metrics`） |
| ≥5 架集群 + ≥2 机型数据面 | **通过**（5v5 + `aircraft_catalog`） |
| 追踪模式 ≥2 种 + 补位 + 路径联动 | **通过** |
| 整体验收（含地图 UI / 导入 UI / 实飞） | **部分通过**，见 §6、§8 |

---

## 2. 验收范围

### 2.1 纳入本次验收

- 规则级战术决策：`CommandDecisionSystem`（规避 / 交战 / 巡逻 / RTB）
- 决策协调器：`DecisionCoordinator` → `ctx.info["command_decision"]`
- 命令执行：`CommandExecutor` → `ctx.info["task_assignment"]`
- RL 动作混合：`ActionBlender` + `MissionGuidance`（追踪模式驱动）
- 结构化任务方案：`task_plan.py` → `task_plan` / `execution_metrics`
- 读 `unified_picture`（fallback `situation`）
- 5v5 集群场景 + 混合机型场景（固定翼 / 旋翼）
- 自动补位：`reposition.py` + `auto_reposition_enabled`
- 追踪模式：`preset_route` / `proportional_nav` / `periodic_loop`
- 指挥 → 路径规划算法联动
- 编队参数存储：`formation_store`
- 机型目录：`aircraft_catalog`（reset/step 导出）
- 验收文档、演示脚本、自动化测试

### 2.2 不纳入本次验收

- 实时电子地图任务设定 UI
- 双机型**图形化**导入 UI（上传按钮、表单校验界面）
- 11 架集群场景（`11v11/NoWeapon/CommandAcceptance.yaml`）
- ▲ 实飞指挥 / 编队检测报告
- 意图识别 / CAC 全量决策引擎
- 任务进度可视化录屏（建议 Phase 4 补充）

---

## 3. 交付物清单

### 3.1 核心代码

| 模块 | 路径 | 说明 |
|------|------|------|
| 指挥门面 | `envs/JSBSim/systems/command/coordinator.py` | 决策 → 补位 → 执行 → 追踪快照 |
| 决策系统 | `envs/JSBSim/systems/command/decision.py` | 战略/战术/执行三级规则决策 |
| 决策协调 | `envs/JSBSim/systems/command/decision_coordinator.py` | 多编队长并行；`command_plans` 索引 |
| 任务方案 | `envs/JSBSim/systems/command/task_plan.py` | `TaskPlan` / `TaskPhase` / 时间指标 |
| 命令执行 | `envs/JSBSim/systems/command/executor.py` | pending_commands → assigned_task / 航点 |
| 自动补位 | `envs/JSBSim/systems/command/reposition.py` | 僚机损失 → `REJOIN` |
| 追踪模式 | `envs/JSBSim/systems/command/tracking_modes.py` | 3 种闭环追踪 |
| 交战规则 | `envs/JSBSim/systems/command/engagement.py` | WEAPONS_FREE / HOLD / TIGHT |
| 动作混合 | `envs/JSBSim/systems/command/action_blender.py` | RL + 高层引导混合 |
| 任务引导 | `envs/JSBSim/systems/path_planning/guidance.py` | 按追踪模式计算引导动作 |
| 路径联动 | `envs/JSBSim/systems/path_planning/coordinator.py` | task_plan 阶段 → 算法选择 |
| 编队存储 | `envs/JSBSim/systems/formation/formation_manager.py` | `formation_store` / `formation_events` |
| 机型解析 | `envs/JSBSim/system_configs/aircraft_config.py` | 预设合并 + `list_aircraft_presets()` |
| 调度集成 | `envs/JSBSim/core/scheduler.py` | perception → formation → command → path_planning |

### 3.2 配置与场景

| 文件 | 说明 |
|------|------|
| `envs/JSBSim/system_configs/combat_config.py` | 全部 `command_*` / `auto_reposition_*` 配置键 |
| `envs/JSBSim/configs/3v3/NoWeapon/CommandSelfplay.yaml` | 3v3 基线指挥场景 |
| `envs/JSBSim/configs/5v5/NoWeapon/CommandSelfplay.yaml` | ★8 ≥5 架集群 |
| `envs/JSBSim/configs/5v5/NoWeapon/CommandMixedFleet.yaml` | 固定翼 + 旋翼混合编队 |
| `envs/JSBSim/configs/5v5/NoWeapon/CommandAcceptance.yaml` | Phase 3 全开验收场景 |

### 3.3 文档

| 文档 | 说明 |
|------|------|
| [command_cac_migration_plan.md](./command_cac_migration_plan.md) | 迁移计划与 Phase 对照 |
| 本文档 | 仿真验收报告 + 机型导入接口约定 |

### 3.4 演示与测试

| 文件 | 说明 |
|------|------|
| `scripts/demo/command_acceptance_demo.py` | 交互演示（task_plan / tracking / formation_store） |
| `tests/test_command_decision.py` | Phase 0 基线 + 3v3 集成 |
| `tests/test_command_phase1.py` | Phase 1 任务方案 + unified_picture |
| `tests/test_command_phase2.py` | Phase 2 5v5 + 双机型 |
| `tests/test_command_phase3.py` | Phase 3 补位 + 追踪 + 路径联动 |
| `tests/test_path_planning.py` | 路径规划回归 |

---

## 4. 功能验收对照

### 4.1 Phase 0 — 规则决策与协同执行

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 0.1 | 导弹告警规避 | `missile_warning` → EVADE | **通过** | `test_strategic_evade_on_missile_warning` |
| 0.2 | 交战规则 HOLD | WEAPONS_HOLD 限制为巡逻 | **通过** | `test_weapons_hold_limits_to_patrol` |
| 0.3 | 长机晋升重绑 | 晋升后决策系统重绑 | **通过** | `test_sync_leader_systems_rebinds_after_promotion` |
| 0.4 | 3v3 集成 | reset/step 含 `command_decision` | **通过** | `test_3v3_command_info_after_step` |
| 0.5 | 总开关 | `enable_command_decision=false` 不写 info | **通过** | `test_disabled_skips_command_info` |

### 4.2 Phase 1 — 任务方案 + 时间指标 + unified_picture

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 1.1 | 结构化 task_plan | `plan_id` + `phases` + `total_estimated_duration_s` | **通过** | `test_task_plan_emitted_on_decide` |
| 1.2 | 执行时间指标 | `execution_metrics` 每步更新 | **通过** | `test_execution_metrics_update_each_step` |
| 1.3 | unified_picture 输入 | 仅有 unified_picture 时可决策 | **通过** | `test_build_context_reads_unified_picture` |
| 1.4 | 场景集成 | CommandSelfplay step 输出 task_plan | **通过** | `test_command_selfplay_emits_task_plan` |

### 4.3 Phase 2 — 5v5 集群 + 双机型

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 2.1 | ≥5 架集群 | 5v5 reset/step 含 4 个长机决策 | **通过** | `test_5v5_command_info_after_step` |
| 2.2 | 双机型预设 | `aircraft_catalog.presets` ≥2 种 | **通过** | `test_mixed_fleet_presets_loaded` |
| 2.3 | 混合机型加载 | fixed_wing + rotary_wing 不崩溃 | **通过** | `CommandMixedFleet.yaml` + 2.2 |
| 2.4 | 拓扑正确 | 10 agents / 4 formations | **通过** | `test_5v5_agent_topology` |

### 4.4 Phase 3 — 补位 + 追踪 + 路径联动

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 3.1 | 僚机损失补位 | `wingman_lost` → `REJOIN` 命令 | **通过** | `test_wingman_loss_triggers_reposition_command` |
| 3.2 | 追踪模式切换 | PN 与 preset_route 引导不同 | **通过** | `test_tracking_mode_switch` |
| 3.3 | 路径算法联动 | attack → THREAT_AVOIDANCE；rtb → DIRECT | **通过** | `test_path_mode_follows_task_plan` |
| 3.4 | 编队事件 | `formation.reorganize()` 发出 `wingman_lost` | **通过** | `test_formation_emits_wingman_lost_event` |
| 3.5 | 路径规划回归 | 4 算法 + 默认关闭 | **通过** | `test_path_planning.py` 全绿 |

### 4.5 双机型数据面（补充验收）

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 4.1 | 内置预设 ≥2 | `fixed_wing` + `rotary_wing` | **通过** | `test_system_configs.py`；`list_aircraft_presets()` |
| 4.2 | 场景解析 | `aircraft_type` / `model` 合并预设 | **通过** | `resolve_aircraft_config()` |
| 4.3 | 运行时目录 | reset/step 导出 `aircraft_catalog` | **通过** | `env_base._build_aircraft_catalog()` |
| 4.4 | 混合编队指挥 | 旋翼 + 固定翼并行决策不报错 | **通过** | demo `CommandMixedFleet` |

---

## 5. 测试执行记录

**执行环境：** Windows 10；Python 3.11；项目根目录 `D:\Code\RL\LAG-master`

**执行命令：**

```powershell
pytest tests/test_command_phase1.py `
       tests/test_command_phase2.py `
       tests/test_command_phase3.py `
       tests/test_command_decision.py `
       tests/test_path_planning.py -q
```

**执行结果（2026-06-24）：**

```
24 passed in ~4s
```

**交互演示：**

```powershell
python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandAcceptance --steps 20
```

预期：4 个长机 `task_plan` / `execution_metrics`；`command_tracking` 含 `preset_route`；`formation_store` 含 4 个编队；Phase 3 配置项打印为 `true`。

**混合机型演示：**

```powershell
python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandMixedFleet --steps 10
```

预期：`aircraft_catalog.types` 含 `fixed_wing` 与 `rotary_wing`。

---

## 6. 数据接口摘要

仿真每步通过 `ctx.info` 导出，供前端 / UDP / 投标材料只读消费。

### 6.1 指挥决策快照

| 键 | 内容 |
|----|------|
| `command_decision[leader_uid]` | `recommended_action`、`commands`、`task_plan`、`execution_metrics`、`engagement_rule` |
| `command_plans[plan_id]` | 全局任务方案索引（可选） |
| `task_assignment[uid]` | 当前分配任务、航点、追踪模式 |
| `command_tracking[uid]` | `mode`（preset_route / proportional_nav / periodic_loop）、`active` |
| `command_reposition[]` | 本步补位动作（`auto_reposition_enabled` 时） |
| `formation_store[formation_id]` | 队形类型、间距、长机、僚机列表、历史 |
| `formation_events[]` | `wingman_lost` / `leader_promoted` 等 |
| `aircraft_catalog` | 预设目录 + 场景内各机解析结果（reset/step） |

**`command_decision` 示例（节选）：**

```json
{
  "A0100": {
    "recommended_action": "engage",
    "confidence": 0.85,
    "task_plan": {
      "plan_id": "tp_A0100_00001",
      "phases": [
        {
          "phase_id": "p1",
          "name": "approach",
          "assigned_uids": ["A0100", "A0200", "A0300"],
          "estimated_duration_s": 60.0,
          "eta_s": 60.0
        }
      ],
      "total_estimated_duration_s": 180.0,
      "created_at_s": 0.2
    },
    "execution_metrics": {
      "phase_index": 0,
      "phase_elapsed_s": 0.2,
      "phase_remaining_s": 59.8,
      "plan_progress": 0.001
    }
  }
}
```

### 6.2 机型目录 `aircraft_catalog`

```json
{
  "schema_version": 1,
  "presets": {
    "fixed_wing": {
      "name": "固定翼飞机",
      "aircraft_type": "fixed_wing",
      "jsbsim_model": "f16",
      "hover_capable": false,
      "max_speed": 544.0,
      "max_altitude": 15240.0
    },
    "rotary_wing": {
      "name": "旋翼飞机",
      "aircraft_type": "rotary_wing",
      "jsbsim_model": "ah1s",
      "hover_capable": true,
      "max_speed": 80.0,
      "max_altitude": 6400.0
    }
  },
  "agents": {
    "A0100": {
      "aircraft_type": "fixed_wing",
      "jsbsim_model": "f16",
      "name": "固定翼飞机",
      "hover_capable": false,
      "max_speed": 544.0,
      "max_altitude": 15240.0
    }
  },
  "types_in_scenario": ["fixed_wing", "rotary_wing"]
}
```

### 6.3 主要配置键

| 键 | 默认值 | 用途 |
|----|--------|------|
| `enable_command_decision` | false | 总开关 |
| `command_decision_interval` | 1.0 | 决策周期 (s) |
| `enable_task_plan_output` | true | 输出 task_plan |
| `enable_auto_command_execution` | false | 自动执行命令 |
| `enable_action_blender` | false | RL + 引导混合 |
| `auto_reposition_enabled` | false | 节点损失自动补位 |
| `command_tracking_mode` | preset_route | 全局追踪模式 |
| `command_path_planning_linkage` | false | 指挥驱动路径算法 |
| `enable_path_planning` | false | 路径规划总开关 |
| `engagement_rule` | WEAPONS_FREE | 交战规则 |

---

## 7. 指标缺口对照（10 项）

| # | 缺口项 | 仿真侧 | 本次验收 |
|---|--------|--------|----------|
| 1 | 结构化任务方案 | `task_plan.py` | **通过** |
| 2 | 任务执行时间指标 | `execution_metrics` | **通过** |
| 3 | 读 unified_picture | `decision._build_context` | **通过** |
| 4 | ≥5 架集群 | `5v5/CommandSelfplay` | **通过** |
| 5 | ≥2 机型数据 | 预设 + `aircraft_catalog` | **通过**（数据面）；导入 UI 待 Phase 4 |
| 6 | 自动补位 | `reposition.py` | **通过** |
| 7 | 追踪模式 ≥2 种 | `tracking_modes.py`（3 种） | **通过** |
| 8 | 指挥 → 路径联动 | `path_planning/coordinator.py` | **通过** |
| 9 | 实时地图 + 任务设定 UI | 数据面完整 | **数据面通过**；UI 待 Phase 4 |
| 10 | 11 架 + 实飞 | — | **未开始** |

---

## 8. 遗留项与建议（Phase 4）

| 优先级 | 事项 | 建议负责 | 说明 |
|--------|------|----------|------|
| P0 | 实时电子地图 + 任务设定 UI | 前端仓库 | 绑 `task_plan` / `execution_metrics`；拖拽航点写回场景 |
| P0 | 双机型导入 UI | 前端 + 后端 API | 见 §9、附录 C |
| P1 | 11 架集群场景 | 仿真配置 | `11v11/NoWeapon/CommandAcceptance.yaml` |
| P1 | 任务进度可视化录屏 | 演示 / 投标 | demo + 前端时间轴 |
| P1 | UDP 导出指挥快照 | 后端可选 | 扩展 `udp_bridge` 推送 `command_decision` |
| P2 | ▲ 实飞指挥检测报告 | 外场 | 不在本仓库 |
| P2 | 意图识别 / CAC 全量决策 | 可选 | 范围外 |

---

## 9. 双机型导入 UI 与 yaml/json 上传流程（Phase 4 设计）

> **本次验收结论：** 仿真后端已支持 ≥2 机型**数据结构与运行时解析**；图形化上传 UI 属于 Phase 4，本节给出前后端对接约定，便于并行开发。

### 9.1 现状（仿真内，已验收）

| 能力 | 实现方式 |
|------|----------|
| 内置机型预设 | `AIRCRAFT_PRESETS`：`fixed_wing`（f16）、`rotary_wing`（ah1s） |
| 场景内指定机型 | yaml `aircraft_configs[uid].aircraft_type` 或 `model` |
| 运行时目录 | `reset()` / `step()` → `info["aircraft_catalog"]` |
| 混合编队验收 | `5v5/NoWeapon/CommandMixedFleet.yaml` |

**yaml 内联示例（当前推荐方式）：**

```yaml
aircraft_configs: {
  A0100: {
    color: Red,
    aircraft_type: fixed_wing,
    model: f16,
    radar_enabled: true,
    formation_role: leader,
    formation_id: red_a,
    init_state: { ... },
  },
  A0500: {
    color: Red,
    aircraft_type: rotary_wing,
    model: ah1s,
    radar_enabled: true,
    formation_role: wingman,
    formation_id: red_b,
    init_state: { ... },
  },
}
```

### 9.2 目标 UI 流程（Phase 4）

```mermaid
flowchart LR
  A[用户选择机型文件] --> B{格式}
  B -->|YAML| C[前端解析 / 校验]
  B -->|JSON| C
  C --> D[POST /api/aircraft/import]
  D --> E[后端校验 schema]
  E --> F[合并 AIRCRAFT_PRESETS 或注册自定义 preset]
  F --> G[写入场景 draft / 返回 catalog 预览]
  G --> H[用户在地图分配 UID + 初始位置]
  H --> I[保存场景 yaml → 启动仿真]
```

### 9.3 上传 JSON Schema（`schema_version: 1`）

前端上传单机型定义或批量定义时，请求体建议采用下列结构（与 `resolve_aircraft_config` 字段对齐）：

```json
{
  "schema_version": 1,
  "preset_id": "custom_uav",
  "display_name": "自定义侦察无人机",
  "aircraft_type": "fixed_wing",
  "jsbsim_model": "f16",
  "hover_capable": false,
  "max_speed": 120.0,
  "max_altitude": 8000.0,
  "radar_enabled": true,
  "radar_model": "GENERIC",
  "eo_enabled": false,
  "missile_count": 0
}
```

**批量导入（多机型包）：**

```json
{
  "schema_version": 1,
  "presets": [
    { "preset_id": "fixed_wing", "...": "..." },
    { "preset_id": "rotary_wing", "...": "..." }
  ]
}
```

### 9.4 建议 REST API（前端仓库实现，仿真侧只读消费）

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/api/aircraft/presets` | 返回与 `list_aircraft_presets()` 相同结构 |
| `POST` | `/api/aircraft/import` | 上传 JSON；校验后返回 `{ "preset_id", "catalog_entry" }` |
| `POST` | `/api/aircraft/import/yaml` | 上传 yaml 文件；解析 `aircraft_configs` 片段 |
| `GET` | `/api/scenario/{id}/catalog` | 代理仿真 `info["aircraft_catalog"]`（WebSocket 或轮询） |

**`POST /api/aircraft/import` 响应示例：**

```json
{
  "ok": true,
  "preset_id": "custom_uav",
  "catalog_entry": {
    "name": "自定义侦察无人机",
    "aircraft_type": "fixed_wing",
    "jsbsim_model": "f16",
    "hover_capable": false,
    "max_speed": 120.0,
    "max_altitude": 8000.0
  },
  "validation_warnings": []
}
```

### 9.5 校验规则（前后端一致）

| 字段 | 规则 |
|------|------|
| `aircraft_type` | `fixed_wing` \| `rotary_wing` 或别名（`fighter` / `helicopter` 等，见 `normalize_aircraft_type`） |
| `jsbsim_model` | 须在 `JSBSIM_MODELS` 内：`f16`, `ah1s`, `c172`, `f15`, `b747` |
| `max_speed` / `max_altitude` | ≥ 0 |
| `preset_id` | 小写字母数字下划线；不与内置键冲突时可注册为自定义预设 |
| `schema_version` | 必须为 `1` |

### 9.6 仿真侧接入点（无需改内核即可验收 UI）

1. **只读预览：** 前端轮询 `command_acceptance_demo.py --json` 或 env `info["aircraft_catalog"]`。
2. **写场景：** UI 将导入结果写入 `aircraft_configs` 段，保存为 `configs/**/CustomFleet.yaml`，用现有 `MultipleCombatEnv(config)` 加载。
3. **动态预设（可选增强）：** 后端 API 将自定义 preset 写入临时 yaml overlay，经 `load_system_configs(..., overrides=)` 注入；与 `scenario_loader` 现有 override 机制兼容。

### 9.7 Phase 4 验收标准（导入 UI）

| # | 验收项 | 标准 |
|---|--------|------|
| UI-1 | 文件选择 | 支持 `.yaml` / `.json` 上传 |
| UI-2 | 校验反馈 | 非法 `jsbsim_model` 时前端展示错误，不启动仿真 |
| UI-3 | 双机型场景 | 导入后场景 `types_in_scenario.length >= 2` |
| UI-4 | 指挥联动 | 混合机型场景 step 后 `command_decision` 非空 |
| UI-5 | 导出 | 可将当前编队保存为 yaml，与 `CommandMixedFleet.yaml` 结构兼容 |

---

## 10. 验收签字（模板）

| 角色 | 姓名 | 日期 | 意见 |
|------|------|------|------|
| 开发负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |
| 测试负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |
| 项目负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |

**备注：** 本次验收覆盖 LAG 仓库 Phase 0–3 仿真后端及双机型**数据面**；Phase 4 导入 UI / 地图 UI 完成后需另行组织整体验收。

---

## 附录 A：快速回归命令

```powershell
# 全量指挥测试
pytest tests/test_command_phase1.py tests/test_command_phase2.py `
       tests/test_command_phase3.py tests/test_command_decision.py `
       tests/test_path_planning.py -q

# Phase 3 全开演示
python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandAcceptance --steps 20

# 双机型演示
python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandMixedFleet --steps 10

# JSON 输出（投标材料）
python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandAcceptance --steps 5 --json
```

## 附录 B：相关文档索引

- 迁移计划：[command_cac_migration_plan.md](./command_cac_migration_plan.md)
- 通信验收（格式参考）：[communication_acceptance_report.md](./communication_acceptance_report.md)
- 仿真总验收：[simulation_acceptance_report.md](./simulation_acceptance_report.md)
- 仿真重建计划：[simulation_rebuild_plan.md](./simulation_rebuild_plan.md) 阶段 5c
- 机型配置代码：`envs/JSBSim/system_configs/aircraft_config.py`

## 附录 C：yaml 片段导入示例

将下列片段保存为 `my_rotary.yaml`，由 UI 解析后合并进场景 `aircraft_configs`：

```yaml
# my_rotary.yaml — 单机型片段（UI 导入用）
schema_version: 1
aircraft_template:
  aircraft_type: rotary_wing
  model: ah1s
  radar_enabled: true
  radar_model: GENERIC
  hover_capable: true
  max_speed: 80.0
  max_altitude: 6400.0
```

UI 分配 UID 后生成完整场景条目：

```yaml
A0500: {
  color: Red,
  aircraft_type: rotary_wing,
  model: ah1s,
  formation_role: wingman,
  formation_id: red_b,
  init_state: {
    ic_long_gc_deg: 120.04,
    ic_lat_geod_deg: 60.0,
    ic_h_sl_ft: 8000,
    ic_psi_true_deg: 0.0,
    ic_u_fps: 200.0,
  },
}
```
