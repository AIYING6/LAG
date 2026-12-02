# CAC 扩展功能重建方案（LAG 版）

本文档定义从 CAC 扩展版本（`D:\CAC`）向 LAG-master **重建**仿真与平台能力的总体方案。

> **核心结论：在 LAG 上按层增量重建，不整包迁移 CAC 代码。**

相关文档：

- [新功能开发指南](feature_development_guide.md) — Task / Runner / 训练接线
- [**《技术指标要求》实施计划**](technical_requirements_implementation_plan.md) — 三种预设任务 × 三种决策模式、双轨 RL、分阶段验收（基本功能稳定后实施）
- [指挥决策迁移计划](command_cac_migration_plan.md) — command Phase 0–3 细则与验收报告索引
- [导弹动力学](missile_engine.md)
- [发射先验策略](parameterized_shooting.md)
- CAC 规格参考：`D:\CAC\docs\jsbsim_subsystems\`（子系统蓝图，非实现源码）

---

## 目录

1. [背景与目标](#1-背景与目标)
2. [总原则](#2-总原则)
3. [六阶段路线图](#3-六阶段路线图)
4. [阶段详情与验收门槛](#4-阶段详情与验收门槛)
5. [明确不优先迁移的模块](#5-明确不优先迁移的模块)
6. [LAG 与 CAC 模块对照](#6-lag-与-cac-模块对照)
7. [每阶段固定工作流](#7-每阶段固定工作流)
8. [阶段 1 开工清单（可直接执行）](#8-阶段-1-开工清单可直接执行)
9. [与 feature_development_guide 的分工](#9-与-feature_development_guide-的分工)

---

## 1. 背景与目标

### 1.1 两个项目的关系

| 项目 | 路径 | 定位 |
|------|------|------|
| LAG-master | `D:\Code\RL\LAG-master` | 基线：精简、可跑通的 RL + JSBSim 环境 |
| CAC | `D:\CAC` | 扩展版：传感器、武器、战术、Web 平台等，但多处模块存在缺陷 |

LAG 已有能力：SingleControl / 1v1 / 2v2、PPO / MAPPO、比例导引导弹、分层控制、self-play。

CAC 扩展能力（LAG 尚未具备或实现质量不足）：

- 模块化仿真子系统（`systems/`、`system_configs/`）
- 3v3 / 4v4、传感器/态势/编队/指挥（5d 燃料/人机/Reward/反制：**不实现**）
- 雷达 / 传感器 / 态势感知 / 战术 / 协同
- 离策略算法（SAC/TD3）、Attention 编码器
- 全栈 Web 训练平台（FastAPI + React）

### 1.2 为什么不直接复制 CAC

CAC 自身重建文档（`jsbsim_simulation_rebuild_plan.md`）已指出不宜继承的问题：

- `env_base.py` 膨胀至 ~2100 行，职责过多
- `AircraftSimulator` 同时承担物理、装配、更新、战术
- `system_configs/` 与 `systems/*_configs.py` 双轨配置
- 高级模块（战术、cluster、可解释性）与底层强耦合且部分未完成
- `runner/selfplay_mixin.py` 等文件存在源码质量风险

**因此本方案选择：以 LAG 为地基，以 CAC 文档为蓝图，逐层重建。**

---

## 2. 总原则

| 做 | 不做 |
|----|------|
| 以 LAG 现有 env / task / runner 为稳定基线 | 整包替换为 CAC 的 `env_base.py` |
| 每层增量加模块，每层有测试门槛 | 一次性移植 CAC 整棵 `systems/` 树（~89 文件） |
| 参考 CAC `docs/jsbsim_subsystems/` 规格定义边界 | 直接复用 CAC 有缺陷的实现 |
| 保持 `tests/test_jsbsim.py` 持续全绿 | 改完再补测试 |
| 唯一配置源（阶段 2 起） | 在多处维护重复静态配置表 |

### 目标架构分层

```text
config 层     system_configs/          ← 唯一配置源
pipeline 层   scheduler / event_bus    ← 步进调度
system 层     weapons / sensors / …  ← 可插拔子系统
entity 层     aircraft / missile       ← 运行时对象
physics 层    JSBSim 包装              ← LAG 现有 simulator
env/task 层   obs / reward / done      ← LAG 现有 Task 框架
training 层   Runner / Algorithm       ← 最后扩展
web 层        训练平台 UI              ← 最后接入
```

---

## 3. 六阶段路线图

```mermaid
flowchart TB
    P1["阶段 1<br/>仿真骨架<br/>Week 1"]
    P2["阶段 2<br/>统一配置<br/>Week 2"]
    P3["阶段 3<br/>武器导弹闭环<br/>Week 3"]
    P4["阶段 4<br/>传感器与感知<br/>Week 4-5"]
    P5["阶段 5<br/>Task 与场景扩展<br/>Week 6-7"]
    P6["阶段 6<br/>训练增强与 Web<br/>Week 8+"]

    P1 --> P2 --> P3 --> P4 --> P5 --> P6
```

| 阶段 | 周期 | 核心交付 | 依赖 |
|------|------|----------|------|
| 1 仿真骨架 | Week 1 | Scheduler、StepContext、EventBus | LAG 现有 env_base |
| 2 统一配置 | Week 2 | `system_configs/` | 阶段 1 |
| 3 武器导弹 | Week 3 | WeaponSystem、MissileAdapter | 阶段 2 |
| 4 传感器感知 | Week 4–5 | 雷达、IRST、态势感知 | 阶段 3 |
| 5 Task 扩展 | Week 6–7 | 3v3/4v4、编队、指挥（5d 跳过） | 阶段 3–4 |
| 6 训练与 Web | Week 8+ | 日志、算法、Web 平台 | 阶段 1–5 稳定 |

---

## 4. 阶段详情与验收门槛

### 阶段 1：仿真骨架（**已完成**）

**目标：** 为后续所有 CAC 功能提供干净的挂载点，行为与重构前一致。

**新增文件（LAG）：**

```text
envs/JSBSim/core/
  scheduler.py       # 固定每步更新顺序
  step_context.py    # 步进上下文（agents、step、dt、events）
  event_bus.py       # 发射 / 命中 / 探测等事件
```

**改动：** 仅重构 `envs/JSBSim/envs/env_base.py` 的 `step()`：

```text
apply_action → physics_tick → systems_update → task.step → obs / reward / done
```

**参考：** `D:\CAC\docs\jsbsim_subsystems\01_core_env_config.md`

**验收门槛（Gate G1）：**

- [x] 现有 scenario 均可 `reset` / `step`（逻辑路径已接入 scheduler）
- [x] `pytest tests/test_jsbsim.py` 全绿（32 passed）
- [x] `pytest tests/test_scheduler.py` 通过（调度顺序与 EventBus）
- [x] 固定 seed 下 2 次回放步骤与 obs 一致（test_jsbsim 可复现性用例）
- [x] 无 NaN / Inf（`_pack` 断言 + 测试通过）
- [x] 阶段执行顺序可经 EventBus 追踪

---

### 阶段 2：统一配置（**已完成**）

**目标：** 建立唯一配置源，消除 CAC 双轨配置问题。

**已新增（LAG）：**

```text
envs/JSBSim/system_configs/
  base_config.py          # 带校验的配置基类
  config_manager.py       # 每环境独立实例（非 CAC 单例）
  combat_config.py        # 场景级作战/仿真参数
  missile_config.py       # 导弹预设（PN 比例导引）
  aircraft_config.py      # 每架飞机挂载
  scenario_loader.py      # 从 scenario yaml 加载 + JSON 覆盖
```

**接入点：** `env_base.load()` → `self.system_configs = load_system_configs(self.config)`

**用法：**

```python
env.system_configs.get_combat().max_attack_distance
env.system_configs.get_aircraft("A0100").missile_count
env.system_configs.get_missile("PN")
```

**规则：**

- 新型号参数只在此目录维护
- 配置优先级：默认 < 场景 yaml < 运行时覆盖（CLI `--env-config-overrides-json` 可后续加）
- 禁止在 `systems/` 内长期维护第二套静态配置表

**参考：** CAC `system_configs/` 接口设计；规格见 CAC 文档 Gate G2

**验收门槛（Gate G2）：**

- [x] 错误配置字段级报错（`CombatConfig` 校验）
- [x] 场景 yaml 参数可加载到 `system_configs`（combat / aircraft / missile）
- [x] 并行 env 配置隔离（非全局单例）
- [x] JSON 导入导出 roundtrip
- [x] `pytest tests/test_system_configs.py` 通过
- [x] `pytest tests/test_jsbsim.py` 全绿（行为不变）
- [x] 同型号参数在训练与渲染链路一致（`missile_adapter` 每步 apply config）

---

### 阶段 3：武器-导弹最小闭环

**目标：** 在 LAG 现有比例导引导弹基础上，扩展模块化武器系统。

**范围（项目决策）：**

- **仅保留 LAG 原版 `MissileSimulator`（PN 比例导引）** — 发射许可、弹药、冷却、事件
- **不实现机炮/航炮（cannon）** — CAC `WeaponSystem` 中的航炮逻辑不在本仓库范围内
- **不引入 CAC 多型号导弹工厂**（AIM-9L / SARH / ARH 等）— 配置层仅 PN 预设

**新增：**

```text
envs/JSBSim/core/missile_adapter.py    # 桥接 LAG 旧 MissileSimulator ↔ 新 API
envs/JSBSim/systems/weapon_system.py   # 最小武器子系统（后续可拆 weapons/ / missiles/）
tests/test_weapon_system.py
```

**策略：**

1. 先实现 1 种导弹（PN）+ `env.launch_missile()` 统一发射 API
2. Task 发射点迁移至 `env.try_launch_missile()`（`singlecombat_with_missle_task`、`multiplecombat_task`）
3. 用 `1v1/DodgeMissile` + `2v2/ShootMissile` scenario 回归

**参考：** `D:\CAC\docs\jsbsim_subsystems\02_aircraft_weapon_missile_countermeasure.md`

**验收门槛（Gate G3）：**

- [x] 发射许可链与失败码一致（`WeaponSystem.try_launch` + `env.try_launch_missile`）
- [x] 导弹状态机：`INACTIVE → LAUNCHED → HIT / MISS`（复用 legacy `MissileSimulator`）
- [x] 发射 / 命中 / 脱靶事件经 EventBus 上报（`MISSILE_LAUNCHED` / `HIT` / `MISS`）
- [x] 重放可复现（`tests/test_weapon_system.py::TestMissileReplayReproducibility`）
- [x] `pytest tests/test_weapon_system.py` + `test_jsbsim.py` 全绿

---

### 阶段 4：传感器与感知（**按需求简化版已完成**）

**目标：** 雷达扫描（飞机+导弹）、通信共享、态势评估；导弹仍用 LAG 原有 `MissileSimulator`，不新增型号规格。

**LAG 传感器简化规格（相对 CAC）：**

| 能力 | LAG 实现 | 不做 |
|------|----------|------|
| 雷达 | `ON/OFF` + 波束扫描；探测敌方 **飞机** 与 **来袭导弹** | 7 种模式、STT/TWS/ACM、测量噪声 |
| 导弹 | 复用 `WeaponSystem` + legacy `MissileSimulator`（PN） | 新型号/新动力学 |
| 通信 | `TeamDatalink`：队友共享本机雷达接触 | TTL/ACK/丢包/消息优先级 |
| 态势感知 | `SituationAssessment`：威胁等级、最近敌机、攻击窗口 | 意图识别、Bayesian、编队威胁 |

**已新增（LAG）：**

```text
envs/JSBSim/utils/spatial_index.py
envs/JSBSim/system_configs/radar_config.py
envs/JSBSim/systems/sensor_coordinator.py
envs/JSBSim/systems/sensors/
  radar.py              # ON/OFF 扫描雷达
  sensor_system.py
envs/JSBSim/systems/communication/
  team_datalink.py      # 队友共享探测
envs/JSBSim/systems/situation_awareness/
  assessment.py         # 战场评估摘要
tests/test_sensor_system.py
tests/test_weapon_system.py
tests/test_subsystems_integration.py   # 雷达 / 导弹 / 通信 全链路集成
configs/1v1/NoWeapon/SensorSelfplay.yaml
```

**场景 yaml 开关：**

```yaml
enable_sensor_system: true
enable_communication: true
enable_situation_awareness: true
use_sensor_obs: true
radar_on_at_start: true   # 默认 true

aircraft_configs:
  A0100:
    radar_enabled: true
    radar_model: GENERIC
```

**每步输出：**

- `info["sensors"][uid]` — 本机/共享探测列表（飞机 uid、导弹 uid）
- `info["situation"][uid]` — `threat_level`、`known_enemy_aircraft`、`attack_window_open` 等

**参考：** `D:\CAC\docs\jsbsim_subsystems\03_sensor_communication_situation.md`（仅作语义参考）

**验收门槛（Gate G4）：**

- [x] 雷达可打开/关闭，扫描探测敌方飞机与导弹
- [x] 队友通信共享探测结果（2v2+ 有 partners 时）
- [x] 态势评估写入 `info["situation"]`
- [x] 探测结果可进入 obs（`use_sensor_obs`）且维度不变
- [x] `enable_sensor_system: false` 时与阶段 3 行为一致

---

### 阶段 5：Task 与场景扩展（**5a–5c 已完成；5d 不实现**）

**目标：** 在仿真层稳定后，按 LAG 既有模式扩展任务与配置。

| 子阶段 | 功能 | 状态 |
|--------|------|------|
| **5a** | 3v3 / 4v4 场景（`num_agents` 随 yaml 飞机数） | ✅ 含 Hierarchy / ShootMissile / Sensor 全系列 |
| **5b** | 编队（formation，最简） | ✅ 参照 CAC `formation*` 模块；`formations` yaml + `info["formation"]` |
| **5c** | 指挥决策（规则级，非 CAC 全量） | ✅ 参照 CAC `CommandDecisionSystem`；`info["command_decision"]`；指标补齐见 [command_cac_migration_plan.md](command_cac_migration_plan.md) |
| **5e** | 集群指标验收（3 任务 × 3 决策 + 平台数据面） | ⏸ 规划见 [technical_requirements_implementation_plan.md](technical_requirements_implementation_plan.md)；待基本功能收口后 Phase 1 开工 |
| **5c+** | 协同执行层（决策 → 动作） | ✅ `CommandExecutor` / `ActionBlender` / `MissionGuidance`；`info["task_assignment"]` |
| **5d** | 燃料、人机、新 Reward、反制 | ⏭ **范围外**；可选：`enable_fuel_termination`、`FormationKeepingReward` |

> **5d 说明：** 按项目决策，燃料终止、战术 Reward、人机对战、箔条/热焰弹反制均不在本仓库范围内；阶段 5 在 5c 结束。

| 功能 | 状态 | 备注 |
|------|------|------|
| 3v3 / 4v4 | ✅ 5a | `multiplecombat_task.py`、yaml 场景 |
| 编队 formation | ✅ 5b | `FormationManager`、`FormationSelfplay.yaml` |
| 指挥决策 | ✅ 5c | `CommandCoordinator`、`CommandSelfplay.yaml` |
| 协同执行 | ✅ 5c+ | `systems/coordination/`、`COORDINATED_PHASE_ORDER`、`use_command_obs` |
| 反制（箔条/热焰弹） | ⏭ 不做 | — |
| 新 Reward / 燃料终止 / 人机对战 | 可选轻量 | `FormationKeepingReward`、`FuelExhausted`（yaml 开关，默认关） |

**接线：** 严格遵循 [feature_development_guide.md](feature_development_guide.md) 中的 Task 注册、Runner 兼容、测试清单。

**5a 已新增场景：**

```text
configs/3v3/NoWeapon/Selfplay.yaml
configs/3v3/NoWeapon/HierarchySelfplay.yaml
configs/3v3/ShootMissile/HierarchySelfplay.yaml
configs/4v4/NoWeapon/Selfplay.yaml
configs/4v4/NoWeapon/HierarchySelfplay.yaml
configs/3v3/NoWeapon/SensorSelfplay.yaml
configs/4v4/NoWeapon/SensorSelfplay.yaml
configs/3v3/NoWeapon/CommandSelfplay.yaml
configs/3v3/ShootMissile/CommandSelfplay.yaml
configs/1v1/DodgeMissile/SensorSelfplay.yaml
```

**5c+ 已新增（协同执行）：**

```text
envs/JSBSim/systems/coordination/
  command_executor.py   # pending_commands → assigned_task / waypoint / auto-launch
  action_blender.py     # RL 动作与任务引导混合
  mission_guidance.py   # 航点 → 4 维引导动作
  task_assignment.py    # AssignedTask 枚举与 agent 状态重置
tests/test_coordination.py
```

**协同流水线：** `enable_action_blender` 或 `enable_auto_command_execution` 为 true 时，调度顺序为  
`systems_update → apply_action → physics_tick → weapon_update → task_step`（先决策/分配，再混合动作）。

**验收门槛（Gate G5）：**

- [x] 每个新 scenario 有 `test_jsbsim` parametrized 用例
- [x] 短训练冒烟通过（`--num-env-steps 1e4`，`TestJSBSimRunner`）
- [x] self-play / vsBaseline / `--use-prior` 参数组合正确

**Gate G5 冒烟矩阵（`tests/test_jsbsim.py::TestJSBSimRunner`）：**

| 场景 | 算法 | 关键参数 | 状态 |
|------|------|----------|------|
| `3v3/NoWeapon/HierarchySelfplay` | MAPPO | `--use-selfplay` | ✅ |
| `4v4/NoWeapon/Selfplay` | MAPPO | `--use-selfplay` | ✅ |
| `3v3/ShootMissile/HierarchySelfplay` | MAPPO | `--use-selfplay` | ✅ |
| `3v3/ShootMissile/CommandSelfplay` | MAPPO | `--use-selfplay`（传感器+编队+指挥+协同+导弹） | ✅ |
| `1v1/ShootMissile/HierarchySelfplay` | PPO | `--use-selfplay --use-prior` | ✅ |
| `1v1/DodgeMissile/vsBaseline` | PPO | （无 selfplay） | ✅ |

---

### 阶段 6：训练增强与 Web

**目标：** 仿真与 Task 稳定后，再扩展训练链路与平台。

| 模块 | 做法 | 注意 |
|------|------|------|
| 日志 | 可选接入 SwanLab 或保留 wandb | 不阻塞仿真重建 |
| 算法 | SAC/TD3、Attention 等 | LAG Runner 结构清晰，按需加 factory |
| Runner | 增强 eval、callback | **不搬** CAC `selfplay_mixin.py` |
| Web | FastAPI + React | 依赖训练 subprocess、配置 API、WebSocket |

**参考：** CAC `web/`、`utils/swanlab_utils.py`；战术发现 / Shapley 等标记为低优先级（CAC 自身未完全接入 Runner）。

**验收门槛（Gate G6）：**

- [ ] Web 可创建任务并收到训练回调
- [ ]  battlefield 可视化与仿真快照字段一致
- [ ] 不影响无 Web 时的 CLI 训练

---

## 5. 明确不优先迁移的模块

| 模块 | 路径 | 原因 |
|------|------|------|
| 整份 CAC env_base | `D:\CAC\envs\JSBSim\envs\env_base.py` | 单体过大，缺陷会一并引入 |
| 战术系统（先期） | `D:\CAC\envs\JSBSim\systems\tactics\` | 复杂、依赖 Web DB，集成不完整 |
| 集群控制（CAC 实现） | `D:\CAC\envs\JSBSim\systems\cluster_control\` | 不迁移；LAG 按 [technical_requirements_implementation_plan.md](technical_requirements_implementation_plan.md) 在 `systems/cluster/` 重建 |
| Selfplay mixin | `D:\CAC\runner\selfplay_mixin.py` | 源码质量风险；LAG Runner 更清晰 |
| Web 平台（先期） | `D:\CAC\web\` | 依赖全链路，应最后接入 |
| 发现报告产物 | `D:\CAC\discovery_output\` | 生成物，非源码 |
| 恢复目录 | `D:\CAC\_recovery*` | 非权威源码 |
| 顶层 utils/config_manager | `D:\CAC\utils\config_manager.py` | CAC 内已标记 deprecated |

---

## 6. LAG 与 CAC 模块对照

| 能力 | LAG-master | CAC | 重建策略 |
|------|------------|-----|----------|
| env_base | ~240 行 | ~2100 行 | **保留 LAG，增量扩展** |
| 导弹 | `core/simulatior.py` 比例导引 | `systems/missiles/` 多型号 | Adapter + 逐步替换 |
| 配置 | 场景 yaml | yaml + system_configs | 阶段 2 引入 system_configs |
| 算法 | PPO、MAPPO | + SAC/TD3/Attention | 阶段 6 |
| Runner | jsbsim / selfplay / share | + offpolicy / human / mixin | 保留 LAG 结构，按需加 runner |
| 场景 | 最多 2v2 | 3v3、4v4、human | 阶段 5 |
| 日志 | SwanLab（`--use-swanlab`）+ `metrics.csv` fallback | SwanLab | **已完成** |
| Web | 无 | 全栈 | 阶段 6 |
| 测试 | test_jsbsim、test_ppo | systems smoke、backend smoke | **保留 LAG 测试，逐阶段追加** |

---

## 7. 每阶段固定工作流

```text
1. 阅读 CAC 对应子系统规格（`docs/jsbsim_subsystems/0X_*.md`）并对照 CAC 同名实现（如 `systems/formation/`），提取接口与数据结构
2. 在 LAG 实现该阶段最小版本（不整文件复制 CAC，但保持 yaml 字段、info 键名、枚举语义一致）
3. 扩展 tests/test_jsbsim.py 或新增 smoke test
4. pytest 全绿
5. 短训练冒烟（见 feature_development_guide 第 11 节）
6. 更新本文档阶段 checkbox
7. 进入下一阶段
```

---

## 8. 阶段 1 开工清单（可直接执行）

### 8.1 阅读

- [ ] 本文档阶段 1 与验收门槛
- [ ] `D:\CAC\docs\jsbsim_subsystems\01_core_env_config.md`
- [ ] [feature_development_guide.md](feature_development_guide.md) 第 1、11 节

### 8.2 实现

- [x] 新建 `envs/JSBSim/core/step_context.py`
- [x] 新建 `envs/JSBSim/core/event_bus.py`
- [x] 新建 `envs/JSBSim/core/scheduler.py`
- [x] 重构 `env_base.step()` 调用 scheduler（**对外行为不变**）
- [x] `multiplecombat_env.step()` 同步使用 scheduler
- [x] 各 Env `reset()` 调用 `_on_episode_reset()` 清空 EventBus
- [ ] 可选：阶段名 debug 日志（`SimulationScheduler(trace_phases=True)`）

### 8.3 验证

```bash
# 项目根目录
pytest tests/test_jsbsim.py -v
```

- [x] 全部通过（32 passed，约 13 min）
- [x] 可复现性由 test_jsbsim 覆盖

### 8.4 文档

- [ ] 在本文件阶段 1 验收项打勾
- [ ] 若接口稳定，在 `feature_development_guide.md` 增加「仿真调度层」一节（可选）

---

## 9. 与 feature_development_guide 的分工

| 文档 | 覆盖范围 |
|------|----------|
| **simulation_rebuild_plan.md**（本文） | CAC → LAG 仿真子系统重建：骨架、配置、武器、传感器、阶段顺序 |
| **feature_development_guide.md** | 在已有 env 上新增 Task / scenario / 训练模式时的接线与测试 |

两者关系：

```text
仿真重建（本文）          功能开发（feature_development_guide）
        ↓                              ↓
   env 以下新增能力              Task / Runner / 训练脚本扩展
        ↓                              ↓
              合并后形成完整 CAC 能力
```

阶段 5 及以后，每新增 Task 或 scenario，**同时**参照两份文档。

---

## 阶段 1–5 收口验收（Gate G5+）

**2026-06-24** 全量回归通过，仿真重建主线（阶段 1–5）正式收口。

**验收文档：** [simulation_acceptance_report.md](simulation_acceptance_report.md)（总册）；分册见感知/通信/指挥 `*_acceptance_report.md`。

```bash
pytest tests/ -v
# 214 passed in ~4695 s (~1 h 18 min)，Python 3.8.20 / Windows
```

| 测试模块 | 覆盖范围 |
|----------|----------|
| `test_jsbsim.py` | 环境步进、vec env、短训练冒烟（含 3v3/4v4、CommandSelfplay、self-play、vsBaseline、`--use-prior`） |
| `test_scheduler.py` / `test_coordination.py` | 调度流水线、协同执行阶段顺序 |
| `test_system_configs.py` | 统一配置加载与隔离 |
| `test_weapon_system.py` / `test_subsystems_integration.py` | 武器许可链、导弹生命周期、子系统管线 |
| `test_sensor_system.py` / `test_obs_extensions.py` | 雷达/通信/态势、obs 扩展 |
| `test_formation_system.py` / `test_command_decision.py` | 编队、指挥决策 |
| `test_ppo.py` | PPO/MAPPO 网络与 buffer（训练链路未改） |

**日常维护：** 见 [maintenance_runbook.md](maintenance_runbook.md)（三层回归 + demo + benchmark）。

**结论：** 阶段 1–5 交付物稳定；`enable_*` 子系统关闭时与 LAG 基线行为一致；开启时各 Gate（G1–G5）用例均绿。阶段 6（训练增强 / Web）为可选后续，不阻塞当前仿真与 CLI 训练使用。

---

## 进度追踪

| 阶段 | 状态 | 完成日期 | 备注 |
|------|------|----------|------|
| 1 仿真骨架 | ✅ 已完成 | 2026-06-09 | test_jsbsim 32 passed + test_scheduler 3 passed |
| 2 统一配置 | ✅ 已完成 | 2026-06-09 | system_configs/ 已接入 env_base |
| 3 武器导弹 | ✅ 已完成 | 2026-06-23 | try_launch 许可链 + 导弹重放可复现测试 |
| 4 传感器感知 | ✅ 简化版已完成 | 2026-06-16 | 雷达 ON/OFF 扫描+通信+态势；导弹沿用 LAG |
| 5 Task 扩展 | ✅ 已收口 | 2026-06-24 | 3v3/4v4 + 编队 + 指挥 + 协同；全量 214 passed |
| 5f 评估补齐 | ✅ 已完成 | 2026-06-24 | E1–E3 + NoWeapon/ShootMissile 验收 + benchmark + [assessment_acceptance_report.md](assessment_acceptance_report.md) |
| 5e 指标验收 | ⏸ Phase 1 完成 | 2026-06-24 | ClusterSnapshot + UDP；P2 集群编排待开工 |
| 6 训练与 Web | ⏸ 未开始（可选） | — | 非必须；CLI 训练已可用 |

---

## 小结

**方案 = LAG 当地基 + CAC 文档当蓝图 + 六阶段增量重建 + 每阶段测试门禁。**

**阶段 1–5 已画句号**（2026-06-24，`pytest tests/` 214 passed）。**阶段 5f 评估层**（威胁/战场/效能）已补齐，验收场景 `3v3/NoWeapon/AssessmentAcceptance` 与 `3v3/ShootMissile/AssessmentAcceptance`，报告见 [assessment_acceptance_report.md](assessment_acceptance_report.md)，benchmark 见 `scripts/benchmark/run_episodes.py`。**指标验收 Phase 1**（ClusterSnapshot + UDP）已完成；**Phase 2 集群编排及以后已冻结**，见 [delivery_closure.md](delivery_closure.md)。后续如需恢复开发，可从 Phase 2 或阶段 6 择一开工。
