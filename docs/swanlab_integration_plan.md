# SwanLab 训练日志集成计划（已实施）

> 状态：**已完成**（2025-06）。wandb 已移除，仅保留 SwanLab + `metrics.csv` fallback。

---

## 1. 背景与目标

### 1.1 现状

| 维度 | LAG-master | CAC |
|------|------------|-----|
| 实验追踪 | **wandb**（`--use-wandb`） | **SwanLab**（`--use-swanlab`） |
| 本地 fallback | `metrics.csv`（`base_runner.log_info`） | 同上 + SwanLab local 模式 |
| 入口脚本 | `scripts/train/train_jsbsim.py`、`train_gym.py` | 同上，经 `setup_run_dir()` 统一初始化 |
| Runner | `base_runner` + 3 个 JSBSim runner | `base_runner` + 多算法 runner + `SwanLabTracker` |
| Web 平台 | 无 | FastAPI 任务创建时透传 `--use-swanlab` |

LAG 当前 wandb 接入点：

- `config.py`：`--use-wandb`、`--wandb-name`
- `scripts/train/train_jsbsim.py`：`wandb.init()` / `run.finish()`
- `runner/base_runner.py`：`save_dir` 取自 `wandb.run.dir`；`log_info()` 写 wandb 或 `metrics.csv`

CAC 核心参考实现：

- `D:\CAC\utils\swanlab_utils.py`（~770 行）：初始化、指标分类、profile 过滤、`SwanLabTracker`
- `D:\CAC\runner\base_runner.py`：`log_info()` → `tracker.log_metrics()` / `log_swanlab()`
- `D:\CAC\config.py`：`--use-swanlab`、`--swanlab-mode`、`--swanlab-metrics-profile`

### 1.2 目标

1. **新增 SwanLab 作为可选训练日志后端**，CLI 与 CAC 参数语义对齐。
2. **保留 wandb 与 metrics.csv**，三者互斥优先级：`swanlab > wandb > csv`。
3. **最小侵入**：优先改 `utils/`、`config.py`、`train_jsbsim.py`、`base_runner.py`；Runner 子类仅在需要时扩展。
4. **不影响** `scripts/benchmark/` 与 [experiment_data_schema.md](experiment_data_schema.md) 定义的评测 CSV 管线。
5. **Windows 可用**：沿用 CAC 的 `SWANLAB_DISABLE_GIT` 默认值。

### 1.3 非目标（本阶段不做）

- CAC `web/` 训练任务 UI 与 WebSocket 回调
- CAC `MAPPORunner` 中的 LR scheduler、系统监控（psutil/pynvml）、战术/战场 extra 聚合
- 用 SwanLab 替代 benchmark 的 `episodes.csv` / `summary.csv`
- 删除 wandb（留作兼容，文档标注 deprecated 可选）

---

## 2. 设计原则

### 2.1 日志后端选择

```text
--use-swanlab          → swanlab.init + swanlab.log（或 SwanLabTracker）
--use-wandb（且无 swanlab） → 保持现有 wandb 行为
（均未启用）          → metrics.csv（现有逻辑不变）
```

若同时传入 `--use-swanlab` 与 `--use-wandb`，**以 SwanLab 为准**并打印 warning（与 CAC「单一后端」一致）。

### 2.2 目录与 checkpoint 布局

| 模式 | run 目录 | checkpoint |
|------|----------|------------|
| SwanLab | `setup_run_dir()` 返回 SwanLab 创建的 `run-*` 或 `runN` | `actor_latest.pt` 仍在 `save_dir` |
| wandb | 现有 `wandb.run.dir` | 不变 |
| 纯本地 | 现有 `run1/run2/...` | 不变 |

SwanLab 模式下 `save_dir = run_dir`（CAC 做法），不再依赖 `wandb.run.dir`。

### 2.3 指标命名

CAC 通过 `categorize_metrics()` 将扁平键转为 `train/`、`eval/` 等前缀，便于 SwanLab 面板分组。  
LAG Runner 当前输出的原始键示例：

| 来源 | 典型键 |
|------|--------|
| PPO/MAPPO train | `value_loss`, `policy_loss`, `policy_entropy_loss`, `average_episode_rewards` |
| eval | `eval_average_episode_rewards` |
| selfplay eval | `latest_elo` |

**策略**：在 `log_swanlab()` / `SwanLabTracker.log_metrics()` 内统一做 categorization，**不改** trainer 返回值，避免双后端行为分叉。

### 2.4 指标 profile（可选降噪）

沿用 CAC 三档：

- `core`（默认）：loss、reward、eval、elo 等核心曲线
- `diagnose`：core + clip_fraction、Q 值等
- `full`：不过滤

通过 `--swanlab-metrics-profile` 控制，避免 SwanLab 面板指标过多。

---

## 3. 实施阶段

### 阶段 A：基础设施（必做，约 0.5–1 天）

| 序号 | 任务 | 说明 |
|------|------|------|
| A1 | 新增 `utils/swanlab_utils.py` | 从 CAC 精简移植：`setup_run_dir`、`finish_swanlab`、`log_swanlab`、`categorize_metrics`、`prepare_metrics_for_logging`、`create_tracker`、`SwanLabTracker`（保留 core 能力，系统监控类方法可保留但默认不调用） |
| A2 | 扩展 `config.py` | 增加 `--use-swanlab`、`--swanlab-mode {cloud,local,disabled}`、`--swanlab-metrics-profile {core,diagnose,full}`；保留现有 wandb 参数 |
| A3 | 更新 `requirements-train.txt` | 添加 `swanlab>=0.3.0`；wandb 保留 |
| A4 | 改 `scripts/train/train_jsbsim.py` | 用 `setup_run_dir(all_args, base_run_dir)` 替代手写 run 目录 + wandb.init；`finally` 中 `finish_swanlab()`；wandb 分支保留为 fallback |
| A5 | 改 `runner/base_runner.py` | `use_swanlab` 标志；`save_dir` 逻辑与 CAC 对齐；`log_info()` 走 tracker / `log_swanlab()`；无 swanlab 时维持 wandb + csv |
| A6 | 改 `scripts/train/train_gym.py` | 与 train_jsbsim 相同模式（若仍维护） |

**验收 A：**

```bash
# 本地模式冒烟（无需云端账号）
python scripts/train/train_jsbsim.py \
  --env-name SingleControl --scenario 1/heading \
  --algorithm-name ppo --experiment-name swanlab_smoke \
  --num-env-steps 5000 --n-rollout-threads 1 \
  --use-swanlab --swanlab-mode local

# 确认：run 目录存在 actor_latest.pt；SwanLab local 日志目录有数据；无 swanlab 时 metrics.csv 仍写入
pytest tests/test_jsbsim.py -k config -q
```

### 阶段 B：Runner 增强（可选，约 0.5 天）

LAG 的 `ShareJSBSimRunner` / `SelfplayJSBSimRunner` 已调用 `log_info()`，阶段 A 即可覆盖基本曲线。

可选增强（按 CAC `mappo_runner` 思路，**按需**）：

| 序号 | 任务 | 价值 |
|------|------|------|
| B1 | `base_runner.load()` 创建 `self.tracker = create_tracker(...)` | 统一入口 |
| B2 | `ShareJSBSimRunner.run()` 开头 `tracker.start_training()` | FPS / ETA |
| B3 | selfplay eval 后 `tracker.log_selfplay_results()` | 胜率窗口统计（需从 eval 逻辑提取 win/loss/tie） |
| B4 | eval 后 `tracker.check_best_model(..., source='eval')` | 记录 best eval reward |

**验收 B：** selfplay 场景下 SwanLab 面板可见 `eval/latest_elo`、`selfplay/recent_win_rate`（若实现 B3）。

### 阶段 C：文档与脚本（约 0.25 天）

| 序号 | 任务 |
|------|------|
| C1 | 更新 `README.md`：SwanLab 安装与 `--use-swanlab` 示例 |
| C2 | 新增 `docs/swanlab.md`：模式说明、profile、与 wandb 对照、常见问题（Windows Git、离线） |
| C3 | 训练 shell 脚本增加注释示例：`# --use-swanlab --swanlab-mode cloud`（默认仍不加，避免破坏现有流程） |
| C4 | 更新 `docs/maintenance_runbook.md` 依赖说明 |

### 阶段 D：测试（约 0.25 天）

| 序号 | 任务 |
|------|------|
| D1 | `tests/test_swanlab_utils.py`：profile 过滤、categorize_metrics、双后端互斥解析（mock swanlab） |
| D2 | 扩展 `tests/test_jsbsim.py`：解析 `--use-swanlab` 默认值、`--swanlab-mode` choices |
| D3 | CI：不强制安装 swanlab；无 swanlab 时 `setup_run_dir` 降级为 runN + csv |

---

## 4. 文件变更清单

```text
新增
  utils/swanlab_utils.py          # 自 CAC 移植并精简
  docs/swanlab.md                 # 使用说明（阶段 C）
  tests/test_swanlab_utils.py     # 单元测试（阶段 D）

修改
  config.py                       # CLI 参数
  requirements-train.txt          # swanlab 依赖
  runner/base_runner.py           # log_info / save_dir / tracker
  scripts/train/train_jsbsim.py   # setup_run_dir / finish_swanlab
  scripts/train/train_gym.py      # 同上
  README.md
  docs/maintenance_runbook.md

暂不修改
  runner/share_jsbsim_runner.py   # 阶段 A 无需改（已通过 log_info）
  runner/jsbsim_runner.py
  runner/selfplay_jsbsim_runner.py
  scripts/benchmark/*             # 评测管线独立
  envs/JSBSim/**                  # 仿真层
```

---

## 5. 与 CAC 的差异说明

| CAC 能力 | LAG 处理方式 |
|----------|--------------|
| 仅 SwanLab，无 wandb | LAG **双后端并存**，便于迁移过渡 |
| `MAPPORunner` 内嵌 tracker 高级 API | 阶段 A 仅 `log_info` 路径；阶段 B 可选 |
| Web `training_service` 拼 CLI | 留待未来 Web 阶段，本计划只保证 CLI 参数稳定 |
| off-policy runner tracker | LAG 暂无 SAC/TD3 runner，不移植 |
| `pynvml` / `psutil` 系统指标 | 代码可保留，默认不在 LAG runner 中周期性调用 |

---

## 6. 配置参数对照

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--use-swanlab` | False | 启用 SwanLab |
| `--swanlab-mode` | `cloud` | `cloud` 云端；`local` 本地目录；`disabled` 初始化但不外传 |
| `--swanlab-metrics-profile` | `core` | 指标过滤档位 |
| `--use-wandb` | False | 与 swanlab 互斥时忽略 |
| `--wandb-name` | `liuqh` | 仅 wandb 使用 |

环境变量（Windows 建议）：

```bash
# train_jsbsim 内 setup_run_dir 会自动 setdefault
SWANLAB_DISABLE_GIT=True
```

---

## 7. 数据流（训练时）

```mermaid
flowchart TD
    A[train_jsbsim.py main] --> B{use_swanlab?}
    B -->|yes| C[setup_run_dir + swanlab.init]
    B -->|no| D{use_wandb?}
    D -->|yes| E[wandb.init]
    D -->|no| F[run1/run2 目录]
    C --> G[Runner.run]
    E --> G
    F --> G
    G --> H[log_info each log_interval]
    H --> I{backend}
    I -->|swanlab| J[categorize + profile + swanlab.log]
    I -->|wandb| K[wandb.log]
    I -->|none| L[metrics.csv append]
    G --> M[finally: finish_swanlab / wandb.finish]
```

---

## 8. 风险与缓解

| 风险 | 缓解 |
|------|------|
| swanlab 未安装导致训练失败 | `HAS_SWANLAB` 检测，降级并 warning（CAC 已实现） |
| Windows Git 元数据采集失败 | 默认 `SWANLAB_DISABLE_GIT=True` |
| 与 wandb 双写混淆 | CLI 互斥 + 文档说明 |
| SwanLab run 目录与 benchmark `model-dir` 不一致 | 文档约定：评测时使用 `save_dir/actor_latest.pt` 路径 |
| 指标键名变更影响旧 dashboard | categorization 只做前缀追加，保留原键兼容 alias |

---

## 9. 验收标准（总 Gate）

- [ ] `--use-swanlab --swanlab-mode local` 完成一次短训练，生成 checkpoint 与 SwanLab 本地日志
- [ ] 不启用任何日志后端时，`metrics.csv` 行为与改动前一致
- [ ] `--use-wandb` 单独使用时行为与改动前一致
- [ ] `pytest` 新增/现有 config 测试通过
- [ ] README / swanlab.md 含可复制的最小示例
- [ ] benchmark 脚本与 `experiment_data_schema.md` 无回归

---

## 10. 建议实施顺序

1. **阶段 A1–A6**（核心可用）  
2. **阶段 D1–D3**（防回归）  
3. **阶段 C1–C4**（文档）  
4. **阶段 B1–B4**（有 selfplay 可视化需求时再做）

预估总工时：**1.5–2.5 人天**（含冒烟与文档）。

---

## 11. 参考路径

| 说明 | 路径 |
|------|------|
| CAC SwanLab 工具 | `D:\CAC\utils\swanlab_utils.py` |
| CAC Runner 日志 | `D:\CAC\runner\base_runner.py` |
| CAC 训练入口 | `D:\CAC\scripts\train\train_jsbsim.py` |
| CAC CLI | `D:\CAC\config.py`（Prepare parameters 段） |
| LAG 重建计划阶段 6 | `docs/simulation_rebuild_plan.md` |
| LAG 评测数据规格 | `docs/experiment_data_schema.md` |
