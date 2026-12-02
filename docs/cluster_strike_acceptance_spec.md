# 追踪打击预设（track_strike）验收规格 — 封板

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **状态** | **FROZEN** — track_strike 预设产品需求封板；实现以本文为准 |
| **日期** | 2026-08-01 |
| **验收格** | F-03-07、F-03-08、F-03-09（`cluster_preset=track_strike` × 三种 `cluster_decision_mode`） |
| **不含** | RL 训练主路径；实飞；独立「仅识别不打击」任务 |
| **关联** | [cluster_mission_lifecycle_spec.md](./cluster_mission_lifecycle_spec.md)、[cluster_formation_policy_spec.md](./cluster_formation_policy_spec.md)、[cluster_acceptance_report.md](./cluster_acceptance_report.md) |

---

## 1. 核心结论

1. **九格不绑机数**：打击三格只约束 `cluster_preset` + `cluster_decision_mode`；红蓝架数由场景 yaml / Web overlay 定义。
2. **任务故事**：`patrol(search) → detect(approach_path) → engage → rtb → complete`（搜索 → 规划接敌 → 入包线开火 → 评 → 返）。
3. **作战目标** = **BDA 达标**（默认：任务蓝方 roster **全部击毁**）。**识别到目标 ≠ `objectives_met`**。
4. **任务完成** = 作战目标达成后自动 RTB，全存活红机到出发点（见 lifecycle spec）。
5. **验收飞控**：红方走 **`flight_mode: rule_only`** + **clustercontrol.TrackStrikeMissionOrchestrator**；Web 必须 `LAG_USE_SESSION_RUNNER=1`。
6. **人在回路**：入开火包线后 `CommandGate` Pending（`engage` / `restrike`）→ 批准后才 `WEAPONS_FREE` 发弹（与突防 `route_replan` 同类闸门；与 search「直接 override」不同）。
7. **Web 演示几何**：红蓝开局远距侧接（非对头贴脸）；蓝方 `maneuver`；地图画开环金色叉 / 闭环跟踪线；侧栏大模式条。Gate B CLI 可仍用静止蓝 + 宽包线保证冒烟稳定。

---

## 2. 作战目标与任务完成

> **生命周期总则**：[cluster_mission_lifecycle_spec.md](./cluster_mission_lifecycle_spec.md)。

### 2.1 作战目标 `objectives_met`

| 指标 | 字段 | 默认阈值 | 说明 |
|------|------|----------|------|
| **BDA / 击毁** | `cluster_metrics.targets_destroyed` / progress.strike | **`targets_alive == 0`** 且 `targets_total ≥ 1` | sticky 蓝方 roster；晚生成蓝方并入统计 |

可选 yaml（预留，v1.0 默认「全灭」）：

```yaml
mission_geometry:
  strike:
    destroy_required: all   # all | count
    destroy_count: 1        # 仅当 destroy_required=count
```

**禁止**：仅以 `targets_identified ≥ 1` 置位 `objectives_met`。

### 2.2 阶段流转（track_strike）

| 事件 | `cluster.phase` | 说明 |
|------|-----------------|------|
| 起飞 / 出航搜索 | `takeoff` → `patrol` | 覆盖/梳扫航路；未识别前不接敌 |
| 至少 1 个蓝方 identify | **`detect`** | 生成接敌航路并跟随；开环冻结首次瞄准点与分配 |
| 入开火包线且允许交战 | **`engage`** | 闭环自动；人环需批准 `engage`；开环到时机自动 |
| 达成 §2.1 | **`rtb`** | 自动返航；`cluster_events` 含 `auto_rtb` / `targets_destroyed` |
| 全部存活 ego 到出发点 | **`complete`** | `mission_complete=true` |

仅 `objectives_met` **不算** 任务完成。

### 2.3 BDA 定义

| 项 | 规格 |
|----|------|
| **roster** | `reset` 时蓝方 `enm_ids`（sticky）；存活集合每步刷新 |
| **destroyed** | roster 中当前不在存活集合的 uid |
| **alive** | 当前存活蓝方 |
| **bda_complete** | `targets_total > 0` 且 `targets_alive == 0` |

Web：`cluster_mission_progress.strike` 暴露 `targets_total/alive/destroyed`、`assignments`、`engage_approved`。

---

## 3. 三模式行为（F-03-07~09）

| 模式 | 跟踪 / 接敌 | 分配 | 开火 | 再打击 | 演示一眼看懂 |
|------|-------------|------|------|--------|-------------|
| **open_loop** | 首次接敌航路钉死；飞向**冻结 LLA（金色叉）** | **首次分配后冻结**；不因新目标改分配 | 入包线后自动 | **禁止** | 蓝机动，红仍冲金叉；无 Pending |
| **software_closed** | 接敌航路可重规划；线跟着蓝 | 可再分配 | 入包线后自动 | **自动**补打 | 线跟蓝；`adaptation` 增加 |
| **human_in_loop** | 同闭环接敌 | 可再分配 | **Pending `engage`**，未批无弹 | **Pending `restrike`** | 入包线后 Pending；不批无弹 |

### 3.1 开环冻结规则

1. 首次 identify 的目标写入 `_frozen_target_positions`（lat/lon/alt）；地图金色叉。
2. 首次形成的 `_track_assignments` / `_strike_assignments` **锁定**；后续不得把已分配红机改挂到**新发现**蓝方。
3. 冻结集内某目标死亡后，该红机可改挂到**同一冻结集内仍存活**的目标以完成 BDA；**不得**引入冻结后新 identify 的目标。
4. 接敌航路按冻结点规划一次，不因蓝机动重规划。

### 3.2 人环闸门

| 动作 | Pending action | 批准前 | 批准后 |
|------|----------------|--------|--------|
| 首次开火 | `engage` | 停在 `detect` 接敌（入包线才出 Pending） | → `engage`，`WEAPONS_FREE` |
| 再打击 | `restrike` | `cluster_restrike_pending=true`，清武器自由 | 再次允许攻击 |

### 3.3 开火包线

```yaml
mission_geometry:
  strike:
    engage_range_m: 9000      # Web 演示默认；Gate B 可用更大值
    approach_waypoints: 5
    approach_replan_steps: 25 # 仅闭环/人环重规划周期
```

`detect` 段跟随接敌折线；水平距瞄准点 ≤ `engage_range_m` 后才允许进入 `engage` / 提交人环 Pending。

---

## 4. 参考场景

| 项 | 默认值 |
|----|--------|
| 建议 yaml | `5v5/NoWeapon/ClusterStrike_{Open,Closed,Human}.yaml` |
| Web / Session 模板 | `3v3/NoWeapon/ClusterSearchUAV` + track_strike overlay（红 3 / 蓝 2） |
| 算法默认 | `lead_pursuit`（Web 另支持 `proportional_nav` / `pure_pursuit`） |
| 算法差异 | 前置追踪：预测提前点；比例导引：当前目标 + LOS 角速率；纯追踪：当前目标 + 直接朝向。起飞前选定，与 `cluster_decision_mode` 正交 |
| 武器 | Session overlay 为红方启用导弹栈（验收可 `guaranteed_hit`） |
| 仿真步长 | 与场景一致；通常 `time_interval ≈ 0.2 s` |

---

## 5. Snapshot / 指标字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `cluster.phase` | string | `patrol/detect/engage/rtb/complete` |
| `cluster_metrics.objectives_met` | bool | §2.1 BDA |
| `cluster_metrics.mission_complete` | bool | RTB 到点 |
| `cluster_metrics.targets_identified` | int | sticky 识别数（**不是**作战目标） |
| `cluster_metrics.targets_destroyed` | int | BDA 击毁数 |
| `cluster_metrics.targets_alive` | int | 存活蓝方 |
| `cluster_metrics.adaptation_events` | int | 闭环 engage / 再分配 / 自动补打 |
| `cluster_pending_commands` | list | 人环 Pending |
| `cluster_restrike_pending` | bool | 再打击等待批准 |
| `cluster_mission_progress.strike` | object | 分配、BDA、engage_approved、`tracking_algorithm` |

---

## 6. Gate 断言清单

| Gate | 断言 |
|------|------|
| A | preset/mode 贯通；SessionRunner 可启动；无 crash |
| B（LIGHT） | 短步 smoke：字段正确；至少经历 2 个阶段 |
| B（FULL · open） | 进入 `engage` 后分配冻结；`restrike` 不出现；坐标用冻结点 |
| B（FULL · closed） | `phase` 含 `engage`；`adaptation_events≥1`；目标机动时跟踪/再分配可见 |
| B（FULL · human） | 未批准无导弹；`engage` Pending；批准后武器事件；存活目标可出现 `restrike` |
| B（目标） | BDA 全灭 → `objectives_met` → ≤3 step 内 `rtb` → 到点 `mission_complete` |
| C | Web：阶段条、打击分配/BDA 面板、人环 Pending+批准、三模式差异可辨 |

---

## 7. 明确不做

- 用「仅 identify」冒充作战目标达成
- 开环自动再分配 / 再打击
- 人环无 Pending 直接发弹（致命动作必须闸门）
- 以旧 `ClusterJSBSimRunner` 作为 Web 打击验收主路径（实现可暂留，验收走 SessionRunner）
