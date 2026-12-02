# 新功能开发指南

本文档说明在 LAG 项目中新增功能时，如何系统性地梳理相关代码、降低遗漏与运行错误。适用于新增 Task、Reward、训练模式、算法参数等场景。

> 相关文档：[parameterized_shooting.md](parameterized_shooting.md)（发射导弹先验策略）、[missile_engine.md](missile_engine.md)（导弹动力学）、[simulation_rebuild_plan.md](simulation_rebuild_plan.md)（CAC 仿真重建方案）、[rl_training_vs_subsystem_acceptance.md](rl_training_vs_subsystem_acceptance.md)（**RL 训练 vs 仿真子系统边界**）、[rl_subsystem_integration_plan.md](rl_subsystem_integration_plan.md)（**RL+子系统协同收敛草案**）、[mission_rl_training_master_plan.md](mission_rl_training_master_plan.md)（**专用任务 RL 总计划**）、[cooperative_recon_rl_training_plan.md](cooperative_recon_rl_training_plan.md)（协同侦察子计划）

---

## 目录

1. [项目调用链概览](#1-项目调用链概览)
2. [前置条件](#2-前置条件)
3. [Scenario 与 Task 配置规则](#3-scenario-与-task-配置规则)
4. [Env / Algorithm / Runner 兼容矩阵](#4-env--algorithm--runner-兼容矩阵)
5. [以相似功能为模板](#5-以相似功能为模板)
6. [分层检查清单](#6-分层检查清单)
7. [按功能类型的改动范围](#7-按功能类型的改动范围)
8. [Task 实现要点](#8-task-实现要点)
9. [Reward / Termination 配置约定](#9-reward--termination-配置约定)
10. [搜索隐性耦合点](#10-搜索隐性耦合点)
11. [最小验证闭环](#11-最小验证闭环)
12. [常见错误与排查](#12-常见错误与排查)
13. [Feature Checklist 模板](#13-feature-checklist-模板)
14. [关键注册点速查](#14-关键注册点速查)
15. [与 AI 协作的建议](#15-与-ai-协作的建议)

---

## 1. 项目调用链概览

```
scripts/train_*.sh          # 工作目录须在 scripts/ 下
    └── scripts/train/train_jsbsim.py
            ├── parse_args()  → --scenario-name 解析为 yaml 路径
            ├── make_train_env() / make_eval_env()
            │       └── Env (SingleControl / SingleCombat / MultipleCombat)
            │               ├── parse_config()  → envs/JSBSim/configs/{scenario}.yaml
            │               ├── load_simulator() → aircraft_configs
            │               └── load_task()      → Task 类
            │                       ├── reward_functions/
            │                       ├── termination_conditions/
            │                       └── obs / action space
            ├── Runner 选择
            │       ├── MultipleCombat → ShareJSBSimRunner
            │       ├── use_selfplay   → SelfplayJSBSimRunner
            │       └── 其他           → JSBSimRunner
            └── Algorithm
                    ├── ppo  → algorithms/ppo/
                    └── mappo → algorithms/mappo/
```

新增功能时，从**入口**出发，沿 `reset → step → get_obs → get_reward → get_termination → done` 完整走一遍，而不是只改 Task 文件。

---

## 2. 前置条件

开发或运行前确认以下依赖已就绪，否则会在运行阶段才报错：

| 依赖 | 路径 / 说明 |
|------|-------------|
| JSBSim 数据 | `envs/JSBSim/data/`（git submodule，见 README） |
| 分层 Task 低层策略 | `envs/JSBSim/model/baseline_model.pt`（需先训练 SingleControl heading 任务） |
| Python 包 | `torch`, `jsbsim==1.1.6`, `gymnasium`, `pymap3d` 等（见 README） |

**分层 Task**（名称含 `hierarchical_`）在初始化时会加载 `baseline_model.pt`。若文件不存在，env 创建即失败。

---

## 3. Scenario 与 Task 配置规则

### 3.1 `--scenario-name` 格式

`--scenario-name` **不含** `.yaml` 后缀，对应文件路径为：

```
envs/JSBSim/configs/{scenario-name}.yaml
```

示例：

| `--scenario-name` | 实际文件 |
|-------------------|----------|
| `1/heading` | `envs/JSBSim/configs/1/heading.yaml` |
| `1v1/DodgeMissile/HierarchySelfplay` | `envs/JSBSim/configs/1v1/DodgeMissile/HierarchySelfplay.yaml` |
| `2v2/NoWeapon/HierarchySelfplay` | `envs/JSBSim/configs/2v2/NoWeapon/HierarchySelfplay.yaml` |

解析逻辑见 `envs/JSBSim/utils/utils.py` 中的 `parse_config()`。

### 3.2 YAML 中 `task:` 字段

YAML 的 `task:` 值必须与对应 Env 类中 `load_task()` 的分支名**完全一致**（区分大小写、下划线）。

### 3.3 已有 Scenario 与 Task 对照表

| Scenario | task 值 | env-name |
|----------|---------|----------|
| `1/heading` | `heading` | `SingleControl` |
| `1v1/NoWeapon/Selfplay` | `singlecombat` | `SingleCombat` |
| `1v1/NoWeapon/vsBaseline` | `singlecombat` | `SingleCombat` |
| `1v1/NoWeapon/HierarchySelfplay` | `hierarchical_singlecombat` | `SingleCombat` |
| `1v1/DodgeMissile/Selfplay` | `singlecombat_dodge_missile` | `SingleCombat` |
| `1v1/DodgeMissile/HierarchySelfplay` | `hierarchical_singlecombat_dodge_missile` | `SingleCombat` |
| `1v1/ShootMissile/Selfplay` | `singlecombat_shoot` | `SingleCombat` |
| `1v1/ShootMissile/HierarchySelfplay` | `hierarchical_singlecombat_shoot` | `SingleCombat` |
| `2v2/NoWeapon/Selfplay` | `multiplecombat` | `MultipleCombat` |
| `2v2/NoWeapon/HierarchySelfplay` | `hierarchical_multiplecombat` | `MultipleCombat` |
| `2v2/ShootMissile/HierarchySelfplay` | `hierarchical_multiplecombat_shoot` | `MultipleCombat` |

### 3.4 `aircraft_configs` 约定

- 每个 key 为飞机 uid（如 `A0100`、`B0100`）
- **uid 首字符**决定阵营：`A*` 为 ego，`B*` 为 enemy（见 `env_base.load_simulator()`）
- 1v1 必须恰好 2 架飞机；2v2 必须 4 架
- 导弹任务需在配置中设置 `missile: N`（整数）

---

## 4. Env / Algorithm / Runner 兼容矩阵

以下组合**必须匹配**，否则会在 `load()` 或 env 创建时抛出 `NotImplementedError` / `AssertionError`：

| env-name | algorithm-name | Runner | VecEnv |
|----------|----------------|--------|--------|
| `SingleControl` | `ppo` | `JSBSimRunner` | `DummyVecEnv` / `SubprocVecEnv` |
| `SingleCombat` | `ppo` | `JSBSimRunner` 或 `SelfplayJSBSimRunner` | 同上 |
| `MultipleCombat` | `mappo` | `ShareJSBSimRunner` | `ShareDummyVecEnv` / `ShareSubprocVecEnv` |

### 训练模式选择

| 模式 | YAML 配置 | CLI 参数 | 说明 |
|------|-----------|----------|------|
| Self-play | 2 机对打，无 `use_baseline` | `--use-selfplay --selfplay-algorithm fsp --n-choose-opponents 1` | Buffer 只存 ego（`num_agents // 2`） |
| vs Baseline | `use_baseline: true` | **不要**加 `--use-selfplay` | 仅训练 ego，`num_agents == 1` |
| 普通 1v1 | 2 机，无 baseline | 无 selfplay | 同时训练双方 |
| 发射导弹 | task 含 `shoot` | 额外加 `--use-prior` | 见 [parameterized_shooting.md](parameterized_shooting.md) |

### Self-play 约束（违反即 AssertionError）

- `n_choose_opponents <= n_rollout_threads`
- `eval_episodes >= n_choose_opponents`（启用 `--use-eval` 时）
- `selfplay-algorithm` 可选：`sp` / `fsp` / `pfsp`

---

## 5. 以相似功能为模板

最可靠的做法：找到最接近的已有功能，逐文件对照。

### 示例 A：新增 1v1 导弹规避 Task

| 层级 | 参考文件 |
|------|----------|
| 配置 | `envs/JSBSim/configs/1v1/DodgeMissile/HierarchySelfplay.yaml` |
| Task | `envs/JSBSim/tasks/singlecombat_with_missle_task.py` |
| 注册 | `envs/JSBSim/envs/singlecombat_env.py` → `load_task()` |
| 导出 | `envs/JSBSim/tasks/__init__.py` |
| 训练脚本 | `scripts/train_selfplay.sh` |
| 测试 | `tests/test_jsbsim.py` → `TestSingleCombatEnv` |
| 渲染 | `renders/render_1v1.py` |

### 示例 B：新增 1v1 发射导弹 Task

在示例 A 基础上额外检查：

| 层级 | 参考文件 |
|------|----------|
| 配置 | `envs/JSBSim/configs/1v1/ShootMissile/HierarchySelfplay.yaml` |
| Task | `singlecombat_with_missle_task.py` → `SingleCombatShootMissileTask` |
| 算法 | `algorithms/ppo/ppo_actor.py`（`--use-prior`） |
| 动作空间 | `algorithms/utils/act.py`（`Tuple[MultiDiscrete, Discrete]`） |
| 训练脚本 | `scripts/train_selfplay_shoot.sh` |
| 文档 | `docs/parameterized_shooting.md` |

### 示例 C：新增 2v2 Task

| 层级 | 参考文件 |
|------|----------|
| 配置 | `envs/JSBSim/configs/2v2/NoWeapon/HierarchySelfplay.yaml` |
| Task | `envs/JSBSim/tasks/multiplecombat_task.py` |
| 注册 | `envs/JSBSim/envs/multiplecombat_env.py` |
| 训练脚本 | `scripts/train_share_selfplay.sh`（`algo=mappo`） |
| 测试 | `tests/test_jsbsim.py` → `TestMultipleCombatEnv` |
| 渲染 | `renders/render_2v2.py` |

对模板中每个文件，逐项确认：**新功能是否需要修改？** 能解释「为什么不用改」，才算真正考虑过。

---

## 6. 分层检查清单

### 6.1 环境层（几乎必查）

- [ ] **YAML 配置**：`envs/JSBSim/configs/` 下新建 scenario，`task:` 与注册名一致
- [ ] **Task 类**：继承合适基类，实现必要方法（见第 8 节）
- [ ] **Env 注册**：对应 `*_env.py` 中 `load_task()` 新增 `elif` 分支
- [ ] **tasks/__init__.py**：导出新 Task 类
- [ ] **Reward / Termination**：新类或在 Task `__init__` 中注册列表
- [ ] **Simulator**：导弹逻辑查 `core/simulatior.py`；baseline 查 `model/baseline.py`
- [ ] **分层依赖**：若 task 含 `hierarchical_`，确认 `baseline_model.pt` 存在

### 6.2 训练层

- [ ] **config.py**：新 CLI 参数（若需要）
- [ ] **train_jsbsim.py**：仅当新增第四种 Env 类型时才需改 `make_train_env()`
- [ ] **Runner**：通常无需改；仅当 obs/reward 收集逻辑有特殊需求时检查
- [ ] **env_wrappers.py**：obs/action shape、done 类型；MultipleCombat 还需 `share_obs`
- [ ] **Algorithm**：action space 变化 → `algorithms/utils/act.py`；obs 索引变化 → `ppo_actor.py`（`use_prior` 硬编码了 obs[11]、obs[13]）

### 6.3 外围

- [ ] **scripts/train_*.sh**：新 scenario 的训练入口（在 `scripts/` 目录下执行）
- [ ] **scripts/render/render_jsbsim.py**、**renders/**：评估渲染
- [ ] **tests/test_jsbsim.py**：env 测试 + 短训练冒烟
- [ ] **README.md**：新 task 或参数说明

---

## 7. 按功能类型的改动范围

| 功能类型 | 通常必改 | 可能需要改 | 通常不改 |
|----------|----------|------------|----------|
| 新 Task（同 obs/action） | yaml, Task, env 注册, `__init__.py`, 测试 | reward/termination 类 | Runner, Algorithm |
| 新 obs/action 维度 | 同上 + `act.py` | `ppo_actor.py`, buffer | train_jsbsim.py |
| 新 Reward | Reward 类, yaml 参数, Task 注册列表 | — | Runner |
| 新 Termination | Termination 类, yaml 参数, Task 注册列表 | — | Runner |
| 新 Scenario（已有 task） | 仅 yaml + 训练脚本 | — | Task 代码 |
| 发射类动作 | Task action space, `act.py`, `--use-prior` | `ppo_actor.py` 先验规则 | — |
| 新 Baseline 对手 | `model/baseline.py`, yaml `baseline_type` | `singlecombat_task.load_agent()` | — |
| 2v2 新 Task | multiplecombat Task, env 注册 | `share_observation_space` | ppo（应用 mappo） |

---

## 8. Task 实现要点

### 8.1 必须实现的方法

继承 `BaseTask`（`envs/JSBSim/tasks/task_base.py`）时：

| 方法 | 用途 |
|------|------|
| `load_variables()` | 定义 `state_var`、`action_var`（JSBSim 属性名） |
| `load_observation_space()` | 定义 `self.observation_space` |
| `load_action_space()` | 定义 `self.action_space` |
| `get_obs(env, agent_id)` | 仿真状态 → 观测向量 |
| `normalize_action(env, agent_id, action)` | 网络输出 → 仿真器输入 |
| `reset(env)` | episode 级重置（需调用 `super` 或手动 reset reward） |
| `step(env)` | 每步任务逻辑（导弹发射、baseline 动作等） |

在 Task `__init__` 中注册：

```python
self.reward_functions = [PostureReward(self.config), ...]
self.termination_conditions = [LowAltitude(self.config), Timeout(self.config), ...]
```

### 8.2 `num_agents` 属性

- 覆盖 `@property num_agents` 当 agent 数量与飞机数不同时（如 vsBaseline 时 `use_baseline=True` 返回 1）
- Self-play 训练依赖 env 返回的 `num_agents` 做 ego/enemy 切分

### 8.3 分层 Task 多继承注意

`HierarchicalSingleCombatDodgeMissileTask` 等使用多继承，注意 `__init__` 调用顺序和 `load_action_space()` 委托方式。新增类似 Task 时直接参照现有类的 MRO 写法。

### 8.4 MultipleCombat 额外要求

- 实现 `get_state(env, agent_id)` 供 MAPPO 使用
- 定义 `share_observation_space` 属性
- `step()` 返回值比 1v1 多一个 `share_obs`（由 `MultipleCombatEnv.step()` 封装）

---

## 9. Reward / Termination 配置约定

Reward 基类（`reward_function_base.py`）按**类名**自动读取 yaml 参数：

```yaml
PostureReward_scale: 15.0
PostureReward_potential: true
PostureReward_orientation_version: v2
```

规则：`{ClassName}_{parameter_name}`。新增 Reward 时在 yaml 中按此命名，或在类内用 `getattr(self.config, ...)` 自定义。

已有 Reward 类（`reward_functions/__init__.py`）：

- `AltitudeReward`, `PostureReward`, `EventDrivenReward`
- `HeadingReward`, `RelativeAltitudeReward`
- `MissilePostureReward`, `ShootPenaltyReward`

已有 Termination 类（`termination_conditions/__init__.py`）：

- `LowAltitude`, `ExtremeState`, `Overload`, `SafeReturn`, `Timeout`, `UnreachHeading`

---

## 10. 搜索隐性耦合点

改完核心代码后全局搜索：

```bash
# 在项目根目录执行
rg "your_task_name|YourNewTask" .

rg "NotImplementedError|elif taskname|env_name ==" .

rg "action_space|observation_space|use_prior|share_obs" .
```

重点关注：

- 所有 `load_task()` 分支
- `algorithms/utils/act.py` 的 action space 类型分支
- `ppo_actor.py` 中 `use_prior` 对 obs 维度的硬编码
- `env_wrappers.py` 中 done 聚合逻辑

---

## 11. 最小验证闭环

按成本递增验证，**每步通过再进入下一步**：

| 阶段 | 命令 | 验证目标 |
|------|------|----------|
| 1. 配置存在 | 检查 yaml 文件路径 | `parse_config` 不报错 |
| 2. Env 冒烟 | 见下方 Python 片段 | Task 注册、reset/step 正常 |
| 3. 单元测试 | `pytest tests/test_jsbsim.py -k "YourKeyword" -v` | shape、可复现性 |
| 4. 短训练 | `--num-env-steps 1e4 --n-rollout-threads 5 --buffer-size 1000` | Runner/Algorithm 接通 |
| 5. 正式训练 + render | 对应 `train_*.sh` | 端到端可用 |

### Env 冒烟（在项目根目录执行）

```python
import numpy as np
from envs.JSBSim.envs.singlecombat_env import SingleCombatEnv

env = SingleCombatEnv("1v1/DodgeMissile/HierarchySelfplay")
obs = env.reset()
actions = np.array([env.action_space.sample() for _ in range(env.num_agents)])
obs, rewards, dones, info = env.step(actions)
print("obs:", obs.shape, "reward:", rewards.shape, "done:", dones.shape)
```

### 短训练冒烟（在 scripts/ 目录执行）

```bash
cd scripts
python train/train_jsbsim.py \
    --env-name SingleCombat \
    --algorithm-name ppo \
    --scenario-name 1v1/DodgeMissile/Selfplay \
    --experiment-name dev_smoke \
    --seed 1 \
    --n-training-threads 1 \
    --n-rollout-threads 5 \
    --num-env-steps 1e4 \
    --buffer-size 1000 \
    --use-selfplay \
    --selfplay-algorithm fsp \
    --n-choose-opponents 1
```

### 推荐测试覆盖

新增 scenario 后，在 `tests/test_jsbsim.py` 中至少：

1. 加入 `@pytest.mark.parametrize("config", [...])` 的 env 测试
2. 如有 selfplay / 分层 / 新 action space，考虑加入 `TestJSBSimRunner.test_training` 的参数行

现有测试已覆盖的模式可直接参照：

- `TestSingleControlEnv` → `"1/heading"`
- `TestSingleCombatEnv` → 多种 1v1 config
- `TestMultipleCombatEnv` → `"2v2/..."`
- `TestJSBSimRunner` → 短训练端到端

---

## 12. 常见错误与排查

| 报错信息 | 原因 | 处理 |
|----------|------|------|
| `config path ... does not exist` | `--scenario-name` 写错或 yaml 未创建 | 核对路径规则（第 3 节），注意不含 `.yaml` |
| `Unknown taskname: xxx` | yaml 中 `task:` 未在 `load_task()` 注册 | 添加 env 分支 + 确认拼写一致 |
| `Can not support the ... environment` | `--env-name` 拼写错误或大小写不对 | 必须为 `SingleControl` / `SingleCombat` / `MultipleCombat` |
| `Unsupported action space type` | 新 action space 未在 `act.py` 实现 | 扩展 `ACTLayer` 或使用已有空间类型 |
| `FileNotFoundError: baseline_model.pt` | 分层 task 缺少低层模型 | 先运行 `scripts/train_heading.sh` 训练并保存模型 |
| `Number of different opponents ... must less than ...` | selfplay 参数不合法 | 增大 `n_rollout_threads` 或减小 `n_choose_opponents` |
| `Only supports 1v1 scenarios!` | SingleCombat 配置了 ≠2 架飞机 | 检查 `aircraft_configs` |
| `Only supports 1 aircraft!` | SingleControl 配置了 ≠1 架飞机 | 检查 yaml |
| obs/reward shape 断言失败 | obs 维度或 num_agents 与训练不一致 | 对照 `get_obs` 与 `observation_space.shape` |
| 训练正常但发射行为异常 | 未加 `--use-prior` 或 obs 索引与先验不匹配 | 参照 `ppo_actor.py` 中 obs[11]/obs[13] 含义 |

---

## 13. Feature Checklist 模板

每次加功能前复制，逐项打勾：

```markdown
## 新功能: <task_name>

### 前置
- [ ] JSBSim data submodule 已就绪
- [ ] 分层 task 已确认 baseline_model.pt 存在

### 定义
- [ ] yaml 配置（task 名、aircraft_configs、reward 参数）
- [ ] Task 类实现（obs/action/reward/termination）
- [ ] env.load_task() 注册
- [ ] tasks/__init__.py 导出
- [ ] reward/termination 新类（如需要）

### 训练
- [ ] env-name + algorithm-name 组合正确
- [ ] config.py 新参数（如需要）
- [ ] train_*.sh 脚本
- [ ] selfplay / use-prior 等 CLI 参数正确
- [ ] act.py / ppo_actor.py（action 或 obs 变化时）

### 验证
- [ ] Env 冒烟脚本通过
- [ ] test_jsbsim 用例已添加
- [ ] 短训练冒烟通过
- [ ] render（如需要）
- [ ] README / docs 更新
```

---

## 14. 关键注册点速查

### Task 注册

| Env 类 | 文件 | 支持的 task 值 |
|--------|------|----------------|
| `SingleControlEnv` | `envs/JSBSim/envs/singlecontrol_env.py` | `heading` |
| `SingleCombatEnv` | `envs/JSBSim/envs/singlecombat_env.py` | `singlecombat`, `hierarchical_singlecombat`, `singlecombat_dodge_missile`, `singlecombat_shoot`, `hierarchical_singlecombat_dodge_missile`, `hierarchical_singlecombat_shoot` |
| `MultipleCombatEnv` | `envs/JSBSim/envs/multiplecombat_env.py` | `multiplecombat`, `hierarchical_multiplecombat`, `hierarchical_multiplecombat_shoot` |

### 训练入口脚本对照

| 脚本 | env | scenario 示例 | 特殊参数 |
|------|-----|---------------|----------|
| `train_heading.sh` | SingleControl | `1/heading` | — |
| `train_vsbaseline.sh` | SingleCombat | `1v1/NoWeapon/vsBaseline` | 无 selfplay |
| `train_selfplay.sh` | SingleCombat | `1v1/NoWeapon/Selfplay` | `--use-selfplay` |
| `train_selfplay_shoot.sh` | SingleCombat | `1v1/ShootMissile/HierarchySelfplay` | `--use-selfplay --use-prior` |
| `train_share_selfplay.sh` | MultipleCombat | `2v2/NoWeapon/HierarchySelfplay` | `algo=mappo`, `--use-selfplay` |

### 全部代码接线点（新增第四种 Env 或全局机制时）

| 文件 | 作用 |
|------|------|
| `envs/JSBSim/envs/*.py` | Env 类与 task 注册 |
| `envs/JSBSim/tasks/*.py` | Task 逻辑 |
| `envs/JSBSim/tasks/__init__.py` | Task 导出 |
| `envs/JSBSim/configs/**/*.yaml` | Scenario 配置 |
| `envs/JSBSim/reward_functions/` | 奖励函数 |
| `envs/JSBSim/termination_conditions/` | 终止条件 |
| `envs/JSBSim/core/` | 仿真器（飞机、导弹） |
| `envs/JSBSim/model/` | Baseline 策略与模型文件 |
| `envs/env_wrappers.py` | 向量化封装 |
| `scripts/train/train_jsbsim.py` | 训练主入口 |
| `scripts/render/render_jsbsim.py` | 渲染入口 |
| `runner/jsbsim_runner.py` | PPO 训练循环 |
| `runner/selfplay_jsbsim_runner.py` | Self-play 扩展 |
| `runner/share_jsbsim_runner.py` | MAPPO + 2v2 |
| `algorithms/ppo/` | 1v1 算法 |
| `algorithms/mappo/` | 2v2 算法 |
| `algorithms/utils/act.py` | 动作空间适配 |
| `config.py` | 全局 CLI 参数 |
| `tests/test_jsbsim.py` | 集成测试 |

---

## 15. 与 AI 协作的建议

使用 Cursor 等工具时，建议分两步，避免漏改：

**第一步 — Impact Analysis（只分析不写代码）：**

> 参考 `hierarchical_singlecombat_shoot`，新增 xxx 任务。请列出所有需要修改的文件、每个文件的改动点、需要的 yaml 字段和 CLI 参数，并指出哪些文件不需要改及原因。

**第二步 — 实现 + 测试：**

> 按上述清单逐项实现，并在 `tests/test_jsbsim.py` 中添加 parametrized 测试，最后给出短训练冒烟命令。

---

## 小结

确保相关代码都被考虑到，核心三件事：

1. **沿数据流追踪**（scenario yaml → env → task → runner → algorithm）
2. **复制最相似功能的完整改动路径**，并对照兼容矩阵检查参数
3. **搜索 + 分层 checklist + 最小验证闭环**，每步通过再继续
