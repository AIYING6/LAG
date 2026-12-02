# 专用任务 RL 训练总计划（Master Plan）

| 项目 | 内容 |
|------|------|
| **文档版本** | v0.2-plan |
| **状态** | 计划文档，**尚未实现** |
| **目标** | 在 LAG 上按 **统一工程模板** 落地多种集群/战术任务 RL 训练线，与默认空战训练、规则验收 demo **分离** |
| **前置阅读** | [rl_training_vs_subsystem_acceptance.md](./rl_training_vs_subsystem_acceptance.md)、[rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md)、[feature_development_guide.md](./feature_development_guide.md) |

---

## 0. 核心结论

**可以系统化支持多种任务（搜索、追踪博弈、避障、突防等），但不是改一个 `cluster_preset` 就自动学会。**

每种任务 = **同一套底座** + **独立的**：

```text
MissionTracker（指标/状态机）
  + Task + Reward + Termination
  + 训练 yaml（flight_mode: rl）
  + eval 指标 + checkpoint 目录
```

本总计划定义 **公共模板** 与 **任务目录**；各任务细节见分计划文档。

---

## 1. 任务目录与文档索引

| 任务 | `cluster_preset` | 验收 yaml 模板 | 分计划文档 | 优先级 | 状态 |
|------|------------------|----------------|------------|--------|------|
| **协同侦察 / 搜索** | `search` | `ClusterSearch_*.yaml` | [cooperative_recon_rl_training_plan.md](./cooperative_recon_rl_training_plan.md) | **P0** | 计划已写 |
| **追踪 / 协同博弈** | `track_strike` | `ClusterStrike_*.yaml` | [mission_track_strike_rl_training_plan.md](./mission_track_strike_rl_training_plan.md) | P1 | 计划已写 |
| **集群避障** | `cluster_avoidance` | `ClusterAvoidance_*.yaml` | [mission_cluster_avoidance_rl_training_plan.md](./mission_cluster_avoidance_rl_training_plan.md) | P1 | 计划已写 |
| **突防** | `penetration`（**待增枚举**） | 待增 `ClusterPenetration_*.yaml` | [mission_penetration_rl_training_plan.md](./mission_penetration_rl_training_plan.md) | P2 | 计划已写 |
| **默认空战** | — | `HierarchySelfplay` / `HierarchyTrain*` | [rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md) | 并行主线 | 已有草案 |

**Web 入口**：`ClusterCommandPage` 预设下拉与上表 `cluster_preset` 对应；训练完成后经 snapshot + 2D 视图展示（见 [clustercontrol_web_implementation_plan.md](./clustercontrol_web_implementation_plan.md)）。

---

## 2. 三条并行主线（勿混）

```text
┌─────────────────────────────────────────────────────────────────┐
│ A. 仿真验收（rule_only + 子系统全开）                            │
│    ClusterSearch/Strike/Avoidance_* → demo、九格矩阵、snapshot   │
├─────────────────────────────────────────────────────────────────┤
│ B. 专用任务 RL（本 Master Plan）                                 │
│    MissionTracker + 专用 reward → MAPPO → reports/mission/*    │
├─────────────────────────────────────────────────────────────────┤
│ C. 默认空战 RL（现有）                                           │
│    Posture + Event + Shoot → Selfplay / Stage0~2               │
└─────────────────────────────────────────────────────────────────┘
```

| 误区 | 正确做法 |
|------|----------|
| 用 `ClusterSearch_Closed.yaml` 直接长训 MAPPO | 复制为 `ReconTrain.yaml`，改 task/reward/control |
| 侦察 checkpoint 用于 Strike 场景 | 每任务每规模 **独立** model 目录 |
| Acceptance 开 auto_command 同时期望 RL 学射击 | 训练期见 [rl_training_vs_subsystem_acceptance.md](./rl_training_vs_subsystem_acceptance.md) §3 |

---

## 3. 公共工程模板（所有任务复用）

### 3.1 分层架构

```text
Layer 0  JSBSim + scheduler + 子系统（感知/通信/指挥/编队/path）
Layer 1  MissionTrackerBase.update(env, ctx.info) → mission_metrics
Layer 2  MissionTask（注册 task 名）+ mission 专用 rewards
Layer 3  ShareJSBSimRunner + MAPPO + train_*.sh
Layer 4  eval_trace / mission_eval_runner → reports/{mission}/
Layer 5  Web snapshot + 2D（可选）
```

### 3.2 `MissionTrackerBase` 接口（待实现，R0 公共项）

建议路径：`envs/JSBSim/systems/mission/tracker_base.py`

```python
class MissionTrackerBase:
    mission_id: str  # "recon" | "track_strike" | "avoidance" | "penetration"

    def reset(self, env) -> None: ...
    def update(self, env, info: dict) -> dict:
        """返回 mission_metrics dict，写入 info['mission_metrics']。"""
        ...
    def is_success(self) -> bool: ...
    def is_failure(self) -> bool: ...
```

各任务继承并实现：

| 子类 | 路径（计划） |
|------|--------------|
| `ReconTracker` | `systems/recon/tracker.py` |
| `TrackStrikeTracker` | `systems/mission/track_strike_tracker.py` |
| `AvoidanceTracker` | `systems/mission/avoidance_tracker.py` |
| `PenetrationTracker` | `systems/mission/penetration_tracker.py` |

### 3.3 三件套原则（与 obs 扩展同义）

子系统要对 RL **可学**，必须同时满足（见 [rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md) §1.1）：

```text
enable_*     子系统在仿真里运行
use_*_obs    RL 观测包含相关输出（若启用）
reward_*     奖励与 mission_metrics 对齐
```

缺一项会出现「系统在工作、策略学不到」。

### 3.4 训练 yaml 公共头部（草案）

```yaml
# 各任务 Train yaml 公共段 — 复制后只改 task / cluster_preset / reward 段
enable_cluster_control: true
cluster_decision_mode: software_closed
flight_mode: rl                         # 训练必须 RL 主控
enable_auto_command_execution: false    # 早期关闭
enable_action_blender: false
enable_command_decision: false          # P1 任务先关；Track Strike P2 再开
enable_path_planning: false             # 按任务打开（避障/突防 true）

enable_sensor_system: true
enable_situation_awareness: true
enable_communication: true
enable_formation_system: true           # 按任务决定是否 reward
```

### 3.5 评测与产物约定

```text
reports/{mission_id}/{timestamp}/
  eval_episodes.csv
  best_model_info.json
  mission_metrics_summary.json
  optional: tacview/*.acmi
```

`docs/experiment_data_schema.md` 实施时为每个 `mission_id` 增加字段表（待办）。

### 3.6 Task 注册命名约定

| 任务 | task 名（计划） |
|------|-----------------|
| 侦察 | `hierarchical_multiplecombat_recon` |
| 追踪博弈 | `hierarchical_multiplecombat_track_strike` |
| 避障 | `hierarchical_multiplecombat_avoidance` |
| 突防 | `hierarchical_multiplecombat_penetration` |

均走 `MultipleCombatEnv` + `ShareJSBSimRunner`，除非单机简化想定另议。

---

## 4. 任务间依赖与复用

```text
                    MissionTrackerBase + eval 框架
                                │
         ┌──────────────────────┼──────────────────────┐
         ▼                      ▼                      ▼
    ReconTracker          TrackStrikeTracker      AvoidanceTracker
    (搜索/覆盖)            (锁定/博弈)              (clearance/replan)
         │                      │                      │
         └──────────┬───────────┘                      │
                    ▼                                  │
            TrackMaintainReward 等可共享模块 ◄─────────┘
                    │
                    ▼
            PenetrationTracker（依赖 path + 威胁 + 生存）
```

| 可共享模块 | 复用方 |
|------------|--------|
| `TrackMaintainReward` / track 质量计算 | Recon、Track Strike |
| `path_planning` + 威胁区 | Avoidance、Penetration |
| `CoopTrackReward` / 多机协同计数 | Recon、Track Strike |
| `FormationKeepingReward` | Track Strike、Penetration（编队突防） |
| `TaskAlignmentReward`（待实现） | Track Strike、Penetration |

---

## 5. 总体实施路线图

### 5.1 阶段 G0 — 公共基础设施（所有任务前置）

| 项 | 产出 | 预估 |
|----|------|------|
| G0.1 | `MissionTrackerBase` + `info["mission_metrics"]` 约定 | 1 天 |
| G0.2 | `task.load` 注册 mission task 名 | 0.5 天 |
| G0.3 | `eval_trace.py --mission {id}` 与 CSV 列模板 | 1 天 |
| G0.4 | `docs/experiment_data_schema.md` mission 段 | 0.5 天 |

**G0 完成标志**：Recon R0 可在无 RL 下导出 CSV（见侦察分计划）。

### 5.2 阶段 G1 — 任务逐个落地（建议顺序）

| 顺序 | 任务 | 理由 |
|------|------|------|
| 1 | **协同侦察** | 与 marl 对标清晰；蓝方可 passive；reward 易 shaping |
| 2 | **追踪博弈** | 复用 track 模块；与 Shoot 空战有交集但 success 判据不同 |
| 3 | **集群避障** | path_planning 已有；需定义障碍/威胁几何 |
| 4 | **突防** | 依赖 path + 威胁 + 终点；想定配置量最大 |

**不要** 并行开四个 Task 长训；**串行** 证明模板可行后再扩展。

### 5.3 阶段 G2 — Web 与验收统一（可选）

- `ClusterCommandPage`：按 preset 加载对应训好 checkpoint
- snapshot 统一读 `mission_metrics` + `cluster.phase`
- 2D 视图：责任区、track 线、威胁区、航路（按任务切换图层）

---

## 6. 公共代码清单（G0）

- [ ] `envs/JSBSim/systems/mission/tracker_base.py`
- [ ] `envs/JSBSim/systems/mission/__init__.py`
- [ ] `envs/JSBSim/systems/mission/registry.py` — preset → Tracker 类
- [ ] `envs/JSBSim/core/scheduler.py` — 统一调用 `mission_tracker.update`
- [ ] `runner/mission_eval_runner.py` 或扩展 `eval_trace.py`
- [ ] `scripts/benchmark/mission_metrics.py`
- [ ] `tests/test_mission_tracker_base.py`
- [ ] `clustercontrol/types.py` — 增加 `ClusterPreset.PENETRATION`（突防）

---

## 7. 训练脚本命名约定

```text
scripts/train_recon_*.sh          # 侦察
scripts/train_track_strike_*.sh   # 追踪博弈
scripts/train_avoidance_*.sh      # 避障
scripts/train_penetration_*.sh    # 突防
```

每脚本仅改 `--scenario-name` 与 `--experiment-name`；**禁止** 一个脚本混训多任务。

---

## 8. 训练前任务锁定与需求变更（必读）

### 8.1 原则

**一次长训对应一个「训练分布」**：在该分布下固定的成功判据、观测、奖励、环境动力学、智能体规模。  
分布变了，旧 checkpoint **不一定报废**，但 **不能默认仍是最优**；按 §8.2 判定复用方式。

```text
训练学的是：P(动作 | 观测) 在「某个 MDP/Dec-POMDP」下最大化累计奖励
MDP 变了 → 策略最优性不保证 → 至少复测，通常微调或重训
```

### 8.2 需求变更检查表（所有任务通用）

变更需求时，逐项勾选「相对当前已训 checkpoint 的 yaml」：

| # | 变更项 | 变了？ | 对旧模型的影响 | 建议动作 |
|---|--------|--------|----------------|----------|
| 1 | **成功判据**（如：到终点 → 编队到终点） | | 最优策略不同 | **新 yaml + 新训**；或旧权重 **fine-tune** |
| 2 | **奖励项 / 权重**（加 FormationKeeping 等） | | 目标函数变 | **fine-tune**（obs 不变时）或新训 |
| 3 | **观测维度 / 语义**（开 formation/command obs） | | 网络输入变 | **obs 扩展加载**（见 [rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md) §1.4）或新训 |
| 4 | **智能体数量 / 编队规模** | | actor 数、全局维变 | **不可直接加载**；新规模 **新训** |
| 5 | **环境动力学**（静态威胁 → 动态威胁） | | 转移概率变 | 训练时**未见过**则 **fine-tune 或重训** |
| 6 | **威胁/障碍仅随机化参数**（位置每局随机，**训练时已如此**） | | 仍在训练分布内 | **可继续用**；仅需 eval 复测 |
| 7 | **动作空间 / 控制权**（开 blender、auto_command） | | 实际执行动作变 | 按 acceptance 文档隔离；通常 **新阶段 yaml** |
| 8 | **对手策略**（passive → selfplay） | | 非平稳 | **课程**或新训；旧模型可作 warm start |
| 9 | **仅 UI / 日志 / 评测 K 增加** | | 无 | **不影响** checkpoint |

**快速决策**（三问）：

1. obs 维或 agent 数变了吗？→ **是** → 不能裸加载，除非实现扩展加载  
2. 成功条件或主要 reward 变了吗？→ **是** → fine-tune 或新训  
3. 环境规则（威胁动静态、编队硬约束）变了吗？→ **是** → 若训练时未包含 → fine-tune 或新训  

### 8.3 checkpoint 复用矩阵

| 场景 | 复用方式 |
|------|----------|
| 同 yaml、同规模、只加长训步数 | **续训** `--model-dir` |
| 同 task，奖励微调 | **fine-tune**，小 lr，短 run |
| obs 增加 K 维（如 +formation） | **扩展输入层** + fine-tune |
| 单机突防 → 编队突防 | **fine-tune**（推荐）或 PN 新课程 yaml |
| 静态威胁 → 动态威胁（新动力学） | **新课程** + 旧 checkpoint warm start |
| 4v1 侦察 → 8v2 侦察 | **不可加载**；新目录新训 |
| 突防 → 空战 Shoot | **不可混用**；不同 task/reward |

### 8.4 任务版本化约定

避免「改需求全废」的工程习惯：

```text
{Mission}Train_v{major}.yaml     #  breaking 变更升 major
{Mission}Train_v{major}.{minor}.yaml  # 同分布内调参升 minor
results/{mission}/{version}/...  # checkpoint 与 yaml 版本同目录
best_model_info.json             # 写入 source_yaml_hash / version 字段
```

**breaking 变更**（必须升 major）：§8.2 表中 1、3、4、5、7 任一项相对 v1 改变。  
**non-breaking**（minor）：仅威胁位置随机种子、max_steps、日志；且 eval 指标仍可比。

### 8.5 课程学习 vs 事后改需求

| 方式 | 说明 |
|------|------|
| **计划内课程**（推荐） | Master Plan / 分计划预先写 PN1→PN2→PN3；每阶段独立 checkpoint，下一阶段 **允许** warm start |
| **事后改需求** | 未在课程中的变更 → 按 §8.2 表评估；**默认**需要新阶段训练 |

突防课程示例见 [mission_penetration_rl_training_plan.md](./mission_penetration_rl_training_plan.md) §5。

---

## 9. 与现有文档关系

| 文档 | 关系 |
|------|------|
| [cooperative_recon_rl_training_plan.md](./cooperative_recon_rl_training_plan.md) | Master Plan **P0 子计划** |
| [mission_track_strike_rl_training_plan.md](./mission_track_strike_rl_training_plan.md) | P1 子计划 |
| [mission_cluster_avoidance_rl_training_plan.md](./mission_cluster_avoidance_rl_training_plan.md) | P1 子计划 |
| [mission_penetration_rl_training_plan.md](./mission_penetration_rl_training_plan.md) | P2 子计划 |
| [rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md) | **空战** FullTrain；不与 mission yaml 合并 |
| [rl_training_vs_subsystem_acceptance.md](./rl_training_vs_subsystem_acceptance.md) | 验收 vs 训练边界 |

---

## 10. 变更记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v0.1-plan | 2026-06-25 | 初版：任务目录、公共模板、路线图、分计划索引 |
| v0.2-plan | 2026-06-25 | 新增 §8 训练前任务锁定、需求变更检查表、checkpoint 复用矩阵、版本化约定 |
