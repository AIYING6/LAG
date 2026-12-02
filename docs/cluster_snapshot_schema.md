# ClusterSnapshot 统一数据面 Schema

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **Schema 版本** | `schema_version: 1` |
| **生成入口** | `env.get_cluster_snapshot(info)` / `info["cluster_snapshot"]`（`enable_cluster_snapshot: true`） |
| **UDP 出口** | `comm_udp_enabled: true` → 步末广播完整 snapshot |
| **关联计划** | [technical_requirements_implementation_plan.md](./technical_requirements_implementation_plan.md) Phase 1 |

---

## 1. 目的

将分散在 `ctx.info` 各子系统中的运行时数据聚合为 **单一 JSON 文档**，满足《技术指标要求》：

- **1-1** 三类信息分类（感知 / 指挥 / 通信）
- **1-2** 统一数据标准，信息条目 **>20**
- **总体 5** 统一任务态势图数据面（仿真后端；可视化在 Phase 4）

---

## 2. 三类信息分类

| 类 | 标识 | Snapshot 字段 | 说明 |
|----|------|---------------|------|
| **感知类** | `perception` | `sensors`, `situation`, `unified_picture`, `battlefield` | 雷达、融合航迹、威胁/战场评估 |
| **指挥类** | `command` | `command_decision`, `command_plans`, `commands`, `task_assignment`, `command_tracking`, `command_reposition`, `path_planning`, `execution_metrics`, `cluster`, `cluster_metrics` | 决策、任务、路径、集群阶段（P2 填充） |
| **通信类** | `communication` | `comm_network`, `comm_messages`, `comm_events` | 链路质量、标准消息、链路事件 |

通信消息类型细目见 [comm_message_catalog.md](./comm_message_catalog.md)（34 种 `CommMessageType`）。

---

## 3. 顶层字段

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `schema_version` | int | ✅ | 固定 `1` |
| `step` | int | ✅ | 当前仿真步（与 `current_step` 一致） |
| `step_index` | int | ✅ | UDP 兼容别名 |
| `sim_time` | float | ✅ | `step × time_interval`（秒） |
| `scenario` | string | ✅ | 场景路径，如 `3v3/NoWeapon/AssessmentAcceptance` |
| `features_enabled` | object | ✅ | 子系统开关快照 |
| `cluster` | object | ✅ | 集群编排占位（P2：`preset` / `phase` / `decision_mode`） |
| `agents` | array | ✅ | 统一 agent 数组（位置、任务、编队） |
| `execution_metrics` | object | ⏸ | 从 `command_decision[*].execution_metrics` 聚合 |
| `cluster_metrics` | object | ⏸ | P2：覆盖率、BDA 等 |
| `engagement_rule` | string | ✅ | 交战规则 |
| `comm_max_range_m` | float | ✅ | 通信最大距离 |
| `aircraft_catalog` | object | ⏸ | 机型目录 |
| `sensors` | object | ⏸ | 按 agent 的传感器快照 |
| `situation` | object | ⏸ | 态势 / 威胁 |
| `unified_picture` | object | ⏸ | 融合图景 |
| `comm_network` | object | ⏸ | 链路状态 |
| `comm_messages` | object | ⏸ | 标准消息滚动窗口 |
| `comm_events` | array | ⏸ | 链路策略事件 |
| `formation` | object | ⏸ | 单机编队偏差 |
| `formations` | object | ⏸ | 编队状态 |
| `formation_store` | object | ⏸ | 编队存储索引 |
| `formation_datalink` | object | ⏸ | 编队数据链可见性 |
| `formation_events` | array | ⏸ | 编队变更事件 |
| `command_decision` | object | ⏸ | 长机决策 |
| `command_plans` | object | ⏸ | 任务方案索引 |
| `commands` | object | ⏸ | 待执行命令 |
| `task_assignment` | object | ⏸ | 任务分配 |
| `command_tracking` | object | ⏸ | 追踪模式 |
| `command_reposition` | array | ⏸ | 自动补位 |
| `path_planning` | object | ⏸ | 路径规划 |
| `battlefield` | object | ⏸ | 战场评估 |
| `effectiveness` | object | ⏸ | 作战效能 |
| `remaining_missiles` | object | ⏸ | 剩余导弹 |

⏸ = 子系统未开启时不出现。顶层字段合计 **≥20**（验收场景全开时通常 **25+**）。

---

## 4. `agents[]` 元素

```json
{
  "uid": "A0100",
  "color": "Red",
  "alive": true,
  "aircraft_type": "f16",
  "formation_id": "red_a",
  "formation_role": "leader",
  "position": [x, y, z],
  "velocity": [vx, vy, vz],
  "assigned_task": "patrol",
  "assigned_target_id": null,
  "assigned_waypoint": null
}
```

---

## 5. `cluster` 占位（Phase 2 填充）

```json
{
  "preset": null,
  "decision_mode": "software_closed",
  "phase": "idle",
  "flight_mode": "rule_only"
}
```

| 字段 | P1 默认 | P2 计划值 |
|------|---------|-----------|
| `preset` | `null` | `search` / `cluster_avoidance` / `track_strike` |
| `decision_mode` | `software_closed` | `open_loop` / `software_closed` / `human_in_loop` |
| `phase` | `idle` | `takeoff` / `patrol` / `engage` / `rtb` … |
| `flight_mode` | `rule_only` | `rule_only` / `rl` / `rl_blend` |

---

## 6. 配置开关

```yaml
# 写入 info["cluster_snapshot"]（每步）
enable_cluster_snapshot: false

# 步末 UDP 广播完整 ClusterSnapshot（仍兼容 comm_network / comm_messages 顶层键）
comm_udp_enabled: false
comm_udp_host: 127.0.0.1
comm_udp_port: 17777
```

**默认全部关闭**，对现有训练/仿真无影响。

---

## 7. 代码入口

| 组件 | 路径 |
|------|------|
| 构建器 | `envs/JSBSim/systems/cluster/snapshot.py` |
| Env API | `envs/JSBSim/envs/env_base.py` → `get_cluster_snapshot()` |
| UDP | `envs/JSBSim/systems/communication/transport/udp_bridge.py` |
| 测试 | `tests/test_cluster_snapshot.py` |

---

## 8. 示例（节选）

```json
{
  "schema_version": 1,
  "step": 12,
  "sim_time": 2.4,
  "scenario": "3v3/NoWeapon/AssessmentAcceptance",
  "features_enabled": {
    "sensor_system": true,
    "communication": true,
    "command_decision": true,
    "threat_assessment": true
  },
  "cluster": {
    "preset": null,
    "decision_mode": "software_closed",
    "phase": "idle",
    "flight_mode": "rule_only"
  },
  "agents": [
    {
      "uid": "A0100",
      "color": "Red",
      "alive": true,
      "position": [0.0, 11112.0, 6096.0],
      "velocity": [243.84, 0.0, 0.0],
      "assigned_task": "patrol"
    }
  ],
  "situation": { "A0100": { "threat_score": 0.72 } },
  "command_decision": { "A0100": { "recommended_action": "patrol" } },
  "comm_network": { "A0100": { "link_state": "up" } },
  "cluster_metrics": {}
}
```

---

## 9. 修订记录

| 版本 | 日期 | 说明 |
|------|------|------|
| v1.0 | 2026-06-24 | Phase 1 初版：聚合 info + agents 数组 + UDP 全量广播 |
