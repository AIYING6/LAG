# RL 训练 vs 仿真子系统：设计目标与使用边界

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **日期** | 2026-06-24 |
| **适用范围** | LAG 仓库中 CAC 子系统（感知 / 通信 / 指挥 / 编队 / 评估）与 MAPPO/PPO 训练 |
| **相关文档** | [simulation_acceptance_report.md](./simulation_acceptance_report.md)、[delivery_closure.md](./delivery_closure.md)、[feature_development_guide.md](./feature_development_guide.md)、[parameterized_shooting.md](./parameterized_shooting.md)、[mission_rl_training_master_plan.md](./mission_rl_training_master_plan.md) |

---

## 1. 核心结论（请先读这一段）

**本仓库里有两条并行主线，目标不同，不能混为一谈：**

| 主线 | 要证明什么 | 典型场景 yaml | 成功标准 |
|------|------------|---------------|----------|
| **仿真验收（CAC 子系统）** | 平台具备感知、通信、指挥、编队、评估等能力，行为符合技术指标 | `HierarchyAcceptance`、`CommandAcceptance`、`AssessmentAcceptance` | demo 跑通、专项测试通过、ACMI/CSV 可复盘 |
| **RL 训练（空战主线）** | 神经网络通过奖励信号学会空战（机动、射击、协同） | `HierarchySelfplay`、`HierarchyTrainStage1` | eval reward / 胜率持续上升并平台化 |
| **RL 训练（专用任务）** | 按任务训出搜索/跟踪/避障/突防等 **可测行为**（与验收 demo 分离） | `ReconTrain`、`TrackStrikeTrain`、`AvoidanceTrain` 等（**计划**，见 [mission_rl_training_master_plan.md](./mission_rl_training_master_plan.md)） | mission_metrics CSV 达标；**非**击毁率 |

**一句话：子系统 primarily 是为「仿真验收与演示」而集成的；RL 训练需要单独的配置策略，不能指望「Acceptance 全开 + 长训」自动收敛。**

这不是说子系统「没用」，而是说：**它们和 RL 在抢控制权、抢奖励信号**——若不刻意隔离或分阶段放权，训练会变难甚至学不到东西，但验收 demo 仍然可以看起来「系统在工作」。

---

## 2. 为什么会有这种错位

### 2.1 历史脉络

1. **LAG 原版**：JSBSim 飞行动力学 + 分层 RL（SingleControl 低层 + 高层 MAPPO/PPO），已在 1v1/2v2 验证。
2. **CAC 迁移（阶段 1–5 + 5f）**：按《技术指标要求》补齐感知、通信、指挥、编队、评估、统一数据面。
3. **验收收口（2026-06-24）**：仿真后端冻结；训练链路只要求 **CLI 冒烟**（能跑、不改 obs 维度假设），**不要求**训出强策略。

因此：**子系统的集成验收已完成**；**「全栈 + RL 端到端训出好模型」** 不在本次交付范围内，也尚未在仓库中用长训曲线证明。

### 2.2 设计出发点不同

| 维度 | 仿真验收 / 子系统 | RL 训练 |
|------|-------------------|---------|
| 决策者 | 规则引擎（指挥决策、task_plan、补位、自动射击） | Actor 网络（高层离散动作 + 可选射击维） |
| 观测 | 可扩展（situation / formation / command obs） | 希望稳定、维度可控、与奖励对齐 |
| 动作 | RL 输出可被 **blend**、可被 **规则覆盖** | 希望 RL 动作 ≈ 实际执行动作（否则梯度失真） |
| 奖励 | 子系统内部指标（威胁、效能）多作 **日志/评估** | 需要 **可微、稠密、可学** 的 shaping |
| 配置代表 | `HierarchyAcceptance` | `HierarchySelfplay` → `HierarchyTrainStage1` |

---

## 3. 子系统如何干扰 RL（代码级说明）

以下机制在 **验收 demo 中合理**，在 **从零长训 中 problematic**。

### 3.1 指挥自动射击 — RL 射击权被剥夺

开启 `enable_auto_command_execution: true` 时，飞机被分配 **ATTACK** 任务后，**规则系统负责发射**，RL 的射击动作无效：

```python
# envs/JSBSim/systems/command/engagement.py
def should_allow_rl_shoot(env, agent) -> bool:
    if not getattr(combat, "enable_auto_command_execution", False):
        return True
    if getattr(combat, "enable_rl_shoot_with_auto_command", False):
        return True
    task = getattr(agent, "assigned_task", AssignedTask.FREE)
    if task == AssignedTask.ATTACK:
        return False  # ATTACK 期间 RL 不能射击
    return True
```

**验收视角**：展示「指挥系统能下令攻击并自动开火」。  
**训练视角**：射击维度的学习信号被切断，信用分配混乱（飞行动作是 RL 的，开火却是规则的）。

**缓解**：Stage 1 关闭 `enable_auto_command_execution`；Stage 2 打开时同时设 `enable_rl_shoot_with_auto_command: true`。

### 3.2 Action Blender — RL 只控部分飞行动作

`enable_action_blender: true` 且 `action_high_level_weight: 0.4` 时，实际执行动作是 RL 与任务引导的加权混合：

```python
# envs/JSBSim/systems/command/action_blender.py
blended = (1.0 - weight) * rl + weight * guide  # weight=0.4 → RL 仅占 60%
```

**验收视角**：展示「RL + 任务引导混合控制」。  
**训练视角**：策略梯度只作用于 blended 动作的一部分，环境对 RL 而言更非平稳。

**缓解**：Stage 1 设 `enable_action_blender: false`；Stage 2 从 `action_high_level_weight: 0.2` 起逐步加大，且加载 Stage 1 checkpoint。

### 3.3 奖励与子系统未对齐

默认 `MultipleCombatTask` / `HierarchicalMultipleCombatShootTask` 奖励仍为：

- `PostureReward`（态势优势）
- `MissilePostureReward`（导弹相关姿态）
- `AltitudeReward`
- `EventDrivenReward`（击毁 / 被击等事件）

编队、指挥任务、E1/E2 评估 **默认不进 reward**（除非显式 `enable_formation_keeping_reward: true`）。

**验收视角**：子系统在 `info` / benchmark CSV / ClusterSnapshot 中输出完整指标。  
**训练视角**：RL **没有动机**学习「听指挥、保编队、读态势 obs」——扩展 obs 反而增加维度却不增加可学信号。

**缓解**：Stage 1 可开轻量 `enable_formation_keeping_reward`；FullTrain 阶段再开扩展 obs，并考虑补充任务对齐奖励（后续研发项）。

### 3.4 观测：验收要「全」，训练要「稳」

| 标志 | 验收常用 | 训练建议 |
|------|----------|----------|
| `use_sensor_obs` | true（部分可观测） | Stage 0–1：**false**（全信息，先学战术） |
| `use_situation_obs` / `use_formation_obs` / `use_command_obs` | Acceptance / FullTrain 开 | 等基线收敛后再开（+14 维） |

`HierarchyTrainStage1` 故意 **不** 扩展 obs，与 `HierarchySelfplay` 同维，便于 checkpoint 迁移。

### 3.5 射击探索：MAPPO 曾缺多智能体先验

1v1 射击可用 `--use-prior`（Beta 先验，见 [parameterized_shooting.md](./parameterized_shooting.md)）；5v5 MAPPO 需 `--use-prior --team-size 5`（见 `algorithms/utils/shoot_prior.py`）。  
验收不要求此项；**训练强烈建议开启**，否则 5v5 射击从零探索极难。

---

## 4. 配置对照：验收 vs 训练

| 用途 | 推荐 yaml | 子系统 | blender | auto command | 扩展 obs | 典型命令 |
|------|-----------|--------|---------|--------------|----------|----------|
| 投标 / 演示 / 回归 | `5v5/ShootMissile/HierarchyAcceptance` | 全开 | 0.4 | true | 全开 | demo / benchmark |
| RL Stage 0 基线 | `5v5/ShootMissile/HierarchySelfplay` | 全关 | — | — | 无 | `scripts/train_5v5_stage0.sh` |
| RL Stage 1 | `5v5/ShootMissile/HierarchyTrainStage1` | 感知/通信/编队开 | **关** | **关** | 无 | `scripts/train_5v5_stage1.sh` |
| RL Stage 2 | `5v5/ShootMissile/HierarchyTrain` | 指挥开 | 0.2 | true + `enable_rl_shoot_with_auto_command` | 无 | `scripts/train_5v5_stage2.sh` |
| RL Stage 3（可选） | `5v5/ShootMissile/HierarchyFullTrain` | + E1/E2 | 0.2–0.4 | 同上 | +14 | 需 `--shoot-prior-extra-obs-dim 14` |

**切勿**用 `HierarchyAcceptance` 作为首次长训配置。

---

## 5. 推荐训练路径（课程学习）

```text
Stage 0  HierarchySelfplay      子系统关     学会基本空战（机动 + 射击 + 躲弹）
   ↓ 加载 checkpoint
Stage 1  HierarchyTrainStage1   RL 全权     子系统在 sim 中运行，但不抢控制权
   ↓
Stage 2  HierarchyTrain          轻 blender   逐步引入指挥与混合控制
   ↓
Stage 3  HierarchyFullTrain     扩展 obs     与 Acceptance 观测对齐（可选）
```

每阶段关注：

- SwanLab / eval：`eval_average_episode_rewards` 是否上升后平台
- eval trace：击杀数、存活率、导弹命中率
- 是否「假收敛」：reward 涨但击杀主要来自 `auto_command_execution` 而非 RL 射击

---

## 6. 常见误解

| 误解 | 实际情况 |
|------|----------|
| 「子系统越多，RL 越强」 | 规则系统会代劳决策，RL 可学空间变小 |
| 「Acceptance 能跑通就能直接训」 | Acceptance 验的是仿真正确性，不是 RL 可学性 |
| 「验收通过 = 能训出好模型」 | 交付清单中训练仅要求 CLI 冒烟 |
| 「指挥 / 评估 obs 开了 RL 就会用」 | 无对应 reward 或行为约束时，网络常忽略这些维 |
| 「5v5 和 2v2 只是规模变大」 | 自博弈非平稳性、射击探索、信用分配难度显著上升 |

---

## 7. 若未来要让 RL「真正利用」子系统

详见 **[rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md)**（v0.1 草案：6 Phase 课程、reward 对齐、obs 扩展加载、backlog）。

概要：

1. **奖励对齐**：任务完成度、编队偏差、态势利用等进入 reward 或 potential-based shaping  
2. **课程**：先 `use_command_obs: false` 训飞控，再开 obs + 轻 reward  
3. **控制权 schedule**：`action_high_level_weight` 从 0 随训练步数递增  
4. **明确分工**：哪些行为必须 RL 学、哪些保留规则（避免与 `should_allow_rl_shoot` 冲突）  
5. **benchmark 契约**：改 obs 维时同步更新 [maintenance_runbook.md](./maintenance_runbook.md) 红线

---

## 8. 文档索引

| 类型 | 文件 |
|------|------|
| 验收总册 | [simulation_acceptance_report.md](./simulation_acceptance_report.md) |
| 交付冻结 | [delivery_closure.md](./delivery_closure.md) |
| 子系统 yaml 速查 | [subsystem_config_cheatsheet.md](./subsystem_config_cheatsheet.md) |
| 训练 / 开发 | [feature_development_guide.md](./feature_development_guide.md) |
| **RL+子系统收敛草案** | [rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md) |
| 射击先验原理 | [parameterized_shooting.md](./parameterized_shooting.md) |
| Stage 训练脚本 | `scripts/train_5v5_stage0.sh` ~ `stage2.sh` |

---

## 9. 摘要

- **子系统**：为仿真平台能力验收与演示而设计，成功标准是「系统行为正确、可测、可导出」。  
- **RL 训练**：为策略优化而设计，成功标准是「reward / 胜率可重复地改善」。  
- 二者共用同一 JSBSim 环境，但 **默认配置偏向验收**；训练时必须用 **分阶段 yaml + 射击先验 + 减弱规则抢权**，否则容易出现「demo 好看、曲线不涨」的假象。
