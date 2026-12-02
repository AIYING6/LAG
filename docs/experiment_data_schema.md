# 实验数据规格（episodes.csv）

本文档定义 `scripts/benchmark/` 工具链输出的论文实验数据格式。

## 工具链

| 脚本 | 作用 |
|------|------|
| `run_episodes.py` | 批量跑局 → `episodes.csv` + `config.json` |
| `summarize_experiment.py` | 聚合 mean±std → `summary.csv` |
| `merge_experiments.py` | 合并多组实验的 `episodes.csv` |
| `--save-final-info` | 末步 info JSON |
| `--save-steps` | 写 `steps.csv`（步级子系统指标） |
| `--save-events` | 写 `events.csv`（离散事件流） |
| `--save-messages` | 写 `messages.csv`（通信消息，隐含 `--save-events`） |
| `--step-log-interval` | steps 采样间隔（默认 1） |

## 目录结构

```text
experiments/
  exp001_rule_baseline/
    config.json
    episodes.csv
    summary.csv
    seeds/seed0/episodes.csv
    seeds/seed0/final_info/episode_0000.json   # --save-final-info
```

## 快速开始

```bash
# 1) 规则基线（yaml: enable_action_blender: false）
python scripts/benchmark/run_episodes.py \
  --experiment-id exp001_rule \
  --method rule_only \
  --scenario 3v3/NoWeapon/AssessmentAcceptance \
  --seeds 0-4 --episodes 50 --action-policy random

# 2) RL 策略评测（需先训练得到 actor_latest.pt）
python scripts/benchmark/run_episodes.py \
  --experiment-id exp002_rl_blend \
  --method rl_blend \
  --scenario 3v3/ShootMissile/CommandSelfplay \
  --action-policy neural \
  --model-dir scripts/results/.../run1 \
  --algorithm mappo --use-prior \
  --seeds 0-4 --episodes 50

# 3) 汇总
python scripts/benchmark/summarize_experiment.py \
  --experiment-dir experiments/exp001_rule

# 4) 合并消融实验
python scripts/benchmark/merge_experiments.py \
  experiments/exp001_rule experiments/exp001_wo_comm \
  --output experiments/ablation_merged/episodes.csv
```

**推荐 yaml（评估场景）：**

```yaml
enable_effectiveness_eval: true
effectiveness_report_interval: 1
enable_battlefield_assessment: true
enable_threat_assessment: true
```

参考场景：`3v3/NoWeapon/AssessmentAcceptance`、`3v3/ShootMissile/AssessmentAcceptance`

---

## episodes.csv 字段（55 列）

### 标识与配置

| 列名 | 说明 |
|------|------|
| `experiment_id` | 实验 ID |
| `method` | 对比组名（rule_only / rl_blend_0.4 / w/o_comm） |
| `scenario` | yaml 路径 |
| `seed` / `episode` | 随机种子与局序号 |
| `action_policy` | random / zero / neural |
| `model_dir` | checkpoint 目录（neural 时） |

### 局级结果

| 列名 | 来源 | 论文用途 |
|------|------|----------|
| `episode_steps` | `info.current_step` | 局长度 |
| `wall_time_s` | 脚本计时 | 耗时 |
| `steps_per_second` | steps / wall_time | 仿真性能 |
| `terminated_early` | done 触发 | 0/1 |
| `termination_reason` | `info.termination_reason` | 终止原因 |
| `total_reward_ego` / `total_reward_enm` | 逐步累加 reward | 主指标 |

### 战损与武器

| 列名 | 来源 |
|------|------|
| `red/blue_surviving`, `kills`, `losses` | `effectiveness.teams` |
| `missiles_fired/hit`, `missile_efficiency` | `effectiveness.summary` |
| `first_shot_kill_rate`, `mission_outcome` | `effectiveness.summary` |
| `engagement_event_count` | `effectiveness.summary` |
| `launch_attempts/failures/fail_rate` | `WeaponSystem.last_launch_result` 逐步去重 |
| `launch_out_of_range_count` | 失败码 OUT_OF_RANGE |
| `launch_cooldown_count` | 失败码 COOLDOWN |
| `red/blue_detection_count` | `effectiveness.agents.*.detection_count` |

### 指挥与任务

| 列名 | 来源 |
|------|------|
| `plan_progress_mean/max` | `command_decision.*.execution_metrics` |
| `reposition_count` | 逐步 `command_reposition` 累计 |
| `mean_decision_confidence` | `command_decision.*.confidence` 均值 |
| `engage_step_ratio` | engage/attack 步数占比 |
| `comm_rtb_count` | RTB 消息/事件去重计数 |

### 通信

| 列名 | 来源 |
|------|------|
| `comm_link_up_ratio` | `comm_network` 链路 up 比例（局内均值） |
| `comm_avg_latency_ms` | `comm_network.*.latency_ms` 均值 |
| `track_share_count` | `comm_messages` 中 TRACK_SHARE 条数 |

### 编队

| 列名 | 来源 |
|------|------|
| `formation_spacing_error_mean` | `formation.*.deviation_m` 局内均值 |
| `formation_in_formation_ratio` | `formation.*.in_formation` 局内均值 |
| `formation_event_count` | `formation_events` 累计 |

### 感知与评估

| 列名 | 来源 |
|------|------|
| `mean_track_count` | `unified_picture.*.track_count` 局内均值 |
| `red/blue_battlefield_score` | `battlefield.Red/Blue.overall_score` |
| `red/blue_battlefield_advantage` | `battlefield.*.advantage` |

### 追踪聚合（需 `--save-steps`）

| 列名 | 来源 |
|------|------|
| `mean_threat_score` | 局内 `steps.csv` 威胁均值 |
| `imminent_threat_step_ratio` | 局内存在 imminent 威胁的步占比 |
| `comm_degraded_ratio` | 局内 degraded 链路比例均值 |
| `mesh_reachable_mean` | 局内 mesh 可达数均值 |
| `shared_aircraft_count_mean` | 局内共享航迹数均值 |
| `path_planning_active_ratio` | 局内活跃路径占 agent 比例 |

完整列表见 `scripts/benchmark/metrics.py` → `EPISODE_CSV_FIELDS`。

---

## steps.csv（步级标量，需 `--save-steps`）

每 N 步一行（`--step-log-interval`，默认 1），覆盖感知 / 通信 / 编队 / 指挥 / 路径 / 评估 / 武器 / 奖励。

| 子系统 | 主要列 |
|--------|--------|
| 感知 | `mean_track_count`, `shared_aircraft_count_mean`, `local_contact_count_mean`, `mean_threat_score`, `imminent_threat_count` |
| 通信 | `comm_link_up_ratio`, `comm_degraded_ratio`, `comm_down_ratio`, `comm_avg_latency_ms`, `comm_mesh_size_mean`, `track_share_step`, `comm_message_count` |
| 编队 | `formation_spacing_error_mean`, `formation_in_formation_ratio`, `formation_event_step` |
| 指挥 | `plan_progress_mean`, `mean_decision_confidence`, `engage_flag`, `reposition_step` |
| 路径 | `path_planning_active_count` |
| 评估 | `red/blue_battlefield_score`, `missiles_fired`, `red_surviving` |
| 奖励 | `reward_ego_step`, `reward_ego_cum` |

字段定义：`scripts/benchmark/trace_metrics.py` → `STEP_CSV_FIELDS`。

```bash
python scripts/benchmark/run_episodes.py \
  --experiment-id exp_trace \
  --scenario 3v3/NoWeapon/AssessmentAcceptance \
  --seeds 0 --episodes 2 --action-policy zero \
  --save-steps --save-events --step-log-interval 1
```

---

## events.csv（离散事件流，需 `--save-events`）

每行一个子系统事件，列：`subsystem`, `event_type`, `source_uid`, `target_uid`, `detail`。

| subsystem | 典型 event_type |
|-----------|-----------------|
| `communication` | `TRACK_SHARE`, `RTB_COMMAND`, `LINK_DOWN_RTB`, … |
| `formation` | `LEADER_CHANGED`, `FORMATION_TYPE_CHANGED`, … |
| `command` | `COMMAND_DECISION`, `REPOSITION` |
| `weapon` | `LAUNCH_SUCCESS`, `LAUNCH_FAILURE` |
| `assessment` | `IMMINENT_THREAT` |
| `path_planning` | `PATH_REPLAN_NEEDED` |

---

## messages.csv（通信消息，需 `--save-messages`）

从 `comm_messages` 提取的标准消息行：`msg_type`, `category`, `source_uid`, `dest_uid`, `latency_ms`, …

---

## 输出目录（开启 trace 时）

```text
experiments/exp_trace/
  episodes.csv
  steps.csv          # --save-steps
  events.csv         # --save-events
  messages.csv       # --save-messages
  seeds/seed0/
    episodes.csv
    steps.csv
    events.csv
    messages.csv
    final_info/      # --save-final-info
```

---

## summary.csv

对每个 `method` 计算 `SUMMARY_METRICS` 中各指标的 `*_mean` 和 `*_std`。

---

## RL 训练数据（独立管线）

| 文件 | 内容 |
|------|------|
| `scripts/results/.../metrics.csv` | 全部 `eval/subsystem/*`（**~50+ 键**，覆盖感知/通信/编队/指挥/路径/评估/武器） |
| `scripts/results/.../eval_trace/steps.csv` | 训练 eval 步级子系统指标（`--eval-trace`） |
| `scripts/results/.../eval_trace/events.csv` | 训练 eval 事件流（`--eval-trace`） |
| `scripts/results/.../eval_trace/messages.csv` | 训练 eval 通信消息（`--eval-trace --eval-save-messages`） |
| `actor_latest.pt` | 供 `--action-policy neural` 使用 |

---

## 统计规范

- 每配置：≥5 seeds × ≥50 episodes
- 论文表格：report mean ± std
- 主对比建议列：`red_surviving`, `plan_progress_mean`, `missile_efficiency`, `total_reward_ego`, `comm_link_up_ratio`
