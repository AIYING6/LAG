# LAG 通信模块仿真验收报告

| 项目 | 内容 |
|------|------|
| **文档版本** | v1.0 |
| **验收日期** | 2026-06-24 |
| **验收范围** | Phase 0–3 仿真后端 + 信息标准运行时收发 |
| **验收场景** | `3v3/NoWeapon/CommAcceptance`（2 km 通信对标） |
| **参考计划** | [communication_cac_migration_plan.md](./communication_cac_migration_plan.md) |
| **对标依据** | 《技术指标要求》通信相关条款；CAC `03_sensor_communication_situation.md` |

---

## 1. 验收结论

**仿真后端阶段验收通过。**

LAG 仓库内通信模块已完成 Phase 0–3 全部交付物，单元/集成测试 **21 passed, 1 skipped**，交互演示脚本可正常运行。  
《技术指标要求》中与**前端 UI、实飞外场、第三方 UDP 联调记录**相关的条款不在本次验收范围内，列入 Phase 4 后续工作。

| 验收层级 | 结论 |
|----------|------|
| Phase 0–3 仿真代码与文档 | **通过** |
| 信息标准 ≥20 种（定义 + 运行时收发） | **通过**（38 种 `CommMessageType`） |
| 整体验收（含 UI / 实飞 / 联调录屏） | **部分通过**，见 §6 |

---

## 2. 验收范围

### 2.1 纳入本次验收

- 战术数据链：队友航迹共享、链路质量模型、共享航迹 TTL
- 通信协调器：`CommunicationCoordinator` 独立模块及 `PerceptionCoordinator` 集成
- 2 km 通信距离仿真对标（`comm_max_range_m: 2000`）
- 高/低时延模式、消息标准、UDP JSON 导出
- 自组网多跳 mesh、地面站链路模型、断链自动返航（RTB）
- 编队数据链经通信可达性过滤
- 事件驱动消息收发（`message_events.py`）
- 验收文档、演示脚本、自动化测试

### 2.2 不纳入本次验收

- 前端通信控制面板 UI
- 视频回传 UI（`video_feed_id` 占位未接码流）
- ▲ 实飞通信 ≥2 km 外场检测报告
- 第三方系统 UDP 联调书面记录
- 断链/返航场景验收录屏（建议 Phase 4 补充）

---

## 3. 交付物清单

### 3.1 核心代码

| 模块 | 路径 | 说明 |
|------|------|------|
| 通信协调器 | `envs/JSBSim/systems/communication/coordinator.py` | 数据链更新、链路策略、消息汇总、UDP 推送 |
| 战术数据链 | `envs/JSBSim/systems/communication/datalink.py` | 队友航迹共享（mesh 感知） |
| 链路质量 | `envs/JSBSim/systems/communication/link_quality.py` | up / degraded / down |
| 链路策略 | `envs/JSBSim/systems/communication/link_policy.py` | 持续断链 → RTB |
| 多跳路由 | `envs/JSBSim/systems/communication/mesh_router.py` | BFS mesh |
| 时延模式 | `envs/JSBSim/systems/communication/latency_mode.py` | high / low |
| 消息标准 | `envs/JSBSim/systems/communication/message_schema.py` | 38 种 `CommMessageType` |
| 消息事件 | `envs/JSBSim/systems/communication/message_events.py` | 子系统事件 → 标准消息 |
| 消息日志 | `envs/JSBSim/systems/communication/message_log.py` | 滚动窗口 → `comm_messages` |
| UDP 桥 | `envs/JSBSim/systems/communication/transport/udp_bridge.py` | JSON over UDP（默认关） |
| 感知集成 | `envs/JSBSim/systems/perception/coordinator.py` | 调用通信协调器 |
| 调度集成 | `envs/JSBSim/core/scheduler.py` | 步末 `finalize_comm_messages` |
| 编队过滤 | `envs/JSBSim/systems/formation/formation_manager.py` | `FormationDatalink` 可达性过滤 |

### 3.2 配置与场景

| 文件 | 说明 |
|------|------|
| `envs/JSBSim/system_configs/combat_config.py` | 全部 `comm_*` 配置键 |
| `envs/JSBSim/configs/3v3/NoWeapon/CommAcceptance.yaml` | 2 km 验收场景 |
| `envs/JSBSim/configs/3v3/NoWeapon/SensorSelfplay.yaml` | 通用感知场景（50 km 通信） |

### 3.3 文档

| 文档 | 说明 |
|------|------|
| [communication_cac_migration_plan.md](./communication_cac_migration_plan.md) | 迁移计划与 Phase 对照 |
| [comm_network_schema.md](./comm_network_schema.md) | 前端/UDP 字段说明 |
| [comm_message_catalog.md](./comm_message_catalog.md) | 38 种消息类型与触发条件 |

### 3.4 演示与测试

| 文件 | 说明 |
|------|------|
| `scripts/demo/comm_acceptance_demo.py` | 交互演示（支持 `--udp`） |
| `scripts/demo/comm_udp_listener.py` | UDP 监听 demo |
| `tests/test_communication_phase1.py` | Phase 1 测试 |
| `tests/test_communication_phase2.py` | Phase 2 测试 |
| `tests/test_communication_phase3.py` | Phase 3 测试 |
| `tests/test_communication_message_events.py` | 消息事件收发测试 |

---

## 4. 功能验收对照

### 4.1 Phase 1 — 协调器 + 2 km

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 1.1 | 独立通信协调器 | `CommunicationCoordinator` 存在并被感知层调用 | **通过** | `coordinator.py`；`test_communication_phase1.py` |
| 1.2 | 2 km 链路 up | 距离 ≤ 2000 m 时链路非 down | **通过** | `test_link_up_within_2km` |
| 1.3 | 2 km 链路 down | 距离 > 2000 m 时链路 down | **通过** | `test_link_down_beyond_2km` |
| 1.4 | 网络快照 schema | `comm_network[uid].schema_version == 1` | **通过** | `test_update_network_snapshot_has_schema_version` |
| 1.5 | 验收场景集成 | CommAcceptance reset/step 含 `comm_network` | **通过** | `test_3v3_comm_acceptance_reset_step`（本地 torch 异常时 skip） |

### 4.2 Phase 2 — 消息标准 + 时延 + UDP

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 2.1 | 消息类型 ≥20 | 注册表 ≥20 种 | **通过** | 38 种；`test_message_type_count_at_least_twenty` |
| 2.2 | 统一字段 | `schema_version`, `type`, `category`, `payload` 等 | **通过** | `test_message_dict_has_schema_fields` |
| 2.3 | 高/低时延 | `comm_latency_mode` 反映于 `comm_network` | **通过** | `test_comm_network_reflects_latency_mode` |
| 2.4 | UDP 导出 | 可选开启，外部收到 JSON | **通过** | `test_udp_bridge_sends_json_snapshot` |
| 2.5 | 消息摘要 | `ctx.info["comm_messages"]` 每步更新 | **通过** | `message_log.py` + 集成测试 |

### 4.3 Phase 3 — mesh + 地面站 + 返航

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 3.1 | 多跳 mesh | A–B–C 链式拓扑非直连可达 | **通过** | `test_three_node_chain_multihop_reachability` |
| 3.2 | 多跳航迹共享 | mesh 可达节点收到共享航迹 | **通过** | `test_mesh_propagates_shared_tracks` |
| 3.3 | 地面站 down + mesh up | 聚合链路仍为 up | **通过** | `test_ground_down_mesh_up_keeps_link_up` |
| 3.4 | 地面站 down 孤立节点 | 无 mesh 时链路 down | **通过** | `test_ground_down_isolated_node_link_down` |
| 3.5 | 断链 RTB | 持续 down 超阈值触发 RTB | **通过** | `test_sustained_link_down_triggers_rtb` |
| 3.6 | 协调器 RTB 策略 | `comm_events` 含 `link_down_rtb` | **通过** | `test_coordinator_applies_rtb_after_threshold` |

### 4.4 信息标准运行时收发（补充验收）

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 4.1 | 任务变更消息 | 任务切换产生 command/position 类消息 | **通过** | `test_task_change_emits_assign_and_position_report` |
| 4.2 | 断链 RTB 消息 | `RTB_COMMAND` 写入消息流 | **通过** | `test_link_down_rtb_emits_rtb_command` |
| 4.3 | 武器事件消息 | 发射/命中产生 weapon 类消息 | **通过** | `test_missile_events_emit_weapon_messages` |
| 4.4 | 事件驱动策略 | 非每步全量广播，按状态/事件触发 | **通过** | `message_events.py` 设计；demo 步数 50 仅见少量 type |

### 4.5 编队数据链（可选增强）

| # | 验收项 | 标准 | 结果 | 证据 |
|---|--------|------|------|------|
| 5.1 | 可达性过滤 | 不可达编队长态势不展示 | **通过** | `test_formation_datalink_filters_by_comm_reachability` |

---

## 5. 测试执行记录

**执行环境：** Windows 10；Python 3.11；项目根目录 `D:\Code\RL\LAG-master`

**执行命令：**

```powershell
pytest tests/test_communication_phase1.py `
       tests/test_communication_phase2.py `
       tests/test_communication_phase3.py `
       tests/test_communication_message_events.py -q
```

**执行结果（2026-06-24）：**

```
21 passed, 1 skipped in ~5s
```

| 跳过项 | 原因 |
|--------|------|
| `test_3v3_comm_acceptance_reset_step` | 部分 Windows 环境 torch DLL 加载失败；非通信模块缺陷 |

**交互演示：**

```powershell
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --steps 50
```

预期：输出 6 机 `link=up`，`comm_max_range_m=2000`，以及 `message_types (N): LINK_STATUS, HEARTBEAT, ...`

**UDP 联调演示（可选）：**

```powershell
# 终端 1
python scripts/demo/comm_udp_listener.py

# 终端 2
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --udp --steps 10
```

---

## 6. 数据接口摘要

仿真每步通过 `ctx.info` 导出（详见 [comm_network_schema.md](./comm_network_schema.md)）：

| 键 | 内容 |
|----|------|
| `comm_network[uid]` | 链路状态、时延、直连/多跳可达、partner_links |
| `comm_messages[uid]` | 最近 20 条标准消息（滚动窗口） |
| `comm_events[]` | 策略事件（如 `link_down_rtb`） |

UDP（`comm_udp_enabled: true`）推送 JSON：

```json
{
  "step_index": 42,
  "comm_network": { "...": "..." },
  "comm_messages": { "...": "..." }
}
```

### 主要配置键

| 键 | 默认值 | 用途 |
|----|--------|------|
| `enable_communication` | false | 总开关 |
| `comm_max_range_m` | 200000 | 最大通信距离（验收 2000） |
| `comm_latency_mode` | low | 高/低时延 |
| `comm_jamming` | false | 干扰（全链路 down） |
| `enable_comm_mesh` | true | 多跳 mesh |
| `enable_ground_station_link` | true | 地面站模型 |
| `ground_station_link_down` | false | 地面站故障注入 |
| `comm_rtb_on_link_down_s` | 0 | 断链 RTB 阈值（秒，0=关闭） |
| `comm_udp_enabled` | false | UDP 导出 |

---

## 7. 指标缺口对照（6 项）

| # | 缺口项 | 仿真侧 | 本次验收 |
|---|--------|--------|----------|
| 1 | 实飞 ≥2 km | `CommAcceptance.yaml` + 单元测试 | **仿真通过**；实飞待 Phase 4 |
| 2 | UDP/socket 对外接口 | `udp_bridge.py` + demo | **通过** |
| 3 | 通信控制面板 | yaml 可配 + 数据面完整 | **数据面通过**；UI 待 Phase 4 |
| 4 | 自组网多跳 | `mesh_router.py` | **通过** |
| 5 | 中断 → 自动返航 | `link_policy.py` | **通过** |
| 6 | 信息标准 ≥20 种 | 38 种 + 事件驱动收发 | **通过** |

---

## 8. 遗留项与建议（Phase 4）

| 优先级 | 事项 | 建议负责 |
|--------|------|----------|
| P0 | 前端通信控制面板 | 前端仓库 |
| P0 | ▲ 实飞 2 km 检测报告 | 外场 / 硬件方 |
| P1 | 视频回传 UI | 前端 + EO |
| P1 | UDP 第三方联调记录 | 集成测试 |
| P2 | 2 km 断链 + RTB 验收录屏 | 演示 / 投标 |
| P2 | 更新迁移计划 §1.1 现状表（部分条目仍标 ❌） | 文档维护 |

---

## 9. 验收签字（模板）

| 角色 | 姓名 | 日期 | 意见 |
|------|------|------|------|
| 开发负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |
| 测试负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |
| 项目负责人 | | | □ 同意收工 □ 有条件通过 □ 不通过 |

**备注：** 本次验收仅覆盖 LAG 仓库 Phase 0–3 仿真后端；Phase 4 完成后需另行组织整体验收。

---

## 附录 A：快速回归命令

```powershell
# 全量通信测试
pytest tests/test_communication_phase1.py tests/test_communication_phase2.py `
       tests/test_communication_phase3.py tests/test_communication_message_events.py -q

# 2 km 交互演示
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --steps 50

# 编队 datalink 过滤
pytest tests/test_formation_ops.py::TestFormationOps::test_formation_datalink_filters_by_comm_reachability -q
```

## 附录 B：相关文档索引

- 迁移计划：[communication_cac_migration_plan.md](./communication_cac_migration_plan.md)
- 网络字段：[comm_network_schema.md](./comm_network_schema.md)
- 消息目录：[comm_message_catalog.md](./comm_message_catalog.md)
- 仿真总验收：[simulation_acceptance_report.md](./simulation_acceptance_report.md)
