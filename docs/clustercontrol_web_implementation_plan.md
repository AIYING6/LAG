# clustercontrol + web 实施计划

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.2 |
| **日期** | 2026-06-25 |
| **状态** | 待评审（含逐功能验收规格 + 主任务清单） |
| **主任务清单** | **[technical_requirements_task_checklist.md](./technical_requirements_task_checklist.md)** ← 实施勾选源 |
| **对标** | 《技术指标要求》docx（除实飞/硬件外全部仿真 + Web 侧落地） |
| **参考实现** | `D:\CAC\web`（复现能力、重构结构） |
| **前置文档** | [technical_requirements_implementation_plan.md](./technical_requirements_implementation_plan.md)、[cluster_snapshot_schema.md](./cluster_snapshot_schema.md)、[rl_training_vs_subsystem_acceptance.md](./rl_training_vs_subsystem_acceptance.md)、[delivery_closure.md](./delivery_closure.md) |

---

## 0. 摘要

在 **不破坏 LAG 现有训练/仿真默认行为** 的前提下，新增两个顶层目录：

| 目录 | 职责 |
|------|------|
| **`clustercontrol/`** | 《技术指标要求》仿真侧编排模块：3 预设任务 × 3 决策模式、阶段机、指标聚合、人机闸门；**底层依赖 LAG env + 子系统** |
> **注（2026-06）：** 轻量 `web/` 已移除，Web 统一使用 `gui/`（CAC 全栈移植）。


**控制路径结论（必读）：**

- **指标验收 / demo / Web 答辩 → 子系统规则 + `clustercontrol` 编排，`flight_mode: rule_only`**
- **RL → 可选飞控增强（`rl` / `rl_blend`），不作为 ★ 条款唯一实现路径**

实飞、控制站/无人机硬件环境指标（总体 10–17、▲14–17）→ 承诺函/外场文档，不在本仓库代码实现。

**任务追踪：** 全部待办项见 [technical_requirements_task_checklist.md](./technical_requirements_task_checklist.md)（T-SIM / T-MTX / T-PNL / T-VIS / T-SYS / T-CC / T-WEB / T-TST，共 **80+** 条，含 docx 遗漏对照 §15）。

---

## 1. 范围

### 1.1 纳入（In Scope）

| 域 | 内容 | 主要落点 |
|----|------|----------|
| 仿真编排 | 3 预设任务、3 决策模式、9 格行为矩阵、阶段机、`cluster_metrics` | `clustercontrol/` + LAG scheduler 挂接 |
| 子系统复用 | 感知/通信/编队/指挥/路径/评估/武器 | 现有 `envs/JSBSim/systems/*`，不重写 |
| 数据面 | ClusterSnapshot 真实字段、UDP 可选 | 已有 `snapshot.py` + `clustercontrol` 填充 |
| Web 可视化 | 2D/3D 态势、雷达/链路/威胁、集群侧边栏、甘特/进度、通信/识别面板 | `web/frontend` |
| Web 后端 | 会话管理、仿真步进驱动、REST/WS、**不内嵌第二套仿真逻辑** | `web/backend` |
| 场景 | 5v5 验收场景；11v11 扩展 yaml | `envs/JSBSim/configs/` + cluster 专用 yaml |
| 测试/演示 | **每项功能**均含：自动化测试 + CLI demo + Web 可视验收 | `tests/`、`scripts/demo/`、`docs/cluster_acceptance_report.md` |

### 1.2 不纳入（Out of Scope）

| 项 | 响应方式 |
|----|----------|
| 实飞外场、▲ 探测/通信实测 | 承诺函 + 外场报告 |
| 控制站/无人机硬件性能（总体 10–13） | 产品规格书 |
| LAG RL 长训收敛证明 | 独立训练管线，不阻塞指标验收 |
| 权限/日志/数据管理的完整企业级实现 | Phase 4 最小可用 + 接口预留 |

### 1.3 与 LAG 冻结项的关系

[delivery_closure.md](./delivery_closure.md) 曾冻结 Phase 2 集群编排。本计划 **有意重启 Phase 2**，但采用 **独立 `clustercontrol/` 包 + 可开关挂接**，满足「不破坏 LAG 基线」约束；合并前需更新 delivery_closure 决策记录。

---

## 2. 总体架构

### 2.1 三层分工

```text
┌─────────────────────────────────────────────────────────────┐
│  web/                                                        │
│  展示 + 人机交互 + REST/WebSocket                             │
│  modules/cluster（首期）| modules/training（占位）| …           │
└───────────────────────────┬─────────────────────────────────┘
                            │ HTTP / WS（ClusterSnapshot + 控制命令）
┌───────────────────────────▼─────────────────────────────────┐
│  clustercontrol/                                             │
│  SessionRunner · ClusterCoordinator · CommandGate · Metrics  │
│  读/写 LAG env；默认 enable_cluster_control=false 时不加载    │
└───────────────────────────┬─────────────────────────────────┘
                            │ import / 薄适配层
┌───────────────────────────▼─────────────────────────────────┐
│  LAG（现有 envs/ runner/ …）                                  │
│  JSBSim · 子系统 · ClusterSnapshot · RL（可选 flight_mode）   │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 数据流（单步）

```text
Web UI 操作（改 preset / 批准命令）
  → web/backend API
  → clustercontrol.SessionRunner.apply_control(command)
  → LAG env step（子系统 pipeline 不变）
  → ctx.info + get_cluster_snapshot()
  → WebSocket 广播给 frontend
```

**禁止（CAC 教训）：** 在 `web/backend` 内维护独立的 `ClusterJSBSimRunner` 作为主仿真源；步进必须走 LAG `MultipleCombatEnv`（或等价 env）。

### 2.3 控制路径：规则 vs RL

| 场景 | `flight_mode` | 任务/决策层 | 飞控层 |
|------|---------------|-------------|--------|
| ★ 指标答辩、9 格 demo、Web 默认 | `rule_only` | clustercontrol + command | MissionGuidance / tracking_modes |
| 智能机动演示 | `rl_blend` | 同上 | RL + ActionBlender |
| 纯科研训练 | `rl` | 可弱化 | MAPPO/PPO（现有 runner） |

Web 与 clustercontrol **首期只保证 `rule_only` 全功能**；`rl_blend` 为 Phase 5 可选。

---

## 3. clustercontrol/ 模块设计

### 3.1 目录结构（规划）

```text
clustercontrol/
├── README.md
├── pyproject.toml              # 或 requirements.txt，依赖 LAG 根目录
├── clustercontrol/
│   ├── __init__.py
│   ├── types.py                  # 自 envs/.../cluster/types.py 迁入或 re-export
│   ├── config.py                 # ClusterControlConfig（preset/mode/flight_mode/…）
│   ├── coordinator.py            # ClusterCoordinator：pre_command / post_command
│   ├── phase_machine.py          # idle → takeoff → patrol → detect → engage → rtb
│   ├── mission_profile.py        # search / cluster_avoidance / track_strike 定义
│   ├── decision_mode.py          # open_loop / software_closed / human_in_loop 分支
│   ├── command_gate.py           # 人在回路：pending / approve / reject
│   ├── metrics.py                # 覆盖率、BDA、任务时间 → cluster_metrics
│   ├── hints.py                  # 写入 ctx.info["cluster_hints"] 供 command/path 消费
│   ├── session.py                # SessionRunner：封装 env 生命周期 + 步进
│   └── adapter/
│       └── lag_env.py            # 创建 env、注入 combat 开关、读取 snapshot
├── configs/                      # cluster 专用场景模板（可引用 envs yaml）
└── tests/
    └── test_cluster_*.py
```

### 3.2 与 LAG 的最小挂接点

| 位置 | 改动 | 原则 |
|------|------|------|
| `combat_config.py` | 新增 `enable_cluster_control`, `cluster_preset`, `cluster_decision_mode`, `flight_mode` | 默认 false / null，基线不变 |
| `scenario_loader.py` | 白名单上述字段 | 与现有一致 |
| `scheduler.py` | `_systems_update` 中 formation 之后、command 之前调用 `cluster.pre_command`；path 之后 `post_command` | 仅 `enable_cluster_control=true` |
| `env_base.py` | 持有 `_cluster_coordinator`（lazy 或 from clustercontrol） | 关时不实例化 |
| `snapshot.py` | 从 `ctx.info["cluster"]` / `cluster_metrics` 读真实值，去掉 idle 占位 | 向后兼容 schema v1 |

**不在 LAG 核心里写业务逻辑**：编排算法全部在 `clustercontrol/`。

### 3.3 九格行为矩阵（★1-3）

| preset \ mode | open_loop | software_closed | human_in_loop |
|---------------|-----------|-----------------|---------------|
| **search** | 固定 patrol 航路 | 覆盖率反馈补位 | 改区域/终止需批 |
| **cluster_avoidance** | 战前绕障后冻结 | Web/态势动态绕路 | 改路需批 |
| **track_strike** | 固定打击坐标 | 跟踪再分配、自动 engage | 开火/再打击需批 |

实现策略：

- **open_loop**：只读 yaml 初始 `patrol_waypoints` / `path_goal`，不根据 situation 改任务
- **software_closed**：读 `situation` / `battlefield` / `unified_picture`，通过 `cluster_hints` 建议 command/path
- **human_in_loop**：关键动作进 `command_gate`，Web 批准后 executor 才执行

### 3.4 阶段机（与 docx / CAC 对齐）

| 阶段 | 典型触发 | 依赖子系统 |
|------|----------|------------|
| `takeoff` | 任务开始 | command |
| `patrol` | 出航完成 | path + formation |
| `detect` | 感知发现目标 | perception + comm |
| `engage` | 打击任务 | command + weapon |
| `rtb` | 任务完成/断链/人工 | comm link_policy |
| `complete` | 返航落地 | metrics 汇总 |

### 3.5 ctx.info 契约（新增键）

| 键 | 写入者 | 说明 |
|----|--------|------|
| `cluster` | coordinator | preset, decision_mode, phase, flight_mode |
| `cluster_metrics` | metrics | coverage, plan_progress, bda, elapsed_s |
| `cluster_hints` | coordinator | 给 command/path 的软约束（非强制覆盖） |
| `cluster_pending_commands` | command_gate | 待人机批准列表 |
| `cluster_events` | coordinator | 阶段切换、批准/拒绝事件 |

不改已有键名（`command_decision`、`comm_network` 等保持不变）。

---

## 4. web/ 模块设计

### 4.1 设计目标

1. **项目级 Web 壳**：路由、布局、API 客户端、模块注册可挂 cluster / training / scenarios 等。
2. **复现 CAC 优秀体验**：2D/3D 战场、集群侧边栏、甘特、通信/识别面板。
3. **拆解 CAC 混乱结构**：单页巨石 → 页面 + feature 模块 + hooks + services 分层。
4. **仿真不在 Web 后端**：Web 只调 `clustercontrol.SessionRunner`。

### 4.2 CAC → LAG 对照（保留 / 重构）

| CAC 路径 / 能力 | 评价 | LAG web 处置 |
|-----------------|------|--------------|
| `Battlefield2DView` / `Battlefield3DView` | ✅ 保留 | `web/frontend/src/modules/battlefield/views/` |
| `Radar3D` / `CommunicationLinks3D` / `ThreatZone3D` | ✅ 保留 | `modules/battlefield/layers/` |
| `ClusterControlSidebar` | ✅ 保留 | `modules/cluster/components/ClusterSidebar.tsx` |
| `ClusterMissionGantt` / `ClusterMissionProgressPanel` | ✅ 保留 | `modules/cluster/components/` |
| `ClusterRecognitionVideoPanel` | ✅ 保留（mock URL） | `modules/cluster/components/` |
| `CommunicationPanel` / `BattlefieldInfoPanel` | ✅ 保留 | `modules/battlefield/panels/` |
| `BattlefieldCommandPage.tsx`（4000+ 行） | ❌ 拆分 | `pages/ClusterCommandPage.tsx` + 子组件 + hooks |
| `cluster_jsbsim_runner.py` | ❌ 移除主路径 | `clustercontrol.session.SessionRunner` |
| `ClusterMissionController` 在 web backend | ❌ 下沉 | `clustercontrol.coordinator` |
| training/equipment/auth 与 cluster 同页耦合 | ❌ 模块化 | `modules/training/` 仅占位路由 |

### 4.3 目录结构（规划）

```text
web/
├── README.md
├── docker-compose.yml            # 可选：frontend + backend + 静态地图
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── core/                 # config, logging（无仿真逻辑）
│   │   ├── api/v1/
│   │   │   ├── cluster.py        # 任务 CRUD、控制命令
│   │   │   ├── websocket.py      # snapshot 广播
│   │   │   ├── health.py
│   │   │   └── training.py       # 占位，501 或 stub
│   │   ├── schemas/              # Pydantic，对齐 cluster_snapshot_schema
│   │   └── services/
│   │       └── simulation_service.py  # 薄封装：持有 SessionRunner 字典
│   └── requirements.txt
└── frontend/
    ├── src/
    │   ├── app/                  # 路由、布局、模块注册
    │   ├── modules/
    │   │   ├── cluster/          # 首期完整实现
    │   │   ├── battlefield/      # 2D/3D 共用可视化内核
    │   │   └── training/         # 占位：路由 + EmptyState
    │   ├── shared/               # api client, ws, ui kit, types
    │   └── pages/
    │       └── ClusterCommandPage.tsx
    ├── package.json
    └── vite.config.ts
```

### 4.4 前端模块边界

```text
shared/types/snapshot.ts     ← ClusterSnapshot schema（与 docs 同步）
shared/services/ws.ts        ← 通用 WebSocket 客户端
modules/battlefield/         ← 纯展示：给定 snapshot → 渲染（无 cluster 业务）
modules/cluster/             ← 业务：preset 切换、人机批准、任务创建表单
pages/ClusterCommandPage     ← 组合 battlefield + cluster 面板
```

**扩展约定：** 新 LAG 能力在 `modules/<name>/manifest.ts` 注册路由与侧栏项，不修改 battlefield 内核。

### 4.5 API 契约（首期）

#### REST

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/cluster/sessions` | 创建会话（scenario yaml + preset + mode） |
| POST | `/api/v1/cluster/sessions/{id}/step` | 单步（调试） |
| POST | `/api/v1/cluster/sessions/{id}/run` | 连续运行 N 步 / 实时循环 |
| POST | `/api/v1/cluster/sessions/{id}/pause` | 暂停 |
| PATCH | `/api/v1/cluster/sessions/{id}/config` | 改 preset / decision_mode / 探测开关 |
| GET | `/api/v1/cluster/sessions/{id}/snapshot` | 最新 ClusterSnapshot |
| GET | `/api/v1/cluster/sessions/{id}/pending-commands` | 人机回路队列 |
| POST | `/api/v1/cluster/sessions/{id}/commands/{cmd_id}/approve` | 批准 |
| POST | `/api/v1/cluster/sessions/{id}/commands/{cmd_id}/reject` | 拒绝 |
| GET | `/api/v1/health` | 健康检查 |

#### WebSocket

| 频道 |  payload | 说明 |
|------|----------|------|
| `/ws/cluster/{session_id}` | `{ type: "snapshot", data: ClusterSnapshot }` | 每步推送 |
| 同上 | `{ type: "cluster_log", ... }` | 阶段/命令日志 |
| 同上 | `{ type: "pending_command", ... }` | 人机批准提醒 |

类型定义优先 **复用** `cluster_snapshot_schema.md` + CAC `clusterControl.ts` 交集中稳定字段；Web 专用字段放 `web/backend/app/schemas/`。

### 4.6 docx Web/面板功能映射

| docx 要求 | Web 模块 | 数据来源 |
|-----------|----------|----------|
| 11 架集群设定（首期 5v5，11 扩展） | 场景创建向导 | REST + yaml |
| 3 种队形 | ClusterFormationPanel | snapshot.formations |
| 探测开关 + 10km + 误差显示 | DetectionPanel | snapshot.sensors + combat 配置 |
| 识别开关 + 视频小窗 | RecognitionPanel | recognition_enabled + mock feed |
| 自组网补位/返航 | 只读展示 + 日志 | comm_events, formation_events |
| 决策模式 / 3 预设任务 | ClusterSidebar | cluster.preset / decision_mode |
| 任务方案 + 时间指标 | Gantt + Progress | execution_metrics, cluster_metrics |
| 通信控制面板 | CommunicationPanel | comm_network, latency 配置 PATCH |
| 2D/3D 态势 | Battlefield2D/3D | snapshot.agents, path_planning |
| UDP/socket | 可选：backend 转发 LAG UDP | comm_udp_enabled |

---

## 5. 验收总则（每项功能必过三重门）

> **原则：没有「只做后端、不看界面」的交付。** 除实飞/硬件外，docx 中每一项仿真与 Web 能力均须 **可测、可演示、可视化可辨认**。

### 5.1 三重验收门（Gate A / B / C）

| 门类 | Gate | 内容 | 未通过则 |
|------|------|------|----------|
| **A — 自动化** | 单元/集成测试 | `pytest` 断言行为与 snapshot 字段 | **不可合并** |
| **B — CLI 演示** | 无 UI 可复现 | `scripts/demo/*` 或 `run_episodes.py` 输出指标 | **不可标「完成」** |
| **C — Web 可视化** | 浏览器可看到效果 | 2D/3D + 对应面板与日志联动 | **不可标「验收通过」** |

**发布门槛：** 功能项 = Gate A + B + C 全绿；Phase 里程碑 = 该 Phase 内所有功能项全绿。

### 5.2 验收证据包（每项功能归档）

```text
docs/acceptance_evidence/<feature_id>/
  test.log              # Gate A：pytest 输出
  cli_demo.txt          # Gate B：demo 终端摘录
  web_screenshot/       # Gate C：关键帧截图（≥2 张）
  web_recording.mp4     # Gate C：可选录屏（9 格矩阵必填）
  snapshot_sample.json  # 典型 ClusterSnapshot 片段
```

汇总写入 [cluster_acceptance_report.md](./cluster_acceptance_report.md)（分册，与 perception/command 等对齐）。

### 5.3 指标条款 ↔ 功能 ID 索引

| 功能 ID | 条款 | 名称 | Gate A | Gate B | Gate C |
|---------|------|------|--------|--------|--------|
| F-01 | ★1-1 | 三类信息分类 | `test_cluster_snapshot_categories` | demo 打印三类字段 | Info 面板三类 Tab |
| F-02 | ★1-2 | >20 信息条目 | `test_cluster_snapshot_field_count` | benchmark CSV | Snapshot 调试面板字段数 |
| F-03 | ★1-3 | 9 格任务×模式 | `test_cluster_matrix_*`（9 用例） | `cluster_matrix_demo.sh` | 9 格 Web 向导逐格演示 |
| F-04 | ▲1-4 | 10km/10 目标 | `test_sensor_system` | SensorSelfplay demo | 2D 雷达圈 + 目标列表 |
| F-05 | 1-5 | 探测误差界 | `test_perception_measurement` | 测量 demo | 目标误差标注 overlay |
| F-06 | ★1-6 | 路径≥3 算法 | `test_path_planning` | path demo | 航迹线切换算法 |
| F-07 | ★1-7 | ≥3 队形 | `test_formation_system` | formation demo | 队形切换面板 |
| F-08 | ▲1-8 | ≥5 架 + 2 机型 | CommandAcceptance 测试 | command demo | 5v5 实体 + 机型标签 |
| F-09 | 总体 2 | 方案+时间指标 | `test_cluster_metrics` | metrics 输出 | Gantt + Progress 面板 |
| F-10 | 总体 5 | 统一态势图 | snapshot schema 测试 | UDP 监听 demo | 2D 融合态势主视图 |
| F-11 | 总体 8 | 三维态势+进度 | — | — | 3D 视图 + 进度条 |
| F-12 | 节点面板 | 探测/识别开关 | API 测试 | PATCH 探测开关 | Detection/Recognition 面板 |
| F-13 | 通信面板 | 时延/断链/链路 | comm 测试 | comm_acceptance_demo | CommunicationPanel 链路色 |
| F-14 | 自组网 | 补位/返航 | formation/comm 测试 | 断链 demo | 补位/RTB 事件日志 |
| F-15 | 人机回路 | 批准/拒绝 | `test_command_gate` | approve CLI | Pending 命令弹窗 |
| F-16 | 追踪模式 | ≥2 种闭环 | tracking_modes 测试 | tracking demo | command_tracking 模式标签 |

---

## 6. 九格矩阵逐条验收规格（★1-3 核心）

> **9 条线路必须各自独立可跑、可测、Web 上能一眼看出与另 8 格不同。**

### 6.1 场景 yaml 命名约定

```text
envs/JSBSim/configs/5v5/NoWeapon/
  ClusterSearch_Open.yaml
  ClusterSearch_Closed.yaml
  ClusterSearch_Human.yaml
  ClusterAvoidance_Open.yaml
  ClusterAvoidance_Closed.yaml
  ClusterAvoidance_Human.yaml
  ClusterStrike_Open.yaml
  ClusterStrike_Closed.yaml
  ClusterStrike_Human.yaml
```

公共头部（每格仅改 `cluster_preset` + `cluster_decision_mode`）：

```yaml
enable_cluster_control: true
cluster_preset: search                    # 按格替换
cluster_decision_mode: open_loop          # 按格替换
flight_mode: rule_only
enable_cluster_snapshot: true
# … 子系统全开（感知/通信/编队/指挥/路径）见 CommandAcceptance 基线
```

### 6.2 九格验收表（每格 = 独立功能项 F-03-xx）

| ID | preset | mode | yaml | 自动化测试 | CLI demo | Web 必须看到的差异 |
|----|--------|------|------|------------|----------|-------------------|
| **F-03-01** | search | open_loop | `ClusterSearch_Open` | `test_matrix_search_open` | `demo --config …Open --steps 500` | 飞机沿**固定** patrol 航路；威胁变化时**航路不变**；覆盖率**不**因漏扫补位 |
| **F-03-02** | search | software_closed | `ClusterSearch_Closed` | `test_matrix_search_closed` | 同上 Closed | 漏扫区出现**补位**事件；`cluster_metrics.coverage` 上升；甘特 phase 可跳 `detect` |
| **F-03-03** | search | human_in_loop | `ClusterSearch_Human` | `test_matrix_search_human` | demo + `--approve` | **Pending**「改搜索区域/终止」；未批准不执行；批准后日志+航路变化 |
| **F-03-04** | cluster_avoidance | open_loop | `ClusterAvoidance_Open` | `test_matrix_avoid_open` | demo | 战前绕障后冻结；中途新威胁**不**重规划 |
| **F-03-05** | cluster_avoidance | software_closed | `ClusterAvoidance_Closed` | `test_matrix_avoid_closed` | demo | 威胁区 overlay 变红时**重规划**；`cluster_metrics.replan_count` ≥1 |
| **F-03-06** | cluster_avoidance | human_in_loop | `ClusterAvoidance_Human` | `test_matrix_avoid_human` | demo + approve | 大范围绕路请求 **Pending**；批准后才改 `path_planning` |
| **F-03-07** | track_strike | open_loop | `ClusterStrike_Open` | `test_matrix_strike_open` | demo | 按 yaml **固定坐标**推进；不因新目标改分配 |
| **F-03-08** | track_strike | software_closed | `ClusterStrike_Closed` | `test_matrix_strike_closed` | demo | 发现目标后 **engage**；`cluster.phase`→`engage`；分配变化可在 task_assignment 看到 |
| **F-03-09** | track_strike | human_in_loop | `ClusterStrike_Human` | `test_matrix_strike_human` | demo + approve | **开火/再打击** Pending；未批准无导弹发射；批准后武器事件+3D 导弹 |

### 6.3 每格通用通过标准（Gate A）

| # | 断言 | 说明 |
|---|------|------|
| 1 | 500≤steps≤1000 无 crash / 无 JSBSim NaN | 稳定性 |
| 2 | `info["cluster"]["preset"]` 与 yaml 一致 | 配置生效 |
| 3 | `info["cluster"]["decision_mode"]` 与 yaml 一致 | 配置生效 |
| 4 | `cluster.phase` 至少经历 2 个不同合法阶段 | 阶段机推进 |
| 5 | `get_cluster_snapshot()` 顶层字段 ≥20 | F-02 联动 |
| 6 | **开环 vs 闭环**（同 preset 对比测试）：closed 的 `cluster_metrics` 或 `path_planning` 变更次数 **严格大于** open | 行为可区分 |
| 7 | **human 格**：未批准时 forbidden 动作不发生；批准后发生 | 闸门有效 |

### 6.4 每格 Web 可视化检查单（Gate C）

在 **ClusterCommandPage** 打开对应 session 后，评审员勾选：

| 检查项 | F-03-01~03 search | F-03-04~06 avoid | F-03-07~09 strike |
|--------|-------------------|------------------|-------------------|
| 2D 地图飞机位置连续更新 | ☐ | ☐ | ☐ |
| 预设任务名称与决策模式标签正确 | ☐ | ☐ | ☐ |
| 当前 `cluster.phase` 与侧边栏一致 | ☐ | ☐ | ☐ |
| 任务甘特/进度条随步进变化 | ☐ | ☐ | ☐ |
| 搜索：覆盖率热力/网格（Closed 才有明显补扫） | ☐ | — | — |
| 避障：威胁区 overlay + 航迹绕开（Closed） | — | ☐ | — |
| 打击：目标分配/engage 状态（Closed） | — | — | ☐ |
| 人机：Pending 命令条 + 批准/拒绝按钮（Human） | ☐* | ☐* | ☐* |

\* 仅 Human 列必填。

### 6.5 九格 CLI 一键回归

```powershell
# 实施后提供：逐格跑 demo 并生成 evidence
.\scripts\demo\cluster_matrix_acceptance.ps1 -Steps 500 -EvidenceDir docs/acceptance_evidence/F-03
```

```bash
# Linux / CI
bash scripts/demo/cluster_matrix_acceptance.sh --steps 500 --evidence docs/acceptance_evidence/F-03
```

**CI 矩阵：** 9 jobs parallel，每 job 跑 1 yaml × 200 steps + 1 张 headless 截图（Phase 4+）。

---

## 7. 分项功能验收规格（除九格外）

### 7.1 感知与探测（F-04、F-05、F-12）

| 验收项 | Gate A | Gate B | Gate C（Web） |
|--------|--------|--------|---------------|
| 雷达 10km 圈 | `test_sensor_system` | SensorSelfplay 10 步 | 2D/3D 雷达半径圈，标 10km |
| 10 目标容量 | 跟踪数断言 | 打印 track 数 | 目标列表 ≤10 且有 ID |
| 探测开关 | API `PATCH detection` | demo toggle | DetectionPanel 开关状态同步 |
| 误差界显示 | `test_perception_measurement` | 误差字段 dump | 目标旁 ±1m/±0.5m/±0.5m/s 标注 |
| 识别开关+视频窗 | recognition 字段测试 | mock feed URL | RecognitionPanel 小窗可开关 |

### 7.2 通信与自组网（F-13、F-14）

| 验收项 | Gate A | Gate B | Gate C |
|--------|--------|--------|--------|
| 2km 链路 up/down | comm phase 测试 | `comm_acceptance_demo` | 链路绿/红/灰 |
| 时延高/低切换 | latency PATCH 测试 | demo 改 mode | CommunicationPanel 时延标签 |
| 断链 RTB | link_policy 测试 | 断链 demo | RTB 事件 + 飞机返航航迹 |
| 自动补位 | reposition 测试 | leader_lost demo | formation_events 日志 + 队形恢复 |

### 7.3 编队与指挥（F-07、F-08、F-16）

| 验收项 | Gate A | Gate B | Gate C |
|--------|--------|--------|--------|
| 3 种队形切换 | `test_formation_system` | formation demo | FormationPanel 切换 + 间距线 |
| 5v5 多子编队 | CommandAcceptance | command demo | ≥5 机 + 编队色区分 |
| 2 机型标签 | MixedFleet 测试 | MixedFleet demo | 实体 tooltip 显示机型 |
| task_plan + 时间 | command 测试 | 打印 execution_metrics | Gantt 阶段时长 |
| 追踪模式 ≥2 | tracking_modes 测试 | 切换 preset_route / proportional_nav | command_tracking 模式名 |

### 7.4 路径规划（F-06）

| 验收项 | Gate A | Gate B | Gate C |
|--------|--------|--------|--------|
| ≥3 算法 | `test_path_planning` | 逐算法 demo | 侧边栏算法下拉 + 航迹对比 |
| 编队存储 | formation_store 测试 | export dump | formation_store 面板只读 |

### 7.5 数据面与态势（F-01、F-02、F-10、F-11）

| 验收项 | Gate A | Gate B | Gate C |
|--------|--------|--------|--------|
| 三类信息 | category 测试 | snapshot jq 过滤 | Info 面板三分类 Tab |
| >20 条目 | field count 测试 | count 打印 | 调试抽屉显示字段计数 |
| UDP 广播 | udp_bridge 测试 | `comm_udp_listener` | （可选）外部 listener 收包 |
| 2D 统一态势 | — | — | 全实体+链路+航迹一屏 |
| 3D 态势+进度 | — | — | 3D 实体+任务进度 HUD |

### 7.6 人机回路（F-15，贯穿 Human 列）

| 验收项 | Gate A | Gate B | Gate C |
|--------|--------|--------|--------|
| pending 队列 | `test_command_gate` | curl GET pending | 黄色 Pending 条 |
| approve | approve 后动作发生 | curl POST approve | 条消失+动作执行 |
| reject | reject 后动作不发生 | curl POST reject | 条消失+日志 rejected |

---

## 8. 指标条款总表（与功能 ID 联动）

| 条款 | 功能 ID | Phase 完成条件 |
|------|---------|----------------|
| ★1-1 | F-01 | A+B+C |
| ★1-2 | F-02 | A+B+C |
| ★1-3 | F-03-01~09 | **9 格各自** A+B+C |
| ▲1-4 | F-04 | A+B+C |
| 1-5 | F-05 | A+B+C |
| ★1-6 | F-06 | A+B+C |
| ★1-7 | F-07 | A+B+C |
| ▲1-8 | F-08 | A+B+C |
| 总体 2 | F-09 | A+B+C |
| 总体 5 | F-10 | A+B+C |
| 总体 8 | F-11 | A+B+C |
| 节点面板 | F-12 | A+B+C |
| 通信面板 | F-13 | A+B+C |
| 自组网 | F-14 | A+B+C |
| 人机回路 | F-15 | A+B+C（+ Human 三格） |
| 追踪模式 | F-16 | A+B+C |

**★1-3 收口标准：** F-03-01~09 **全部** green，且附 9 段 Web 录屏或 9×2 截图证据包。

---

## 9. 分阶段实施路线（每 Phase 绑定验收门）

> **规则：** Phase 内列出的功能 ID 必须 **Gate A+B+C 全绿** 才可关闭该 Phase。

### Phase 0 — 基线与契约（约 3 天）

| 任务 | 交付物 | 验收功能 |
|------|--------|----------|
| 创建 `clustercontrol/`、`web/` 骨架 | README | — |
| combat_config cluster 字段（默认关） | 测试 | 基线回归 |
| 验收证据目录模板 | `docs/acceptance_evidence/README.md` | — |
| 分册验收报告骨架 | `docs/cluster_acceptance_report.md` | — |

**出口：** quick 回归无回归；验收报告模板可填。

### Phase 1 — clustercontrol 编排 + 九格 Gate A/B（约 2 周）

| 任务 | 交付物 | 验收功能 |
|------|--------|----------|
| coordinator / phase_machine / decision_mode | 代码 | F-03 全体 Gate A |
| 9 个 yaml | `Cluster*.yaml` | F-03-01~09 |
| `cluster_matrix_acceptance.sh` | demo 脚本 | F-03 全体 Gate B |
| 子系统联动（已有测试保持绿） | — | F-04~08 Gate A |

**出口：** 9 格 CLI 500 步全过；**Web 尚未要求**（Phase 3 补 Gate C）。

### Phase 2 — web 后端 + 实时链路（约 1.5 周）

| 任务 | 交付物 | 验收功能 |
|------|--------|----------|
| SessionRunner + REST/WS | backend | F-10 Gate A/B |
| command_gate API | approve/reject | F-15 Gate A/B |
| snapshot 推送 | WS | 为 Gate C 做准备 |

**出口：** curl 创建 session + WS 收到 snapshot；Human 格可 CLI approve。

### Phase 3 — web 前端 + **全功能 Gate C**（约 2.5 周）

| 任务 | 交付物 | 验收功能 |
|------|--------|----------|
| battlefield 2D/3D | frontend | F-10, F-11 Gate C |
| cluster Sidebar / Gantt / Progress | frontend | F-09, F-03 Gate C |
| Detection / Communication / Recognition | frontend | F-12, F-13 Gate C |
| Formation / Pending 命令 UI | frontend | F-07, F-15 Gate C |
| **九格 Web 演示录屏** | evidence 包 | **F-03-01~09 Gate C 全部** |

**出口：** §6.4 检查单 9 格均可勾选；F-01~16 的 Gate C 首批完成。

### Phase 4 — 验收收口（约 1 周）

| 任务 | 交付物 | 验收功能 |
|------|--------|----------|
| 填充分册 `cluster_acceptance_report.md` | 报告 | 全部 F-* |
| CI 9 格 matrix | workflow | F-03 |
| 11v11 yaml（可选） | 扩展 | F-08 扩展 |
| 投标录屏包 | `docs/acceptance_evidence/` | 全部 ★ 条款 |

**出口：** 项目负责人签字模板（见 cluster_acceptance_report.md）。

### Phase 5 — 可选 RL 双轨（不阻塞 ★ 验收）

| 任务 | 交付物 | 验收 |
|------|--------|------|
| `flight_mode: rl_blend` | env 分支 | 独立 demo，**不要求** Gate C 九格 |

---

## 10. 测试策略

| 层级 | 命令 / 内容 | 对应 Gate |
|------|-------------|-----------|
| LAG 回归 | `.\scripts\smoke_regression.ps1` | 基线（cluster 关） |
| 九格矩阵 | `pytest tests/test_cluster_matrix.py -v` | F-03 Gate A |
| 九格 CLI | `cluster_matrix_acceptance.ps1` | F-03 Gate B |
| 分项功能 | `pytest tests/test_cluster_*.py` + 既有子系统 tests | F-01~16 Gate A |
| Web E2E | Playwright `web/e2e/cluster_matrix.spec.ts` | F-03 Gate C |
| 可视化人工 | §6.4 + §7 检查单 | Gate C 终审 |

**测试文件规划（实施后创建）：**

```text
tests/test_cluster_matrix.py          # 9 parametrized cases
tests/test_cluster_metrics.py
tests/test_command_gate.py
clustercontrol/tests/test_decision_mode.py
web/e2e/cluster_matrix.spec.ts        # 9 scenarios headless screenshot
```

---

## 11. 风险与缓解

| 风险 | 缓解 |
|------|------|
| cluster 挂接破坏 LAG 基线 | 默认 `enable_cluster_control=false`；CI 必跑 quick 回归 |
| 重复 CAC「Web 里跑仿真」 | SessionRunner 唯一步进入口；code review 红线 |
| 前端再度巨石页 | 单文件 >800 行必须拆；ESLint 规则可选 |
| 11 架性能 | 降频 assessment；yaml 调大步长 |
| RL 与规则抢权 | 指标验收固定 rule_only；blend 仅 Phase 5 |
| CAC 代码许可/拷贝 | 移植时重写并注明参考；保留 API 语义而非逐行复制 |

---

## 12. 里程碑与交付清单

| 里程碑 | 日期（建议） | 交付 | 验收标准 |
|--------|--------------|------|----------|
| M0 计划评审 | T+0 | 本文档 v1.1 | 九格+分项 Gate 定义 approved |
| M1 九格 A+B | T+2w | 9 yaml + pytest + CLI | F-03 Gate A+B 全绿 |
| M2 后端联通 | T+3.5w | REST/WS | F-10, F-15 Gate A+B |
| M3 **全功能可视** | T+6w | Web 前端 | **F-01~16 Gate C 全绿** |
| M4 验收收口 | T+7w | cluster_acceptance_report + 录屏 | 签字模板 |

---

## 13. 文档与代码索引（实施后维护）

| 类型 | 路径 |
|------|------|
| 本计划 | `docs/clustercontrol_web_implementation_plan.md` |
| **主任务清单（实施勾选）** | `docs/technical_requirements_task_checklist.md` |
| 待新建 | [cluster_acceptance_report.md](./cluster_acceptance_report.md) |
| 验收证据包 | [acceptance_evidence/README.md](./acceptance_evidence/README.md) |
| Snapshot Schema | `docs/cluster_snapshot_schema.md` |
| clustercontrol README | `clustercontrol/README.md` |
| web README | `web/README.md` |
| 指标映射（历史） | `docs/technical_requirements_implementation_plan.md` |
| 验收总册 | `docs/simulation_acceptance_report.md` |

---

## 14. 修订记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v1.0 | 2026-06-25 | 初稿：clustercontrol + 共用 web、CAC 借鉴策略、规则主路径、分 Phase |
| v1.1 | 2026-06-25 | 增补：三重验收门、九格逐条规格、分项 Gate A/B/C、Phase 绑定功能 ID |
| v1.2 | 2026-06-25 | 关联主任务清单 technical_requirements_task_checklist.md |

---

## 附录 A — 首期应创建的占位文件（评审通过后执行）

```text
clustercontrol/README.md
clustercontrol/clustercontrol/__init__.py
web/README.md
web/backend/app/main.py
web/frontend/src/app/routes.tsx
web/frontend/src/modules/training/manifest.ts   # 占位
```

## 附录 B — LAG 侧最小 diff 清单（Phase 1）

1. `combat_config.py` — 4 个 cluster 字段  
2. `scenario_loader.py` — 白名单  
3. `scheduler.py` — 2 行 cluster 调用（guard 后）  
4. `env_base.py` — coordinator 属性 + reset  
5. `snapshot.py` — 读 `info["cluster"]` 优先  

其余业务代码 **仅** 在 `clustercontrol/` 与 `web/` 增长。

## 附录 C — 九格 open vs closed 可区分性（测试伪代码）

```python
@pytest.mark.parametrize("preset", ["search", "cluster_avoidance", "track_strike"])
def test_closed_more_adaptive_than_open(preset):
    open_metrics = run_episode(f"Cluster{preset.title()}_Open", steps=500)
    closed_metrics = run_episode(f"Cluster{preset.title()}_Closed", steps=500)
    assert closed_metrics["adaptation_events"] > open_metrics["adaptation_events"]
    # adaptation_events = replan_count | coverage_delta | engage_reassign_count（按 preset）
```

## 附录 D — `cluster_acceptance_report.md` 章节结构（模板）

```markdown
# 集群编排与 Web 验收报告（分册）

## 1. 结论（Pass/Fail + 日期）
## 2. 三重门汇总表（F-01 ~ F-16 × A/B/C）
## 3. 九格矩阵明细（F-03-01 ~ F-03-09 各一节：测试号、截图、录屏链接）
## 4. Web 面板逐项截图索引
## 5. 遗留项与风险
## 6. 签字
```

## 附录 E — Web 九格演示操作脚本（评审员用）

```text
1. 启动 web/backend + frontend
2. 打开 ClusterCommandPage → 「验收向导」
3. 对 F-03-01 ~ F-03-09 每一格：
   a. 选择 preset + decision_mode（自动加载对应 yaml）
   b. 点击「运行」500 步
   c. 对照 §6.4 检查单勾选
   d. 导出截图到 docs/acceptance_evidence/F-03-<id>/
4. Human 三格：故意不批准 → 确认无动作 → 批准 → 确认动作发生
5. 将 9 份检查单 PDF 附入 cluster_acceptance_report.md
```
