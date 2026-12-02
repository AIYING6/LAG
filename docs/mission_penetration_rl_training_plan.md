# 突防专用 RL 训练计划

| 项目 | 内容 |
|------|------|
| **文档版本** | v0.2-plan |
| **状态** | 计划文档，**尚未实现** |
| **上级文档** | [mission_rl_training_master_plan.md](./mission_rl_training_master_plan.md) |
| **目标** | 训出 **穿透威胁走廊、生存到达目标区、可选编队协同突防** 行为 |
| **preset** | `penetration`（**需在 `ClusterPreset` 枚举与 Web 下拉中新增**） |
| **前置** | 建议 **Avoidance AV1+**（共享 path/threat/clearance 模块） |

---

## 0. 任务语义

| 维度 | 说明 |
|------|------|
| **突防** | 从入口区穿越防空/威胁带，到达 HVT 或终点区域 |
| **成功** | 指定 agent/编队 **存活 + 进入 goal 区 + 威胁暴露低于阈值** |
| **失败** | 被击落、超时、暴露超限、未到达 |
| **与避障** | 避障强调全程安全；突防允许 **有限暴露** 换 **进度**（multi-objective） |

当前仓库 **无** `ClusterPenetration_*.yaml`；本计划包含想定模板设计。

---

## 1. 成功标准

| 指标 | 定义 |
|------|------|
| **penetration_progress** | 沿突防走廊的投影进度 0–1 |
| **survival_rate** | 存活过线比例 |
| **time_to_goal** | 首架到达 goal 区时间 |
| **cumulative_exposure** | 威胁区累计暴露 |
| **detection_risk_proxy** | 被 track/锁定事件次数（来自 perception） |

| 阶段 | 通过 |
|------|------|
| PN0 | PenetrationTracker + 想定 yaml 冒烟 |
| PN1 | 1v0 突防：成功率 ≥ 50% |
| PN2 | 4v0 编队突防：≥3/4 到达 |

---

## 2. 架构

```text
ClusterPenetrationTrain.yaml（新建）
  cluster_preset: penetration
  enable_path_planning: true
  path_planning_mode: threat_avoidance
  flight_mode: rl
        ↓
PenetrationTracker（progress、exposure、goal reach）
  + PenetrationProgressReward
  + SurvivalReward（稀疏：到达终点）
  + ExposureBudgetPenalty（软约束暴露上限）
  + FormationKeepingReward（编队突防）
        ↓
MAPPO；威胁圈静态 → 动态 SAM（后期）
        ↓
reports/penetration/
```

---

## 3. 想定模板（草案）

路径：`envs/JSBSim/configs/2v0/NoWeapon/PenetrationTrain.yaml`

```yaml
task: hierarchical_multiplecombat_penetration
enable_cluster_control: true
cluster_preset: penetration
cluster_decision_mode: software_closed
flight_mode: rl
enable_auto_command_execution: false
enable_path_planning: true
path_planning_mode: threat_avoidance

# 突防专用段（待 scenario_loader 支持）
penetration:
  entry_corridor: { lat: 60.0, lon: 120.0, width_m: 20000 }
  goal_region: { lat: 60.15, lon: 120.2, radius_m: 25000 }
  threat_belts: [
    { center: [120.08, 60.06, 0], radius_m: 18000, lethality: 0.3 },
  ]
  max_exposure_s: 120
  min_survivors: 1
```

**枚举扩展**：

- `envs/JSBSim/systems/cluster/types.py` — `PENETRATION = "penetration"`
- `clustercontrol/clustercontrol/types.py` — 同步
- `ClusterCommandPage.tsx` — 下拉增加「突防」

---

## 4. 分阶段计划

### Phase PN0 — 想定 + 度量（3–5 天）

| 项 | 动作 |
|----|------|
| 配置 | `penetration` 段解析（`scenario_loader` 或 `combat_config`） |
| Tracker | `PenetrationTracker` |
| 可视化 | battlefield info 输出 entry/goal/threat（Web 后期画） |
| 测试 | 固定航迹 scripted agent 验证 progress 单调 |

### Phase PN1 — Task + Reward（3–5 天）

- `tasks/penetration_task.py`
- `reward_functions/penetration_progress_reward.py`
- `reward_functions/exposure_budget_penalty.py`
- `termination_conditions/penetration_success.py`

### Phase PN2 — 训练（1–2 周）

**按课程版本串行推进**（见 §5），每版本 **独立 checkpoint 目录**；下一版本可 `--model-dir` warm start，**不保证**免训。

| 想定 | 说明 |
|------|------|
| `1v0/NoWeapon/PenetrationTrain_v1.yaml` | 单机突防 baseline |
| `4v0/NoWeapon/PenetrationTrain_v2.yaml` | 编队保持 + 突防 |
| 后期 | 弱对抗：蓝方 patrol intercept（scripted，非 full selfplay） |

**脚本**：`scripts/train_penetration_1v0.sh`、`train_penetration_4v0.sh`

### Phase PN3 — 与 Strike 衔接（可选）

- 突防成功后进入 **Track Strike** 子阶段（phase_machine：DETECT→ENGAGE）
- 联合 yaml 仅用于 **demo**；训练仍 **分任务分 checkpoint**

---

## 5. 课程版本与训练分布（防需求反复）

### 5.1 版本路线图

```text
PenetrationTrain_v1.0  单机，静态威胁，威胁位置每局随机（训练分布内）
        ↓ warm start 可选
PenetrationTrain_v2.0  编队突防，静态威胁，+ FormationKeepingReward
        ↓ warm start 可选
PenetrationTrain_v3.0  动态威胁（慢速），单机或编队（与 v2 分支）
        ↓
PenetrationTrain_v3.1  动态威胁加速 / 多威胁圈（minor：同 v3 分布扩展）
```

| 版本 | yaml（计划路径） | 成功判据 | 威胁 | 编队 | 旧版 checkpoint |
|------|------------------|----------|------|------|-----------------|
| **v1.0** | `1v0/.../PenetrationTrain_v1.yaml` | 单机存活进 goal | 静态，**每局随机位置** | 无 | — |
| **v2.0** | `4v0/.../PenetrationTrain_v2.yaml` | ≥3/4 进 goal + 队形约束 | 同 v1 | **有** | v1 → **fine-tune** |
| **v3.0** | `.../PenetrationTrain_v3.yaml` | 同 v2 或 v1 | **动态（训练内可见）** | 可选 | v2 → **fine-tune**；v1 直接上 v3 **不推荐** |
| **v3.1** | 参数 tuning | 同 v3 | 更快/更多威胁 | 同 v3 | v3 **续训** |

### 5.2 典型变更判定（突防专用）

#### 案例 A：静态随机威胁 → 动态威胁区

| 问题 | 答案 |
|------|------|
| 训练时威胁是否移动？ | v1/v2 **否**；v3 **是** |
| 旧 v1 模型能否用于 v3 demo？ | 可 **试跑**；预期路径次优、暴露偏高 |
| 是否必须重训？ | **建议** v2→v3 fine-tune 或 v3 新训；**不**假设 v1 直接可用 |
| 若 demo 先上动态、训练仍静态？ | **分布偏移** → 仅适合 rule/验收，**不适合**宣称 RL 已学会动态突防 |

yaml 差异（草案）：

```yaml
# v1 / v2
penetration:
  threat_belts: [{ ..., mobility: static, randomize_center_each_episode: true }]

# v3
penetration:
  threat_belts: [{ ..., mobility: linear, speed_mps: 50, randomize_center_each_episode: true }]
```

#### 案例 B：单机到终点 → 编队保持到终点

| 问题 | 答案 |
|------|------|
| 是否同一任务？ | **相关但不同**（v1 vs v2） |
| v1 模型在 v2 表现？ | 易 **各飞各的**、队形散 |
| 推荐做法 | 新 yaml `PenetrationTrain_v2.yaml`；`enable_formation_keeping_reward: true`；从 v1 **fine-tune** |
| 能否不训只用规则编队？ | 验收 demo 可以（formation 子系统 + rule）；**RL 训练线**仍应单独 v2 |

#### 案例 C：仅增加「威胁每局随机位置」（v1 已包含）

| 问题 | 答案 |
|------|------|
| 要重训吗？ | **不要**（已在训练分布内） |
| 要做什么？ | eval 集上复测成功率；记录 seed |

### 5.3 突防需求变更检查表

相对 **当前已发布 checkpoint 的 yaml 版本**填写（通用表见 Master Plan §8.2）：

| 变更 | v1→v2 | v2→v3 | 动作 |
|------|-------|-------|------|
| 加编队成功条件 | ✓ | — | 新训 v2 或 v1 fine-tune |
| 威胁改为动态 | — | ✓ | v2 fine-tune 或 v3 新训 |
| 威胁随机位置（原先固定） | ✓ | ✓ | 升 minor 或续训 |
| 4 机改 8 机 | ✓ | ✓ | **新规模新训** |
| 加 `use_formation_obs` | ✓ | — | obs 扩展 + fine-tune |
| 仅改 Web 地图显示 | — | — | 不影响模型 |

**实施时**：在 `best_model_info.json` 写入：

```json
{
  "mission": "penetration",
  "train_yaml": "1v0/NoWeapon/PenetrationTrain_v1.yaml",
  "train_yaml_version": "v1.0",
  "compatible_eval_yaml": ["1v0/NoWeapon/PenetrationTrain_v1.yaml"],
  "warm_start_for": ["PenetrationTrain_v2.yaml"]
}
```

---

## 6. 代码清单

- [ ] `ClusterPreset.PENETRATION` 枚举
- [ ] `configs/5v5/NoWeapon/ClusterPenetration_Closed.yaml`（验收）
- [ ] `configs/2v0/NoWeapon/PenetrationTrain.yaml`（训练）
- [ ] `systems/mission/penetration_tracker.py`
- [ ] `tasks/penetration_task.py`
- [ ] reward / termination 模块
- [ ] `clustercontrol/coordinator.py` — penetration 分支 metrics
- [ ] `tests/test_penetration_tracker.py`

---

## 7. 风险

| 风险 | 缓解 |
|------|------|
| 想定字段新增量大 | PN0 只做 1 条走廊 + 1 威胁圈 |
| 与空战混淆 | 独立 task；无击毁 reward（PN1） |
| 暴露 vs 进度 tradeoff 难学 | ExposureBudget 软惩罚 + curriculum 放宽 |
| 需求中途改动态/编队 | 按 §5 升版本；**禁止** 不换 yaml 不换 checkpoint 目录 |

---

## 8. 变更记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v0.1-plan | 2026-06-25 | 初版 |
| v0.2-plan | 2026-06-25 | 新增 §5 课程版本、典型变更案例、突防需求变更检查表 |
