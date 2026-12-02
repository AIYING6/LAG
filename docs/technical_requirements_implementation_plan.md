# 《技术指标要求》实施计划（LAG）

> **文档性质：** 需求分解与分阶段实施方案（规划文档，非验收报告）。  
> **对标来源：** `【技术指标要求】.docx`（节点面板、总体功能指标、软件仿真系统★/▲条款）。  
> **实施前提：** 感知 / 通信 / 编队 / 指挥 / 路径规划等**基本功能稳定**后再按本文推进集群编排层与平台层。  
> **设计原则：** 不照搬 CAC 外置 Runner 集群链路；仿真内 Coordinator 流水线 + 可选 RL 飞控双模式。
>
> **收尾状态（2026-06-24）：** Phase 1（统一数据面）已完成并验收；**Phase 2 及以后暂停实施**，不在当前交付范围。详见 [delivery_closure.md](delivery_closure.md)。

**关联文档：**

| 文档 | 关系 |
|------|------|
| [command_cac_migration_plan.md](command_cac_migration_plan.md) | 指挥决策 Phase 0–3 细则 |
| [command_acceptance_report.md](command_acceptance_report.md) | 当前仿真后端验收结论 |
| [communication_acceptance_report.md](communication_acceptance_report.md) | 通信子系统验收 |
| [simulation_rebuild_plan.md](simulation_rebuild_plan.md) | 仿真重建总计划 |
| [feature_development_guide.md](feature_development_guide.md) | Task / 训练 / 注册规范 |

---

## 1. 建设目标

建设 **无人集群仿真验证平台**，满足：

1. **软件仿真**：模块化任务生成、通信网络、节点行为、可视化；标准数据接口（UDP/Socket）。
2. **指标演示**：三种预设任务 × 三种决策模式；任务方案与执行时间指标；≥5 架（扩展 11 架）集群指挥。
3. **可选 RL**：同一套场景 yaml 可在 `rule_only` / `rl` / `rl_blend` 间切换，训练与投标演示不互相拆台。
4. **实飞与外场**：由承诺函与外场方案响应，不在本仓库仿真代码范围内单独实现。

---

## 2. 总体架构

### 2.1 平台四模块（对标招标文件「系统组成」）

```text
┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
│  任务生成     │  │  通信网络     │  │  节点行为     │  │  可视化       │
│  cluster     │  │  communication│  │  perception  │  │  Web/三维     │
│  command     │  │  + udp_bridge │  │  formation   │  │  态势/进度    │
│  path_plan   │  │              │  │  weapon      │  │              │
└──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘
       └─────────────────┴─────────────────┴─────────────────┘
                         ClusterSnapshot（统一数据面）
                         UDP / WebSocket / REST API
```

### 2.2 仿真内核流水线（已有，保持不变）

`SimulationScheduler` 协同顺序：

```text
perception(+communication) → formation → command → path_planning
→ apply_action（可选 RL blend）→ physics → weapon → task_step
```

**禁止：** 外置 Runner 重写 `mission_waypoint`、关闭仿真内 `command` 决策链（CAC 集群失败教训）。

### 2.3 双轨飞控（规划）

| `flight_mode` | 决策/任务层 | 飞控层 | 用途 |
|---------------|-------------|--------|------|
| `rule_only` | cluster + command + path | `MissionGuidance` / `tracking_modes` 100% | ★条款答辩、可复现录屏 |
| `rl_blend` | 同上 | RL 策略 + `ActionBlender` | 训练、智能机动演示 |
| `rl` | 可弱化 command | RL 端到端 | 纯自博弈科研训练 |

**结论：** 指标相关的「三种任务、三种决策模式」由 **规则编排层** 实现；RL 为 **可选飞控增强**，不作为★条款唯一实现路径。

---

## 3. 指标条款映射

图例：**✅ 已有** | **⏸ 部分** | **❌ 未做** | **📋 外场/硬件**

### 3.1 软件仿真系统（带★为关键，必须全部响应）

| 序号 | 条款摘要 | 优先级 | 实现模块 | LAG 状态 | 实施 Phase |
|------|----------|--------|----------|----------|----------|
| 1-1 | 网络信息需求分类 ≥3 类 | ★ | `message_schema` 分类 + 文档 | ✅ | P1 |
| 1-2 | 统一数据标准，信息条目 >20 | ★ | `ClusterSnapshot` JSON Schema | ✅ | P1 |
| 1-3 | 决策快速闭环模式 >2 种；3 预设任务 | ★ | `cluster/decision_mode` + `tracking_modes` | ⏸ | P2 |
| 1-4 | 探测 ≥10km，同时 ≥10 目标 | ▲ | `radar_config` + 场景 yaml | ⏸ | P2 |
| 1-5 | 探测误差（水平±1m，垂直±0.5m，速度±0.5m/s） | — | `perception/measurement.py` | ❌ | P2 |
| 1-6 | 任务规划 + 路径 ≥3 算法 + 编队存储 | ★ | `task_plan` + `path_planner` + `formation_store` | ✅/⏸ | P1 |
| 1-7 | 单编队架数 > 实飞架数；≥3 队形 | ★ | `formation` + 5v5/11v11 yaml | ⏸ | P2 |
| 1-8 | ≥5 架指挥、多编队拆分、≥2 机型导入 | ▲ | `CommandAcceptance` + 导入 API | ⏸ | P2/P4 |

### 3.2 节点行为面板

| 功能 | 实现要点 | 状态 | Phase |
|------|----------|------|-------|
| 11 架多编队设定与拆分 | `formation_manager` + API | ❌ 11 架 | P2 |
| ≥3 队形快速设置 | `FormationType` + API | ✅ | P4 UI |
| 探测开关 + 10km 圈 + 误差显示 | 读 `sensors` / snapshot | ⏸ | P4 |
| 识别开关 + 视频小窗 | `recognition_enabled` + mock URL | ❌ | P4 |
| 自组网：自动补位、自动返航 | `reposition` + `link_policy` | ✅ | — |
| 决策模式开关（开环/闭环/人机） | `cluster_decision_mode` | ❌ | P2 |
| 3 预设任务（搜索/避障/打击） | `cluster_preset` | ❌ | P2 |
| 任务方案 + 时间指标展示 | `task_plan` + `execution_metrics` | ✅ | P4 UI |
| 通信控制面板 | `latency_mode` / link 开关 | ⏸ | P4 |
| 快速航线规划 ≥3 算法 | `PathPlannerMode` ×4 | ✅ | — |

### 3.3 总体功能指标（摘选）

| 条款 | 实现 | 状态 | Phase |
|------|------|------|-------|
| 总体 1 分层模块化 + 标准接口 | 模块边界 + UDP/WS | ⏸ | P1/P4 |
| 总体 2 实时态势 → 方案 + 时间指标 | command + cluster.metrics | ⏸ | P2 |
| 总体 3★ 地面站受限时机间自组网完成任务 | comm mesh + 规则决策 | ⏸ | P2 |
| 总体 4 无中心抗损、补位、断链返航 | formation + reposition + link_policy | ✅ | — |
| 总体 5 统一任务态势图 | `ClusterSnapshot` | ✅ P1 | P4 UI |
| 总体 8 三维态势、链路、任务进度 | Web 前端 | ❌ | P4 |
| 总体 9 有效识别目标 | EO + recognition | ⏸ | P2 |

### 3.4 实飞与硬件（仅投标承诺，非仿真仓库交付）

| 条款 | 响应方式 |
|------|----------|
| ★14 五架固定翼/旋翼编队构型 | 承诺函 + 外场方案 |
| ▲15 通信 ≥2km、自组网 | 设备规格 + 外场报告 |
| ▲16 实飞探测误差 | 外场测试数据 |
| ▲17 展开撤收 ≤15 分钟 | 外场流程说明 |
| 总体 10–13 控制站/无人机环境性能 | 产品规格书 |

---

## 4. 三种预设任务 × 三种决策模式

### 4.1 预设任务（`cluster_preset`）

| 值 | 显示名 | 阶段流 | 主要依赖模块 | 专有指标 |
|----|--------|--------|--------------|----------|
| `search` | 搜索 | takeoff → patrol → detect → rtb | perception, comm, path, command | 覆盖率、漏扫补位 |
| `cluster_avoidance` | 集群避障 | takeoff → patrol(突防) → rtb | path(THREAT_AVOIDANCE), formation | 威胁暴露、重规划次数 |
| `track_strike` | 追踪打击 | patrol → detect → engage → rtb | command, weapon, comm, path | 目标分配、BDA |

### 4.2 决策模式（`cluster_decision_mode`）

| 值 | 显示名 | 行为摘要 |
|----|--------|----------|
| `open_loop` | 开环前馈 | 仅预设航线/参数；不根据态势改任务、不重规划 |
| `software_closed` | 软件闭环 | 读 `situation`；动态补扫、避障、分配、交战 |
| `human_in_loop` | 人在回路 | 同闭环自动运行 + 操作员 **直接 override**（无 Pending）；search 见 [cluster_search_acceptance_spec.md](./cluster_search_acceptance_spec.md) |

### 4.3 行为矩阵（9 格，实施时逐格验收）

实现文件（规划）：`envs/JSBSim/systems/cluster/decision_mode.py`

|  | open_loop | software_closed | human_in_loop |
|--|-----------|-----------------|---------------|
| **search** | 固定 patrol_routes | 覆盖率反馈补位（R3）；自动 split/merge | 直接 override（H6）；[规格封板](./cluster_search_acceptance_spec.md) |
| **cluster_avoidance** | 战前绕障后冻结 | Web/态势动态绕路 | 改路需批 |
| **track_strike** | 固定坐标打击 | 跟踪再分配、自动 engage | 开火/再打击需批 |

### 4.4 快速闭环追踪（软件表 1-3，与决策模式正交）

已有 `command/tracking_modes.py`：

- `preset_route`（预置航迹）
- `proportional_nav`（比例导引）
- `periodic_loop`（周期回路）

配置项：`command_tracking_mode`（per-agent 或 global）。

---

## 5. 规划新增模块

> **实施时机：** 基本功能（§6 前置）稳定后开工。

```text
envs/JSBSim/systems/cluster/
├── __init__.py
├── coordinator.py          # ClusterCoordinator：阶段机、指标汇总
├── mission_profile.py      # 3 种预设任务定义
├── decision_mode.py        # 3×3 行为矩阵
├── command_gate.py         # 人在回路：pending / approve / reject
├── phase_machine.py        # cluster_phase 流转
└── metrics.py              # 覆盖率、BDA、任务时间聚合

envs/JSBSim/system_configs/
└── cluster_config.py       # cluster_preset / decision_mode / flight_mode 等字段

docs/
├── cluster_formation_policy_spec.md   # 编队策略 + 通用 REST/FormationService（三 preset）
├── cluster_mission_lifecycle_spec.md  # 目标达成→自动 RTB→到出发点=完成（三 preset）
├── cluster_search_acceptance_spec.md  # search 分册（封板）
└── cluster_snapshot_schema.md         # P1：统一数据面 JSON Schema（>20 条目）
```

### 5.1 `ClusterCoordinator` 职责边界

**负责：**

- 读 `ctx.info`（situation, formation, command_decision, path_planning, comm_network）
- 推进 `cluster_phase`；写 `ctx.info["cluster"]`
- 按 `decision_mode` 启用/禁用闭环逻辑
- 聚合 `cluster.metrics`（覆盖率、进度、BDA）

**不负责：**

- 直接写 JSBSim 舵面
- 绕过 `CommandExecutor` 发射导弹
- 替代 `PathPlanningCoordinator` 算航路

### 5.2 调度器挂接点（规划）

在 `scheduler._systems_update` 中：

```text
perception → formation
→ cluster.pre_command()      # 新增：阶段判定、开环/闭环分支
→ command (decision → reposition → executor)
→ path_planning
→ cluster.post_command()     # 新增：指标、完成判定
```

### 5.3 统一数据面 `ClusterSnapshot`（P1）

每步或按频率导出一份 JSON，供可视化 / UDP / 投标白皮书引用。

**建议顶层字段：**

```json
{
  "schema_version": 1,
  "step": 0,
  "sim_time": 0.0,
  "cluster": { "preset", "decision_mode", "phase", "flight_mode" },
  "agents": [],
  "formations": [],
  "sensors": {},
  "comm_network": {},
  "comm_messages": {},
  "command_decision": {},
  "task_assignment": {},
  "path_planning": {},
  "execution_metrics": {},
  "cluster_metrics": {}
}
```

信息条目 >20：由 `comm_message_catalog` + 上表字段合计满足。

三类信息分类：

| 类 | 典型字段 |
|----|----------|
| 感知类 | sensors, unified_picture, detection_errors |
| 指挥类 | command_decision, task_assignment, task_plan, cluster |
| 通信类 | comm_network, comm_messages, link_events |

---

## 6. 配置与场景 yaml 规划

### 6.1 核心开关（写入 `combat_config` / 场景 yaml）

```yaml
# --- 集群编排（P2 新增）---
enable_cluster_control: false
cluster_preset: search                    # search | cluster_avoidance | track_strike
cluster_decision_mode: software_closed    # open_loop | software_closed | human_in_loop

# --- 飞控模式（P2 新增）---
flight_mode: rule_only                    # rule_only | rl | rl_blend

# --- 已有子系统（基本功能完善后默认组合）---
enable_sensor_system: true
enable_communication: true
enable_situation_awareness: true
enable_formation_system: true
enable_command_decision: true
enable_auto_command_execution: true
enable_path_planning: true
command_path_planning_linkage: true
command_tracking_mode: preset_route
auto_reposition_enabled: true

# --- RL 相关（flight_mode 派生）---
enable_action_blender: false              # rl_blend 时 true
action_high_level_weight: 0.0             # rule_only: 0；rl_blend: 0.3~0.5
```

### 6.2 规划场景文件

| 场景路径 | 用途 |
|----------|------|
| `5v5/NoWeapon/CommandAcceptance.yaml` | 已有：指挥 Phase 3 验收 |
| `5v5/NoWeapon/ClusterSearch_*.yaml` | 搜索 × 3 决策模式 |
| `5v5/NoWeapon/ClusterAvoidance_*.yaml` | 避障 × 3 决策模式 |
| `5v5/NoWeapon/ClusterStrike_*.yaml` | 打击 × 3 决策模式 |
| `5v5/NoWeapon/ClusterSearchTrain.yaml` | RL 训练（`flight_mode: rl_blend`） |
| `11v11/NoWeapon/ClusterAcceptance.yaml` | 11 架扩展验收 |

### 6.3 `flight_mode` 与现有流水线

| 模式 | `uses_coordinated_pipeline` | `apply_action` 行为 |
|------|----------------------------|---------------------|
| `rule_only` | true（command/path 开） | 仅 `MissionGuidance`，忽略 RL 动作 |
| `rl_blend` | true | `ActionBlender` 混合 |
| `rl` | 可 false | 纯 RL；集群指标演示不推荐 |

---

## 7. 分阶段实施路线

> **当前阶段：** 基本功能已稳定；**Phase 1 已完成**；Phase 2+ **已冻结**（见 [delivery_closure.md](delivery_closure.md)）。

### Phase 0 — 基本功能稳定（当前工作，阻塞后续）

见 §8。完成后更新 [command_acceptance_report.md](command_acceptance_report.md) 等子报告。

### Phase 1 — 统一数据面（约 1 周）✅ 2026-06-24

| 任务 | 交付物 | 状态 |
|------|--------|------|
| 定义 `ClusterSnapshot` JSON Schema | `docs/cluster_snapshot_schema.md` | ✅ |
| `env` 每步导出 snapshot | `env_base.get_cluster_snapshot()` | ✅ |
| 三类信息分类标注 | `comm_message_catalog.md` + schema §2 | ✅ |
| UDP 广播 snapshot | `udp_bridge.py` + 步末 `_publish_cluster_snapshot` | ✅ |
| 单元测试 | `tests/test_cluster_snapshot.py` | ✅ |

**验收：** snapshot 顶层字段 ≥20；UDP 客户端可解析；默认关闭对 step 无副作用。

### Phase 2 — 集群编排层（约 2 周）

| 任务 | 交付物 |
|------|--------|
| `systems/cluster/*` 模块 | coordinator + profile + decision_mode + gate |
| `cluster_config` + `flight_mode` | `combat_config.py` / `scenario_loader.py` |
| 调度器挂接 | `scheduler.py` |
| 9 套场景 yaml（`rule_only`） | `configs/5v5/NoWeapon/Cluster*.yaml` |
| 探测误差模型 | `perception/measurement.py` |
| 搜索覆盖率 / 打击 BDA | `cluster/metrics.py` |
| 11v11 场景 | `configs/11v11/...` |
| 集成测试 | `tests/test_cluster_phase*.py` |

**验收：** 9 种 preset×mode 组合可跑 1000 步；`ctx.info["cluster"]` 含 phase/metrics；开环与闭环行为可区分。

### Phase 3 — RL 双轨（约 1 周，可选）

| 任务 | 交付物 |
|------|--------|
| `flight_mode` 分支逻辑 | `env_base.py` |
| `ClusterSearchTrain.yaml` + reward 设计 | task / reward 扩展 |
| 训练冒烟 | `tests/test_jsbsim.py` 新 parametrized 行 |
| 加载权重演示脚本 | `scripts/demo/cluster_rl_demo.py` |

**验收：** 同场景 `rule_only` 与 `rl_blend` 均可演示；指标数据面一致。

### Phase 4 — 平台与 UI（与仿真解耦，投标并行）

| 任务 | 交付物 |
|------|--------|
| REST + WebSocket | 读 snapshot、改 preset/mode |
| 三维态势 / 链路 / 进度 | 前端 |
| 节点面板开关 | 探测/识别/决策模式/通信 |
| 数据导入导出 | 坐标、队形、2 机型 |
| 权限 / 日志 | 系统管理 |
| 演示录屏与白皮书 | 投标材料 |

### Phase 5 — 实飞（外场，非本仓库）

承诺函、五架编队外场、2km 通信报告、部署效率报告。

---

## 8. 实施前置清单（基本功能完善）

以下条件满足后再启动 Phase 1：

| # | 模块 | 完成标准 | 当前 |
|---|------|----------|------|
| 1 | perception | 雷达/融合/态势稳定；`SensorSelfplay` 测试通过 | ✅ |
| 2 | communication | 共享航迹、消息、断链 RTB；Phase2 测试通过 | ✅ |
| 3 | formation | 5v5 多子编队、`formation_store`、补位事件 | ✅ |
| 4 | command | `CommandAcceptance` 24 passed | ✅ |
| 5 | path_planning | ≥3 算法 + `command_path_planning_linkage` | ✅ |
| 6 | scheduler | 协同流水线无冲突；见协调器顺序文档 | ✅ |
| 7 | weapon | 打击场景 `CommandSelfplay` 冒烟 | ⏸ 按需 |
| 8 | 文档 | 子模块 acceptance report 与代码一致 | ⏸ 维护中 |

**已知待完善（基本功能，优先于 cluster）：**

- [ ] 11v11 规模配置与性能验证
- [ ] 探测误差有界噪声（指标 1-5，可在 P2 并入 cluster）
- [ ] `ClusterSnapshot` 导出前的 `info` 字段命名冻结
- [ ] 识别 / 视频回传占位协议（可与 P4 UI 同步）

---

## 9. 验收与测试矩阵（实施后执行）

### 9.1 ★ 条款仿真验收勾选项

| 条款 | 测试 / 演示 |
|------|-------------|
| 1-1 三类信息 | schema 文档 + catalog 分类 |
| 1-2 >20 条目 | `test_cluster_snapshot_field_count` |
| 1-3 闭环 >2 + 3 任务 | 9 yaml × `tracking_modes` 切换 |
| 1-6 规划+路径+编队存储 | `test_path_planning` + formation export |
| 1-7 ≥3 队形 | formation 枚举 + yaml |
| 1-8 ≥5 架指挥 | `5v5/Cluster*` 演示 |

### 9.2 9 格决策矩阵（`rule_only`）

| preset \ mode | open_loop | software_closed | human_in_loop |
|---------------|-----------|-----------------|---------------|
| search | `ClusterSearch_Open.yaml` | `ClusterSearch_Closed.yaml` | `ClusterSearch_Human.yaml` |
| cluster_avoidance | `ClusterAvoidance_Open.yaml` | … | … |
| track_strike | `ClusterStrike_Open.yaml` | … | … |

每格至少：1000 步无 crash；`cluster.phase` 合理推进；开环与闭环 snapshot  diff 可说明。

### 9.3 RL 双轨（Phase 3）

| 场景 | 命令 |
|------|------|
| 训练 | `train_jsbsim.py --scenario-name 5v5/NoWeapon/ClusterSearchTrain` |
| 演示 | 同场景 `ClusterSearchDemo` + `--restore` + `flight_mode: rl_blend` |

---

## 10. 风险与约束

| 风险 | 缓解 |
|------|------|
| 纯 RL 无法满足开环/人机条款 | 规则 cluster 层必做；RL 仅飞控 |
| `mission_waypoint` 多模块争用 | cluster 只写 `path_goal`；path 写 waypoint |
| 11 架性能 | 降频 sensor/comm；yaml 可配 `agent_interaction_steps` |
| 投标 UI 滞后 | P1 snapshot 先供后端联调；前端可 mock |
| 与 CAC 方案混淆 | 本文明确禁止外置 Runner 飞控 |

---

## 11. 文档维护

| 事件 | 动作 |
|------|------|
| 基本功能阶段完成 | 更新 §8 勾选；发布子模块 acceptance report |
| Phase 1 开工 | 新建 `cluster_snapshot_schema.md`；本表 §7 P1 打勾 |
| Phase 2 完成 | 新建 `cluster_acceptance_report.md` |
| 投标前 | 从 snapshot 自动生成白皮书信息条目表 |

---

## 12. 修订记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v0.1 | 2026-06-24 | 初稿：指标映射、双轨 RL、分阶段计划、前置阻塞条件 |
| v0.2 | 2026-06-24 | Phase 1 完成；Phase 2+ 冻结，项目收尾 |
