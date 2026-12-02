# 追踪 / 协同博弈专用 RL 训练计划

| 项目 | 内容 |
|------|------|
| **文档版本** | v0.1-plan |
| **状态** | 计划文档，**尚未实现** |
| **上级文档** | [mission_rl_training_master_plan.md](./mission_rl_training_master_plan.md) |
| **目标** | 训出 **发现目标 → 稳定跟踪 → 占位/协同压制 →（可选）交战** 行为，对齐 `track_strike` preset |
| **验收 yaml 模板** | `envs/JSBSim/configs/5v5/NoWeapon/ClusterStrike_*.yaml` |
| **前置** | 建议 **Recon G0/R1 完成**（共享 `TrackMaintainReward` 与 track 质量逻辑） |

---

## 0. 与侦察 / 空战的区别

| | 协同侦察 | 追踪博弈（本计划） | 默认空战 Shoot |
|--|----------|-------------------|----------------|
| 核心 | 搜索覆盖 + 发现 | **相对运动跟踪 + 协同占位** | 击毁 + 态势 |
| 对手 | passive / 弱机动 | **机动目标或弱对抗 AI** | 全对抗 selfplay |
| 成功 | track ≥ N 步 | track 质量 + 编队位 + BDA 代理 | 击落 |
| 武器 | NoWeapon 优先 | Stage1 NoWeapon → Stage2 有限 Shoot | 导弹全开 |

---

## 1. 成功标准

### 1.1 任务级指标

| 指标 | 定义 |
|------|------|
| **track 质量均值** | fused track quality 时间积分 |
| **lock 持续时间** | 连续满足 TA/AO/距离 阈值的步数（可复用 Shoot 任务 `lock_duration` 思路） |
| **协同占位分** | 多机对同一目标的角度/距离分布（类似 marl `r_coop` 语义，JSBSim 版） |
| **目标分配率** | `assigned_target_id` 与真实威胁一致比例（开 command 后） |
| **BDA 代理** | 目标态势恶化 / 被迫机动 /（后期）击毁 |

### 1.2 训练通过线（草案）

| 阶段 | 通过 |
|------|------|
| TS0 | `TrackStrikeTracker` 冒烟 + CSV |
| TS1 2v1 NoWeapon | lock 成功率 ≥ 40% vs 随机 |
| TS2 2v2 / 4v2 | 协同占位指标优于单智能体基线 |
| TS3 + Shoot | 在 `enable_rl_shoot_with_auto_command` 下 RL 射击权不空白 |

---

## 2. 架构

```text
ClusterStrikeTrain.yaml
  task: hierarchical_multiplecombat_track_strike
  cluster_preset: track_strike
  flight_mode: rl
        ↓
TrackStrikeTracker（ENGAGE 阶段逻辑 + lock 统计）
  + TrackMaintainReward（复用 recon）
  + RelativeGeometryReward（TA/AO/距离 shaping）
  + CoopEncirclementReward（多机角度分布）
  + TaskAlignmentReward（P1，对齐 command obs）
        ↓
MAPPO；对手：scripted → baseline → selfplay（后期）
        ↓
reports/track_strike/
```

---

## 3. 分阶段计划

### Phase TS0 — 度量（2–3 天）

| 项 | 动作 |
|----|------|
| Tracker | `TrackStrikeTracker`：读 situation + fused tracks + `get_AO_TA_R` |
| 阶段 | 对齐 `phase_machine`：PATROL→DETECT→ENGAGE→RTB（指标用，训练不强制逐步） |
| 场景 | 复制 `ClusterStrike_Closed.yaml` → `2v1/NoWeapon/TrackStrikeBaseline.yaml` |
| 输出 | `info["mission_metrics"]["track_strike"]` |

### Phase TS1 — Task + Reward（3–5 天）

**新增文件**：

- `envs/JSBSim/tasks/track_strike_task.py`
- `envs/JSBSim/reward_functions/relative_geometry_reward.py`
- `envs/JSBSim/reward_functions/coop_encirclement_reward.py`
- `envs/JSBSim/termination_conditions/track_strike_success.py`

**yaml 段（草案）**：

```yaml
task: hierarchical_multiplecombat_track_strike
cluster_preset: track_strike
RelativeGeometryReward_scale: 0.08
CoopEncirclementReward_scale: 0.05
TrackMaintainReward_min_quality: 0.65
min_lock_steps: 50
enable_event_driven_reward: false   # TS1 关闭击毁主导
```

### Phase TS2 — 训练（1–2 周）

| 想定 | 说明 |
|------|------|
| `2v1/NoWeapon/TrackStrikeTrain.yaml` | 2 红 vs 1 机动蓝 |
| `2v2/NoWeapon/TrackStrikeTrain.yaml` | 双机协同 |
| `4v2/ShootMissile/TrackStrikeTrainStage2.yaml` | 后期加射击，见 [rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md) 控制权表 |

**对手课程**：passive → `ManeuverAgent` baseline → selfplay pool。

**脚本**：`scripts/train_track_strike_2v1.sh`、`train_track_strike_selfplay.sh`

### Phase TS3 — 指挥协同（可选，1 周）

- 打开 `enable_command_decision` + `use_command_obs`
- 实现 `TaskAlignmentReward`（[rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md) §3.2 P0）
- `enable_auto_command_execution: false` 或 `enable_rl_shoot_with_auto_command: true`

### Phase TS4 — Eval + Web

- eval 列：lock 时长、占位分、BDA 代理
- Web preset `track_strike` 加载 checkpoint

---

## 4. 代码清单

- [ ] `systems/mission/track_strike_tracker.py`
- [ ] `tasks/track_strike_task.py`
- [ ] `reward_functions/relative_geometry_reward.py`
- [ ] `reward_functions/coop_encirclement_reward.py`
- [ ] `configs/2v1/NoWeapon/TrackStrikeTrain.yaml`
- [ ] `tests/test_track_strike_tracker.py`
- [ ] `scripts/train_track_strike_2v1.sh`

---

## 5. 风险

| 风险 | 缓解 |
|------|------|
| 与 Shoot 空战 reward 冲突 | 独立 task；TS1 不用 EventDriven |
| selfplay 不收敛 | 先 scripted 对手；再 pool |
| command 抢射击权 | 见 acceptance 文档 §3.1 |

---

## 6. 变更记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v0.1-plan | 2026-06-25 | 初版 |
