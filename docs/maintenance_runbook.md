# LAG 仿真维护手册

> **范围：** 阶段 1–5 + 5f 已交付子系统的日常维护（**不含**集群编排 `ClusterCoordinator`、11v11、Web 前端）。  
> **权威状态：** 以 [simulation_acceptance_report.md](./simulation_acceptance_report.md) 及各分册验收报告为准；`*_cac_migration_plan.md` 为历史设计参考。  
> **收尾说明：** 项目已冻结扩展开发，见 [delivery_closure.md](./delivery_closure.md)。

---

## 1. 三层回归门禁

在项目根目录执行：

```powershell
# 日常改动后（~15–30 min）
.\scripts\smoke_regression.ps1

# 子系统专项（~20 min）
.\scripts\smoke_regression.ps1 -Tier subsystems

# 发版前全量（~1 h+，排除 torch 集成用例）
.\scripts\smoke_regression.ps1 -Tier full
```

脚本设置 `PYTHONNOUSERSITE=1`，避免 Windows 用户目录下损坏的 torch 污染测试。

**维护红线：**

1. `enable_*` 全关时，`test_jsbsim.py` 行为与 LAG 基线一致  
2. 不改 `info` 键名、`episodes.csv` 列名（benchmark 契约）  
3. 默认不改 obs 维度  

---

## 2. 验收演示（投标 / 联调）

```powershell
# 通信 2 km
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --steps 50

# 指挥 5v5
python scripts/demo/command_acceptance_demo.py --config 5v5/NoWeapon/CommandAcceptance --steps 20

# 评估 E1–E3
python scripts/demo/assessment_acceptance_demo.py --steps 20

# UDP 联调（两终端）
python scripts/demo/comm_udp_listener.py
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --udp --steps 10
```

---

## 3. Benchmark 实验链

```powershell
# 结构验收场景（无武器）
python scripts/benchmark/run_episodes.py `
  --experiment-id smoke_struct `
  --method rule_only `
  --scenario 3v3/NoWeapon/AssessmentAcceptance `
  --seeds 0 --episodes 2 --action-policy zero

# 武器效能场景
python scripts/benchmark/run_episodes.py `
  --experiment-id smoke_weapon `
  --method rule_only `
  --scenario 3v3/ShootMissile/AssessmentAcceptance `
  --seeds 0 --episodes 2 --action-policy zero

# 聚合 summary.csv
python scripts/benchmark/summarize_experiment.py experiments/smoke_struct
```

输出目录 `experiments/` 已加入 `.gitignore`，本地生成即可。

规格见 [experiment_data_schema.md](./experiment_data_schema.md)。

---

## 4. PyTorch / 神经网络评测

**Python 环境（推荐）：**

```powershell
# 一次性：创建 .venv 并安装仿真 + 测试依赖
.\scripts\setup_venv.ps1

# 需要训练 / 分层 ShootMissile / neural benchmark 时追加 torch（CPU 版）
.\scripts\setup_venv.ps1 -Train

.\.venv\Scripts\Activate.ps1
.\scripts\smoke_regression.ps1
```

依赖清单：`requirements.txt`（仿真+测试）、`requirements-train.txt`（torch/swanlab 等）。  
JSBSim 机体数据须存在于 `envs/JSBSim/data/`（git submodule，见 README）。

Windows 上若出现 `c10.dll` 加载失败：

1. 使用 `scripts/run_torch.ps1` 包装命令（`PYTHONNOUSERSITE=1`）  
2. 或在项目 `.venv` 安装 CPU 版 torch：  
   `python -m pip install torch --index-url https://download.pytorch.org/whl/cpu`  
3. 全量回归排除 torch 集成用例：`test_3v3_comm_acceptance_reset_step`

```powershell
.\scripts\run_torch.ps1 scripts/benchmark/run_episodes.py `
  --action-policy neural --model-dir <checkpoint_dir> ...
```

---

## 5. 调试 API

```python
env.reset()
env.step(actions)
status = env.get_system_status()          # features_enabled 开关快照
snapshot = env.get_cluster_snapshot(info)   # 统一 JSON 数据面（只读聚合）
```

`enable_cluster_snapshot: true` 时，`info["cluster_snapshot"]` 与 UDP（`comm_udp_enabled`）同步导出。

Schema 见 [cluster_snapshot_schema.md](./cluster_snapshot_schema.md)。

---

## 6. 子系统开关速查

完整字段见 [subsystem_config_cheatsheet.md](./subsystem_config_cheatsheet.md)。

| 能力 | yaml 开关 | 主要 `info` 键 |
|------|-----------|----------------|
| 雷达 / 融合 | `enable_sensor_system` | `sensors`, `unified_picture` |
| 通信 | `enable_communication` | `comm_network`, `comm_messages` |
| 态势摘要 | `enable_situation_awareness` | `situation` |
| 编队 | `enable_formation_system` | `formation`, `formation_store` |
| 指挥 | `enable_command_decision` | `command_decision`, `task_assignment` |
| 路径 | `enable_path_planning` | `path_planning` |
| 威胁 / 战场 | `enable_threat_assessment`, `enable_battlefield_assessment` | `situation`, `battlefield` |
| 效能 | `enable_effectiveness_eval` | `effectiveness` |
| 数据面导出 | `enable_cluster_snapshot` | `cluster_snapshot` |

---

## 7. 发版检查清单

- [ ] `.\scripts\smoke_regression.ps1 -Tier full` 通过  
- [ ] 4 个 demo 脚本各跑 ≥10 步无异常  
- [ ] benchmark smoke 生成 `episodes.csv` 列齐全  
- [ ] 若改 `combat_config` / `info` / snapshot：同步契约文档  
- [ ] 更新 `simulation_acceptance_report.md` 测试数字（可选）  

---

## 8. 明确不做（本维护阶段）

- `systems/cluster/coordinator.py` 及 3×3 任务矩阵  
- 11v11、Web UI、实飞外场  
- IRST/RWR/MAWS、战术库、反制、机炮  
- SAC/TD3、阶段 6 训练增强  
