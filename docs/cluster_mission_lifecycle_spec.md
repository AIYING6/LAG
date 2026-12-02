# 集群任务生命周期与返航完成 — 封板

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **状态** | **FROZEN** — 三种 `cluster_preset` 共用 |
| **日期** | 2026-06-25 |
| **适用范围** | `search` · `cluster_avoidance` · `track_strike` × 三种 `cluster_decision_mode` |
| **关联** | [cluster_formation_policy_spec.md](./cluster_formation_policy_spec.md)、[cluster_search_acceptance_spec.md](./cluster_search_acceptance_spec.md)、[cluster_avoidance_acceptance_spec.md](./cluster_avoidance_acceptance_spec.md)、[cluster_strike_acceptance_spec.md](./cluster_strike_acceptance_spec.md)、[clustercontrol_web_implementation_plan.md](./clustercontrol_web_implementation_plan.md) |

---

## 1. 两阶段完成模型

任务 **不是** 在作战目标达成后立即结束，而是 **两阶段**：

| 阶段 | 名称 | 含义 | `cluster.phase` |
|------|------|------|-----------------|
| **①** | **作战目标达成** | 各 preset 定义的 `objectives_met`（如 search 覆盖+发现） | 转入 **`rtb`** |
| **②** | **任务完成** | 红方存活飞机 **返航至出发点** 并到达 | **`complete`** |

```
patrol / detect / engage …
        │
        ▼ objectives_met（preset 专有）
       rtb  ← 自动返航（全员 mission_waypoint → 出发点）
        │
        ▼ 全部存活 ego 进入 arrival 半径
    complete  ← 任务结束（episode 可终止）
```

**track_strike 阶段细化**（见 strike 规格）：`patrol`=搜索梳扫；`detect`=规划接敌航路；`engage`=入开火包线后发弹。

**核心规则（用户定稿）**：

1. **作战目标完成后 → 自动返航**（无需人工下令；human 仍可 override 提前/延后 RTB）。
2. **返航到达出发点 → 任务完成**（`mission_complete=true`，非仅 `objectives_met`）。

---

## 2. 出发点（departure point）

| 项 | 规格 |
|----|------|
| **默认** | 每架飞机 **`reset` 时初始位置**（`aircraft_configs.*.init_state` 对应 NEU/world 坐标） |
| **可选** | 场景级统一 `mission_lifecycle.rally_point`（全队返同一集结点） |
| **存储** | Session 开始时写入 `departure_points: {uid: [x,y,z]}`，RTB 全程 **不变** |

每架 ego 各自返 **自己的** 出发点（默认）；编队 RTB 时仍可保持队形，但 **到点判定按单机**。

---

## 3. 到点判定

| 参数 | 默认 | 说明 |
|------|------|------|
| `rtb_arrival_radius_m` | **500** | 水平距离 ≤ 半径即视为「到达出发点」 |
| `rtb_arrival_alt_tolerance_m` | **300** | 高度与出发点差 ≤ 容差 |
| `require_all_alive_ego` | **true** | 所有 **存活** 红机到点才算 `mission_complete` |
| `count_dead_as_satisfied` | **true** | 已阵亡 ego **不参与** 到点计数（不阻塞 complete） |

**`mission_complete`** 当且仅当：

```text
∀ uid ∈ ego_ids where agents[uid].is_alive:
  horizontal_dist(uid, departure_points[uid]) ≤ rtb_arrival_radius_m
  AND |alt(uid) - alt(departure[uid])| ≤ rtb_arrival_alt_tolerance_m
```

---

## 4. 自动返航行为

作战目标达成（`objectives_met`）后 **下一步**（或同一 scheduler tick 内）：

1. `ClusterCoordinator` / phase_machine：`phase ← rtb`
2. `CommandExecutor` / path：为每存活 ego 设置 `mission_waypoint = departure_points[uid]`
3. `assigned_task ← RTB`（或等价任务枚举）
4. 写 `cluster_events[]`：`{type: "auto_rtb", reason: "objectives_met", step}`

**open_loop / closed / human 均执行自动 RTB**（作战目标达成后）；human 可在 RTB 前 override 阶段，但 **不得** 取消默认 RTB  unless 显式 H5 改阶段。

返航飞控：沿用 **`flight_mode: rule_only`** + MissionGuidance / tracking_modes（与任务段相同 L2 链路）。

---

## 5. 各 preset 的 `objectives_met`（作战目标）

| preset | `objectives_met` 条件 | 文档 |
|--------|----------------------|------|
| **search** | `coverage ≥ threshold` **且** `targets_identified ≥ targets_required`（默认全部蓝方） | [cluster_search_acceptance_spec.md §2.1](./cluster_search_acceptance_spec.md) |
| **cluster_avoidance** | 全队到达突防终点 **且** `threat_exposure_s ≤ avoidance_max_threat_exposure_s` | [cluster_avoidance_acceptance_spec.md §2.1](./cluster_avoidance_acceptance_spec.md) |
| **track_strike** | 蓝方 roster **全部击毁**（BDA；`targets_alive==0`） | [cluster_strike_acceptance_spec.md §2.1](./cluster_strike_acceptance_spec.md) |

**`objectives_met` 不等于 `mission_complete`**。指标与 snapshot 中 **分列**。

---

## 6. Snapshot 与指标

| 字段 | 类型 | 说明 |
|------|------|------|
| `cluster.phase` | string | `… → rtb → complete` |
| `cluster_metrics.objectives_met` | bool | 作战目标是否已达成 |
| `cluster_metrics.objectives_met_step` | int | 首次达成步号 |
| `cluster_metrics.mission_complete` | bool | 是否全员到点（§3） |
| `cluster_metrics.mission_complete_step` | int | 首次 complete 步号 |
| `cluster_metrics.rtb_progress` | float [0,1] | 已到点存活 ego / 存活 ego 总数 |
| `departure_points` | object | uid → [x,y,z]（可选暴露在 snapshot） |

**Episode 终止建议**：

- **验收/demo**：`mission_complete` 时结束，或 `max_steps` 超时失败。
- **训练**：可仅用到 `objectives_met`（若单独 RL 线）。

---

## 7. yaml 配置

```yaml
mission_lifecycle:
  auto_rtb_on_objectives: true       # 目标达成后自动 RTB
  departure_point: per_aircraft      # per_aircraft | rally
  rally_point: null                  # [lon, lat, alt_m] 仅 departure_point=rally
  rtb_arrival_radius_m: 500
  rtb_arrival_alt_tolerance_m: 300
  require_all_alive_ego: true
  end_episode_on_complete: true      # 验收默认 true
```

---

## 8. human_in_loop

| 命令 | 与生命周期关系 |
|------|----------------|
| H5 `set_phase: rtb` | **提前** RTB（目标未达成也可，需记录 reason=manual） |
| H5 `set_phase: patrol` | 中断 RTB 返回任务区（人控优先） |
| 作战目标达成 | 仍 **自动** 进入 RTB，除非当步有人控 phase override |

---

## 9. Gate 断言（通用）

任意 preset × closed / human（F-03-02 等）：

1. `objectives_met` 后 **≤ 3 step** 内 `cluster.phase == rtb`
2. RTB 期间 `mission_waypoint` 指向对应 `departure_points[uid]`
3. 仿真继续直至 `mission_complete` 或超时
4. `mission_complete` 时 `cluster.phase == complete`
5. **不得** 在仅 `objectives_met` 时结束 episode（当 `end_episode_on_complete: true`）

---

## 10. 实现 backlog

| 项 | 状态 |
|----|------|
| Session 记录 `departure_points` | ✅ snapshot + ctx.info |
| phase_machine：`objectives_met` → RTB | ✅ |
| RTB → COMPLETE 到点检测 | ✅ team rally（UAV 模板 2200 m 半径） |
| RTB waypoint | ✅ team rally 水平均值（登记豁免：非 per-aircraft） |
| `cluster_metrics` 新字段 | ✅ §6 全字段 |
| search objectives_met 接线 | ✅ |
| track_strike objectives_met（BDA）接线 | ✅ 见 [cluster_strike_acceptance_spec.md](./cluster_strike_acceptance_spec.md) |
| avoidance objectives_met 接线 | ✅ 见 [cluster_avoidance_acceptance_spec.md](./cluster_avoidance_acceptance_spec.md) |

---

## 11. 变更记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v1.0 | 2026-06-25 | 三 preset 通用：目标达成→自动 RTB→到出发点=任务完成 |

---

**封板声明**：任务 **完成** 以 **`mission_complete`（到出发点）** 为准；各 preset 分册只定义 **`objectives_met`**，不得省略 RTB 阶段。
