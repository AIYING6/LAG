# LAG 仿真后端交付收尾清单

| 项目 | 内容 |
|------|------|
| **收尾日期** | 2026-06-24 |
| **决策** | 仿真后端按当前能力冻结，**不继续 Phase 2 集群编排 / Web / 阶段 6** |
| **权威验收** | [simulation_acceptance_report.md](./simulation_acceptance_report.md)（总册） |
| **日常维护** | [maintenance_runbook.md](./maintenance_runbook.md) |

---

## 1. 交付范围（已包含）

### 1.1 仿真内核与子系统

| 域 | 阶段 | 验收文档 | 演示 |
|----|------|----------|------|
| 调度 / 配置 / 武器 | 1–3 | 总册 §4.1 | — |
| 感知（雷达/融合/测量） | 4 | [perception_acceptance_report.md](./perception_acceptance_report.md) | — |
| 通信（2km/mesh/UDP） | CAC P0–3 | [communication_acceptance_report.md](./communication_acceptance_report.md) | `comm_acceptance_demo.py` |
| 指挥（5v5/task_plan） | CAC P0–3 | [command_acceptance_report.md](./command_acceptance_report.md) | `command_acceptance_demo.py` |
| 编队 / 路径 / 协同 | 5 | 总册 §4.5 | — |
| 评估 E1–E3 | 5f | [assessment_acceptance_report.md](./assessment_acceptance_report.md) | `assessment_acceptance_demo.py` |
| 统一数据面 | 指标 P1 | [cluster_snapshot_schema.md](./cluster_snapshot_schema.md) | UDP 见通信演示 |

### 1.2 工具链

| 用途 | 路径 |
|------|------|
| 三层回归 | `scripts/smoke_regression.ps1` |
| venv / CUDA torch | `scripts/setup_venv.ps1`、`scripts/run_torch.ps1` |
| 批量 benchmark | `scripts/benchmark/run_episodes.py`、`summarize_experiment.py`、`merge_experiments.py` |
| CLI 训练 | `scripts/train/train_jsbsim.py` |
| 依赖清单 | `requirements.txt`、`requirements-train.txt` |
| 配置速查 | [subsystem_config_cheatsheet.md](./subsystem_config_cheatsheet.md) |
| 实验 CSV 契约 | [experiment_data_schema.md](./experiment_data_schema.md) |

**验收收口已移除：** 分层训练导出脚本（`train_heading_export*`、`export_baseline_model.py`）、评估长训脚本（`train_assessment_hierarchy.sh`、`eval_hierarchy_training.py`）、可选特性单测（`test_fuel_termination.py`、`test_formation_reward.py`）、训练曲线绘图（`plot_training_metrics.py`）。

### 1.3 关键验收场景

```text
3v3/NoWeapon/CommAcceptance
3v3/NoWeapon/SensorSelfplay
3v3/NoWeapon/CommandSelfplay
5v5/NoWeapon/CommandAcceptance
3v3/NoWeapon/AssessmentAcceptance
3v3/ShootMissile/AssessmentAcceptance
```

---

## 2. 明确不包含（已冻结）

以下能力在规划文档中有设计，**本阶段不交付、不继续开发**：

| 项 | 规划位置 | 说明 |
|----|----------|------|
| `ClusterCoordinator` 阶段机 | 指标 Phase 2 | 仅 `cluster/snapshot.py` 数据导出 |
| 3 预设任务 × 3 决策模式 | 指标 Phase 2 | 9 格行为矩阵未实现 |
| `flight_mode` RL 双轨演示 | 指标 Phase 3 | CLI 训练仍可用，无专用 cluster 训练场景 |
| Web 前端 / 三维态势 | 指标 Phase 4 / 阶段 6 | — |
| 11v11 场景 | 指标 Phase 2 | 5v5 已验收 |
| CAC 全量战术库 / Ps 威胁包线 | 5f 范围外 | 见评估验收 §6 |
| 实飞外场 | 承诺函 | 非本仓库 |

恢复开发时，建议从 [technical_requirements_implementation_plan.md](./technical_requirements_implementation_plan.md) Phase 2 或 [simulation_rebuild_plan.md](./simulation_rebuild_plan.md) 阶段 6 择一开工。

---

## 3. 收尾验证（已通过）

**环境：** Windows 10；项目 `.venv`；`PYTHONNOUSERSITE=1`

```powershell
# 1) 日常 quick 回归（~15 min）
.\scripts\smoke_regression.ps1

# 2) 子系统专项（~20 min）
.\scripts\smoke_regression.ps1 -Tier subsystems

# 3) 演示冒烟
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --steps 20
python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandAcceptance --steps 20
python scripts/demo/assessment_acceptance_demo.py --steps 20
```

**2026-06-24 quick 回归结果：** 59 passed, 26 skipped（torch 分层用例在 venv 下 skip 为预期行为）。

**发版前（可选）：** `.\scripts\smoke_regression.ps1 -Tier full`（~1 h+）。

---

## 4. 维护红线

改动已交付代码时须遵守 [maintenance_runbook.md](./maintenance_runbook.md) §1：

1. `enable_*` 全关时，`test_jsbsim.py` 与 LAG 基线行为一致  
2. 不改 `info` 键名、`episodes.csv` 列名（benchmark 契约）  
3. 默认不改 obs 维度  

---

## 5. 已知环境事项

| 现象 | 处理 |
|------|------|
| 系统 Python 加载 torch DLL 失败 | 使用 `.venv` + `PYTHONNOUSERSITE=1`；`conftest.py` 已对 OSError 降级为 skip |
| `test_3v3_comm_acceptance_reset_step` | 部分环境因 torch 跳过；非通信逻辑缺陷 |
| JSBSim 首次 import 打印 banner | 正常，测试仍通过 |

---

## 6. 未提交工作区说明

收尾时工作区含评估层（5f）、数据面（P1）、benchmark、维护脚本等待入库文件。建议一次性提交，提交前执行：

```powershell
.\scripts\smoke_regression.ps1 -Tier subsystems
git status
```

**建议提交范围：** `envs/`、`tests/`、`scripts/`、`docs/`、`requirements*.txt`、`pytest.ini`、`.gitignore`  
**勿提交：** `.venv/`、`experiments/`、`runs/`（已在 `.gitignore`）

---

## 7. 文档索引（收尾态）

| 类型 | 文件 |
|------|------|
| **收尾** | 本文 |
| **正式验收** | [项目验收报告.md](./项目验收报告.md) |
| **总验收** | [simulation_acceptance_report.md](./simulation_acceptance_report.md) |
| **分册** | perception / communication / command / assessment `*_acceptance_report.md` |
| **重建计划** | [simulation_rebuild_plan.md](./simulation_rebuild_plan.md)（阶段 1–5 + 5f ✅；5e P2+ 冻结） |
| **指标计划** | [technical_requirements_implementation_plan.md](./technical_requirements_implementation_plan.md)（P1 ✅；P2+ 冻结） |
| **维护** | [maintenance_runbook.md](./maintenance_runbook.md) |
| **RL vs 子系统** | [rl_training_vs_subsystem_acceptance.md](./rl_training_vs_subsystem_acceptance.md) |
| **RL+子系统收敛草案** | [rl_subsystem_integration_plan.md](./rl_subsystem_integration_plan.md) |

---

## 8. 签字（模板）

| 角色 | 姓名 | 日期 | 意见 |
|------|------|------|------|
| 仿真开发 | | | □ 同意冻结交付 |
| 测试 | | | □ quick 回归已绿 |
| 项目负责人 | | | □ 同意不再扩展范围 |

**备注：** 本清单标志 LAG 仓库仿真后端阶段性收工；前端、集群编排、实飞为独立后续项目。
