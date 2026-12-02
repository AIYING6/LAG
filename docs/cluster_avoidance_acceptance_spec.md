# 突防避障预设（cluster_avoidance）验收规格 — 封板

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **状态** | **FROZEN** — cluster_avoidance 预设产品需求封板；实现以本文为准 |
| **日期** | 2026-08-01 |
| **验收格** | F-03-04、F-03-05、F-03-06（`cluster_preset=cluster_avoidance` × 三种 `cluster_decision_mode`） |
| **不含** | 独立 `penetration` preset；RL 训练；实飞；默认开启态势威胁气泡 |
| **关联** | [cluster_mission_lifecycle_spec.md](./cluster_mission_lifecycle_spec.md)、[cluster_formation_policy_spec.md](./cluster_formation_policy_spec.md)、[cluster_acceptance_report.md](./cluster_acceptance_report.md) |

---

## 1. 核心结论

1. **九格不绑机数**：避障三格只约束 `cluster_preset` + `cluster_decision_mode`；红方架数、起终点与威胁几何由场景 yaml / Web overlay 定义。
2. **Web 配置面**：用户只设 **起点、终点、威胁区**（不再手动画中间航点）；**中间绕障折线由路径算法规划**，并在地图显示（灰 initial / 蓝 active / 黄 candidate）；抵达终点后算法再规划 **返航航路**（青虚线）回出发点。编队拆分后 **每个子编队 / 独立单机各规划一条路径**（同色多折线）；未拆分时仍为整队一条共享路径。
3. **作战目标** = 全存活红机 **到达突防终点** **且** 队级威胁暴露时间 `threat_exposure_s ≤` 预算。**任务完成**（返航到出发点）见 lifecycle spec。
4. **验收飞控**：红方走 **`flight_mode: rule_only`** + **clustercontrol.AvoidanceMissionOrchestrator**；**不用 RL** 作指标验收主路径。
5. **Web 执行路径**：必须 `LAG_USE_SESSION_RUNNER=1`（SessionRunner）；禁止旧 `ClusterJSBSimRunner` 跑避障验收。
6. **人在回路**：大范围绕路走 `CommandGate` 的 `route_replan` Pending → 批准后才激活候选航路（与 search 的「直接 override」不同）。

---

## 2. 作战目标与任务完成

> **生命周期总则**：[cluster_mission_lifecycle_spec.md](./cluster_mission_lifecycle_spec.md)。

### 2.1 作战目标 `objectives_met`（必须同时满足）

| 指标 | 字段 | 默认阈值 | 说明 |
|------|------|----------|------|
| **到达终点** | 内部 `_all_reached_goal` | 水平距离 ≤ `avoidance_goal_arrival_radius_m` + 编队半径 | 全部存活 ego |
| **暴露预算** | `cluster_avoidance.threat_exposure_s` | **≤ `avoidance_max_threat_exposure_s`（默认 5.0 s）** | 见 §2.2 |

已到 goal 但暴露超限 → 任务 **`FAILED`**，`failure_reason=threat_exposure_exceeded`（避免卡在 penetration）。

开环穿威胁若最终到终点但超预算，按上条失败——这是刻意语义，不是 bug。

### 2.2 `threat_exposure_s` 定义

| 项 | 规格 |
|----|------|
| **累计阶段** | `penetration` / `replan_pending` |
| **判定** | 任一存活 ego 位置落在任一威胁圆柱 **硬边界内**（`margin=0`） |
| **时钟** | 队级 episode 时钟：该 step 有机在区内则 `+= env.time_interval`（不按机数翻倍） |
| **配置键** | `avoidance_max_threat_exposure_s`（默认 `5.0`；YAML 可设 `0` 做严格零暴露） |

路径规划侧的 `path_threat_exposure`（路径长度加权比）**不是**本指标，仅作规划参考。

### 2.3 阶段流转（avoidance）

| 事件 | 内部 phase | 对外 `cluster.phase` |
|------|------------|----------------------|
| 起飞完成 / 集结 | `form_up` → `penetration` | `patrol` |
| 达成 §2.1 | `breach_complete` → `rtb` | **`rtb`** |
| 暴露超限（已到 goal） | `failed` | 失败 |
| 全部存活 ego 到出发点 | `complete` | **`complete`**（`mission_complete=true`） |

仅 `objectives_met` **不算** 任务完成。

---

## 3. 三模式行为（F-03-04~06）

| 模式 | 战前规划 | 运行时重规划 | 威胁来源 | 激活方式 | Gate B 要点 |
|------|----------|-------------|----------|---------|-------------|
| **open_loop** | 用开战前航点+威胁区生成**绕障**航路后冻结 | 禁止 | 仅 static/runtime（**不含**态势气泡） | 只飞 initial；`blocked_runtime_replan_count` 可增 | 中途注入威胁后 `replan_count==0`（仍沿战前绕障航路） |
| **software_closed** | 同左 | 允许 | Web 运行时改威胁/航路 **+** 态势（敌机/导弹气泡） | propose → 立即 activate | 路径被挡后 `replan_count≥1`（FULL） |
| **human_in_loop** | 同左 | 允许 | 同闭环 | propose → Pending `route_replan` → **点击批准**后 activate | 批准前继续沿蓝色 active 路径 |

> 开环「进威胁不绕路」指：**中途新增威胁时不重规划**；不是「战前规划故意穿威胁」。战前已知威胁必须参与初始绕障规划。

---

## 4. 参考场景

| 项 | 默认值 |
|----|--------|
| 建议 yaml | `5v5/NoWeapon/ClusterAvoidance_{Open,Closed,Human}.yaml` |
| 算法默认 | `weighted_astar`（Web 另支持 `tangent_graph` / `kinodynamic_rrt_star`；`dstar_lite` 仍可 YAML 兼容） |
| 算法观感差异 | A* **蓝折线+折点**（右侧锯齿）；Tangent Graph **品红大圆弧**（左侧弓形）；RRT* **橙虚线蛇形**（左右摆动）。同侧通道时仍靠颜色/线型区分；起飞前选定，中途改无效 |
| 态势威胁 | 开环强制关；闭环/人机默认开（`avoidance_use_situation_threats: true`，半径建议 ≤2500 m） |
| 仿真步长 | 与场景一致；通常 `time_interval ≈ 0.2 s` |

### 4.1 作战框硬约束（workspace）

| 项 | 规格 |
|----|------|
| **来源** | Web `operational_bbox` → session overlay → `workspace_bbox_lla`（经纬度硬框）+ 内接 `workspace_{min,max}_ne`（搜索网格） |
| **硬约束** | 航点与段采样必须落在**紫色经纬度矩形**内（不能只用 NEU 外接框，否则地图上仍会穿出紫框） |
| **显示** | 与搜索/追踪共用 `CLUSTER_TACTICAL_DISPLAY_SCALE=0.25`（紫框/航迹/威胁半径同比例压缩）；画框与点选需反变换回真实经纬度再入库。路径 NEU→LLA 原点必须与 `env.center_*` 一致，不得把真实 120E/60N 战区误判成「北极占位」 |
| **无解** | 返回 `no_safe_path_in_workspace` / `path_outside_workspace`（或起终点出框），**不得**画出框绕障折线 |
| **验收** | 地图蓝/灰/青路径折点均在紫色作战框内；框内通道被威胁堵死时 toast/侧栏提示规划失败而非出框 |

---

## 5. Snapshot / 指标字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `cluster_metrics.objectives_met` | bool | §2.1 |
| `cluster_metrics.mission_complete` | bool | RTB 到点 |
| `cluster_metrics.replan_count` | int | 已激活重规划次数 |
| `cluster_avoidance.threat_exposure_s` | float | 累计暴露秒 |
| `cluster_avoidance.max_threat_exposure_s` | float | 预算 |
| `cluster_avoidance.exposure_budget_ok` | bool | `threat_exposure_s ≤ max` |
| `cluster_avoidance.blocked_runtime_replan_count` | int | 开环阻挡计数 |
| `cluster_avoidance.failure_reason` / `last_failure_reason` | string | 如 `threat_exposure_exceeded` |
| `cluster_route_replan_pending` | object\|null | 人机 Pending |
| `cluster_avoidance.group_paths` | list | 每子编队/单机的 active/initial/candidate 路径包；`group_count` 为组数 |
| `cluster_avoidance.rtb_group_paths` | list | 返航阶段每组 RTB 路径 |

Web：`cluster_mission_progress.avoidance` 与 `cluster_avoidance_viz` 同步暴露 `threat_exposure_s` / `max_threat_exposure_s`；`cluster_avoidance_viz.group_paths` 驱动多条蓝/灰/黄/青折线。

---

## 6. Gate 断言清单

| Gate | 断言 |
|------|------|
| A | preset/mode 贯通；SessionRunner 可启动 |
| B（LIGHT） | 短步 smoke：preset/mode 字段正确 |
| B（FULL） | open：`replan_count==0`；closed：`replan_count≥1`；human：Pending + approve 后路径切换 |
| B（目标） | 安全绕障到终点 → `objectives_met`；穿威胁超预算 → `FAILED` / 非 `objectives_met` |
| C | Web：灰/蓝/黄路径、威胁区、暴露累计、Pending 批准 |

---

## 7. 明确不做

- 独立「有限暴露换进度」的 `penetration` preset（另册）
- RL / AvoidanceTracker 训练管线
- 默认打开 `avoidance_use_situation_threats`
- 删除 `ClusterJSBSimRunner` 源文件（仅对 avoidance 门禁）
