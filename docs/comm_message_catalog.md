# Communication Message Catalog

Standard types: `envs/JSBSim/systems/communication/message_schema.py` — **34** `CommMessageType` values.

Runtime output: `ctx.info["comm_messages"][agent_uid]` (rolling deque, max **20** entries per agent), finalized at end of each simulation step.

Aggregated export: [cluster_snapshot_schema.md](./cluster_snapshot_schema.md) → `comm_messages` inside `ClusterSnapshot`.

## Three-way classification (技术指标 1-1)

| 类 | 标识 | 本目录 `category` 映射 |
|----|------|------------------------|
| **感知类** | `perception` | `situation` |
| **指挥类** | `command` | `command`, `weapon` |
| **通信类** | `communication` | `position`, `status`, `request`, `network` |

`ClusterSnapshot` 感知/指挥/通信字段对照见 schema 文档 §2。

## Field shape

| Field | Description |
|-------|-------------|
| `schema_version` | `1` |
| `type` | `CommMessageType` name |
| `category` | situation / command / weapon / status / position / request / network |
| `source_uid` / `dest_uid` | Endpoints |
| `timestamp_s` | Simulation time (s) |
| `payload` | Type-specific body |
| `priority` | low … critical |
| `latency_class` | low / high |
| `direction` | in / out |
| `status` | success / failed |

## Types and triggers

### Situation (5)

| Type | Trigger |
|------|---------|
| `TRACK_SHARE` | Shared track received on datalink |
| `THREAT_WARNING` | Threat level becomes medium |
| `SITUATION_UPDATE` | Threat level change (medium+) |
| `FUSED_TRACK` | New radar detection |
| `THREAT_ALERT` | Threat level high / critical |

### Command (7)

| Type | Trigger |
|------|---------|
| `FORMATION_COMMAND` | Formation leader changed |
| `ATTACK_ASSIGN` | Assigned task → attack |
| `BREAK_COMMAND` | Assigned task → evade |
| `REJOIN_COMMAND` | Evade/attack → formation |
| `RTB_COMMAND` | Link-down RTB policy / task → rtb |
| `TASK_ASSIGN` | Assigned task → patrol/free |
| `FORMATION_CMD` | Formation type changed |

### Weapon (7)

| Type | Trigger |
|------|---------|
| `WEAPON_STATUS` | Missile count changed |
| `LAUNCH_NOTIFY` | Missile launched |
| `KILL_CONFIRM` | Missile hit |
| `MISSILE_GUIDANCE` | Missile launched |
| `TARGET_HANDOFF` | Attack task with target id |
| `LAUNCH_REPORT` | Missile fired (count −1) |
| `HIT_REPORT` | Missile hit or miss |

### Status (7)

| Type | Trigger |
|------|---------|
| `FUEL_STATUS` | Fuel ratio change ≥ 2% |
| `DAMAGE_REPORT` | Health crosses below 50% |
| `BINGO_FUEL` | Fuel ≤ bingo threshold |
| `SYSTEM_STATUS` | Every 50 steps |
| `STATUS_REPORT` | Every 50 steps |
| `HEALTH` | Health change ≥ 5% |
| `SENSOR_STATUS` | New detection |
| `LINK_STATUS` | Every step (link snapshot) |

### Position (3)

| Type | Trigger |
|------|---------|
| `POSITION_REPORT` | Task assignment change |
| `FORMATION_OFFSET` | Wingman enters formation task |
| `WAYPOINT` | Mission waypoint changed |

### Request / feedback (5)

| Type | Trigger |
|------|---------|
| `REQUEST_SUPPORT` | Pending SUPPORT command |
| `REQUEST_TARGET` | Pending ATTACK / INTERCEPT command |
| `ACKNOWLEDGE` | Target detected event |
| `TASK_ACK` | Ack for incoming task message |
| `TASK_COMPLETE` | Attack task completed → patrol |

### Network (3)

| Type | Trigger |
|------|---------|
| `HEARTBEAT` | Every 25 steps (link up) |
| `TOPOLOGY_UPDATE` | Mesh reachable set changed |
| `JAMMING_ALERT` | `comm_jamming: true` |

## Demo

```powershell
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --steps 50
```

The demo prints `message_types (N): ...`. Patrol scenarios typically show `LINK_STATUS`, `HEARTBEAT`, and periodic `SYSTEM_STATUS`; combat/command scenarios add command and weapon types.

## Tests

```powershell
pytest tests/test_communication_message_events.py tests/test_communication_phase2.py -q
```
