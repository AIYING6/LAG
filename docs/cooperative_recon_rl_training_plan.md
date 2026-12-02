# 协同侦察专用 RL 训练计划

| 项目 | 内容 |
|------|------|
| **文档版本** | v0.2-plan |
| **状态** | 计划文档，**尚未实现**；供后续迭代按阶段落地 |
| **上级文档** | [mission_rl_training_master_plan.md](./mission_rl_training_master_plan.md)（**P0 子计划**） |
| **目标** | 在 LAG 中训出可复现的 **搜索 → 发现 → 持续跟踪（锁定）** 行为，对齐验收/demo 可观测指标，**区别于** 默认 5v5 空战 MAPPO 训练 |
| **参考对照** | 外部项目 `marl_1_1` 协同侦察链路（`env_*_t2` + MASAC + `evaluate_runner`） |
| **前置阅读** | [mission_rl_training_master_plan.md](./mission_rl_training_master_plan.md)、[rl_training_vs_subsystem_acceptance.md](./rl_training_vs_subsystem_acceptance.md)、[rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md)、[clustercontrol_web_implementation_plan.md](./clustercontrol_web_implementation_plan.md)、[feature_development_guide.md](./feature_development_guide.md) |

---

## 0. 为什么要单独做一条训练线

### 0.1 现状

| 链路 | 任务 | 控制 | 成功标准 | 现象 |
|------|------|------|----------|------|
| **默认 RL**（`HierarchyTrain*` / Selfplay Shoot） | 5v5 空战 | MAPPO 高层 + 低层 baseline | 击毁、态势、存活 | 缠斗、乱射 |
| **集群验收**（`ClusterSearch_*.yaml`） | 搜索 preset | `flight_mode: rule_only` + 指挥规则 | coverage / phase 等指标 | demo 可跑，**不是 RL 学出来的** |
| **Web 集群页**（`ClusterCommandPage`） | 同上 | 会话步进 + snapshot | JSON 态势 | 2D/3D 视图占位 |

**结论**：LAG 已有感知/通信/指挥/集群 **子系统骨架**，但缺少与 marl_1_1 同级的 **「任务状态机 + 跟踪成功判据 + 专用 reward + 专用训练 yaml + 加载评测」** 闭环。

### 0.2 与 marl_1_1 的差异（设计约束）

| 维度 | marl_1_1 | LAG 本计划 |
|------|----------|------------|
| 动力学 | 2D 简化 | JSBSim 6DOF |
| 发现模型 | 相机视场多边形 | 雷达 + sensor fusion + situation |
| 规模 | 4/8/16 固定 | 建议 **2v1 → 4v1 → 8v2** 课程 |
| 算法 | MASAC/MADDPG | **MAPPO**（现有 runner）为主 |
| 可视化 | PyQt 嵌入 | Web `ClusterCommandPage` + eval trace |

**不追求** 1:1 复刻 2D 几何；**追求** 同等 **可测语义**：运行步数、发现时间、持续跟踪步数/时长、多机协同发现率。

---

## 1. 成功标准（验收口径）

### 1.1 任务级指标（对齐 marl 3.1.4 语义）

| 指标 | 定义（草案） | 记录位置 |
|------|--------------|----------|
| **运行步数** | episode 当前 step | `info["current_step"]` / recon_metrics |
| **发现时间** | 首次 reliable track 建立时刻 | perception / recon_tracker |
| **持续跟踪步数** | 对指定目标连续 maintain track 的步数 | recon_tracker（新增） |
| **跟踪成功** | 持续跟踪 ≥ `min_track_steps`（默认 100） | termination 或 episode info |
| **多机协同发现** | ≥2 机同时 hold track ≥ `min_coop_dwell_steps` | recon_tracker |
| **搜索覆盖率** | 责任区/grid 或 route progress | cluster_metrics + recon_tracker |

### 1.2 训练级指标

| 阶段 | 最低通过 |
|------|----------|
| R0 冒烟 | yaml 可 reset/step；reward 非全零；eval trace CSV 有字段 |
| R1 2v1 | eval：跟踪成功率 ≥ 30%（随机基线 ~0%） |
| R2 4v1 | eval：平均发现时间下降；持续跟踪 ≥ 阈值比例 ≥ 50% |
| R3 8v2 | eval：多目标场景下 per-target 跟踪成功率可报告 |

### 1.3 非目标（本计划不做）

- 不替代现有 5v5 Shoot 空战训练主线
- 不在第一阶段接入导弹射击 optimality
- 不要求 2v2 权重直接迁移 5v5（team size 不同需单独训或课程）

---

## 2. 总体架构

```text
┌─────────────────────────────────────────────────────────────┐
│  Scenario yaml（Recon2v1 / Recon4v1 / Recon8v2）             │
│    task: hierarchical_multiplecombat_recon  （新增）           │
│    enable_cluster_control + cluster_preset: search           │
│    flight_mode: rl | rl_blend                                │
│    enable_auto_command_execution: false  （RL 主控）         │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  ReconTask（新增，继承 MultipleCombatTask 或 BaseTask）       │
│    + ReconTracker（env 内状态机：SEARCH/TRACK/RECAPTURE）     │
│    + reward: SearchCoverage / TrackMaintain / CoopDetect      │
│    + obs: 原生 + use_sensor_obs + use_situation_obs          │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  MAPPO 训练（ShareJSBSimRunner / 专用 selfplay 可选）         │
│    scripts/train_recon_stage*.sh                             │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  ReconEvalRunner / eval_trace 扩展                           │
│    加载 checkpoint → 批量 episode → reports/recon/*.csv      │
│  Web ClusterCommandPage：2D 视图 + 左/右栏指标（Phase 4）     │
└─────────────────────────────────────────────────────────────┘
```

---

## 3. 分阶段实施计划

### Phase R0 — 基线与度量（1–2 天，无 RL）

**目的**：先把「什么叫跟踪成功」在 LAG 里 **算出来并落盘**，再谈训练。

| 项 | 动作 |
|----|------|
| 场景 | 复制 `ClusterSearch_Closed.yaml` → `5v5/NoWeapon/ReconBaseline.yaml`；**蓝方改为 passive/non-shooting 目标角色**（或单独 `Recon4v1` 想定，见 §4） |
| 状态机 | 新增 `envs/JSBSim/systems/recon/tracker.py`：`ReconTracker`（继承 Master Plan 中 `MissionTrackerBase`） |
| 判据 | 从 `perception` fused tracks 读 `reliable_track`；维护 `continuous_track_steps[target_id]` |
| 挂钩 | `scheduler` 或 `task.step` 末尾调用 `recon_tracker.update(env, ctx.info)` |
| 输出 | `info["recon_metrics"]` + 扩展 `build_cluster_snapshot` |
| 测试 | `tests/test_recon_tracker.py`：合成 track 序列 → 断言成功/失败 |
| 评测 | 扩展 `scripts/benchmark/trace_metrics.py` 或 `runner/eval_trace.py` 写 recon 列 |

**R0 完成标志**：rule_only 跑 1 episode，`recon_metrics` 含持续跟踪步数，CSV 可导出。

---

### Phase R1 — 专用 Task + Reward（3–5 天）

**目的**：RL 有 **可学的稠密信号**，且与 obs 语义一致。

#### 3.1 新增 Task

| 文件 | 说明 |
|------|------|
| `envs/JSBSim/tasks/recon_task.py` | `ReconCombatTask` / `HierarchicalReconTask` |
| `envs/JSBSim/tasks/__init__.py` | 注册 `multiplecombat_recon`、`hierarchical_multiplecombat_recon` |
| `envs/JSBSim/envs/multiplecombat_env.py` | 若需覆写 `step` 聚合 recon info（通常 task 足够） |

**Task 职责**：

- 加载 recon 专用 reward / termination
- `get_obs`：在现有 hierarchical obs 上 **固定打开** `use_sensor_obs`、`use_situation_obs`（R1 暂不强制 command/formation obs）
- `step`：调用 `ReconTracker.update`
- **关闭** 击毁导向的 `EventDrivenReward`（或权重置 0）

#### 3.2 新增 Reward（优先级）

| Reward 类 | 作用 | 草案公式 |
|-----------|------|----------|
| `SearchCoverageReward` | 鼓励覆盖责任区 | +Δ coverage_grid 或 route_progress |
| `TrackAcquireReward` | 首次建立 reliable track | +1 事件（稀疏） |
| `TrackMaintainReward` | 持续跟踪 shaping | +small × I(track_quality > τ) 每步 |
| `CoopTrackReward` | 多机同时跟踪 | +medium when ≥2 agents track same target |
| `TrackLossPenalty` | 丢失 track | -small on track break |

配置示例（yaml 段，待实现时写入）：

```yaml
enable_recon_rewards: true
TrackMaintainReward_scale: 0.05
TrackMaintainReward_min_quality: 0.6
CoopTrackReward_min_agents: 2
SearchCoverageReward_scale: 0.02
min_track_steps: 100        # 与 marl min_track_time 对齐语义
min_coop_dwell_steps: 5
```

#### 3.3 Termination

| 条件 | 说明 |
|------|------|
| `ReconSuccess` | 全部目标跟踪达标 → win |
| `ReconTimeout` | 复用 `Timeout` |
| 保留 | `LowAltitude`、`ExtremeState`（安全） |
| **禁用/弱化** | 击毁 win（NoWeapon 场景无导弹） |

**R1 完成标志**：随机策略下 reward 有正有负；手动 scripted agent 能获得更高 return（单元/集成测试）。

---

### Phase R2 — 2v1 / 4v1 课程训练（1–2 周）

**目的**：小规模收敛，验证 MAPPO 能学到「找目标 + 保持 track」。

#### 4.1 场景规模（建议顺序）

| 阶段 | 想定名 | 红方 | 蓝方 | 说明 |
|------|--------|------|------|------|
| R2a | `2v1/NoWeapon/ReconTrain.yaml` | 2 | 1 低速 passive | 最先训 |
| R2b | `4v1/NoWeapon/ReconTrain.yaml` | 4 | 1 | 对齐 marl 4vs1 |
| R2c | `8v2/NoWeapon/ReconTrain.yaml` | 8 | 2 | 对齐 marl 8vs2 |

每档 **单独目录存 checkpoint**（与 marl_1_1 相同原则：**不可跨规模加载**）。

#### 4.2 控制配置（训练专用）

```yaml
# ReconTrain.yaml 头部（草案）
task: hierarchical_multiplecombat_recon
enable_cluster_control: true
cluster_preset: search
cluster_decision_mode: software_closed
flight_mode: rl                    # 关键：RL 主飞
enable_auto_command_execution: false
enable_action_blender: false
enable_command_decision: false     # R2 先关，避免与 RL 抢权
enable_formation_system: true      # 可选：仅观测/轻度 keeping
enable_formation_keeping_reward: false
```

#### 4.3 训练脚本

| 脚本 | 用途 |
|------|------|
| `scripts/train_recon_2v1.sh` | R2a |
| `scripts/train_recon_4v1.sh` | R2b |
| `scripts/train_recon_8v2.sh` | R2c |

调用现有 `train_jsbsim.py` + `ShareJSBSimRunner`；**建议** 先不用 selfplay（蓝方 passive），用固定 baseline 或 scripted 目标机动。

#### 4.4 目标机动

| 模式 | 用途 |
|------|------|
| `passive` | 固定航向/低速 | R2a |
| `constant_turn` | 温和机动 | R2b |
| `scripted_ou` | 参考 marl OU 随机 | R2c |

实现：`aircraft_configs` 中蓝方 `behavior: recon_target` + task 内 target controller（**新增小模块**，不污染 Shoot task）。

**R2 完成标志**：TensorBoard / swanlab 上 `TrackMaintainReward` 均值上升；eval CSV 跟踪成功率达标（§1.2）。

---

### Phase R3 — 评测与模型选择（3–5 天）

对齐 marl_1_1 的 `evaluate_runner` + `ModelSelector` 思路。

| 项 | 动作 |
|----|------|
| Runner | `runner/recon_eval_runner.py` 或在 `eval_trace.py` 加 `--task recon` |
| 加载 | `--model-dir .../recon_4v1/mappo/run1` |
| 流程 | load checkpoint → N episode → 前 K 局录像（可选 ACMI）→ CSV |
| 选模 | 按 `track_success_rate` / `mean_acquire_time` 选 best → `best_model_info.json` |
| 测试 | `tests/test_recon_eval.py` |

**输出目录**：

```text
reports/recon/{timestamp}/
  eval_episodes.csv
  best_model_info.json
  optional: tacview/*.acmi
```

---

### Phase R4 — Web 与可视化（可选，1 周）

对齐 marl 3.1.4 UI 语义，对接已有 Web 骨架。

| 项 | 文件 | 说明 |
|----|------|------|
| Snapshot 字段 | `recon_metrics` 已在 R0 加入 | 含持续跟踪步数、阶段 |
| 前端左栏 | `ClusterCommandPage` 或新 `ReconPanel` | 步数、时间、重捕获、跟踪步数 |
| 前端中栏 | 移植/封装 `Battlefield2D` | 目标高亮、track 线 |
| 前端右栏 | 姿态/滚转（可选） | 取自 agent state |
| 模式 | `flight_mode: rl` + 加载训好权重 | Web 会话 `createSession` 传 checkpoint 路径（API 待扩展） |

参考 [clustercontrol_web_implementation_plan.md](./clustercontrol_web_implementation_plan.md) Phase 3–4。

---

## 4. 想定设计要点

### 4.1 与现有 `ClusterSearch_*.yaml` 的关系

| 现有 | 本计划 |
|------|--------|
| 5v5 双集群对战 | **侦察想定**：红方搜索、蓝方 **非对抗** 或 **弱对抗** |
| `rule_only` | 训练 `rl`；验收 demo 可 `rl_blend` |
| 击毁奖励 | recon 专用 reward |

**建议**：不要直接拿 `ClusterSearch_Closed.yaml` 长训 MAPPO；以其为 **子系统开关模板**，复制后改 task/reward/team 角色。

### 4.2 感知与「锁定」语义映射

| marl_1_1 | LAG 映射 |
|----------|----------|
| 视场多边形 contain | radar in FOV + fusion `track_quality` |
| `camera_target_pos` | fused track position in situation obs |
| 持续 100 步 | `ReconTracker.continuous_steps` |
| 多机同时发现 | 多 agent 对同一 `target_uid` reliable track |

需在 `ReconTracker` 中 **显式读** `ctx.info["sensors"]` / `situation` / `fused_tracks`，写单元测试固定输入输出。

### 4.3 Obs 维度策略

| 阶段 | obs |
|------|-----|
| R2 | 原生 combat obs + `use_sensor_obs` + `use_situation_obs` |
| R3+ | 可选 +formation（编队搜索） |
| 后期 | +command（若 reopen 指挥任务分配） |

**原则**：每加一维 reward 必须有对应项（见 [rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md) §1.1）。

---

## 5. 代码改动清单（实施时勾选）

### 5.1 必改 / 新增

- [ ] `envs/JSBSim/systems/recon/tracker.py` — `ReconTracker`
- [ ] `envs/JSBSim/systems/recon/__init__.py`
- [ ] `envs/JSBSim/tasks/recon_task.py`
- [ ] `envs/JSBSim/reward_functions/search_coverage_reward.py`
- [ ] `envs/JSBSim/reward_functions/track_maintain_reward.py`
- [ ] `envs/JSBSim/reward_functions/coop_track_reward.py`
- [ ] `envs/JSBSim/termination_conditions/recon_success.py`
- [ ] `envs/JSBSim/configs/2v1/NoWeapon/ReconTrain.yaml`（及 4v1、8v2）
- [ ] `envs/JSBSim/tasks/__init__.py` — task 注册
- [ ] `envs/JSBSim/reward_functions/__init__.py` — reward 注册
- [ ] `tests/test_recon_tracker.py`
- [ ] `tests/test_recon_task_smoke.py`
- [ ] `scripts/train_recon_2v1.sh`（及 4v1、8v2）
- [ ] `runner/eval_trace.py` 或 `runner/recon_eval_runner.py` — recon 列
- [ ] `docs/experiment_data_schema.md` — 增加 recon 字段说明

### 5.2 可选 / 后期

- [ ] `clustercontrol/coordinator.py` — 与 `ReconTracker` 共享 coverage 定义，避免双计数
- [ ] `web/backend` — session 加载 checkpoint API
- [ ] `web/frontend` — 2D 视图 + 左右栏
- [ ] `utils/swanlab_utils.py` — recon 指标 log
- [ ] `algorithms/` — 若 MAPPO 不够再评估 MASAC 端口（**非首选**）

### 5.3 明确不改（除非阻塞）

- 现有 `HierarchySelfplay` / Shoot 训练 yaml
- JSBSim 核心动力学
- 默认 `MultipleCombatTask` 击毁逻辑

---

## 6. 训练命令草案（实施后可用）

```bash
# 工作目录：scripts/
# R2a — 2v1 侦察
bash train_recon_2v1.sh

# 或直接：
python train/train_jsbsim.py \
  --env-name MultipleCombat \
  --scenario-name 2v1/NoWeapon/ReconTrain \
  --algorithm-name mappo \
  --experiment-name recon_2v1_mappo \
  --n-training-threads 4 \
  --num-env-steps 5000000 \
  --use-swanlab  # 可选

# 评测
python ../runner/eval_trace.py \
  --scenario-name 4v1/NoWeapon/ReconTrain \
  --model-dir ../results/recon_4v1/mappo/run1 \
  --n-episodes 20 \
  --out reports/recon/eval_4v1
```

（具体 CLI 以落地时 `config.py` / `eval_trace.py` 实际参数为准。）

---

## 7. 风险与缓解

| 风险 | 缓解 |
|------|------|
| JSBSim 训练慢、样本贵 | 2v1 课程；短 horizon；先 NoWeapon |
| 雷达 track 不稳定导致 reward 噪声 | `min_quality` 阈值 + track 丢失 grace period |
| 子系统与 RL 抢控制 | R2 **关闭** auto_command / blender；见 [rl_training_vs_subsystem_acceptance.md](./rl_training_vs_subsystem_acceptance.md) |
| 规模迁移失败 | 每档独立 checkpoint，不跨 4v1/8v2 加载 |
| Web 与训练脱节 | R0–R3 先用 CLI eval + CSV；R4 再接 Web |
| 与 cluster 指标重复 | `ReconTracker` 为权威；cluster `coverage` 仅作辅指标 |

---

## 8. 里程碑时间表（建议）

| 里程碑 | 内容 | 预估 |
|--------|------|------|
| **M0** | R0 度量 + 测试 + CSV | 1–2 天 |
| **M1** | R1 Task/Reward + 2v1 yaml 冒烟 | 3–5 天 |
| **M2** | R2a 2v1 训出非随机跟踪 | 1 周 |
| **M3** | R2b 4v1 达标 | 1 周 |
| **M4** | R3 eval runner + best model | 3–5 天 |
| **M5** | R2c 8v2 + R4 Web（可选） | 2 周 |

---

## 9. 与现有文档的分工

| 文档 | 关系 |
|------|------|
| [mission_rl_training_master_plan.md](./mission_rl_training_master_plan.md) | 公共模板 G0、任务目录、实施顺序 |
| [mission_track_strike_rl_training_plan.md](./mission_track_strike_rl_training_plan.md) | 复用本计划 track 模块后的 **P1** 任务 |
| [mission_cluster_avoidance_rl_training_plan.md](./mission_cluster_avoidance_rl_training_plan.md) | 并行 **P1** 任务 |
| [mission_penetration_rl_training_plan.md](./mission_penetration_rl_training_plan.md) | **P2** 任务，依赖 path/threat |
| [rl_training_vs_subsystem_acceptance.md](./rl_training_vs_subsystem_acceptance.md) | 本计划 **仅训练线**；验收 demo 仍可走 `ClusterSearch_*` + rule_only |
| [rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md) | 空战 FullTrain 收敛；本计划 **不合并** 为一条 yaml，避免 reward 冲突 |
| [clustercontrol_web_implementation_plan.md](./clustercontrol_web_implementation_plan.md) | Web/API 接本计划 R4 |
| [feature_development_guide.md](./feature_development_guide.md) | 实施 Task/Reward 时遵守注册与测试清单 |

---

## 10. 实施入口建议

有时间开工时，**严格按顺序**：

1. **R0** `ReconTracker` + `recon_metrics` + 单测（无 RL）
2. **R1** `recon_task` + 3 个 reward + `2v1/ReconTrain.yaml`
3. **R2a** 短训 + eval CSV 看跟踪成功率
4. 成功率 > 0 后再扩 4v1 / 8v2 与 Web

---

## 11. 变更记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v0.1-plan | 2026-06-25 | 初版计划，基于 marl_1_1 对照与 LAG 现状梳理 |
| v0.2-plan | 2026-06-25 | 纳入 Master Plan；补充与其他 mission 分计划交叉引用 |
