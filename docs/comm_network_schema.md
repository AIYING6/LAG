# Communication Network Schema (v1)

Frontend / UDP consumers read simulation snapshots from `ctx.info` and optional UDP export.
This document describes fields produced by `CommunicationCoordinator` after Phase 3.

## Data paths

| Channel | Location | When updated |
|---------|----------|--------------|
| In-process | `ctx.info["comm_network"]` | Every perception step |
| In-process | `ctx.info["comm_messages"]` | Every perception step |
| In-process | `ctx.info["comm_events"]` | On link-policy triggers (e.g. RTB) |
| UDP (optional) | `comm_udp_host:comm_udp_port` | When `comm_udp_enabled: true` |

UDP payload shape (JSON):

```json
{
  "step_index": 42,
  "comm_network": { "...": "per-agent snapshot" },
  "comm_messages": { "...": "rolling message log" }
}
```

Demo listener: `python scripts/demo/comm_udp_listener.py`

### UDP 联调（两终端）

```powershell
# 终端 1 — 监听 JSON 快照
python scripts/demo/comm_udp_listener.py

# 终端 2 — 跑 2 km 验收场景（--udp 等价于 yaml 里 comm_udp_enabled: true）
python scripts/demo/comm_acceptance_demo.py --config 3v3/NoWeapon/CommAcceptance --udp
```

> 旧文档中的 `python -m envs.JSBSim.test_env` **不存在**，请用上面的 `comm_acceptance_demo.py`。

---

## `comm_network[agent_uid]`

Per-agent tactical datalink snapshot. All agents with sensors enabled appear when
`enable_communication: true`.

| Field | Type | Description |
|-------|------|-------------|
| `schema_version` | int | Always `1` for this document |
| `link_state` | str | Aggregate link: `up` \| `degraded` \| `down` |
| `ground_link_state` | str | Ground-station relay: `up` \| `down` (Phase 3) |
| `latency_mode` | str | `low` or `high` (from `comm_latency_mode`) |
| `latency_ms` | float | Average latency to reachable direct partners |
| `packet_loss` | float | 0.0–1.0 aggregate loss estimate |
| `partners_reachable` | list[str] | Direct partners with link ≠ down |
| `mesh_reachable` | list[str] | Multi-hop reachable UIDs via mesh BFS (Phase 3) |
| `partner_links` | dict | Per-partner link detail (see below) |

### `partner_links[partner_uid]`

| Field | Type | Description |
|-------|------|-------------|
| `link_state` | str | `up` \| `degraded` \| `down` |
| `latency_ms` | float | Estimated one-hop latency |
| `packet_loss` | float | 0.0–1.0 |
| `distance_m` | float | Euclidean distance between aircraft |

### Link aggregation rules

1. **Direct range:** distance > `comm_max_range_m` → partner link `down`.
2. **Jamming:** `comm_jamming: true` → all partner links `down`.
3. **Ground station:** when `enable_ground_station_link` and `ground_station_link_down`:
   - `ground_link_state` = `down`
   - If `mesh_reachable` is non-empty, aggregate `link_state` stays `up` (mesh fallback).
   - If mesh is empty, aggregate `link_state` = `down`.
4. **Degraded:** partner within ~85% of max range or high packet loss → `degraded`.

### UI mapping (Phase 4 frontend)

| Control (yaml key) | Reads / writes | UI suggestion |
|--------------------|----------------|---------------|
| `comm_latency_mode` | `latency_mode`, `latency_ms` | Toggle high / low latency |
| `comm_jamming` | forces all links `down` | Jamming switch |
| `comm_max_range_m` | affects `distance_m` / link_state | Range slider (reload scenario) |
| `ground_station_link_down` | `ground_link_state` | Ground-station fault inject |
| `enable_comm_mesh` | populates `mesh_reachable` | Mesh on/off (reload scenario) |

Topology graph: draw edges from `partner_links` (solid = direct); overlay dashed
edges implied by `mesh_reachable` − `partners_reachable` for multi-hop paths.

---

## `comm_messages[agent_uid]`

Rolling deque (max 20 entries per agent) of standardized messages.

Each entry:

| Field | Type | Description |
|-------|------|-------------|
| `schema_version` | int | Message schema version (`1`) |
| `msg_id` | str \| null | Optional unique id |
| `type` | str | `CommMessageType` name (e.g. `LINK_STATUS`, `TRACK_SHARE`) |
| `category` | str | `situation` \| `command` \| `weapon` \| `status` \| `position` \| `request` \| `network` |
| `source_uid` | str | Sender |
| `dest_uid` | str \| null | Recipient if point-to-point |
| `timestamp_s` | float | Simulation time (seconds) |
| `payload` | object | Type-specific fields |
| `priority` | str | `low` … `critical` |
| `latency_class` | str | `low` or `high` |
| `direction` | str | `in` or `out` |
| `status` | str | Delivery status (`success` in sim) |

Currently populated each step:

- **LINK_STATUS** — mirror of `comm_network[uid]` link fields
- **TRACK_SHARE** — incoming shared tracks (`direction: in`)

Full type catalog: `envs/JSBSim/systems/communication/message_schema.py` (34 types).

---

## `comm_events[]`

Append-only list on `ctx.info` when link policy fires. Not included in UDP export
by default; frontend can poll in-process or extend UDP bridge.

Example — sustained link loss triggers RTB (`comm_rtb_on_link_down_s > 0`):

```json
{
  "type": "link_down_rtb",
  "step_index": 120,
  "agent_uids": ["A0100", "A0200"]
}
```

---

## Related snapshots

| Key | Producer | Comm coupling |
|-----|----------|---------------|
| `formation_datalink` | `FormationDatalink` | Peer formations filtered by `mesh_reachable` / `partners_reachable` |
| `sensors` | `PerceptionCoordinator` | Shared tracks applied when `link_state != down` |
| `situation` | Situation assessment | Uses fused / sensor picture after comm share |

---

## Config reference

See `docs/communication_cac_migration_plan.md` §5 for full yaml keys.

Acceptance scenario (2 km): `envs/JSBSim/configs/3v3/NoWeapon/CommAcceptance.yaml`

```yaml
comm_max_range_m: 2000
comm_udp_enabled: false   # set true + run comm_udp_listener.py for external demo
enable_comm_mesh: true
enable_ground_station_link: true
ground_station_link_down: false
comm_rtb_on_link_down_s: 5.0
```

---

## Version history

| Version | Changes |
|---------|---------|
| 1 | Initial: direct links, mesh, ground station, messages, RTB events |
