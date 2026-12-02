# 集群编队策略与通用接口 — 封板

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **状态** | **FROZEN** — 三种 `cluster_preset` 共用；实现以本文为准 |
| **日期** | 2026-06-25 |
| **适用范围** | `search` · `cluster_avoidance` · `track_strike` × 三种 `cluster_decision_mode` |
| **不含** | RL 训练；实飞 |
| **关联** | [cluster_mission_lifecycle_spec.md](./cluster_mission_lifecycle_spec.md)、[cluster_search_acceptance_spec.md](./cluster_search_acceptance_spec.md)、[cluster_snapshot_schema.md](./cluster_snapshot_schema.md)、[clustercontrol_web_implementation_plan.md](./clustercontrol_web_implementation_plan.md) |
| **LAG 实现** | `envs/JSBSim/systems/formation/formation_manager.py`（`split_formation` / `merge_formations`） |

---

## 1. 定位

编队能力 **不绑定单一 preset**，而是 **cluster 层通用子系统**：

- **任务前**：任意 N 架红机 → 任意多编队 + 队形（yaml 默认，Web 可改）。
- **任务中**：行为由 **`cluster_decision_mode`** 统一裁决（open 锁定 / closed 自动 / human 手控）。
- **各 preset** 只在闭环逻辑里 **调用同一套 Formation API**（例如 search 漏扫补位、avoidance 绕威胁拆分、strike 交战拆分），**不得**在 preset 内重复实现 split/merge。

```
┌─────────────────────────────────────────────────────────┐
│  Web FormationEditor (P3) / Human override (REST)         │
└──────────────────────────┬──────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────┐
│  clustercontrol.FormationService  ← 通用策略 + 编排入口   │
│    · policy(decision_mode) → locked | auto | manual      │
│    · split / merge / reform / assign                     │
└──────────────────────────┬──────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────┐
│  LAG FormationManager + CommandExecutor                  │
│    · split_formation / merge_formations / set_type       │
└─────────────────────────────────────────────────────────┘
         ▲                              ▲
         │ preset 闭环触发               │ snapshot
  ClusterCoordinator              formation_store / events
  (search / avoid / strike)
```

---

## 2. 策略矩阵（三种 decision mode）

| mode | `formation_locked` | 结构（成员 / 子编队数） | 队形（type / spacing） |
|------|-------------------|-------------------------|-------------------------|
| **open_loop** | `true` | **锁定** — 禁止 split / merge / 调成员 | **锁定** |
| **software_closed** | `false` | **自动** split / merge / 重组 | **自动** reform |
| **human_in_loop** | `false` | closed 自动 + **人可** split / merge / 重组 | closed 自动 + **人可** reform；**人控优先** |

**人控优先规则**：同一仿真步内，若人工指令与 closed 自动指令冲突，**以人工为准**；closed 下一步可继续，但不得撤销未过期的人工锁定（可选 `manual_lock_steps`，默认 0 = 仅当步优先）。

**open_loop 拒绝**：对 locked 态调用 split/merge/reform → HTTP **409** / 内部 `FormationLockedError`，snapshot 不变。

---

## 3. 任务前配置（P3 — 三种 preset 共用）

| 步骤 | 行为 |
|------|------|
| 1 | 加载场景 yaml → `formations:` + `aircraft_configs` |
| 2 | Web **FormationEditor** 拖拽分组、选队形 / spacing |
| 3 | `POST …/preview/formations` 校验（成员不重、leader 在组内） |
| 4 | `Start Session` → overlay 写入 `session.formations` |
| 5 | env `reset` → `FormationService.load_initial(formations)` |

**open_loop**：Start 后 FormationEditor **只读**。  
**closed / human**：任务中通过 §5 REST 或 preset 闭环调用变更。

### 3.1 yaml `formations:` 结构

```yaml
formations:
  red_alpha:
    leader: A0100
    wingmen: [A0200, A0300]
    formation_type: line_astern   # line_astern | line_abreast | wedge | echelon | …
    spacing: 900                  # metres
  red_beta:
    leader: A0400
    wingmen: [A0500]
    formation_type: wedge
    spacing: 1200
```

约束：

- 每个 `ego` 飞机 **恰好属于一个编队**（或无编队 solo，验收场景建议全覆盖）。
- `leader` + `wingmen` 必须存在于 `aircraft_configs` 且为红方 uid。
- 队形枚举与 LAG `FormationType` 一致。

### 3.2 Session overlay 字段

```json
{
  "formations": { "...": "同 yaml 结构" },
  "formation_defaults": {
    "merge_after_transient_split": true
  }
}
```

`merge_after_transient_split`：preset 触发的 **临时拆分**（如 search 小洞补扫）完成后是否自动 merge（默认 `true`）。

---

## 4. 队形与成员变更 — 语义

| 操作 | 说明 | LAG 映射 |
|------|------|----------|
| **reform** | 不改成员，只改 `formation_type` / `spacing` | `Formation.set_formation_type()` / spacing 更新 |
| **split** | 一个编队拆成多个子编队，成员重新划分 | `FormationManager.split_formation(id, groups[])` |
| **merge** | 多个编队合成一个，指定新 leader / 队形 | `FormationManager.merge_formations(ids[], new_id, …)` |
| **assign** | 单机或子编队临时离组执行任务（可视为 split 特例） | split 为单机组 + path 指派 |

**split 请求体**（每组）：

```json
{
  "formation_id": "red_alpha",
  "groups": [
    {
      "formation_id": "red_alpha_sub1",
      "leader_id": "A0100",
      "member_ids": ["A0100", "A0200"],
      "formation_type": "line_astern",
      "spacing_m": 900
    },
    {
      "formation_id": "red_alpha_sub2",
      "leader_id": "A0300",
      "member_ids": ["A0300"],
      "formation_type": "line_abreast",
      "spacing_m": 800
    }
  ],
  "reason": "manual | search_gap_small | search_gap_large | avoid_threat | strike_engage"
}
```

**merge 请求体**：

```json
{
  "formation_ids": ["red_alpha_sub1", "red_alpha_sub2"],
  "new_formation_id": "red_alpha",
  "leader_id": "A0100",
  "formation_type": "wedge",
  "spacing_m": 1000,
  "reason": "manual | gap_cleared | phase_rtb"
}
```

---

## 5. 通用 REST API（Web + Gate C）

基路径：`/api/v1/session/{session_id}`。后端 **仅** 经 `clustercontrol.SessionRunner` / `FormationService`，**不** 直连 JSBSim。

| 方法 | 路径 | 时机 | 说明 |
|------|------|------|------|
| GET | `/formations` | 任意 | 返回 `formation_store` + 当前队形 |
| POST | `/preview/formations` | **Start 前** | P3 校验 overlay，不写仿真 |
| PUT | `/formations/initial` | **Start 前** | 提交最终初始编队并锁定到 session |
| POST | `/formations/reform` | 任务中 | `{formation_id, formation_type, spacing_m}` |
| POST | `/formations/split` | 任务中 | §4 split 请求体 |
| POST | `/formations/merge` | 任务中 | §4 merge 请求体 |
| POST | `/formations/assign` | 任务中 | `{agent_ids[], subregion\|waypoints, …}` 临时任务编组 |

响应（成功）：

```json
{
  "ok": true,
  "formation_store": { },
  "formation_events": [
    {"type": "split", "source": "red_alpha", "created": ["red_alpha_sub1", "red_alpha_sub2"], "reason": "search_gap_large", "step": 120}
  ]
}
```

错误码：`409 FormationLocked`（open_loop）、`400 InvalidGrouping`（成员不合法）、`404 UnknownFormation`。

---

## 6. clustercontrol 内部接口（Python）

规划模块：`clustercontrol/formation_service.py`（与 preset 无关）。

```python
class FormationService:
    def load_initial(self, formations: dict) -> None: ...
    def is_locked(self) -> bool: ...  # from cluster_decision_mode

    def reform(self, formation_id: str, formation_type: str, spacing_m: float, *, reason: str) -> FormationResult: ...
    def split(self, formation_id: str, groups: list[dict], *, reason: str) -> FormationResult: ...
    def merge(self, formation_ids: list[str], new_formation_id: str, *, leader_id, formation_type, spacing_m, reason: str) -> FormationResult: ...
    def assign(self, agent_ids: list[str], task: dict, *, reason: str) -> FormationResult: ...

    def maybe_merge_transient(self, *, reason: str) -> FormationResult | None: ...
```

`ClusterCoordinator` **禁止**直接调 LAG `FormationManager`；一律经 `FormationService`，以便：

- 统一 `formation_locked` 检查
- 写 `formation_events` / metrics
- 人工优先仲裁

---

## 7. Preset 如何调用（触发器 — 非 duplicate API）

各 preset 闭环 **只提交 reason + 参数**，走 §6：

| preset | 触发条件 | 编队动作 | reason 枚举 |
|--------|----------|----------|-------------|
| **search** | 漏扫小洞（<10% 区） | split 1 架脱队 | `search_gap_small` |
| **search** | 漏扫大洞（≥10% 区） | split ≥2 子编队 | `search_gap_large` |
| **search** | 子区补扫完成 | merge（若 `merge_after_transient_split`） | `gap_cleared` |
| **cluster_avoidance** | 编队整体需绕威胁 | split / reform（待 avoidance spec 封板） | `avoid_threat` |
| **track_strike** | 交战分配 / 包抄 | split / merge（待 strike spec 封板） | `strike_engage` |

详细阈值与几何见各 preset 分册；**接口**以本文为准。

---

## 8. Snapshot 与指标（通用）

| 字段 | 说明 |
|------|------|
| `formation_store` | 全编队索引（id → leader, members, type, spacing） |
| `formations` | 运行时偏差 / 战术状态 |
| `formation_events[]` | `{type, step, reason, source, created?, merged?}` |
| `cluster_metrics.formation_splits` | 累计 split 次数 |
| `cluster_metrics.formation_merges` | 累计 merge 次数 |

Gate A 通用断言（任意 preset × closed）：

- split 后 `len(formation_store) >= 原数量`
- merge 后编队数减少且成员并集不变
- open_loop 全程 `formation_events` 为空

---

## 9. 配置项汇总

| yaml / combat 字段 | 默认 | 说明 |
|--------------------|------|------|
| `formation_locked` | 由 mode 推导 | open_loop=true，其余 false |
| `formation_merge_after_transient_split` | `true` | 临时拆分后自动 merge |
| `formations` | 场景定义 | 初始拓扑 |

`cluster_decision_mode` 变更时，`FormationService` 在 session start 时解析一次；**运行中不切换 mode**。

---

## 10. 实现 backlog

| 项 | 状态 |
|----|------|
| `FormationService` 封装 + locked 检查 | ❌ |
| REST §5 | ❌ |
| Web FormationEditor P3 | ❌ |
| Coordinator 改调 FormationService | ❌ |
| search R3 触发器 | ❌ |
| avoidance / strike 触发器 | ❌ 待 preset spec |
| pytest `tests/test_formation_service.py` | ❌ |

---

## 11. 变更记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v1.0 | 2026-06-25 | 从 search 分册抽出；三 preset 通用策略 + REST/内部 API 封板 |

---

**封板声明**：编队 **产品策略与 API** 以本文为准；各 preset 分册仅描述 **何时调用** §7 触发器，不得重新定义 split/merge 语义。
