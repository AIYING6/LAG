# RL 与子系统协同收敛方案（草案）

| 项目 | 内容 |
|------|------|
| **文档版本** | v0.1-draft |
| **状态** | 草案，待后续迭代实现 |
| **目标** | 让 MAPPO 在 **启用 CAC 子系统 + 扩展 obs** 的前提下，训出可收敛、可评估、可复现的策略 |
| **前置阅读** | [rl_training_vs_subsystem_acceptance.md](./rl_training_vs_subsystem_acceptance.md)、[parameterized_shooting.md](./parameterized_shooting.md)、[feature_development_guide.md](./feature_development_guide.md)、[mission_rl_training_master_plan.md](./mission_rl_training_master_plan.md)（**专用任务** RL 线，与本文 **空战 FullTrain** 并行） |
| **现有资产** | `HierarchyTrainStage1.yaml`、`HierarchyFullTrain.yaml`、`shoot_prior.py`、`train_5v5_stage0~2.sh`、`FormationKeepingReward` |

---

## 0. 草案摘要

**问题**：子系统为验收集成，RL 默认 reward / 控制权 / obs 未与子系统对齐，直接 `HierarchyAcceptance` 长训难以收敛。

**方案**：采用 **「能力递进 + obs 递进 + reward 对齐 + 控制权 schedule」** 四轨并行课程；最终 RL **看见并响应** 态势 / 编队 / 指挥 obs，而非仅在后台跑规则。

**成功标准（建议）**：

| 阶段 | 最低验收 |
|------|----------|
| P2 | 5v5 + 原生 obs，eval reward 平台期 ≥ N 局，击杀率 > 随机基线 |
| P4 | +扩展 obs（83 维），曲线再次上升或持平，**非**纯靠 auto_command 击杀 |
| P5 | eval trace：任务执行率、编队偏差、威胁下 evade 行为可量化 |

---

## 1. 设计原则

### 1.1 三件套必须一起动

子系统要对 RL **「有用且可学」**，需同时满足：

```text
enable_*     子系统在仿真里真实运行
use_*_obs    RL 观测里包含子系统输出
reward_*     RL 有动机按 obs 行动（否则扩展维常被忽略）
```

缺任何一项都会出现「系统在工作、RL 学不到」的假象。

### 1.2 控制权：RL 为主，规则为辅

| 训练阶段 | `enable_auto_command_execution` | `enable_action_blender` | `action_high_level_weight` |
|----------|--------------------------------|-------------------------|----------------------------|
| 早期 | false | false | — |
| 中期 | true + `enable_rl_shoot_with_auto_command: true` | true | 0.0 → 0.2（schedule） |
| 后期 | 同上 | true | 0.2 → 0.35（上限待定） |

**原则**：blender weight **只增不减** 在同一 run 内；换 phase 加载 checkpoint 时可重置 schedule。

### 1.3 obs 扩展顺序（固定）

```text
原生 obs（69 @ 5v5 shoot）
  → + use_sensor_obs（维度不变，语义变难）
  → + use_situation_obs（+4）
  → + use_formation_obs（+5）
  → + use_command_obs（+5）
  → 全量 83 维
```

**不要**一步从 69 跳到 83 且同时开 blender + 关 reward 对齐。

### 1.4 checkpoint 策略

| 迁移类型 | 策略 |
|----------|------|
| 同 obs 维、同 team size | 直接 `--model-dir` 续训 |
| obs 增加 K 维 | **方案 A（推荐）**：Actor 输入层扩展，旧权重拷贝前 69 列，新列零初始化；Critic 同理 |
| obs 增加 K 维 | **方案 B（保底）**：新 obs 维重新训，仅用旧 checkpoint 作 opponent pool |
| 2v2 ↔ 5v5 | 不互载；低层 `baseline_model.pt` 可共用 |

> **待实现**：`runner/` 或 `scripts/train/` 增加 `--obs-expand-dim` / partial load 工具（见 §6）。

### 1.5 维护红线（继承）

改动时遵守 [maintenance_runbook.md](./maintenance_runbook.md)：

- `enable_*` 全关时行为与 LAG 基线一致
- 不改 `info` 键名、`episodes.csv` 列名（除非版本化 schema）
- 默认不改已有 Acceptance yaml 的 obs 维（新建训练专用 yaml）

---

## 2. 分阶段课程（推荐 6 Phase）

以 **5v5 / ShootMissile / hierarchical** 为主线；2v2/3v3 作冒烟（步数 ÷2~5）。

### Phase 0 — 原生空战基线

| 项 | 值 |
|----|-----|
| **yaml** | `5v5/ShootMissile/HierarchySelfplay` |
| **脚本** | `scripts/train_5v5_stage0.sh` |
| **子系统** | 全关 |
| **use_*_obs** | 全 false |
| **reward** | 原生 Posture + MissilePosture + Altitude + Event |
| **步数建议** | 3e7 ~ 5e7 |
| **CLI** | `--use-prior --team-size 5` |

**出口条件**：eval reward 连续 M 次 eval 无显著上升（如 M=5）。

---

### Phase 1 — 子系统运行，RL 仍用原生 obs

| 项 | 值 |
|----|-----|
| **yaml** | `5v5/ShootMissile/HierarchyTrainStage1` |
| **脚本** | `scripts/train_5v5_stage1.sh` |
| **子系统** | 感知 / 通信 / 态势 / 编队 enable |
| **指挥** | `enable_command_decision: false` |
| **use_*_obs** | 全 false |
| **reward** | + `enable_formation_keeping_reward: true`（已有） |
| **checkpoint** | 加载 Phase 0 |

**目的**：仿真更真实，obs 不变，验证 **续训不断崖**。

---

### Phase 2 — 引入指挥，RL 保留射击权

| 项 | 值 |
|----|-----|
| **yaml** | `5v5/ShootMissile/HierarchyTrain` |
| **脚本** | `scripts/train_5v5_stage2.sh` |
| **指挥** | decision + auto_execution |
| **关键** | `enable_rl_shoot_with_auto_command: true` |
| **blender** | 开，`action_high_level_weight: 0.2` |
| **use_*_obs** | 仍 false |
| **reward** | Phase 1 + 可选 **TaskAlignmentReward**（待实现） |
| **lr** | 降至 1e-4 |

**出口条件**：eval 击杀不低于 Phase 1 的 80%（防「假涨分靠规则」）。

---

### Phase 3 — 部分可观测（雷达）

| 项 | 值 |
|----|-----|
| **yaml** | 新建 `5v5/ShootMissile/HierarchyTrainSensor.yaml`（待建） |
| **use_sensor_obs** | **true** |
| **其余 use_*_obs** | false |
| **obs 维** | 69（不变） |
| **reward** | 保持 Phase 2；可选「发现敌机」小奖励（待实现） |
| **checkpoint** | 加载 Phase 2 |

**目的**：让策略适应 **敌机槽位变 0**，而不改网络结构。

---

### Phase 4 — 扩展 obs（situation + formation）

| 项 | 值 |
|----|-----|
| **yaml** | 新建 `5v5/ShootMissile/HierarchyTrainObsSF.yaml`（待建） |
| **use_situation_obs** | true |
| **use_formation_obs** | true |
| **use_command_obs** | false |
| **obs 维** | 69 + 4 + 5 = **78** |
| **reward** | FormationKeeping（已有）+ **ThreatResponseReward**（待实现，见 §3） |
| **CLI** | `--shoot-prior-extra-obs-dim 9`（4+5） |
| **checkpoint** | **obs 扩展加载**（§1.4 方案 A） |

---

### Phase 5 — 全量 obs + 指挥协同（终点）

| 项 | 值 |
|----|-----|
| **yaml** | `5v5/ShootMissile/HierarchyFullTrain`（微调 reward 段） |
| **use_*_obs** | sensor + situation + formation + command 全开 |
| **obs 维** | **83**（5v5 shoot） |
| **reward** | §3 全套对齐 |
| **blender weight** | schedule 0.2 → 0.3 |
| **CLI** | `--shoot-prior-extra-obs-dim 14` |
| **评估** | 对照 `HierarchyAcceptance` demo 行为，但 **以 RL 指标为准** |

**注意**：FullTrain 现有 E1/E2 评估在后台跑即可；**不要让 E3 每步驱动控制**（Acceptance 才 every-step）。

---

### Phase 可选 — 低层 baseline 升级

若 Phase 2+ 出现「高层对但飞控跟不上」：

1. 用 2v2 NoWeapon 或 1v1 Shoot 重新训低层，export 为 `baseline_model_combat.pt`
2. `LAG_BASELINE_MODEL_PATH` 指向新文件
3. 从 Phase 0 **重跑** 或从 Phase 1 微调

---

## 3. Reward 对齐（草案，待实现）

### 3.1 已有

| Reward | 配置 | 作用 |
|--------|------|------|
| `PostureReward` | yaml 现有 | 态势 / 占位 |
| `MissilePostureReward` | yaml 现有 | 导弹威胁下机动 |
| `EventDrivenReward` | yaml 现有 | 击毁 / 被击 |
| `FormationKeepingReward` | `enable_formation_keeping_reward` | 编队保持（wingman） |

### 3.2 待新增（优先级）

#### P0 — `TaskAlignmentReward`（指挥任务对齐）

**动机**：`use_command_obs` 含 `assigned_task`、`pending ATTACK`；无 reward 则 RL 忽略。

**草案逻辑**（每步，每 agent）：

| 条件 | 奖励 |
|------|------|
| `assigned_task == ATTACK` 且 RL 朝 `assigned_target_id` 机动（TA/AO 改善） | +small |
| `assigned_task == EVADE` 且威胁 obs ↑ 时拉开距离 | +small |
| `assigned_task == FORMATION` 且 formation obs 偏差下降 | +small（与 FormationKeeping 二选一或叠加减半） |
| 任务与行为明显相反（evade 任务却接近最近导弹） | -small |

**配置键（建议）**：

```yaml
enable_task_alignment_reward: true
task_alignment_scale: 0.05
```

**实现位置**：`envs/JSBSim/reward_functions/task_alignment_reward.py`；在 `MultipleCombatTask.__init__` 条件注册。

---

#### P1 — `ThreatResponseReward`（态势 obs 对齐）

**动机**：`use_situation_obs` 含 `threat_level`、`nearest_enemy_range_m`、`attack_window_open`。

**草案逻辑**：

| 条件 | 奖励 |
|------|------|
| threat ≥ medium 且距离增大 | +shaping |
| threat critical 且 survived step | +small |
| attack_window_open 且后续 Event 击毁 | 额外 +bonus（稀疏） |

**注意**：用 **potential-based** 或 **差分 shaping**（\( \gamma \Phi(s') - \Phi(s) \)），避免改最优策略（需评审）。

**配置键**：

```yaml
enable_threat_response_reward: true
threat_response_scale: 0.03
```

---

#### P2 — `CommandObedienceReward`（可选，Phase 5）

**动机**：强化「长机 / 僚机」角色；读 `use_command_obs` 的 `is_leader`、`has_attack_command`。

**草案**：leader 在接敌时获得协同加成；wingman 偏离编队且非 evade 任务时惩罚。

**风险**：与 `auto_command_execution` 抢逻辑；**Phase 5 后期** 且 weight 很小时再开。

---

#### P3 — 评估指标 **不进 reward**（默认）

E3 效能、`effectiveness_eval` 等 **仅作 eval / SwanLab**，避免 reward 过于复杂难调。

---

### 3.3 Reward 权重调参顺序

```text
1. 原生四类 reward 平台
2. + FormationKeeping（小权重）
3. + TaskAlignment
4. + ThreatResponse
5. 最后才考虑 CommandObedience
```

---

## 4. 观测与先验

### 4.1 obs 维度速查（5v5 hierarchical shoot）

| 配置 | 维度 | 计算 |
|------|------|------|
| 原生 | 69 | 9 + 10×6 |
| + situation + formation | 78 | 69 + 4 + 5 |
| + command | 83 | 78 + 5 |
| `use_sensor_obs` | 不变 | 敌机槽位可置零 |

### 4.2 射击先验

| Phase | CLI |
|-------|-----|
| 0–3 | `--use-prior --team-size 5` |
| 4 | `--use-prior --team-size 5 --shoot-prior-extra-obs-dim 9` |
| 5 | `--use-prior --team-size 5 --shoot-prior-extra-obs-dim 14` |

**待完善**：prior 在 `use_sensor_obs` 下应跳过「未探测敌机槽位」（`shoot_prior.py` 增强）。

---

## 5. 配置与脚本清单（待建 / 已有）

| 文件 | 状态 | Phase |
|------|------|-------|
| `HierarchySelfplay.yaml` | 已有 | 0 |
| `HierarchyTrainStage1.yaml` | 已有 | 1 |
| `HierarchyTrain.yaml` | 已有（已调 weight 0.2） | 2 |
| `HierarchyTrainSensor.yaml` | **待建** | 3 |
| `HierarchyTrainObsSF.yaml` | **待建** | 4 |
| `HierarchyFullTrain.yaml` | 已有（补 reward 段） | 5 |
| `train_5v5_stage0~2.sh` | 已有 | 0–2 |
| `train_5v5_stage3_sensor.sh` | **待建** | 3 |
| `train_5v5_stage4_obs_sf.sh` | **待建** | 4 |
| `train_5v5_stage5_full.sh` | **待建** | 5 |

**命名约定**：训练专用 yaml 放 `5v5/ShootMissile/HierarchyTrain*.yaml`；**不修改** `HierarchyAcceptance.yaml`。

---

## 6. 代码改动 Backlog（按优先级）

### P0 — 训练可续跑

- [ ] `scripts/train/load_obs_expand_checkpoint.py`：obs 输入层扩展加载（69→78→83）
- [ ] `shoot_prior.py`：跳过零距离敌机槽位；支持 `use_sensor_obs`
- [ ] 文档化 Phase 3–5 shell 脚本

### P1 — Reward 对齐

- [ ] `TaskAlignmentReward` + yaml 开关
- [ ] `ThreatResponseReward` + yaml 开关
- [ ] `tests/test_task_alignment_reward.py`（确定性小场景）

### P2 — 训练工程

- [ ] `action_high_level_weight` schedule（按 total env steps 线性/分段）
- [ ] SwanLab 增加：`rl_shoot_ratio` vs `command_shoot_ratio`（区分规则击杀）
- [ ] eval_trace 汇总：任务执行率、编队 mean deviation

### P3 — 可选增强

- [ ] BC 预训练：Acceptance demo / 规则策略 → 初始化 Phase 5 actor
- [ ] 低层 `baseline_model_combat.pt` 导出流程恢复（delivery 曾移除 export 脚本）
- [ ] 3v3 规模冒烟 yaml（5v5 的 1/3 算力）

---

## 7. 评估与「真的在用子系统」判定

### 7.1 训练曲线（必要）

- `eval_average_episode_rewards`
- win rate / 击杀数 / 己方存活数
- 导弹发射数、命中率

### 7.2 子系统利用（Phase 4+ 必要）

| 指标 | 来源 | 期望 |
|------|------|------|
| 威胁高时平均距离变化 | eval_trace + situation | evade 行为 |
| wingman 编队偏差均值 | formation obs / CSV | 低于无 reward 基线 |
| ATTACK 任务下接敌 TA | task_assignment + steps | 改善 |
| RL 射击占比 | 日志区分 command vs RL launch | Phase 5 不应 100% command |

### 7.3 失败模式

| 现象 | 可能原因 |
|------|----------|
| reward 涨、击杀全来自 command | auto_command 抢功；降 weight 或关 auto |
| obs 开了曲线不涨 | 缺 reward 对齐 |
| Phase 3 断崖 | sensor obs 突变；减小 lr、延长 Phase 2 |
| 83 维加载失败 | 未做 obs expand load |

---

## 8. 与 Acceptance 的关系

```text
HierarchyAcceptance   →  验收 / demo / benchmark（规则+RL 混合展示）
HierarchyFullTrain    →  RL 终点训练（同 obs 维，但 reward/blender/schedule 不同）
```

**Acceptance 行为 ≠ 训练目标**；Phase 5 训好的策略 **可以** 在 Acceptance 场景做 eval，但 yaml 应对齐 obs 维并关闭训练专用 schedule。

---

## 9. 实施路线图（建议时间盒）

| 里程碑 | 内容 | 预估 |
|--------|------|------|
| M1 | Phase 0–2 跑通 + 曲线文档 | 已有脚本，补 eval 记录 |
| M2 | obs expand checkpoint + Phase 3 yaml | 1–2 天 |
| M3 | TaskAlignment + ThreatResponse + Phase 4 | 2–3 天 |
| M4 | Phase 5 长训 + 指标看板 | 算力依赖 |
| M5 | 文档 v1.0 + 维护 runbook 增补 | 0.5 天 |

---

## 10. 开放问题（后续评审）

1. **Phase 4 是否跳过**，直接 69→83？（省一次实现，但更难收敛）
2. **command obs 是否必须**？或仅用 situation+formation 即可 demo「RL+子系统」？
3. **共享团队 reward** vs 独立 reward（5 ego agents MAPPO）
4. **blender weight 上限** 0.3 还是 0.4（与 Acceptance 对齐）？
5. 是否引入 **CTDE** 以外算法（当前仅 MAPPO）

---

## 11. 文档索引

| 文档 | 关系 |
|------|------|
| [rl_training_vs_subsystem_acceptance.md](./rl_training_vs_subsystem_acceptance.md) | 问题背景与边界 |
| 本文 | **RL+子系统收敛实施草案** |
| [subsystem_config_cheatsheet.md](./subsystem_config_cheatsheet.md) | yaml 开关速查 |
| [experiment_data_schema.md](./experiment_data_schema.md) | eval CSV 契约 |

---

## 12. 变更记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v0.1-draft | 2026-06-24 | 初稿：6 Phase 课程、reward 草案、backlog |
