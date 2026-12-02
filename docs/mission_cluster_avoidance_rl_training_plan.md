# 集群避障专用 RL 训练计划

| 项目 | 内容 |
|------|------|
| **文档版本** | v0.1-plan |
| **状态** | 计划文档，**尚未实现** |
| **上级文档** | [mission_rl_training_master_plan.md](./mission_rl_training_master_plan.md) |
| **目标** | 训出 **编队/集群在威胁与约束下安全机动、重规划、到达航点** 行为 |
| **验收 yaml 模板** | `envs/JSBSim/configs/5v5/NoWeapon/ClusterAvoidance_*.yaml` |
| **关键子系统** | `path_planning`（`threat_avoidance` 模式）、formation、communication |

---

## 0. 任务语义

| 维度 | 说明 |
|------|------|
| **避什么** | 静态禁飞区、威胁暴露、友机间隔、地形/边界（按想定配置） |
| **成功** | 全员存活到达终点 / 完成 patrol 且无碰撞 / replan 成功率达标 |
| **失败** | 碰撞、越界、超时、威胁暴露超阈值 |
| **与 recon 区别** | 不强调 discover track；强调 **clearance + path feasibility** |

现有 `ClusterAvoidance_Closed.yaml` 已开：

```yaml
enable_path_planning: true
path_planning_mode: threat_avoidance
command_path_planning_linkage: true
cluster_preset: cluster_avoidance
flight_mode: rule_only   # 训练需改为 rl
```

---

## 1. 成功标准

| 指标 | 定义 |
|------|------|
| **min_separation_m** | 友机/障碍最小间隔 |
| **threat_exposure_s** | 在威胁区内的累计时间 |
| **replan_count** | 路径重规划次数（`cluster_metrics` 已有 stub） |
| **waypoint_progress** | 航点/走廊完成度 |
| **collision_free_rate** | 无碰撞 episode 比例 |

| 阶段 | 通过 |
|------|------|
| AV0 | AvoidanceTracker + CSV |
| AV1 | 2 机 1 障碍：collision_free ≥ 80% |
| AV2 | 5v5 编队：threat_exposure 低于随机基线 30% |

---

## 2. 架构

```text
ClusterAvoidanceTrain.yaml
  enable_path_planning: true
  path_planning_mode: threat_avoidance
  cluster_preset: cluster_avoidance
  flight_mode: rl
        ↓
AvoidanceTracker（间隔、威胁暴露、replan 事件）
  + ClearanceReward（距离障碍/友机 shaping）
  + ThreatExposurePenalty
  + PathProgressReward（沿 planner 路径前进）
  + FormationKeepingReward（可选，编队避障）
        ↓
MAPPO；无对手或静态威胁场
        ↓
reports/avoidance/
```

**控制权决策（重要）**：

| 模式 | 适用阶段 |
|------|----------|
| **RL 全控** | AV1 简化想定 |
| **RL + path 引导 blend** | AV2：`enable_action_blender: true`，weight 0→0.2 schedule |
| **planner 出航点、RL 跟踪** | 验收 demo；训练后期可选 |

---

## 3. 分阶段计划

### Phase AV0 — 度量（2–3 天）

| 项 | 动作 |
|----|------|
| Tracker | `AvoidanceTracker`：读 `path_planning`、`formation`、agent 间距 |
| 威胁 | 复用 battlefield / threat 配置（需在想定 yaml 定义威胁区） |
| 场景 | `ClusterAvoidance_Closed.yaml` → `2v0/AvoidanceBaseline.yaml`（2 机、无对抗） |

### Phase AV1 — Task + Reward（3–5 天）

**新增**：

- `tasks/avoidance_task.py`
- `reward_functions/clearance_reward.py`
- `reward_functions/threat_exposure_penalty.py`
- `reward_functions/path_progress_reward.py`

```yaml
task: hierarchical_multiplecombat_avoidance
ClearanceReward_safe_dist_m: 500
ThreatExposurePenalty_scale: -0.1
PathProgressReward_scale: 0.03
enable_event_driven_reward: false
```

### Phase AV2 — 想定扩展（1–2 周）

| 想定 | 内容 |
|------|------|
| `2v0/NoWeapon/AvoidanceTrain.yaml` | 双机过威胁走廊 |
| `5v5/NoWeapon/AvoidanceTrain.yaml` | 编队 + `ClusterAvoidance` 拓扑 |
| 动态威胁 | 后期：移动 SAM 圈或时间窗威胁 |

**脚本**：`scripts/train_avoidance_2v0.sh`、`train_avoidance_5v5.sh`

### Phase AV3 — Eval + Web

- CSV：min_separation、exposure、replan
- Web：绘制威胁区、规划路径、编队间距

---

## 4. 想定要素（待 yaml 落地）

需在 `battlefield` 或专用 `avoidance_zones` 段定义：

```yaml
# 草案 — 实施时纳入 scenario_loader
avoidance_zones: [
  { id: sam_1, center: [120.05, 60.02, 0], radius_m: 15000, severity: 1.0 },
]
waypoints: [
  { id: wp1, position: [120.1, 60.05, 6000], radius_m: 2000 },
]
success_condition: all_agents_reach_wp1
```

---

## 5. 代码清单

- [ ] `systems/mission/avoidance_tracker.py`
- [ ] `tasks/avoidance_task.py`
- [ ] `reward_functions/clearance_reward.py`
- [ ] `reward_functions/threat_exposure_penalty.py`
- [ ] `reward_functions/path_progress_reward.py`
- [ ] `configs/2v0/NoWeapon/AvoidanceTrain.yaml`
- [ ] `system_configs/scenario_loader.py` — 解析 avoidance_zones（若需要）
- [ ] `tests/test_avoidance_tracker.py`

---

## 6. 风险

| 风险 | 缓解 |
|------|------|
| planner 与 RL 双重控制 | AV1 全 RL；AV2 才 blend |
| 5v5 碰撞样本稀疏 | 课程从 2 机开始；collision 大惩罚 |
| path_planning 耗时 | 降低 replan 频率；训练用简化威胁 |

---

## 7. 变更记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v0.1-plan | 2026-06-25 | 初版 |
