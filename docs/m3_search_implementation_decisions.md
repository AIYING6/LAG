# Search M3 实现决策 — 封板

| 项目 | 内容 |
|------|------|
| **状态** | **FROZEN** — M3 第一版范围与 UI/兵力边界 |
| **日期** | 2026-06-25 |
| **关联** | [cluster_search_acceptance_spec.md](./cluster_search_acceptance_spec.md)、[cluster_formation_policy_spec.md](./cluster_formation_policy_spec.md) |

---

## 决策表

| # | 项 | 定稿 |
|---|-----|------|
| 1 | 交付 | 后端 + Web **W4**（2D 优先，3D 从 CAC 移植） |
| 2 | 人机 | **U1** — override 工具栏，**无** Pending/approve |
| 3 | 场景 | **S2** — `3v3/NoWeapon/CommandSelfplay` + `session_overlay` |
| 4 | 节奏 | **M3** — 位姿 + 搜索区 2D 先上；覆盖率/识别/RTB 后补 |
| 5 | overlay | **O4** — cluster + `mission_geometry` + `enemy_behavior` + `formations` |
| 6 | 编队 UI | **F3** — Start 前简易 Web 编队编辑器 |
| 7 | 兵力 | **N3** — Web 可选红蓝架数 |
| 8 | 兵力边界 | **L1** — **1–10 红 / 0–5 蓝** |

---

## L1 兵力规则（N3 边界）

- 红方：`red_count ∈ [1, 10]`
- 蓝方：`blue_count ∈ [0, 5]`
- 从 base yaml 的 `aircraft_configs` **按 uid 排序取前 N 架**（红 A01xx、蓝 B01xx）
- 未选中 uid **不参与仿真**（overlay 在 load 前从 config 剔除）
- 编队表在 overlay 应用时 **按存活 uid 裁剪** wingmen

### 实现落点

| 层 | 文件 |
|----|------|
| API 校验 | `gui/backend/app/api/v1/cluster.py` — 兵力/任务 schema |
| 运行时裁剪 | `clustercontrol/clustercontrol/overlay.py` — `filter_aircraft_by_fleet` |
| Web 输入 | `gui/frontend` — CAC 战场指挥 / 集群模式 |
| 测试 | `clustercontrol/tests/test_overlay.py` |

---

## M3 已完成（本迭代）

- `session_overlay` API → `SessionRunner` → env load
- snapshot：`geodetic`、`heading_deg`、`mission_geometry`、`session_overlay`
- Web：`gui/frontend` CAC 战场指挥 + `gui/backend` SessionRunner 桥接
- 创建会话时发送 search overlay（fleet + formations + G1 几何 + `enemy_behavior: maneuver`）

## M3 待办（下一迭代）

- CAC `Battlefield2DView` / 3D 移植 + `lagSnapshotAdapter`
- 搜索指标：coverage grid、identify、R3 编队自适应
- 生命周期：departure_points、auto RTB、`mission_complete`
- `SessionRunner` `rule_only` 步进（替代 random sample）
- 人机 override 工具栏（H1–H5）

---

## 不含

- `cluster_avoidance` / `track_strike` 产品规格（search 验收通过后再开）
- RL 训练路径变更
