# 搜索任务（F-03）重建实现约定

| 项目 | 内容 |
|------|------|
| **状态** | **APPROVED FOR REBUILD** — 按本文重建，旧实现一刀切替换 |
| **需求基准** | [cluster_search_acceptance_spec.md](./cluster_search_acceptance_spec.md) v1.2（FROZEN） |
| **生命周期** | [cluster_mission_lifecycle_spec.md](./cluster_mission_lifecycle_spec.md) |
| **日期** | 2026-06-25 |

---

## 1. 已锁定决策

| ID | 决策 | 说明 |
|----|------|------|
| **D1** | **Env 基类 = `SearchEnv(BaseEnv)`** | 不继承 `MultipleCombatEnv` / `MultipleCombatTask`；与 combat RL 管道完全脱钩 |
| **D2** | **一刀切替换** | 不做长期双轨；新模块就绪后删除旧 `search/` 补丁路径与 combat 宿主 |
| **D3** | **红方验收飞控** | 主路径：`rule_only` + `MissionGuidance`；**预留** `RedActuatorBackend` 接口以便后续接 baseline（Phase 6+，不进 F-03 验收） |
| **D4** | **蓝方算法** | 默认规则中等机动（`SearchManeuverAgent`）；单机 yaml `enemy_control` 可切 baseline / pursue 等 |
| **D5** | **机队** | 红蓝数量 Web overlay 自由设定；默认模板 **3 红（1 固定 + 2 旋翼）+ 2 蓝（1 + 1）** |
| **D6** | **唯一产品入口** | `clustercontrol.SessionRunner`；Web 仅 `LagSessionClusterRunner`；`ClusterJSBSimRunner` **禁止** `preset=search` |
| **D7** | **任务日志** | **不写控制台**；写入 **独立 mission trace 文件**（见 §5） |

---

## 2. 为什么重建（问题陈述）

当前实现将搜索任务 **寄生在 MultipleCombat 管道** 上，通过 `is_search_env`、task 换皮、env_base 飞控补丁等方式拼装，导致：

- 职责边界不清（L1 / 飞控 / 蓝方 / 终止分散在 6+ 模块）
- 执行不可观测（SessionRunner 步进无结构化 trace）
- 混编机队（固定翼 + 旋翼）在多处重复调参，一改即崩
- 测试通过 ≠ 产品可验收

**重建目标**：搜索 = **独立任务域 + 薄仿真壳 + 双执行器 + 文件 trace**，规格不变。

---

## 3. 目标架构

```
┌─────────────────────────────────────────────────────────────┐
│  Entry: SessionRunner  ←  Web / CLI / pytest（同一路径）      │
└────────────────────────────┬────────────────────────────────┘
                             │
┌────────────────────────────▼────────────────────────────────┐
│  L1  clustercontrol/search_mission/                          │
│      SearchMissionController                                 │
│        · phase (patrol → rtb → complete)                     │
│        · coverage / gap / identify                           │
│        · waypoint 分配 / RTB / mission_complete              │
│        · MissionTraceWriter → 独立 trace 文件                 │
└────────────────────────────┬────────────────────────────────┘
                             │ mission_waypoint, phase, metrics
┌────────────────────────────▼────────────────────────────────┐
│  Sim shell  envs/JSBSim/search_mission/   （新目录，一刀切）   │
│      SearchEnv(BaseEnv)                                      │
│      SearchMissionTask（无 combat reward / SafeReturn 胜利）   │
└────────────────────────────┬────────────────────────────────┘
                             │
┌────────────────────────────▼────────────────────────────────┐
│  Actuation                                                   │
│      RedActuator   — backend=guidance（默认）| baseline（预留）│
│      BlueActuator  — backend=maneuver（默认）| baseline（yaml）│
└────────────────────────────┬────────────────────────────────┘
                             │
                      JSBSim + 子系统
```

### 3.1 职责边界（硬规则）

| 模块 | 做 | 不做 |
|------|-----|------|
| `SearchMissionController` | 阶段、覆盖、识别、RTB 触发、metrics、trace | JSBSim 四通道、obs 空间 |
| `SearchEnv` | 加载仿真、调度子系统、委托 actuators | 阶段机、覆盖率算法 |
| `RedActuator` | waypoint → 四通道（guidance / 预留 baseline） | 决定 patrol 航线 |
| `BlueActuator` | 蓝方机动 / baseline | 红方 RTB |
| `SearchMissionTask` | obs/action 壳、终止条件 | 战斗奖励、歼敌胜利 |

### 3.2 红方执行层预留接口（D3）

```python
class RedActuatorBackend(Protocol):
    def compute(self, agent, waypoint, env) -> np.ndarray: ...

# 默认实现
class GuidanceRedBackend: ...      # MissionGuidance + 固定翼/旋翼分支

# Phase 6+ 可选
class BaselineRedBackend: ...        # baseline_model.pt，非 F-03 验收
```

配置：`red_actuator_backend: guidance | baseline`（默认 `guidance`）。

---

## 4. 目录规划（一刀切后）

```
clustercontrol/
  search_mission/
    __init__.py
    controller.py      # SearchMissionController（L1 唯一对外）
    trace.py           # MissionTraceWriter
    state.py           # SearchMissionState  dataclass

envs/JSBSim/search_mission/          # 新；替代 envs/JSBSim/search/ + cluster_search_env
  __init__.py
  env.py               # SearchEnv(BaseEnv)
  task.py              # SearchMissionTask
  factory.py           # create_search_env()
  red_actuator.py
  blue_actuator.py
  termination.py

# 删除（Phase 完成时）
envs/JSBSim/search/                  # 旧补丁包
envs/JSBSim/envs/cluster_search_env.py
envs/JSBSim/tasks/cluster_search_task.py
env_base / executor / decision 中 is_search_* 分支
```

`clustercontrol/coordinator.py` 中 search 逻辑 **迁入** `SearchMissionController`，coordinator 对 search preset 仅做委托。

---

## 5. 任务 trace 日志（D7）

### 5.1 原则

- **不**向 stdout / Web 控制台刷 step 行（避免刷屏）
- **不**依赖 pytest `-s` 才能看见进度
- 所有里程碑写入 **专用 trace 文件**，与 `cac_web_*.log` 分离

### 5.2 路径

| 场景 | 默认路径 |
|------|----------|
| CLI / pytest | `{repo}/logs/search_mission/{session_id}.trace.jsonl` |
| Web backend | `{gui}/logs/search_mission/task_{task_id}_{session_id}.trace.jsonl` |

环境变量：

- `SEARCH_MISSION_TRACE_DIR` — 覆盖目录
- `SEARCH_MISSION_TRACE=0` — 关闭 trace（仅单测极短路径）

### 5.3 记录内容

**周期性行**（默认每 50 step，`trace_interval` 可配）：

```json
{"t":"tick","step":200,"phase":"patrol","coverage":0.42,"identified":"1/2","objectives_met":false,"rtb_progress":0.0,"alive":{"red":3,"blue":2}}
```

**事件行**（立即写入）：

| 事件 | 字段 |
|------|------|
| `session_start` | scenario, preset, decision_mode, fleet |
| `phase_change` | from, to, step |
| `objectives_met` | step, coverage, identified |
| `agent_lost` | uid, side, reason (crash/shotdown) |
| `mission_complete` | step, rtb_progress, success |
| `session_end` | status, total_steps |

### 5.4 集成点

- `SessionRunner.start()` → `session_start`
- `SessionRunner.step()` 每步末尾 → controller 更新 + `MissionTraceWriter.maybe_tick()`
- 阶段 / 坠机 / objectives / complete → `emit_event()`
- Web `LagSessionClusterRunner`：**只**初始化 trace 路径（task_id），**不** `print`；可选 API `GET /cluster/tasks/{id}/trace`  tail 最后 N 行（Phase 4）

---

## 6. 配置与机队（D5）

### 6.1 默认模板 yaml

`envs/JSBSim/configs/3v3/NoWeapon/ClusterSearchUAV.yaml`：

| UID | 红/蓝 | 构型 | 默认机型 |
|-----|-------|------|----------|
| A0100 | 红长机 | fixed_wing | c172p |
| A0200, A0300 | 红僚机 | rotary_wing | ah1s |
| B0100 | 蓝长机 | fixed_wing | c172p |
| B0200 | 蓝僚机 | rotary_wing | ah1s |

全局：`task: cluster_search`，`enemy_behavior: maneuver`，`flight_mode: rule_only`。

### 6.2 机数 overlay

Web `force_config` → `fleet.red_count` / `blue_count` 裁剪 yaml 中 aircraft；**构型分配规则**：

- 红：第 1 架固定翼（长机），其余默认旋翼
- 蓝：第 1 架固定翼，第 2 架起交替或第 2 架旋翼（2 蓝时 = 1+1）

规则实现在 `clustercontrol/overlay.py` 的 fleet 模板函数（Phase 4），**不**写死在 JSBSim。

### 6.3 蓝方 per-agent

`aircraft_configs.{uid}.enemy_control`: `maneuver | pursue | none | <baseline_name>`

---

## 7. 分阶段实施（一刀切顺序）

| Phase | 内容 | 完成标志 |
|-------|------|----------|
| **P0** | 本文 + 删除清单评审 | 团队确认不再改 combat 补丁 |
| **P1** | `MissionTraceWriter` + SessionRunner 挂钩 + `scripts/search_smoke.ps1` | trace 文件可跟完 2000 step 生命周期 |
| **P2** | `SearchMissionController` 从 coordinator 迁出 search 逻辑 | 离线 + trace 650 step closed 达标 |
| **P3** | `SearchEnv(BaseEnv)` + actuators + task；**删除**旧 search 包 | Gate B lifecycle trace 有 `mission_complete` |
| **P4** | Web 仅 SessionRunner；fleet 模板；trace 目录按 task_id | Web 跑通，trace 在 `logs/search_mission/` |
| **P5** | Gate C + 证据归档；旧路径删除 PR | `grep is_search_env env_base` 无结果 |
| **P6+** | `BaselineRedBackend`（可选，非验收） | 训练线文档，不进 F-03 Gate |

**一刀切窗口**：P3 合并后，旧 `ClusterSearchEnv` / `envs/JSBSim/search/` **同 PR 删除**，不保留双轨。

---

## 8. 删除清单（P3/P5 执行）

- [ ] `envs/JSBSim/search/`（整包）
- [ ] `envs/JSBSim/envs/cluster_search_env.py`
- [ ] `envs/JSBSim/tasks/cluster_search_task.py`
- [ ] `env_base.blend_agent_action` 内 search 分支（若仍存在）
- [ ] `executor` / `decision` 内 `is_search_env` Strike 补丁 → 改为 `SearchEnv` 类型或 preset 策略注册
- [ ] `ClusterJSBSimRunner` 对 `preset=search` 的启动路径（改 HTTP 400 + 提示用 SessionRunner）
- [ ] 依赖旧 import 的测试改为 `search_mission` 路径

**保留不动（L1 算法资产）**：

- `clustercontrol/search_coverage.py`
- `clustercontrol/search_identify.py`
- `clustercontrol/search_patrol.py`
- `clustercontrol/mission_lifecycle.py`
- JSBSim 感知 / 通信 / 编队 / 指挥子系统

---

## 9. 测试与验收

| 层级 | 命令 / 产物 | 判据 |
|------|-------------|------|
| L0 离线 | `pytest clustercontrol/tests/test_search_acceptance_offline.py` | 秒级，无 JSBSim |
| L1 冒烟 | `.\scripts\search_smoke.ps1` | 生成 trace；含 `objectives_met` + `mission_complete` 事件 |
| L2 Gate B | `pytest tests/test_cluster_matrix.py -m slow` | trace 归档 |
| L3 Gate C | `python scripts/demo/cluster_matrix_gate_c.py` | snapshot + trace 同 step 对齐 |

**不以 pytest 静默通过为唯一标准**；每个 L1+ 运行必须产出 **可审阅的 `.trace.jsonl`**。

---

## 10. 与规格对齐检查表

- [ ] `objectives_met` = coverage ≥ 阈值 **且** 全部蓝方 identify
- [ ] `objectives_met` 后自动 `phase=rtb`，waypoint = 各机 departure
- [ ] 全部存活 ego 到出发点 → `mission_complete` / `phase=complete`
- [ ] 红方 `rule_only`，metrics 来自 clustercontrol，非 RL reward
- [ ] 蓝方算法控制，默认中等机动，yaml 可切 baseline
- [ ] open_loop / closed / human 三格行为符合 [cluster_search_acceptance_spec §8](./cluster_search_acceptance_spec.md)
- [ ] trace 文件可复现一次完整任务时间线（**不依赖控制台**）

---

## 11. 冻结声明

在 **P3 合并完成前**，禁止向以下位置新增搜索逻辑：

- `multiplecombat_task.py` / `multiplecombat_env.py`
- `env_base.py`（search 相关）
- `executor.py` / `decision.py`（零散 preset 字符串）

新功能只进入 `clustercontrol/search_mission/` 与 `envs/JSBSim/search_mission/`。
