# LAG 通信模块 CAC 借鉴迁移计划

> 目标：对标《技术指标要求》与 CAC `03_sensor_communication_situation.md`，在 LAG 六模块架构下补齐**通信网络**能力（不仅是感知侧战术数据链）。  
> 原则：**先满足 ★/▲ 验收条款的数据面与可演示能力，再扩展 UI 与实飞**；优先移植 CAC 已验证逻辑，避免重复造轮子。

> **完成度快照（2026-06-24）：** Phase 0–3 ✅（仿真后端，见 [communication_acceptance_report.md](./communication_acceptance_report.md)）；Phase 4 未开始（前端 / 实飞）。  
> **维护说明：** §1.1 现状表以验收报告为准；本节历史 ❌ 条目已在 2026-06 后端交付中补齐。

---

## 1. 现状与差距

### 1.1 LAG 现状（`systems/communication/`）

| 能力 | 状态 | 代码位置 |
|------|------|----------|
| 队友雷达 contact 共享 | ✅ | `datalink.py` → `TeamDatalink` |
| 链路质量模型（up/degraded/down） | ✅ | `link_quality.py` → `CommLinkMonitor` |
| 时延 / 丢包 / 距离 / 干扰 | ✅ | `comm_latency_ms`、`comm_packet_loss`、`comm_jamming` |
| 高/低时延模式 | ✅ | `latency_mode.py` + `comm_latency_mode` |
| 通信中断 → 共享航迹 TTL 衰减 | ✅ | `datalink.share()` + `sensor_system.decay_shared_tracks()` |
| 每步 `comm_network` 快照 | ✅ | `CommunicationCoordinator` → `ctx.info["comm_network"]` |
| 编队态势共享（独立通道） | ✅ | `formation/formation_manager.py` → `FormationDatalink` |
| 通信协调器（独立模块入口） | ✅ | `communication/coordinator.py` |
| 多跳 / 自组网路由 | ✅ | `mesh_router.py` + `enable_comm_mesh` |
| 地面站受限模型 | ✅ | `enable_ground_station_link` + `ground_station_link_down` |
| 通信中断 → 自动返航 | ✅ | `command/reposition.py` + `comm_rtb_on_link_down_s` |
| UDP/socket 对外数据接口 | ✅ | `transport/udp_bridge.py` + `ClusterSnapshot` |
| 信息标准（≥20 条目） | ✅ | `message_schema.py` + `message_events.py` → 38 种消息 |
| 通信控制面板（UI） | ❌ | 待前端对接 |
| 视频流回传 | ⏸ | EO `video_feed_id` 占位 |
| 实飞通信 ≥2 km | ❌ | 实飞环节，非仿真仓库 |

### 1.2 CAC 可借鉴源（`D:\CAC\envs\JSBSim\`）

| CAC 路径 | 借鉴价值 |
|----------|----------|
| `systems/communication/comm_manager.py` | 链路时延/中断/质量、地面站受限模型 |
| `systems/communication/datalink.py` | 概率丢包、消息类型、TTL |
| `system_configs/cluster_control_config.py` | 通信距离、干扰、自组网参数 |
| `docs/jsbsim_subsystems/03_sensor_communication_situation.md` | 规格与验收对照 |
| Web 平台通信面板 | UI 字段绑定参考（若存在） |

### 1.3 指标文档硬性要求（通信相关）

| 条款 | 要求 | 优先级 | 当前状态 |
|------|------|--------|----------|
| 节点面板 | 集群通信网络状态监测 | P0（数据面） | ✅ `comm_network`；❌ UI |
| 节点面板 | 通信控制面板（高/低时延、受限、中断、链路、网络监测） | P0 | ✅ 数据面；❌ UI |
| 节点面板 | UDP/socket 标准接口 | P0 | ✅ `udp_bridge` + snapshot |
| 节点面板 | 信息条目 ≥20 种 | P1 | ✅ 38 种消息 |
| ★ 总体 1 | 分层模块化网络架构，高/低时延，标准接口 | P0 | ✅ 仿真后端；UI 待 Phase 4 |
| ★ 总体 3 | 地面站受限时机间自组网维持编队 | P0 | ✅ mesh + 地面站模型 |
| 总体 4 | 通信中断时自动返航 | P1 | ✅ `comm_rtb_on_link_down_s` |
| 总体 7 | 通信监测 + 视频流回传 | P1 | ✅ 监测；⏸ 视频占位 |
| 总体 8 | 可视化：节点位置、链路状态、任务进度 | P1 | ❌ 前端 |
| ★ 软件表 2 | 统一数据标准，典型信息 >20 种 | P0 | ✅ `ClusterSnapshot` + 消息 catalog |
| ▲ 实飞 15 | 最大通信距离 ≥2 km，自主网，编队控制 ≥2 km | P0（实飞） | ✅ 仿真回归；❌ 硬件验证 |
| 自组网飞行 | 自动补位、自动返航（节点面板） | P1 | ✅ 后端；❌ UI |

**与感知计划的分工：** 感知 Phase 3 已完成「链路监测 + 共享航迹」最小集；本计划负责将其升级为独立**通信网络模块**，并补齐 ★/▲ 条款。

---

## 2. 目标架构

```
systems/
├── communication/
│   ├── __init__.py
│   ├── coordinator.py          # 【新】CommunicationCoordinator：统一入口
│   ├── datalink.py             # 扩展：消息类型、多跳、优先级
│   ├── link_quality.py         # 扩展：高/低时延模式、地面站链路
│   ├── mesh_router.py          # 【新】自组网路由（多跳 reachability）
│   ├── message_schema.py       # 【新】≥20 种标准消息 / 字段定义
│   ├── comm_manager.py         # 【新/迁】编排 datalink + link + mesh
│   └── transport/
│       ├── __init__.py
│       └── udp_bridge.py       # 【新】UDP/socket 对外推送（可选进程外）
├── perception/
│   └── coordinator.py          # 委托通信更新给 CommunicationCoordinator
├── formation/
│   └── formation_manager.py    # FormationDatalink 消费 comm 可达性
└── command/
    └── executor.py             # 通信中断触发返航 / 降级任务

system_configs/
├── comm_config.py              # 【新】通信专用配置（从 combat_config 拆出）
├── combat_config.py            # 保留兼容键，逐步 deprecated
└── scenario_loader.py          # 注册 comm_* 键

tests/
├── test_communication_phase1.py   # 协调器 + 2km 配置
├── test_communication_phase2.py   # 消息 schema + 高/低时延
├── test_communication_phase3.py   # 自组网多跳 + 地面站受限
└── test_communication_integration.py  # 全链路 + 返航联动
```

**设计约束：**

- 感知层继续消费「共享航迹」；**不**让 radar/fusion 直接读链路原始状态，统一经 `CommunicationCoordinator`。
- RL 训练默认关闭：`enable_communication=false` 时行为与现 LAG 一致。
- 实飞指标（▲ 2 km）通过**配置 + 演示脚本 + 外场报告**验收，仿真内用 `comm_max_range_m: 2000` 做逻辑回归。
- 前端只读 `ctx.info["comm_network"]` 与 `ctx.info["comm_messages"]`（新），不写仿真内核。

**每步输出（目标 schema）：**

```python
ctx.info["comm_network"] = {
    uid: {
        "schema_version": 1,
        "link_state": "up" | "degraded" | "down",
        "latency_mode": "low" | "high",           # Phase 2
        "latency_ms": float,
        "packet_loss": float,
        "ground_link_state": "up" | "down",        # Phase 3
        "mesh_reachable": [partner_uid, ...],      # Phase 3
        "partners_reachable": [...],
        "partner_links": { ... },
    }
}
ctx.info["comm_messages"] = { uid: [ {...}, ... ] }  # Phase 2，最近 N 条标准消息
```

---

## 3. 分阶段实施

### Phase 0：基线与差距冻结（0.5 天）✅ 已完成

**目的：** 确认感知侧 Phase 3 交付物，作为通信升级起点。

- [x] `TeamDatalink` + `CommLinkMonitor` + `comm_network` 输出
- [x] `test_perception_phase3.py` / `test_perception_integration.py`
- [x] 差距分析文档（本文 §1.3）
- [x] 将 `PerceptionCoordinator` 内通信逻辑迁移至 `CommunicationCoordinator`

**不改行为**，仅文档化当前 `comm_network` 字段（见 `link_quality.py::update_network`）。

---

### Phase 1：通信协调器 + ▲ 2 km 验收配置（P0，2 天）

**对标：** 模块化通信入口、实飞/仿真 2 km 距离约束、链路状态可配置演示

#### 1.1 新增 `CommunicationCoordinator`

- 从 `PerceptionCoordinator.update()` 抽出 datalink + link_monitor 调用
- `reset(env)` / `update(env, ctx)` 接口与 `PerceptionCoordinator` 对齐
- `PerceptionCoordinator` 改为组合调用，保持 `ctx.info["comm_network"]` 字段兼容

#### 1.2 配置与验收场景

新增 `envs/JSBSim/configs/3v3/NoWeapon/CommAcceptance.yaml`（或扩展 SensorSelfplay）：

```yaml
enable_communication: true
comm_max_range_m: 2000          # ▲ 实飞 2 km 仿真对标
comm_latency_ms: 50
comm_packet_loss: 0.0
comm_jamming: false
```

#### 1.3 测试

- [x] `test_communication_phase1.py`：2 km 内 link up、超距 link down
- [x] `test_communication_phase1.py::TestCommAcceptanceEnv`：CommAcceptance 集成（需 torch/JSBSim）
- [x] 回归：`test_perception_phase3.py` 全绿（行为不变）

---

### Phase 2：消息标准 + 高/低时延 + 控制面板数据面（P0，3–4 天）

**对标：** ★ 统一数据标准（>20 条目）、通信控制面板开关、UDP/socket 接口

#### 2.1 `message_schema.py`

**借鉴：** CAC datalink 消息枚举 + 指标文档「位置/状态/指令/反馈」

定义至少 20 种 `CommMessageType`，例如：

| 类别 | 示例类型 |
|------|----------|
| 位置 | `POSITION_REPORT`, `FORMATION_OFFSET`, `WAYPOINT` |
| 状态 | `HEALTH`, `FUEL`, `SENSOR_STATUS`, `LINK_STATUS` |
| 指令 | `TASK_ASSIGN`, `FORMATION_CMD`, `ATTACK_CMD`, `RTB_CMD` |
| 反馈 | `TASK_ACK`, `TASK_COMPLETE`, `LAUNCH_REPORT`, `HIT_REPORT` |
| 感知 | `TRACK_SHARE`, `FUSED_TRACK`, `THREAT_ALERT` |
| 网络 | `HEARTBEAT`, `TOPOLOGY_UPDATE`, `JAMMING_ALERT` |

每条消息统一字段：`msg_id`, `type`, `source_uid`, `dest_uid`, `timestamp_s`, `payload`, `priority`, `latency_class`。

#### 2.2 高/低时延模式

扩展 `CommLinkMonitor`：

```yaml
comm_latency_mode: low    # low | high
comm_high_latency_ms: 500
comm_low_latency_ms: 50
```

- `low`：战术数据链、共享航迹
- `high`：非关键态势同步（可丢包更高）
- 输出 `latency_mode` 到 `comm_network`

#### 2.3 UDP 对外桥接（仿真内可选）

`transport/udp_bridge.py`：

- 订阅 `ctx.info["comm_network"]` + 选定消息类型
- JSON over UDP（端口可配置 `comm_udp_port`）
- 默认**关闭**，仅演示 / 前端联调开启

#### 2.4 测试

- [x] schema 注册表 ≥20 类型（`message_schema.py`，34 种）
- [x] 切换 `comm_latency_mode` 后 `latency_ms` 与 `latency_mode` 一致
- [x] UDP bridge 单测：mock socket 收到合法 JSON（`test_communication_phase2.py`）

---

### Phase 3：自组网 + 地面站受限 + 通信中断返航（P0/P1，4–5 天）

**对标：** ★ 机间自组网、总体指标 3/4、节点面板「自组网飞行」

#### 3.1 `mesh_router.py`

- 输入：全队位置、`comm_max_range_m`、存活节点
- 输出：每节点 `mesh_reachable`（多跳 BFS / 最小生成树 relay）
- `TeamDatalink.share()`：仅向 mesh 可达节点转发（不仅 direct partners）

#### 3.2 地面站链路模型

```yaml
enable_ground_station_link: true
ground_station_link_down: false   # 演示：地面站中断
```

- 地面站 down 时：禁止经地面站中继（若有），强制机间 mesh
- `comm_network[uid]["ground_link_state"]`

#### 3.3 通信中断 → 自动返航

联动现有模块：

- `command/executor.py`：检测 `link_state == down` 持续 N 秒 → `AssignedTask.RTB` 或 `FORMATION` 返航
- `path_planning/coordinator.py`：无链路时禁用依赖共享航迹的协同攻击
- 配置：`comm_rtb_on_link_down_s: 5.0`

#### 3.4 与编队模块集成

- `FormationDatalink` 经 `CommunicationCoordinator.can_reach(a, b)` 过滤
- 节点损失后 `formation.reorganize()` 已有补位；补充「链路丢失 → 降级为单机模式」事件

#### 3.5 测试

- [x] 3 机链式拓扑（A–B–C）：A 与 C 不直连但经 B 多跳共享航迹（`test_communication_phase3.py`）
- [x] `ground_station_link_down=true` 时 mesh 仍可达、ground_link_state=down
- [x] 链路 down 持续超过阈值触发 RTB（`test_communication_phase3.py`）

---

### Phase 4：前端对接 + 视频占位 + 实飞材料（P1，仓库外 / 并行）

**对标：** 节点面板、可视化、▲ 实飞 15、总体指标 7/8

| 任务 | 负责 | 说明 |
|------|------|------|
| 通信控制面板 UI | 前端 | 绑定 `comm_latency_mode`、`comm_jamming`、`ground_station_link_down` |
| 链路拓扑图 | 前端 | 读 `partner_links` + `mesh_reachable` |
| 视频回传窗口 | 前端 + EO | 绑 `video_feed_id`；仿真侧不推真实码流 |
| 实飞 2 km 测试报告 | 外场 | 中标方硬件 + 承诺函/检测报告 |
| 系统展开撤收 ≤15 min | 外场 | ▲ 指标 17，非代码 |

LAG 仓库内交付：

- [x] `docs/comm_network_schema.md`（字段说明供前端）
- [x] `scripts/demo/comm_udp_listener.py`（UDP 演示脚本）
- [ ] 验收录屏脚本：2 km 断链 + 返航场景

---

## 4. CAC → LAG 文件映射

> 对照路径：`D:\CAC\envs\JSBSim\systems\`、`D:\CAC\envs\JSBSim\system_configs\`  
> 图例：**可直接迁** = 枚举/结构可几乎原样搬；**需精简** = 摘核心逻辑，去掉 CAC 特有耦合；**仅参考** = 抄字段/流程，不搬代码；**CAC 无** = LAG 自研。

### 4.1 总表（按缺口 #1–#6）

| 缺口 # | 能力 | CAC 源 | LAG 目标 | 迁移策略 |
|--------|------|--------|----------|----------|
| 1 | 实飞/仿真 ≥2 km | 场景 yaml `enable_comm_system`；`datalink.py` `max_range` | `comm_max_range_m: 2000` | **仅参考** 配置习惯；距离在 LAG `link_quality` 已有，改默认值即可 |
| 2 | UDP/socket 对外接口 | `env_base.py` Web 导出 `comm_messages`/`comm_links`；Web 用 WebSocket | `transport/udp_bridge.py` | **仅参考** JSON 字段；**CAC 无** JSBSim 内 UDP，UDP 自写 |
| 3 | 通信控制面板 | `datalink.py` `DatalinkType` 档位；yaml `datalink_type` | `comm_latency_mode` + 前端 | **需精简** 类型→高/低时延；面板 UI **CAC 无**（Web 另仓库） |
| 4 | 自组网多跳 | — | `mesh_router.py` | **CAC 无** 多跳；仅队友直连 + 编队内广播 |
| 5 | 中断 → 返航 | `message.py` `RTB_COMMAND`；`comm_manager.send_rtb_command`；`simulatior.py` 命令处理 | `command/executor.py` | **需精简** 消息链 + LAG 已有 executor 挂钩 |
| 6 | 信息标准 ≥20 种 | **`message.py`** `MessageType`（20+） | `message_schema.py` | **可直接迁** 枚举 + `Message` dataclass |

### 4.2 `systems/communication/`（核心价值）

| CAC 文件 | 行量级 | 主要内容 | LAG 目标 | 策略 | 备注 |
|----------|--------|----------|----------|------|------|
| **`message.py`** | ~280 | `MessageType` 5 类 20+ 种；`MessagePriority`；工厂方法 | `message_schema.py` | **可直接迁** | 最直接满足 ★ 软件表 2 |
| **`datalink.py`** | ~300 | `DatalinkType` BASIC→TACTICAL；概率通信；干扰/健康/带宽/时延 | 扩展 `link_quality.py` 或并存 `datalink_tier.py` | **需精简** | BASIC latency 0.5s / TACTICAL 0.05s → 高/低时延 |
| **`comm_manager.py`** | ~830 | 优先级队列、延迟投递、带宽窗口、ACK、共享航迹新鲜度、RTB/攻击等 API | `comm_manager.py` + `coordinator.py` | **需精简** | 勿整包复制；去掉 `calculate_line_of_sight` 地形依赖（可选保留曲率） |
| **`__init__.py`** | 小 | 导出 | `communication/__init__.py` | **仅参考** | — |
| LAG **`datalink.py`** | 已有 | `TeamDatalink` 战术共享 | 保留 | — | CAC 无对等「环境级共享」，LAG 更贴近当前架构 |
| LAG **`link_quality.py`** | 已有 | up/degraded/down 快照 | 保留并增强 | **需精简** 合并 CAC 概率模型 | Phase 1 勿破坏现有测试 |

**建议从 CAC 摘取的具体能力（按 Phase）：**

| Phase | 从 CAC 摘什么 | 不摘什么 |
|-------|--------------|----------|
| 1 | `CommunicationSystem` 类骨架；每步 `update(dt, teammates)` 模式 | 800 行完整 outbox/ACK（Phase 2 再开） |
| 2 | **`message.py` 全量**；`message_history` → `ctx.info["comm_messages"]`；`DatalinkType` 档位 | CAC WebSocket 栈 |
| 3 | `RTB_COMMAND` 处理链；`_datalink_autonomy_degraded` 降级思路 | CAC 无 mesh，**自研 `mesh_router.py`** |

### 4.3 CAC 集成点（架构参考，非整文件迁移）

| CAC 位置 | 行为 | LAG 落地方式 | 策略 |
|----------|------|--------------|------|
| `core/simulatior.py` | 每机 `comm_system = CommunicationSystem(datalink_type)` | 环境级 `CommunicationCoordinator` + 可选 per-agent 引用 | **仅参考** LAG 已有 coordinator 模式更干净 |
| `core/simulatior.py` ~1611 | 链路丢失 → `_datalink_autonomy_degraded` | Phase 3：`link_state==down` → RTB / 降级任务 | **需精简** |
| `core/simulatior.py` ~2100 | `MessageType.RTB_COMMAND` → `assigned_task = 'rtb'` | `command/executor.py` 或 `decision.py` | **需精简** |
| `systems/sensor_system.py` ~448 | 融合读 `comm_system.shared_tracks` | LAG 已走 `TeamDatalink` → `sensor_system.apply_shared_tracks` | **不迁** 保持 LAG 路径 |
| `systems/formation/formation.py` | 编队长通过 `comm_system.send_message` 发令 | Phase 3 编队 datalink 经 `can_reach()` 过滤 | **需精简** |
| `envs/env_base.py` ~2137 | 导出 `comm_links`、`comm_messages`（Web 态势） | `ctx.info` 同名字段 + UDP 序列化 | **仅参考** 字段形状 |

**CAC Web 导出字段（LAG Phase 2 可对齐）：**

```python
# comm_messages[] 单条（摘自 CAC env_base 简化）
{
    "id", "timestamp", "from_aircraft", "to_aircraft",
    "category", "type", "content", "status", "priority",
    "requires_ack", "acknowledged", "direction",
}
# comm_links[] 单条
{"from_id", "to_id", "link_type", "signal_quality", "bandwidth", "latency"}
```

> 注意：CAC `comm_links` 在 Web 层为**简化占位**（固定 `signal_quality: 0.85`）；真实链路质量应以 `comm_network` / `Datalink.try_send` 为准。

### 4.4 `system_configs/`（通信字段少，周边可抄）

| CAC 文件 | 与通信关系 | LAG 建议 | 策略 |
|----------|-----------|----------|------|
| **`cluster_control_config.py`** | 无 `comm_*`；有 `command_ack_timeout_sec`、`auto_rtb_fuel_threshold`、`auto_reposition_enabled` | `comm_config.py` 新建；RTB/补位阈值可参考 | **仅参考** 周边参数 |
| **`combat_config.py`** | 场景开关 | LAG `combat_config.enable_communication` 已有 | **不迁** |
| **`aircraft_config.py`** | 无 datalink 字段 | 可选增 `datalink_type` per 飞机 | **仅参考** CAC 写在 yaml 而非 aircraft_config |
| **场景 yaml** | `enable_comm_system`、`datalink_type: standard/enhanced/stealth` | `CommAcceptance.yaml` + 类型别名映射 | **仅参考** |
| **`missile_config.py`** | `datalink_enabled`（导弹末制导链） | 与战术通信分开，Phase 4+ 按需 | **暂不迁** |

CAC **没有**独立 `comm_config.py`；距离/时延/带宽集中在 `datalink.py` 的 `DATALINK_CONFIGS`。LAG 计划中的 `comm_config.py` 仍为合理扩展。

**CAC `DatalinkType` → LAG 配置映射（Phase 2）：**

| CAC 类型 | max_range | latency | 带宽 msg/s | LAG 建议 |
|----------|-----------|---------|------------|----------|
| BASIC | 100 km | 500 ms | 20 | `comm_latency_mode: high` |
| STANDARD | 200 km | 200 ms | 50 | 默认 |
| ADVANCED | 300 km | 100 ms | 100 | `comm_latency_mode: low` |
| TACTICAL | 500 km | 50 ms | 200 | 演示「低时延战术链」 |
| ▲ 2 km 验收 | — | — | — | 覆盖 `comm_max_range_m: 2000`，与类型无关 |

### 4.5 CAC 明确不具备（LAG 必须自研）

| 能力 | CAC 现状 | LAG 计划 |
|------|----------|----------|
| 多跳自组网 / mesh 路由 | 仅同色 `teammates` 直连 + 编队内广播 | `mesh_router.py` Phase 3 |
| 地面站链路 vs 机间链路 | 无独立 ground link；仅有 datalink 丢失降级 | `ground_station_link_down` Phase 3 |
| JSBSim UDP/socket 对外接口 | 无；Web 层 WebSocket | `udp_bridge.py` Phase 2 |
| 实飞 ≥2 km 证明 | 仿真默认 100–500 km | 外场报告 Phase 4 |
| 通信控制面板（指标文档） | Web 集群 UI 另仓库 | 前端 Phase 4 |

### 4.6 精简迁移顺序（推荐）

1. **可直接迁**：`message.py` → `message_schema.py`（Phase 2 第一天）
2. **需精简**：`datalink.py` 的 `DatalinkType` + `try_send` → 增强 `link_quality.py`（Phase 2）
3. **需精简**：`comm_manager.py` 的延迟队列 + `message_history` + track share（Phase 2）
4. **需精简**：RTB 命令链 → `command/executor.py`（Phase 3）
5. **仅参考**：`env_base` 的 `comm_messages`/`comm_links` JSON → `ctx.info` + UDP（Phase 2）
6. **CAC 无**：`mesh_router.py`、`udp_bridge` 协议、`comm_config.py` 字段表（LAG 自建）

---


## 5. 配置键规划（`comm_config.py`）

| 键 | 类型 | 默认 | 阶段 |
|----|------|------|------|
| `enable_communication` | bool | false | 已有 |
| `comm_max_range_m` | float | 200000 | 已有；验收用 2000 |
| `comm_latency_ms` | float | 50 | 已有 |
| `comm_latency_mode` | str | low | Phase 2 |
| `comm_high_latency_ms` | float | 500 | Phase 2 |
| `comm_low_latency_ms` | float | 50 | Phase 2 |
| `comm_packet_loss` | float | 0 | 已有 |
| `comm_jamming` | bool | false | 已有 |
| `comm_shared_track_ttl_s` | float | 10 | 已有 |
| `enable_ground_station_link` | bool | true | Phase 3 |
| `ground_station_link_down` | bool | false | Phase 3 |
| `enable_comm_mesh` | bool | true | Phase 3 |
| `comm_rtb_on_link_down_s` | float | 5 | Phase 3 |
| `comm_udp_enabled` | bool | false | Phase 2 |
| `comm_udp_host` | str | 127.0.0.1 | Phase 2 |
| `comm_udp_port` | int | 17777 | Phase 2 |

`combat_config.py` 保留旧键别名，读取时优先 `comm_config`，避免破坏现有 yaml。

---

## 6. 验收标准

### Phase 1 完成定义

- [x] `CommunicationCoordinator` 独立存在且被 `PerceptionCoordinator` 调用
- [x] `comm_max_range_m: 2000` 场景：超 2 km 链路 down，2 km 内 up（单元测试）
- [x] 现有感知集成测试无回归

### Phase 2 完成定义

- [x] `message_schema` 注册 ≥20 种 `CommMessageType`（34 种）
- [x] `comm_latency_mode` 切换反映于 `comm_network`
- [x] UDP bridge 可选开启，外部进程能收到 JSON 快照
- [x] `ctx.info["comm_messages"]` 含最近消息摘要（LINK_STATUS / TRACK_SHARE）

### Phase 3 完成定义

- [x] 多跳 mesh：非直连队友可收到共享航迹（`enable_comm_mesh=true`）
- [x] 地面站 down + mesh up：编队数据链仍部分可用
- [x] 链路 down 持续超过阈值触发 RTB
- [x] `test_communication_phase3.py` 全绿

### 整体验收（仍缺项）

- [ ] 前端通信控制面板
- [ ] 视频回传 UI
- [x] ★ 20+ 信息条目文档 + 演示截图
- [ ] ▲ 实飞通信 ≥2 km 检测报告
- [ ] UDP/socket 与第三方系统联调记录

**推荐演示命令（Phase 1 完成后）：**

```bash
pytest tests/test_communication_phase1.py tests/test_communication_phase2.py tests/test_communication_phase3.py -q
# 3v3 2km 场景（交互演示）
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance

# UDP 联调（两终端）
python scripts/demo/comm_udp_listener.py
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --udp
```

---

## 7. 风险与对策

| 风险 | 对策 |
|------|------|
| 与 `PerceptionCoordinator` 耦合过紧 | Phase 1 抽协调器，保留字段兼容层 |
| 多跳 mesh 性能（11 架） | BFS 限制在队友子图；每步 O(n²) n≤11 |
| ★ 20 条目过于形式化 | 先实现 20 类型枚举 + 3 类实际收发（TRACK/TASK/LINK） |
| 实飞无法在本仓库验证 | 仿真 2 km + 外场报告双轨验收 |
| UDP 安全 | 默认关闭；文档注明仅 lab 网络 |
| 返航与 RL 奖励冲突 | `comm_rtb_on_link_down_s` 可配置；训练场景默认关闭 |

---

## 8. 工期估算

| 阶段 | 工作量 | 依赖 |
|------|--------|------|
| Phase 0 基线 | 0.5 天 | 感知 Phase 3 ✅ |
| Phase 1 协调器 + 2 km | 2 天 | Phase 0 |
| Phase 2 消息 + 时延 + UDP | 3–4 天 | Phase 1 |
| Phase 3 mesh + 返航 | 4–5 天 | Phase 2 |
| Phase 4 前端 + 实飞 | 并行 / 仓库外 | Phase 2+ |

**建议迭代顺序：** Phase 1 → 2 km 演示 → Phase 2 → Phase 3 → 投标材料整理。

---

## 9. 参考文档

- 指标：《技术指标要求》★ 总体 1/3、▲ 实飞 15、节点通信面板
- CAC：`D:\CAC\docs\jsbsim_subsystems\03_sensor_communication_situation.md`
- CAC 源码（§4 对照）：`D:\CAC\envs\JSBSim\systems\communication\`（`message.py` / `datalink.py` / `comm_manager.py`）
- CAC 集成参考：`D:\CAC\envs\JSBSim\envs\env_base.py`（`comm_links` / `comm_messages` 导出）、`core\simulatior.py`（RTB / datalink 降级）
- LAG：`docs/perception_cac_migration_plan.md`（感知 Phase 3 已完成部分）
- LAG：`docs/simulation_rebuild_plan.md` 阶段 4 通信行
- 代码：`envs/JSBSim/systems/communication/datalink.py`
- 代码：`envs/JSBSim/systems/communication/link_quality.py`

---

## 10. 缺口清单 ↔ Phase 对照

以下 6 项为《技术指标要求》通信模块主要缺口，与本文 Phase 一一对应（**计划已覆盖，代码尚未实现**）。

| # | 缺口项 | 指标来源 | 负责 Phase | 计划交付物 | 代码/文档现状 |
|---|--------|----------|------------|------------|---------------|
| 1 | **实飞指标**：≥2 km 通信、自组网、编队控制范围 | ▲ 实飞 15 | Phase 1（仿真对标）+ Phase 4（外场） | `CommAcceptance.yaml`（`comm_max_range_m: 2000`）；实飞测试报告 / 承诺函 | ✅ 仿真 2 km（单元测试）；❌ 实飞未做 |
| 2 | **UDP/socket 对外接口**：输出 `comm_network`、共享航迹等 | 节点面板 UDP/socket | Phase 2 | `transport/udp_bridge.py`；`scripts/demo/comm_udp_listener.py` | ✅ JSON UDP 可选导出 |
| 3 | **通信控制面板**：绑定 `comm_jamming`、`comm_latency_ms`、`comm_max_range_m` 等 | 节点通信控制面板 | Phase 2（数据面）+ Phase 4（UI） | yaml 可配 + 前端面板开关 | ✅ 配置 + `comm_network` 快照；⏸ 无 UI |
| 4 | **自组网模型**：多跳路由 / 动态拓扑；地面站受限仍维持编队 | ★ 总体 3 | Phase 3 | `mesh_router.py`；`ground_station_link_down` | ✅ `mesh_reachable` + 地面站模型 |
| 5 | **通信中断 → 自动返航**：`link_state == down` 联动指挥 / 路径规划 | 总体 4 | Phase 3 | `link_policy.py` + `comm_rtb_on_link_down_s` | ✅ RTB + `comm_events` |
| 6 | **信息标准**：≥20 种消息（位置、状态、指令、反馈） | ★ 软件表 2 | Phase 2 | `message_schema.py`；`ctx.info["comm_messages"]` | ✅ 34 种 `CommMessageType` |

**Phase 0 已有基础（不计入上表 6 项，但为后续依赖）：**

| 能力 | 现状 |
|------|------|
| `comm_network` 链路快照（`link_state` / `latency_ms` / `partners_reachable`） | ✅ `link_quality.py` |
| 队友雷达航迹共享 | ✅ `datalink.py` |
| 链路中断 → 共享航迹 TTL 衰减 | ✅ Phase 3 感知侧已完成 |

**推荐阅读顺序：** 上表 #1 → Phase 1 → #2/#3/#6 → Phase 2 → #4/#5 → Phase 3 → 实飞 / 前端 → Phase 4。

---

## 11. 下一步行动

1. ~~**Phase 1–3 仿真后端**~~ ✅
2. ~~**文档**：`docs/comm_network_schema.md`~~ ✅
3. ~~**可选**：`FormationDatalink` 经 `can_reach()` 过滤 peer 编队信息~~ ✅
4. **Phase 4（仓库外）**：前端通信面板 + 视频 UI + 实飞 2 km 材料
5. **投标**：实飞测试大纲 + UDP 联调记录 + 2 km 断链/返航录屏
6. **验收报告**：[communication_acceptance_report.md](./communication_acceptance_report.md)（Phase 0–3 仿真收工）
