# SwanLab 训练日志

LAG 使用 [SwanLab](https://swanlab.cn) 记录 RL 训练曲线；未启用时写入 `metrics.csv`。

## 安装

```bash
pip install swanlab>=0.3.0
# 或
pip install -r requirements-train.txt
```

## 快速开始

```bash
# 0) 轻量冒烟（无需 torch / JSBSim）
python scripts/swanlab_smoke.py --swanlab-mode disabled
python scripts/swanlab_smoke.py --swanlab-mode cloud   # 需 swanlab login

# 1) 短训练
python scripts/train/train_jsbsim.py \
  --env-name SingleControl --scenario 1/heading \
  --algorithm-name ppo --experiment-name demo \
  --num-env-steps 100000 \
  --use-swanlab --swanlab-mode local
```

## CLI 参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--use-swanlab` | False | 启用 SwanLab |
| `--swanlab-mode` | `cloud` | `cloud` 云端；`local` 本地；`disabled` 仅初始化不外传 |
| `--swanlab-metrics-profile` | `core` | `core` / `diagnose` / `full`，控制上报指标数量 |

## 输出目录

```text
scripts/results/<env>/<scenario>/<algo>/<experiment>/
  run1/                    # 未启用 SwanLab
  run-<timestamp>/         # SwanLab 创建
    actor_latest.pt
    critic_latest.pt
    metrics.csv            # 未启用 SwanLab 时
```

评测加载 checkpoint：见 [experiment_data_schema.md](experiment_data_schema.md) 中 `--model-dir`。

### 训练 eval 子系统追踪（`--eval-trace`）

在 `train_jsbsim.py` 训练时启用 `--use-eval --eval-trace`，每次 eval 会：

- 追加 `scripts/results/.../run1/eval_trace/steps.csv` 与 `events.csv`
- 将 `eval/subsystem/*` 均值写入 `metrics.csv` / SwanLab（`core` profile 已包含）

```bash
python scripts/train/train_jsbsim.py \
  --env-name MultipleCombat \
  --scenario-name 3v3/NoWeapon/AssessmentAcceptance \
  --algorithm-name mappo --experiment-name demo \
  --use-eval --eval-interval 10 --eval-episodes 3 \
  --eval-trace --eval-save-messages \
  --num-env-steps 50000
```

可选：`--eval-step-log-interval 5` 降低 steps.csv 体积。

## Windows 说明

训练入口会自动：

- 设置 `SWANLAB_DISABLE_GIT=True`（跳过 Git 元数据采集）
- 设置 `PYTHONUTF8=1` 并将 stdout/stderr 切到 UTF-8，避免 SwanLab 控制台 emoji 触发 GBK 编码错误

**local 模式** 需额外安装 dashboard 组件：

```bash
pip install "swanlab[dashboard]"
```

若 local 初始化失败，可改用 `--swanlab-mode cloud`（需 `swanlab login`）或 `--swanlab-mode disabled`（仅本地落盘、不上传云端）。

## 常见指标

Runner 通过 `log_info()` 上报，键名会自动加前缀（如 `train/policy_loss`、`episode/episode_reward`、`episode/average_episode_rewards`、`eval/eval_average_episode_rewards`、`eval/eval_reward`、`eval/latest_elo`）。

`core` profile 默认包含 loss、reward、eval、elo 等核心曲线；调试时可改用 `--swanlab-metrics-profile full`。
