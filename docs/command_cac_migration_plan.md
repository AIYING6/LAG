# LAG 指挥决策模块 CAC 借鉴迁移计划

> 目标：对标《技术指标要求》与 CAC 指挥/协同子系统，在 LAG 六模块架构下补齐**指挥决策**能力（规则级 → 验收级数据面 + 演示）。  
> 原则：**先满足 ★8 / 节点面板 / 总体 2 的数据面与可演示能力，再扩展 UI 与实飞**；与感知、通信、编队、路径规划模块协同，避免重复实现。

> **完成度快照（2026-06-24）：** Phase 0–3 ✅（仿真后端，见 [command_acceptance_report.md](./command_acceptance_report.md)）；Phase 4 未开始（前端 / 实飞）。  
> **维护说明：** §1.3 指标表以验收报告为准；后端已交付项见 §1.1。

---

## 1. 现状与差距

### 1.1 LAG 现状（`systems/command/`）

| 能力 | 状态 | 代码位置 |
|------|------|----------|
| 规则级战术决策（编队长） | ✅ | `decision.py` → `CommandDecisionSystem` |
| 决策协调器（每步输出） | ✅ | `decision_coordinator.py` → `ctx.info["command_decision"]` |
| 命令 → 任务 / 航点执行 | ✅ | `executor.py` → `ctx.info["task_assignment"]` |
| RL 动作混合 / 任务引导 | ✅ | `action_blender.py` + `path_planning/guidance.py` |
| 交战规则（WEAPONS_FREE/HOLD/TIGHT） | ✅ | `engagement.py` + `decision_types.py` |
| 导弹告警 → 规避决策 | ✅ | `decision.py::_strategic_decision` |
| 威胁 / 攻击窗口 → 交战分配 | ✅ | `_tactical_decision` → ATTACK / WEAPONS_FREE |
| 低血量 → RTB | ✅ | `CommandType.RTB` |
| 通信断链 → RTB（联动） | ✅ | `communication/link_policy.py` → `AssignedTask.RTB` |
| 僚机攻击后返队 | ✅ | `executor.py::_return_wingmen_to_formation` |
| 读 `situation` 构建决策上下文 | ✅ | `decision.py::_build_context` |
| 读 `unified_picture` | ✅ | `decision.py::_build_context`（fallback `situation`） |
| 结构化任务方案 | ✅ | `task_plan.py` → `command_decision.task_plan` |
| 任务执行时间指标 | ✅ | `execution_metrics` |
| ≥5 / 11 架集群验收场景 | ⏸ | 5v5 ✅；11v11 ❌ |
| ≥2 种追踪模式可切换 | ✅ | `tracking_modes.py`（preset_route / PN / periodic_loop） |
| 节点损失自动补位（指挥触发） | ✅ | `reposition.py` + `auto_reposition_enabled` |
| 指挥 → 路径规划算法选择 | ✅ | `path_planning/coordinator.py` + `command_path_planning_linkage` |
| 实时电子地图任务设定 UI | ❌ | 待前端 |
| ≥2 机型导入流程 | ⏸ | `aircraft_config` 有固定翼/旋翼预设，无导入 API |
| 意图识别 / CAC 全量决策 | ❌ | 范围外（可选 Phase 4+） |

### 1.2 CAC 可借鉴源（`D:\CAC\envs\JSBSim\`）

| CAC 路径 | 借鉴价值 |
|----------|----------|
| `systems/command_decision/decision_system.py` | 战略/战术/执行三级决策、命令 TTL |
| `systems/command_decision/coordinator.py` | 多编队长并行决策 |
| `systems/coordination/command_executor.py` | pending_commands → assigned_task |
| `systems/coordination/task_assignment.py` | 任务枚举与状态机 |
| `systems/coordination/mission_guidance.py` | 航点引导（已迁入 `path_planning/guidance.py`） |
| `systems/mission_planning/path_planner.py` | 多算法路径规划（已迁入 `path_planning/planner.py`） |
| `systems/formation/formation_manager.py` | 补位 / 重组 / 队形切换 |
| `system_configs/cluster_control_config.py` | `command_ack_timeout_sec`、`auto_reposition_enabled` |
| `docs/jsbsim_subsystems/` 指挥相关章节 | 规格与验收对照 |
| Web 平台指挥面板 | 任务设定、地图、时间轴 UI 参考 |

### 1.3 指标文档硬性要求（指挥决策相关）

| 条款 | 要求 | 优先级 | 当前状态 |
|------|------|--------|----------|
| **★ 软件表 8** | ≥5 架集群指挥；任务设定；实时电子地图；≥2 机型数据 | P0 | ✅ 5v5 后端；⏸ 11v11；❌ 地图/UI/导入 |
| **软件表 1** | 感知/指挥/武器三类信息管理及协调 | P0 | ✅ `ClusterSnapshot` 三类字段 |
| **软件表 3** | 飞行验证：快速闭环追踪 ≥2 种 | P0 | ✅ 3 种 `tracking_modes` |
| **软件表 6** | 路径规划 ≥3 算法 + 编队参数存储（与指挥联动） | P1 | ✅ 4 算法 + `formation_store` + 指挥联动 |
| **软件表 7** | 编队 ≥3 种队形 | P1 | ✅ 4 种队形；❌ 可视化配置 UI |
| **节点面板** | 任务设定（11 架）；预警联动 + 态势 + 方案 + **执行时间指标** | P0 | ✅ 数据面（task_plan / execution_metrics）；❌ UI |
| **节点面板** | 自组网：自动补位、自动返航 | P1 | ✅ 后端；❌ UI |
| **总体 2** | 实时决策：预警联动、态势响应、方案分配、执行时间指标 | P0 | ✅ 规则决策 + 方案/时间数据面 |
| **总体 4** | 通信中断自动返航 | P1 | ✅ `link_policy.py` + reposition |
| **总体 8** | 可视化：节点位置、链路、**任务进度** | P1 | ✅ snapshot 数据面；❌ 前端 |
| **系统管理** | 数据导入导出；≥2 机型；编队参数存储 | P1 | ✅ `aircraft_catalog` + store；❌ 导入 UI |

**与 sibling 模块分工：**

| 模块 | 指挥决策消费 | 指挥决策产出 |
|------|-------------|-------------|
| 感知 | `unified_picture` / `situation` | — |
| 通信 | `comm_network`（断链 RTB） | `comm_messages`（ATTACK_ASSIGN 等） |
| 编队 | `formation` / `formations` | FORMATION 命令、补位事件 |
| 路径规划 | — | 消费 `assigned_task` + 输出 `path_planning` |
| 武器 | — | 自动发射、交战规则 |

---

## 2. 目标架构

```
systems/
├── command/
│   ├── __init__.py
│   ├── coordinator.py              # 【已有】CommandCoordinator 门面
│   ├── decision_coordinator.py       # 【已有】决策协调
│   ├── decision.py                   # 【扩展】读 unified_picture；输出 task_plan
│   ├── decision_types.py             # 【扩展】TaskPlan / TaskPhase / TrackingMode
│   ├── executor.py                   # 【扩展】补位命令；追踪模式切换
│   ├── task_assignment.py            # 【已有】AssignedTask 枚举
│   ├── engagement.py                 # 【已有】
│   ├── action_blender.py             # 【已有】
│   ├── task_plan.py                  # 【新】结构化任务方案 + 时间指标
│   ├── tracking_modes.py             # 【新】预置航迹 / PN / 周期回路
│   └── reposition.py                 # 【新】节点损失 → 补位 / 重组指挥
├── path_planning/
│   ├── coordinator.py                # 【扩展】读 command task_plan 选算法
│   └── guidance.py                   # 【扩展】追踪模式驱动引导
├── formation/
│   └── formation_manager.py          # 【扩展】补位事件 → command 消费
├── communication/
│   └── link_policy.py                # 【已有】断链 RTB
└── perception/
    └── situation/manager.py          # 【已有】unified_picture 源

system_configs/
├── combat_config.py                  # 【扩展】command_* / tracking_mode / auto_reposition
└── scenario_loader.py                # 注册新键

configs/
├── 5v5/NoWeapon/CommandSelfplay.yaml # 【新】★8 ≥5 架验收
├── 5v5/NoWeapon/CommandAcceptance.yaml # 【新】Phase 3 全开验收
└── 11v11/NoWeapon/CommandAcceptance.yaml  # 【新】节点面板 11 架（可选）

tests/
├── test_command_decision.py          # 【扩展】
├── test_command_phase1.py            # 【新】task_plan + unified_picture
├── test_command_phase2.py            # 【新】5v5 场景 + 双机型
└── test_command_phase3.py            # 【新】补位 + 追踪模式 + 路径联动

scripts/demo/
└── command_acceptance_demo.py        # 【新】指挥验收演示（打印 task_plan / 时间指标）
```

**设计约束：**

- 决策输入优先 `unified_picture`，`situation` 作 fallback（与感知计划一致）。
- RL 训练默认关闭：`enable_command_decision=false` 时与现 LAG 一致。
- 任务方案 / 时间指标写入 `ctx.info`，前端只读不写内核。
- 追踪模式仅影响任务引导与路径跟踪，**不**改变 RL obs 维度（除非显式 `use_command_obs` 扩展）。
- 实飞 / 地图 UI 在 Phase 4（仓库外），仿真内提供 JSON 快照 + demo 脚本。

**每步输出（目标 schema）：**

```python
ctx.info["command_decision"] = {
    leader_uid: {
        "recommended_action": "engage",
        "confidence": 0.85,
        "reasoning": "...",
        "commands": [...],
        "context": {...},
        "engagement_rule": "WEAPONS_FREE",
        # Phase 1 新增
        "task_plan": {
            "plan_id": "tp_00042",
            "phases": [
                {
                    "phase_id": "p1",
                    "name": "patrol",
                    "assigned_uids": ["A0100", "A0200"],
                    "target_id": None,
                    "waypoint": [...],
                    "estimated_duration_s": 120.0,
                    "eta_s": 120.0,
                },
                ...
            ],
            "total_estimated_duration_s": 300.0,
            "created_at_s": 10.0,
        },
        "execution_metrics": {
            "phase_index": 0,
            "phase_elapsed_s": 5.2,
            "phase_remaining_s": 114.8,
            "plan_progress": 0.04,
        },
    }
}

ctx.info["task_assignment"] = { ... }  # 已有，扩展 tracking_mode 字段

ctx.info["command_tracking"] = {      # Phase 3 新增
    uid: {
        "mode": "preset_route" | "proportional_nav" | "periodic_loop",
        "active": true,
    }
}
```

---

## 3. 分阶段实施

### Phase 0：基线与规则决策（已完成 ✅）

**对标：** 阶段 5c / 5c+（`simulation_rebuild_plan.md`）

- [x] `CommandDecisionSystem` 规则决策（evade / engage / patrol / rtb）
- [x] `CommandExecutor` 命令 → 任务 / 航点 / 自动发射
- [x] `CommandCoordinator` + `DecisionCoordinator` 统一入口
- [x] `3v3/NoWeapon/CommandSelfplay.yaml` + `test_command_decision.py`
- [x] 协同流水线 `COORDINATED_PHASE_ORDER`（决策先于动作混合）
- [x] 通信断链 RTB 联动（`link_policy.py`）

**交付物：** 214 tests passed（2026-06-24 收口基线）。

---

### Phase 1：任务方案 + 时间指标 + unified_picture（P0，2–3 天）

**对标：** 节点面板「预警联动 + 实时态势 + 任务方案 + 执行时间指标」；总体 2；感知计划 Phase 2 勾选项

#### 1.1 新增 `task_plan.py`

- `TaskPlan` / `TaskPhase` dataclass：阶段名、参与 UID、目标、航点、预计/剩余时长
- `TaskPlanBuilder`：由 `DecisionResult` + 路径 `estimated_time` 组装方案
- 决策周期刷新；阶段推进由 `CommandExecutor` 上报进度

#### 1.2 扩展 `decision.py`

- `_build_context` 优先读 `ctx.info["unified_picture"][uid]`，fallback `situation`
- `decide()` 返回中带 `task_plan` + `execution_metrics`
- 预警联动：融合 `THREAT_ALERT` / `known_hostile_missiles` / `attack_window_open`

#### 1.3 扩展 `decision_coordinator.py`

- 合并 `task_plan` / `execution_metrics` 到 `leader_snapshot`
- 可选：`ctx.info["command_plans"]` 全局索引（供前端 / UDP 导出）

#### 1.4 测试

- [x] `test_command_phase1.py::test_task_plan_emitted_on_decide`
- [x] `test_command_phase1.py::test_execution_metrics_update_each_step`
- [x] `test_command_phase1.py::test_build_context_reads_unified_picture`
- [x] 回归：`test_command_decision.py` + `test_perception_integration.py` 全绿

---

### Phase 2：规模场景 + 双机型 + 验收配置（P0，2–3 天）

**对标：** ★ 软件表 8（≥5 架集群）；系统管理（≥2 机型）

#### 2.1 新增验收场景

**`configs/5v5/NoWeapon/CommandSelfplay.yaml`**

- 5v5（每方 5 机），`enable_command_decision: true`
- 2 个编队（长机 + 僚机），验证多编队长并行决策

**`configs/5v5/NoWeapon/CommandMixedFleet.yaml`**（可选）

- 红方：3 固定翼 + 2 旋翼（`aircraft_type: fixed_wing` / `rotary_wing`）
- 验证不同 `aircraft_type` 下决策 / 引导不崩溃

#### 2.2 机型数据面

- 扩展 `resolve_aircraft_config` 导出 `list_aircraft_presets()` 到 `ctx.info["aircraft_catalog"]`（reset 时）
- demo 脚本展示「支持导入 ≥2 种机型数据结构」（仿真内 yaml 即数据导入）

#### 2.3 测试

- [x] `test_command_phase2.py::test_5v5_command_info_after_step`
- [x] `test_command_phase2.py::test_mixed_fleet_presets_loaded`
- [x] `test_jsbsim.py` parametrized 增加 `5v5/NoWeapon/CommandSelfplay` 冒烟

---

### Phase 3：补位 + 追踪模式 + 路径联动（P1，3–4 天）

**对标：** 节点面板「自动补位」；软件表 3「快速闭环 ≥2 种」；软件表 6 指挥-路径联动

#### 3.1 新增 `reposition.py`

- 监听编队 `wingman_lost` / `leader_lost` 事件（`formation_manager` 扩展 emit）
- 指挥层生成 `REJOIN` / 晋升僚机为长机 / 调整 `FORMATION` 命令
- 配置：`auto_reposition_enabled: true`（默认关，验收场景开）

#### 3.2 新增 `tracking_modes.py`

| 模式 | 说明 | 用途 |
|------|------|------|
| `preset_route` | 沿预置航点 / 巡逻路线 | 节点面板「预置航迹」 |
| `proportional_nav` | 比例导引追踪目标/航点 | 节点面板「比例导引」 |
| `periodic_loop` | 周期回路（巡逻循环） | 节点面板「周期回路追踪」 |

- 配置：`command_tracking_mode: preset_route`（per-agent 或 global）
- `MissionGuidance.compute_guidance_action` 按模式分支
- 输出 `ctx.info["command_tracking"]`

#### 3.3 路径规划联动

- `PathPlanningCoordinator.update`：读 `task_plan` 当前阶段 → 选择 `PathPlannerMode`
  - patrol → `OPTIMAL_FUEL` 或 `periodic_loop`
  - attack → `OPTIMAL_TIME` 或 `THREAT_AVOIDANCE`
  - rtb → `DIRECT`
- 写入 `ctx.info["path_planning"][uid]["selected_by_command"]: true`

#### 3.4 编队参数存储

- `formation_manager` 导出 `ctx.info["formation_store"]`：队形类型、间距、历史变更
- 满足软件表 6「编队队形控制参数存储」数据面

#### 3.5 测试

- [x] `test_command_phase3.py::test_wingman_loss_triggers_reposition_command`
- [x] `test_command_phase3.py::test_tracking_mode_switch`
- [x] `test_command_phase3.py::test_path_mode_follows_task_plan`
- [x] `test_path_planning.py` 回归

---

### Phase 4：前端 + 演示 + 投标材料（P1，仓库外 / 并行）

**对标：** ★8 实时电子地图；总体 8 任务进度可视化；系统管理数据导入 UI

| 任务 | 负责 | 说明 |
|------|------|------|
| 实时电子地图任务设定 | 前端 | 绑 `command_decision.task_plan`；拖拽航点写 yaml / API |
| 任务进度 / 时间轴 | 前端 | 读 `execution_metrics.plan_progress` |
| 追踪模式开关 | 前端 | 写 `command_tracking_mode` 配置 |
| 队形可视化配置 | 前端 | 绑 `formation_store` + `FORMATION` 命令 |
| 双机型导入 UI | 前端 + 后端 | 上传 yaml/json → `aircraft_configs` |
| UDP 导出 task_plan | 后端可选 | 扩展 `udp_bridge` 推送指挥快照 |
| 验收演示脚本 | 本仓库 | `scripts/demo/command_acceptance_demo.py` |
| 验收报告 | 文档 | [command_acceptance_report.md](./command_acceptance_report.md) |
| ▲ 实飞指挥相关 | 外场 | 不在本仓库 |

**推荐演示命令（Phase 1–3 完成后）：**

```bash
pytest tests/test_command_phase1.py tests/test_command_phase2.py tests/test_command_phase3.py -q
pytest tests/test_command_decision.py tests/test_coordination.py -q

python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandAcceptance
python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandSelfplay
python scripts/demo/command_acceptance_demo.py --config 3v3/NoWeapon/CommandSelfplay --steps 50
```

---

## 4. 配置键一览（新增 / 扩展）

| 键 | 类型 | 默认 | Phase | 说明 |
|----|------|------|-------|------|
| `enable_command_decision` | bool | false | 0 | 总开关 |
| `command_decision_interval` | float | 1.0 | 0 | 决策周期 (s) |
| `enable_task_plan_output` | bool | true | 1 | 输出结构化 task_plan |
| `command_plan_default_phase_duration_s` | float | 60.0 | 1 | 无路径 ETA 时的默认阶段时长 |
| `auto_reposition_enabled` | bool | false | 3 | 节点损失自动补位 |
| `command_tracking_mode` | str | preset_route | 3 | preset_route / proportional_nav / periodic_loop |
| `command_path_planning_linkage` | bool | false | 3 | 指挥驱动路径算法选择 |
| `command_ack_timeout_sec` | float | 30.0 | 3 | 命令 ACK 超时（可选） |

---

## 5. 调度顺序（不变）

指挥模块已在 `SimulationScheduler._systems_update` 中按序调用：

```
perception → formation → command → path_planning
```

协同流水线（`enable_action_blender` 或 `enable_auto_command_execution`）使用 `COORDINATED_PHASE_ORDER`，确保决策先于 `blend_agent_action`。

Phase 3 补位事件在 `formation_manager.update` 之后、`command_coordinator.update` 之内消费（或 command 内二次读 `ctx.info["formation_events"]`）。

---

## 6. 验收标准

### Phase 1 完成定义

- [x] `ctx.info["command_decision"][leader_uid]["task_plan"]` 非空且含 `phases` / `total_estimated_duration_s`
- [x] `execution_metrics.phase_remaining_s` 每步递减
- [x] `_build_context` 在仅有 `unified_picture` 时正常工作
- [x] `test_command_phase1.py` 全绿

### Phase 2 完成定义

- [x] `5v5/NoWeapon/CommandSelfplay` reset + step 后 `command_decision` 含 2 个长机条目
- [x] 混合机型场景加载 2 种 `aircraft_type` 不报错
- [x] `test_command_phase2.py` + `test_jsbsim` 5v5 冒烟全绿

### Phase 3 完成定义

- [x] 僚机损失后 `auto_reposition_enabled=true` 产生补位 / 重组命令
- [x] 切换 `command_tracking_mode` 后 `command_tracking` 快照变化
- [x] `path_planning` 快照含 `selected_by_command: true`（联动开启时）
- [x] `test_command_phase3.py` 全绿

### 整体验收（仍缺项）

- [ ] 前端实时地图 + 任务设定 UI
- [ ] 11 架集群场景（可选 `11v11/NoWeapon/CommandAcceptance.yaml`）
- [ ] 数据导入导出 UI（系统管理）
- [ ] ▲ 实飞指挥 / 编队检测报告
- [x] `docs/command_acceptance_report.md`（Phase 0–3 仿真验收 ✅；Phase 4 UI 见 §8–§9）

---

## 7. 风险与对策

| 风险 | 对策 |
|------|------|
| 5v5 / 11 架 JSBSim 性能 | 与 4v4 相同 `agent_interaction_steps`；测试限 `--steps 100` 冒烟 |
| `task_plan` 与 RL 训练干扰 | 默认仅写 `info`；不改变 reward；训练场景可关 `enable_task_plan_output` |
| 追踪模式与 obs 维度 | 不扩展 obs，除非显式新 flag |
| 补位与 self-play 冲突 | `auto_reposition_enabled` 默认 false；仅验收 yaml 开启 |
| 与通信 RTB 双重触发 | RTB 优先级：MANUAL > link_down > low_health；已 RTB 不重复写命令 |
| CAC 全量决策过于复杂 | 保持规则级；意图识别放 Phase 4+ 可选 |
| 前端不在本仓库 | Phase 1–3 保证 JSON schema 稳定 + demo 脚本 |

---

## 8. 工期估算

| 阶段 | 工作量 | 依赖 |
|------|--------|------|
| Phase 0 基线 | — | ✅ 已完成 |
| Phase 1 任务方案 + unified_picture | 2–3 天 | 感知 Phase 2 ✅ |
| Phase 2 5v5 + 双机型 | 2–3 天 | Phase 1 |
| Phase 3 补位 + 追踪 + 路径联动 | 3–4 天 | Phase 2 |
| Phase 4 前端 + 实飞 + 报告 | 并行 / 仓库外 | Phase 1+ |

**建议迭代顺序：** Phase 1 → demo 打印 task_plan → Phase 2 → 5v5 录屏 → Phase 3 → 投标材料。

---

## 9. 参考文档

- 指标：《技术指标要求》★ 软件表 8、节点面板任务决策、总体 2/4/8
- CAC：`D:\CAC\envs\JSBSim\systems\command_decision\`
- CAC：`D:\CAC\envs\JSBSim\systems\coordination\`
- LAG：`docs/simulation_rebuild_plan.md` 阶段 5c / 5c+
- LAG：`docs/perception_cac_migration_plan.md`（`unified_picture` 消费方）
- LAG：`docs/communication_cac_migration_plan.md`（RTB 联动、消息类型）
- 代码：`envs/JSBSim/systems/command/`
- 代码：`envs/JSBSim/systems/path_planning/`
- 代码：`envs/JSBSim/systems/formation/formation_manager.py`

---

## 10. 缺口清单 ↔ Phase 对照

| # | 缺口项 | 指标来源 | 负责 Phase | 计划交付物 | 现状 |
|---|--------|----------|------------|------------|------|
| 1 | **结构化任务方案** | 节点面板 / 总体 2 | Phase 1 | `task_plan.py`；`command_decision.task_plan` | ✅ |
| 2 | **任务执行时间指标** | 节点面板 / 总体 2 | Phase 1 | `execution_metrics` | ✅ |
| 3 | **读 unified_picture** | 感知计划 Phase 2 | Phase 1 | `decision.py::_build_context` | ✅ |
| 4 | **≥5 架集群验收** | ★ 软件表 8 | Phase 2 | `5v5/NoWeapon/CommandSelfplay.yaml` | ✅ |
| 5 | **≥2 机型数据** | ★ 软件表 8 / 系统管理 | Phase 2 | 混合机型 yaml + `aircraft_catalog` | ✅ |
| 6 | **自动补位** | 节点面板 / 总体 4 | Phase 3 | `reposition.py` | ✅ |
| 7 | **追踪模式 ≥2 种** | 软件表 3 / 节点面板 | Phase 3 | `tracking_modes.py` | ✅ |
| 8 | **指挥 → 路径算法联动** | 软件表 6 | Phase 3 | `path_planning/coordinator.py` | ✅ |
| 9 | **实时地图 + 任务设定 UI** | ★ 软件表 8 | Phase 4 | 前端 | ❌ |
| 10 | **11 架集群 + 实飞** | 节点面板 / ▲ | Phase 4 | 11v11 yaml + 外场报告 | ❌ |

**Phase 0 已有基础（不计入上表，但为后续依赖）：**

| 能力 | 现状 |
|------|------|
| 规则决策 + 命令执行 + 协同流水线 | ✅ |
| 导弹告警规避 / 威胁交战 / RTB | ✅ |
| 通信断链 RTB | ✅ |
| 路径 4 算法 / 编队 4 队形 | ✅（兄弟模块） |

---

## 11. 下一步行动

1. ~~**Phase 1**：实现 `task_plan.py` + `decision.py` 改读 `unified_picture` + `test_command_phase1.py`~~ ✅
2. ~~**Demo**：`scripts/demo/command_acceptance_demo.py`（打印 task_plan / execution_metrics）~~ ✅
3. ~~**Phase 2**：新增 `5v5/NoWeapon/CommandSelfplay.yaml` + 混合机型场景~~ ✅
4. ~~**Phase 3**：`reposition.py` + `tracking_modes.py` + 路径联动~~ ✅
5. **Phase 4**：前端地图 / 任务设定 UI + 双机型导入 UI（见 [command_acceptance_report.md](./command_acceptance_report.md) §9）
6. **simulation_rebuild_plan.md**：阶段 5c 备注链接本文（可选）

---

## 12. 与其他迁移计划的关系

```mermaid
flowchart TB
  subgraph done [已完成]
    P[感知 Phase 1-3]
    C[通信 Phase 1-3]
    S[仿真阶段 5c 规则决策]
  end
  subgraph cmd [本计划]
    CP1[Phase 1 任务方案]
    CP2[Phase 2 5v5]
    CP3[Phase 3 补位/追踪]
    CP4[Phase 4 UI/实飞]
  end
  P -->|unified_picture| CP1
  C -->|RTB / comm_messages| S
  S --> CP1
  CP1 --> CP2 --> CP3 --> CP4
```

| 计划文档 | 关系 |
|----------|------|
| `perception_cac_migration_plan.md` | 提供 `unified_picture`；Phase 1 消费 |
| `communication_cac_migration_plan.md` | 提供断链 RTB、`ATTACK_ASSIGN` 消息 |
| `simulation_rebuild_plan.md` | 阶段 5c 已交付 Phase 0；本文接续 Phase 1–4 |
