# 搜索预设（search）验收规格 — 封板

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.2 |
| **状态** | **FROZEN** — search 预设产品需求封板；实现以本文为准 |
| **日期** | 2026-06-25 |
| **验收格** | F-03-01、F-03-02、F-03-03（`cluster_preset=search` × 三种 `cluster_decision_mode`） |
| **不含** | `cluster_avoidance` / `track_strike`（见各预设验收规格）；RL 训练；实飞 |
| **关联** | [cluster_mission_lifecycle_spec.md](./cluster_mission_lifecycle_spec.md)（返航/完成）、[cluster_formation_policy_spec.md](./cluster_formation_policy_spec.md)、[cluster_acceptance_report.md](./cluster_acceptance_report.md) |

---

## 1. 核心结论

1. **九格不绑机数**：search 三格只约束 `cluster_preset` + `cluster_decision_mode`；红蓝架数、搜索区几何由 **场景 yaml** 定义（示例为 3 红 / 2 蓝，可改为 10 架等）。
2. **作战目标** = 两项同时满足：搜索区 **覆盖率 ≥ 阈值** 且 **全部蓝方空中目标**完成 track + identify。**任务完成**（返航到出发点）见 [cluster_mission_lifecycle_spec.md](./cluster_mission_lifecycle_spec.md)。
3. **验收飞控**：红方走 **`flight_mode: rule_only`** + **clustercontrol**；**不用 RL** 作指标验收主路径。
4. **编队**：遵循 **[cluster_formation_policy_spec.md](./cluster_formation_policy_spec.md)**（三 preset 通用；search 闭环触发见 §4）。
5. **人在回路**：操作员 **直接 override**，**无** Pending / 批准 / 拒绝工作流（与旧版 `CommandGate` 审批模型 **作废**，以本文为准）。

---

## 2. 作战目标与任务完成

> **生命周期总则**：[cluster_mission_lifecycle_spec.md](./cluster_mission_lifecycle_spec.md)（三 preset 共用：目标达成 → 自动 RTB → 到出发点 = `mission_complete`）。

### 2.1 作战目标 `objectives_met`（必须同时满足）

| 指标 | 字段 | 默认阈值 | 说明 |
|------|------|----------|------|
| **区域覆盖** | `cluster_metrics.coverage` | **≥ 0.85** | 搜索矩形内栅格被传感器有效覆盖的比例 |
| **目标发现** | `cluster_metrics.targets_identified` | **≥ `targets_required`**（默认 = 场景内全部蓝方） | 雷达扇区扫到一次即 sticky 识别，无需再次识别 |

### 2.2 「发现」定义（F3）

| 阶段 | 条件 | 数据来源 |
|------|------|----------|
| **Identify** | 敌方落入己方雷达 **FOV 扇区**（搜索雷达 `sector_detect`）；连续 ≥ `track_confirm_steps`（默认 **1**）后计入识别；识别结果 **sticky**，离开扇区仍算已识别 | `radar.get_contacts()` → `SearchIdentifyTracker` |

验收断言检查 snapshot 中 `targets_identified` / `cluster_identified_target_uids`。

### 2.3 阶段流转（search）

| 事件 | `cluster.phase` | 说明 |
|------|-----------------|------|
| 达成 §2.1 | **`rtb`** | **自动返航**；每机 `mission_waypoint` → 自身出发点 |
| 全部存活 ego 到出发点 | **`complete`** | **`mission_complete=true`**；episode 可结束 |

未达到 §2.1 前 **不得** 因超时以外原因进入 `complete`。仅 `objectives_met` **不算** 任务完成。

---

## 3. 参考场景（F-03 模板默认值）

> 以下为 **F-03-02 首选模板** 默认参数；实施时可复制为独立 yaml，**不得**写死为九格固有属性。

| 项 | 默认值 |
|----|--------|
| 红方 | **3** 架（`A01xx`） |
| 蓝方 | **2** 架（`B01xx`），机动智能体，非固定 POI |
| 搜索区 | **G1 矩形**：中心 **120.02°E / 60.04°N**，**10 km × 10 km**（UAV 紧凑模板；spec 原 40 km 为大场景参考） |
| 覆盖率阈值 | **85%** |
| 仿真步长 | `agent_interaction_steps: 12`，`sim_freq: 60` → **0.2 s/step** |
| 建议 base 场景 | `3v3/NoWeapon/ClusterSearchUAV` + overlay（紧凑 10 km UAV 模板；亦可 `CommandSelfplay` + overlay） |

---

## 4. 编队（search 触发器）

**通用策略、P3 预配、REST / 内部 API** → [cluster_formation_policy_spec.md](./cluster_formation_policy_spec.md)（**三 preset 共用，本文不重复**）。

search 在 **software_closed / human_in_loop** 下，闭环通过 `FormationService` 触发 split/merge（§7 触发器表）：

### 4.1 漏扫与编队（R3）

| 漏扫规模 | 判定 | 编队 API | 路径 |
|----------|------|----------|------|
| **小洞** | 漏扫占搜索区 **< 10%** | `split`，reason=`search_gap_small`（1 架脱队） | 该机飞向漏扫区中心 |
| **大洞** | 漏扫占搜索区 **≥ 10%** | `split`，reason=`search_gap_large`（≥2 子编队） | 指挥 + path 重规划 |
| **补扫完成** | 子区 coverage 达标 | `merge`，reason=`gap_cleared`（默认，可 yaml 关闭） | — |

**open_loop**：`formation_locked=true`，**不**触发上表。

### 4.2 human_in_loop — search 专有 override

编队 split / merge / reform 走 **通用 REST**（[formation spec §5](./cluster_formation_policy_spec.md#5-通用-rest-apiweb--gate-c)）。  
search **额外**支持：

| ID | 命令 | 效果 |
|----|------|------|
| H1 | `set_search_area` | 改搜索区中心 / 长宽 |
| H2 | `set_patrol_routes` | 改 patrol 航路 |
| H4 | `assign_subregion` | 指派子区域补扫（可调 `formations/assign`） |
| H5 | `set_phase` | 阶段 / RTB |

H3/H6（reform、split、merge）**不重复定义**，见编队通用 spec。

---

## 5. 任务几何 `mission_geometry`（G1）

### 5.1 Schema（矩形，首期仅实现 G1）

```yaml
mission_geometry:
  search_area:
    type: rect
    center: [120.0, 60.05]    # [lon_deg, lat_deg]
    width_km: 40.0
    height_km: 40.0
  coverage:
    threshold: 0.85
    grid_cell_km: 2.0         # 覆盖率栅格分辨率（实现默认 2 km，可配置）
  gap_replan:
    large_gap_ratio: 0.10     # ≥10% 走 R2
    merge_after_gap: true     # 补扫完成后自动 merge
```

### 5.2 坐标系

- 中心与 battlefield 一致：`battle_field_center` 与搜索区中心 **可相同或独立**；NEU 换算使用 env `center_lon/lat/alt`。
- 多边形搜索区（G2）**不在 v1.0 范围**；schema 预留 `type: polygon`。

---

## 6. 蓝方（待发现目标）

| 项 | 规格 |
|----|------|
| 类型 | **机动空中智能体**（飞机），非地理 POI |
| 控制 | 验收默认 **`enemy_behavior: none`**（静止对照）；可选 `maneuver` / `straight` |
| 数量 | 场景 yaml 定义（模板 **2** 架）；可增删 |
| 行为 | 盘旋、规避；不主动接敌、不追击红方 |
| 实现 | `enemy_behavior: maneuver`（或 per-agent `baseline_type`）；扩展 `MultipleCombatTask` 对多机 baseline（同 pursue 接入方式） |

---

## 7. 红方与控制路径

| 层 | 负责 | search 验收要求 |
|----|------|-----------------|
| L1 | clustercontrol + command + path + formation | patrol 航线、补扫、split/merge、阶段机 |
| L2 | MissionGuidance + tracking_modes | 航向/高度/速度 → 四通道 |
| L3 | **`flight_mode: rule_only`** | **禁止** SessionRunner 对红方 `action_space.sample()` |

子系统：验收场景 **开启** 感知、通信、态势、编队、指挥、路径；**关闭** RL 射击与自博弈。

---

## 8. 九格行为 — search 三格

### 8.1 F-03-01 — search × open_loop

| 项 | 规格 |
|----|------|
| yaml 标识 | `cluster_preset: search`，`cluster_decision_mode: open_loop` |
| 航线 | 任务开始前固定 `patrol_routes` / waypoints；**运行中不变** |
| 编队 | **§4.2 锁定**（[通用 spec §2](./cluster_formation_policy_spec.md#2-策略矩阵三种-decision-mode)） |
| 漏扫 | **不**触发补位、**不**改航路、**不** split |
| 成功 | 若仅开环，通常 **难以** 同时满足 §2.1（用于对比格）；本格重点验 **「不变性」** |

**Gate 断言要点**：步进 500+ 步，`patrol_waypoints` hash 不变；`formation_store` 编队数/成员/队形不变；`cluster_metrics.coverage` **可以** 不涨（与 F-03-02 对比）。

### 8.2 F-03-02 — search × software_closed（**模板格 · 优先实现**）

| 项 | 规格 |
|----|------|
| yaml 标识 | `cluster_decision_mode: software_closed` |
| 闭环 | **R3** 漏扫补位（§4.3） |
| 编队 | 可自动 split / merge（[通用 API](./cluster_formation_policy_spec.md) + §4.1 R3） |
| 成功 | **必须**在 `max_steps` 内达到 §2.1 |

**Gate 断言要点**：

- `cluster_metrics.coverage` 随时间 **单调不减**（允许平台期后上升）
- 出现漏扫时 `formation_events` 含 `split` 或 `command_reposition`
- 大洞时 `formation_store` 子编队数 **≥ 2**
- 最终 `targets_identified >= targets_required`（默认全部蓝方）且 `coverage >= 0.85` → `objectives_met`
- `objectives_met` 后 **≤3 step** 进入 `rtb`；`mission_waypoint` 指向出发点
- 最终 `mission_complete` 且 `cluster.phase == complete`（**非**仅目标达成即停）

### 8.3 F-03-03 — search × human_in_loop

| 项 | 规格 |
|----|------|
| 自动行为 | **同 F-03-02**（closed 闭环照跑） |
| 人工 | **直接 override**，无 Pending |

**Human override**：search 专有 H1–H5（§4.2）+ 编队通用 REST split/merge/reform（**无 Pending**）。

**Gate 断言要点**：

- 下发 H1 后 **下一步** snapshot 中 `mission_geometry.search_area` 已更新
- 下发 `POST …/formations/split` 后 `formation_store` 子编队数增加
- override 与 closed 冲突时 **人控优先**（[通用 spec §2](./cluster_formation_policy_spec.md#2-策略矩阵三种-decision-mode)）

---

## 9. `cluster_metrics`（search 专用字段）

| 字段 | 类型 | 说明 |
|------|------|------|
| `coverage` | float [0,1] | §5 栅格覆盖率 |
| `coverage_threshold` | float | 默认 0.85 |
| `targets_tracked` | int | 当前 track 中的蓝方数 |
| `targets_identified` | int | 累计完成 identify 的蓝方数 |
| `gap_cells` | int | 当前漏扫栅格数 |
| `gap_ratio` | float | 漏扫区 / 搜索区面积比 |
| `adaptation_events` | int | 补扫 / 重规划 / split 次数 |
| `formation_splits` | int | split 次数 |
| `formation_merges` | int | merge 次数 |
| `mission_success` | bool | **`objectives_met` 且 `mission_complete`**（见 lifecycle spec） |
| `objectives_met` | bool | §2.1 作战目标 |
| `mission_complete` | bool | 返航到出发点（通用 spec §3） |
| `rtb_progress` | float | 到点进度 |

写入路径：`ctx.info["cluster_metrics"]` → `ClusterSnapshot.cluster_metrics`。

---

## 10. yaml 片段示例

```yaml
# cluster overlay（叠加在任意 multiplecombat 场景上）
cluster_preset: search
cluster_decision_mode: software_closed   # F-03-02；F-03-01/03 替换 mode
flight_mode: rule_only
formation_locked: false                  # open_loop 时 true；见 cluster_formation_policy_spec.md

# formations: 见 cluster_formation_policy_spec.md §3.1

mission_geometry:
  search_area:
    type: rect
    center: [120.0, 60.05]
    width_km: 40.0
    height_km: 40.0
  coverage:
    threshold: 0.85
    grid_cell_km: 2.0
  gap_replan:
    large_gap_ratio: 0.10
    merge_after_gap: true

# 蓝方 baseline 机动（模板 2 架）
enemy_behavior: maneuver
```

（`formations:` 块见 [cluster_formation_policy_spec.md §3.1](./cluster_formation_policy_spec.md#31-yaml-formations-结构)。）

---

## 11. Gate A / B / C 验收清单

### Gate A — pytest（自动化）

| 用例 | 文件 / 函数 |
|------|-------------|
| F-03-01 | `tests/test_cluster_matrix.py::test_matrix_search_open` |
| F-03-02 | `tests/test_cluster_matrix.py::test_matrix_search_closed` |
| F-03-03 | `tests/test_cluster_matrix.py::test_matrix_search_human` |

每例最小断言见 §8；运行环境变量 `CLUSTER_MATRIX_BASE` 指定 base 场景（搜索默认 `3v3/NoWeapon/ClusterSearchUAV`）。

### Gate B — CLI demo

```powershell
pip install -e ./clustercontrol
python scripts/demo/smoke_matrix_one.py --scenario 3v3/NoWeapon/ClusterSearchUAV --preset search --mode software_closed --steps 650
.\scripts\demo\cluster_matrix_acceptance.ps1 -Case F-03-02
.\scripts\cluster_gate_bc.ps1
```

输出：`cluster_metrics` 摘要、最终 `mission_success`、CSV / log 至 `docs/acceptance_evidence/F-03/F-03-0x/`。

### Gate C — Web

| 检查项 | F-03-01 | F-03-02 | F-03-03 |
|--------|---------|---------|---------|
| 搜索区 overlay 2D | ✅ | ✅ | ✅ |
| 覆盖率曲线 / 数值 | 只读 | 实时涨 | 实时涨 |
| 编队边界 / 子编队 | 不变 | split 可见 | split + 手控 |
| 航迹 / 识别面板 | track | track + identify | 同左 + override 控件 |
| 录屏 | 固定航线对比 | 补扫过程 | override 前后对比 |

**红线**：Web 后端 **不得** 内嵌 JSBSim runner；仅 **`clustercontrol.SessionRunner`**。

---

## 12. Web Session — 任务前编队（P3）

→ [cluster_formation_policy_spec.md §3、§5](./cluster_formation_policy_spec.md)（三 preset 通用）。

---

## 13. 实现 backlog（相对本文）

| 优先级 | 项 | 状态 |
|--------|-----|------|
| P0 | F-03-02 yaml + `mission_geometry` 解析 | ✅ `ClusterSearchUAV` + overlay |
| P0 | 覆盖率 / identify 指标进 `cluster_metrics` | ✅ |
| P0 | Coordinator R3 → `FormationService.split/merge` | ✅ |
| P0 | 红方 `rule_only` SessionRunner | ✅ |
| P0 | 蓝方 `enemy_behavior`（验收 none；maneuver 可选） | ⚠️ none 默认 |
| P1 | `FormationService` + REST | ✅ 后端 API |
| P1 | search 专有 override REST（H1–H5） | ✅ |
| P2 | Gate A 三例 pytest 全绿 | ✅ + mission_complete |
| P2 | Gate B/C 自动化脚本 | ✅ CLI + snapshot 校验 |
| P2 | Gate C 录屏/截图 | ⏸ 人工证据 |

---

## 14. 文档冲突处理

| 旧描述 | 本文（为准） |
|--------|--------------|
| human_in_loop = `CommandGate` Pending 批准 | **直接 override**，无审批 |
| 九格绑 5v5 | **不绑**；`CLUSTER_MATRIX_BASE` / yaml |
| search 成功 = 仅覆盖率 | **覆盖率 + identify** |
| F-03-03「批准前后对比」 | **override 前后对比** |

---

## 15. 变更记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v1.2 | 2026-06-25 | 作战目标 vs 任务完成分离；对齐 [cluster_mission_lifecycle_spec.md](./cluster_mission_lifecycle_spec.md) |
| v1.1 | 2026-06-25 | 编队迁至 cluster_formation_policy_spec.md |
| v1.0 | 2026-06-25 | search 预设需求封板 |

---

**封板声明**：自 v1.0 起，search 预设 **产品需求** 以本文为准；实现偏差须先修订本文或显式登记豁免。`cluster_avoidance` / `track_strike` 见各自验收规格。
