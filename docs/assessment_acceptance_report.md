# LAG 评估层仿真验收报告

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **验收日期** | 2026-06-24 |
| **验收范围** | E1 威胁评估 + E2 战场评估 + E3 作战效能 |
| **验收场景** | `3v3/NoWeapon/AssessmentAcceptance`（结构验收）；`3v3/ShootMissile/AssessmentAcceptance`（武器效能） |
| **参考计划** | [simulation_rebuild_plan.md](./simulation_rebuild_plan.md) 阶段 5f |
| **对标依据** | CAC `battlefield_assessment.py` / `combat_effectiveness.py` 子集 |

---

## 1. 验收结论

**仿真后端阶段验收通过。**

LAG 仓库内评估层（威胁 / 战场 / 效能）已完成 E1–E3 交付，单元/集成测试 **18 passed**（专项），与指挥/感知回归合计 **221+ passed**。交互演示与 benchmark 脚本可正常运行。

| 验收层级 | 结论 |
|----------|------|
| E1 威胁评估 | **通过** |
| E2 战场评估 | **通过** |
| E3 作战效能 | **通过** |
| 指挥联动（战场 → RTB/交战） | **通过** |
| benchmark CSV 指标导出 | **通过** |
| CAC 全量 parity（Ps / 威胁包线 / 战术库） | **不纳入**，见 §6 |

---

## 2. 验收范围

### 2.1 纳入本次验收

- **E1 威胁评估**：距离 / 角度 / 接近率 / 武器 / 能量加权；`info["situation"][uid]` 增强 `threat_score`、`top_threats`、`imminent_threat`
- **E2 战场评估**：兵力对比、战术位置、综合得分、推荐阶段、趋势；`info["battlefield"]` 按队色输出
- **E3 作战效能**：EventBus 驱动导弹/探测/杀伤统计；`info["effectiveness"]` 含 agent / team / summary
- **AssessmentCoordinator**：感知步后统一调度威胁 + 战场
- **指挥联动**：`command_use_battlefield_assessment` 读取战场得分影响 RTB / 交战
- **验收场景、演示脚本、benchmark 指标列、自动化测试**

### 2.2 不纳入本次验收

- CAC 全量 `tactics/` 迁移
- Ps / 威胁包线 / 环境因子 / 编队威胁 / 机动 G 载荷
- 传感器门控威胁（当前基于 ground truth + 感知态势）
- 前端评估面板 UI
- 实飞效能评估报告

---

## 3. 交付物清单

### 3.1 核心代码

| 模块 | 路径 | 说明 |
|------|------|------|
| 威胁评估 | `envs/JSBSim/systems/assessment/threat.py` | 加权威胁得分与等级 |
| 战场评估 | `envs/JSBSim/systems/assessment/battlefield.py` | 兵力 / 位置 / 阶段推荐 |
| 评估协调 | `envs/JSBSim/systems/assessment/coordinator.py` | E1 + E2 统一输出 |
| 效能记录 | `envs/JSBSim/systems/effectiveness/records.py` | Agent / Team 统计结构 |
| 效能跟踪 | `envs/JSBSim/systems/effectiveness/tracker.py` | EventBus 消费与汇总 |
| 调度集成 | `envs/JSBSim/core/scheduler.py` | 感知后运行 assessment |
| 步末效能 | `envs/JSBSim/envs/env_base.py` | `_apply_effectiveness_tracking` |
| 指挥读取 | `envs/JSBSim/systems/command/decision.py` | 战场得分 → 决策上下文 |

### 3.2 配置与场景

| 文件 | 说明 |
|------|------|
| `envs/JSBSim/system_configs/combat_config.py` | `enable_threat_assessment` / `enable_battlefield_assessment` / `enable_effectiveness_eval` 等 |
| `envs/JSBSim/configs/3v3/NoWeapon/AssessmentAcceptance.yaml` | 无武器结构验收（威胁/战场/SA） |
| `envs/JSBSim/configs/3v3/ShootMissile/AssessmentAcceptance.yaml` | 带武器效能验收 |

### 3.3 演示与 benchmark

| 文件 | 说明 |
|------|------|
| `scripts/demo/assessment_acceptance_demo.py` | 交互打印 threat / battlefield / effectiveness |
| `scripts/benchmark/run_episodes.py` | 批量 episode → `episodes.csv` |
| `scripts/benchmark/metrics.py` | 提取 battlefield / effectiveness 列 |
| `scripts/benchmark/summarize_experiment.py` | 聚合 mean/std |

### 3.4 测试

| 文件 | 说明 |
|------|------|
| `tests/test_threat_assessment.py` | E1 单元测试 |
| `tests/test_battlefield_assessment.py` | E2 单元测试 |
| `tests/test_combat_effectiveness.py` | E3 单元测试 |
| `tests/test_assessment_integration.py` | 验收场景 reset/step |
| `tests/test_benchmark_metrics.py` | benchmark 行字段与 max_steps 效能 |

---

## 4. 功能验收对照

### 4.1 E1 — 威胁评估

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 1.1 | 近距离高威胁 | 敌机接近时 threat_score 升高 | **通过** | `test_close_head_on_threat_scores_higher_than_distant_target` |
| 1.2 | 导弹威胁 | 来袭导弹 → imminent | **通过** | `test_incoming_missile_marks_imminent_threat` |
| 1.3 | top_threats 排序 | 限制前 5 | **通过** | `test_sorted_threats_limits_to_five` |
| 1.4 | 默认关闭 | `enable_threat_assessment=false` | **通过** | `test_disabled_by_default` |
| 1.5 | 场景集成 | step 后 situation 含 threat 字段 | **通过** | `test_3v3_assessment_acceptance_reset_step` |

### 4.2 E2 — 战场评估

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 2.1 | 兵力对比 | numerical_ratio 正确 | **通过** | `test_numerical_superiority_scores_positive` |
| 2.2 | 防御阶段 | 来袭导弹 → defensive | **通过** | `test_incoming_missile_recommends_defensive` |
| 2.3 | 趋势 | 历史窗口内 score 变化 | **通过** | `test_trend_improves_after_score_increase` |
| 2.4 | 队色输出 | Red/Blue + leader 镜像 | **通过** | `test_writes_team_and_leader_battlefield_blocks` |
| 2.5 | 指挥联动 | 劣势 → RTB | **通过** | `test_withdrawal_phase_triggers_rtb_when_enabled` |

### 4 or 4.3 E3 — 作战效能

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 3.1 | 导弹事件 | LAUNCHED / HIT / MISS 计数 | **通过** | `test_missile_events_update_hit_and_exchange_ratio` |
| 3.2 | 首发命中 | first_shot_hit 逻辑 | **通过** | `test_first_shot_miss_does_not_count_as_first_shot_hit` |
| 3.3 | 探测计数 | TARGET_DETECTED 事件 | **通过** | `test_target_detected_increments_detection_count` |
| 3.4 | 步末报告 | max_steps 触发效能汇总 | **通过** | `test_effectiveness_reported_at_max_steps_without_death` |
| 3.5 | 默认关闭 | 基线场景无 effectiveness | **通过** | `test_assessment_disabled_on_baseline_command_selfplay` |

---

## 5. 测试执行记录

**执行环境：** Windows 10；Python 3.11；项目根 `D:\Code\RL\LAG-master`

**执行命令：**

```powershell
pytest tests/test_threat_assessment.py `
       tests/test_battlefield_assessment.py `
       tests/test_combat_effectiveness.py `
       tests/test_assessment_integration.py `
       tests/test_benchmark_metrics.py -q
```

**演示：**

```powershell
python scripts/demo/assessment_acceptance_demo.py --steps 50
python scripts/demo/assessment_acceptance_demo.py --scenario 3v3/ShootMissile/AssessmentAcceptance --steps 100
```

**Benchmark：**

```powershell
python scripts/benchmark/run_episodes.py `
  --experiment-id assessment_smoke `
  --scenario 3v3/NoWeapon/AssessmentAcceptance `
  --seeds 0 --episodes 2 --max-steps 20
```

---

## 6. 数据接口摘要

| 键 | 内容 |
|----|------|
| `situation[uid].threat_score` | 0–1 加权威胁得分 |
| `situation[uid].threat_level` | `ThreatLevel` 枚举字符串 |
| `situation[uid].top_threats` | 前 N 威胁目标列表 |
| `situation[uid].imminent_threat` | 是否迫在眉睫 |
| `battlefield[Red\|Blue]` | overall_score / advantage / recommended_phase / trend / force |
| `effectiveness.summary` | missiles_fired / missile_efficiency / mission_outcome 等 |
| `effectiveness.teams[color]` | kills / losses / avg_sa / surviving_agents |
| `effectiveness.agents[uid]` | 单机导弹与命中统计 |

### 主要配置键

| 键 | 默认值 | 用途 |
|----|--------|------|
| `enable_threat_assessment` | false | E1 总开关 |
| `enable_battlefield_assessment` | false | E2 总开关 |
| `enable_effectiveness_eval` | false | E3 总开关 |
| `command_use_battlefield_assessment` | false | 指挥读取战场得分 |
| `effectiveness_report_interval` | 0 | 0=仅 episode 结束；N=每 N 步报告 |
| `effectiveness_track_sa` | false | 从 situation 汇总 avg_sa |

**默认全部 false**，不影响 LAG 基线行为。

---

## 7. 已知限制与后续（P2）

| 项 | 说明 |
|----|------|
| 威胁数据源 | 当前混合 ground truth 与感知态势，未完全传感器门控 |
| CAC parity | 无 Ps、威胁包线、环境因子、formation threat |
| NoWeapon 验收 | 导弹/杀伤指标为 0 属预期；武器指标见 ShootMissile 场景 |
| 随机策略 benchmark | random/zero 动作下杀伤率无参考意义，仅验证指标管道 |

---

## 8. 签收

| 角色 | 签字 | 日期 |
|------|------|------|
| 开发 | — | 2026-06-24 |
| 测试 | — | 2026-06-24 |
| 产品/甲方 | — | 待填 |
