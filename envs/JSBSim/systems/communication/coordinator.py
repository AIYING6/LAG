from typing import Dict, Optional, Tuple

from ...system_configs.scenario_loader import SystemConfigBundle
from .datalink import TeamDatalink
from .latency_mode import resolve_latency_settings
from .link_policy import CommLinkPolicy
from .link_quality import CommLinkMonitor, LINK_DOWN, LINK_UP
from .mesh_router import MeshRouter
from .message_events import CommMessageCollectorState, collect_subsystem_messages, seed_collector_state
from .message_log import CommMessageLog
from .transport.udp_bridge import CommUdpBridge

COMM_NETWORK_SCHEMA_VERSION = 1


class CommunicationCoordinator:
    """Environment-level tactical datalink: shared tracks and link quality snapshots."""

    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs
        self._datalink = TeamDatalink()
        self._link_monitor = CommLinkMonitor()
        self._message_log = CommMessageLog()
        self._udp_bridge = CommUdpBridge()
        self._link_policy = CommLinkPolicy(system_configs)
        self._latency_mode = "low"
        self._last_messages: Dict[str, list] = {}
        self._last_mesh: Dict[str, list] = {}
        self._last_network: Dict[str, dict] = {}
        self._collector_state = CommMessageCollectorState()

    @property
    def enabled(self) -> bool:
        combat = self.system_configs.get_combat()
        if not bool(getattr(combat, "enable_sensor_system", False)):
            return False
        return bool(getattr(combat, "enable_communication", False))

    @property
    def max_range_m(self) -> float:
        combat = self.system_configs.get_combat()
        return float(getattr(combat, "comm_max_range_m", 200000.0))

    @property
    def latency_mode(self) -> str:
        return self._latency_mode

    def reset(self, env) -> None:
        combat = self.system_configs.get_combat()
        max_range = float(getattr(combat, "comm_max_range_m", 200000.0))
        latency_mode, latency_ms = resolve_latency_settings(combat)
        self._latency_mode = latency_mode

        self._datalink.reset(max_range_m=max_range)
        self._link_monitor.reset(
            max_range_m=max_range,
            jamming=bool(getattr(combat, "comm_jamming", False)),
        )
        self._link_monitor.set_latency_mode(latency_mode, latency_ms)
        self._link_monitor.base_packet_loss = float(getattr(combat, "comm_packet_loss", 0.0))

        self._message_log.reset()
        self._last_messages = {}
        self._last_mesh = {}
        self._last_network = {}
        seed_collector_state(env, self._collector_state)
        self._udp_bridge.close()
        self._udp_bridge = CommUdpBridge(
            host=str(getattr(combat, "comm_udp_host", "127.0.0.1")),
            port=int(getattr(combat, "comm_udp_port", 17777)),
            enabled=bool(getattr(combat, "comm_udp_enabled", False)),
        )

        for agent in env.agents.values():
            agent._comm_link_down_elapsed = 0.0

    def update(
        self,
        env,
        ctx,
        sensor_systems: Dict[str, object],
        *,
        rng=None,
    ) -> Tuple[Dict[str, dict], Dict[str, list]]:
        if not self.enabled or not sensor_systems:
            self._last_messages = {}
            self._last_mesh = {}
            return {}, {}

        combat = self.system_configs.get_combat()
        dt = env.time_interval
        ttl_s = float(getattr(combat, "comm_shared_track_ttl_s", 10.0))
        agent_uids = list(sensor_systems.keys())
        enable_mesh = bool(getattr(combat, "enable_comm_mesh", True))

        mesh_map = {}
        if enable_mesh:
            mesh_map = MeshRouter.compute_mesh(env, agent_uids, self._link_monitor)
        self._last_mesh = mesh_map

        self._datalink.share(
            env,
            sensor_systems,
            link_monitor=self._link_monitor,
            mesh_map=mesh_map,
            enable_mesh=enable_mesh,
            step_index=ctx.step_index,
            rng=rng,
        )

        network = self._link_monitor.update_network(env, agent_uids)
        network = self._apply_ground_mesh_state(network, mesh_map, combat)

        for uid, sensor_system in sensor_systems.items():
            entry = network.get(uid, {})
            if entry.get("link_state") == LINK_DOWN:
                sensor_system.decay_shared_tracks(dt, ttl_s)
            else:
                sensor_system.apply_shared_tracks(
                    self._datalink.get_shared_for(uid),
                    step_index=ctx.step_index,
                )

        network = self._enrich_network_snapshot(network)

        self._message_log.ingest_step(
            env,
            sensor_systems,
            network,
            step_index=ctx.step_index,
            latency_mode=self._latency_mode,
        )
        self._last_messages = self._message_log.snapshot(agent_uids)
        self._last_network = network

        return network, self._last_messages

    def finalize_messages(
        self,
        env,
        ctx,
        sensor_systems: Dict[str, object],
        *,
        event_bus=None,
    ) -> Dict[str, list]:
        if not self.enabled or not self._last_network:
            return self._last_messages

        combat = self.system_configs.get_combat()
        agent_uids = list(sensor_systems.keys()) if sensor_systems else list(self._last_network.keys())
        step_events = []
        if event_bus is not None:
            step_events = [
                event for event in event_bus.events
                if event.get("step") == ctx.step_index
            ]

        collected = collect_subsystem_messages(
            env,
            ctx,
            combat=combat,
            network=self._last_network,
            state=self._collector_state,
            step_events=step_events,
        )
        self._message_log.ingest_collected(collected)
        self._last_messages = self._message_log.snapshot(agent_uids)
        ctx.info["comm_messages"] = self._last_messages
        return self._last_messages

    def apply_link_policy(self, env, ctx) -> None:
        self._link_policy.apply(env, ctx)

    def can_reach(self, env, source_uid: str, dest_uid: str, agent_uids: Optional[list] = None) -> bool:
        if not self._last_mesh and agent_uids is None:
            return False
        if agent_uids is None:
            return dest_uid in self._last_mesh.get(source_uid, [])
        return MeshRouter.can_reach(env, agent_uids, self._link_monitor, source_uid, dest_uid)

    @staticmethod
    def _apply_ground_mesh_state(network: Dict[str, dict], mesh_map: Dict[str, list], combat) -> Dict[str, dict]:
        enable_ground = bool(getattr(combat, "enable_ground_station_link", True))
        ground_down = bool(getattr(combat, "ground_station_link_down", False))

        updated: Dict[str, dict] = {}
        for uid, entry in network.items():
            mesh_reachable = list(mesh_map.get(uid, []))
            ground_state = "down" if (enable_ground and ground_down) else LINK_UP
            link_state = entry.get("link_state", LINK_UP)

            if enable_ground and ground_down:
                link_state = LINK_UP if mesh_reachable else LINK_DOWN

            updated[uid] = {
                **entry,
                "ground_link_state": ground_state,
                "mesh_reachable": mesh_reachable,
                "link_state": link_state,
                "partners_reachable": list(entry.get("partners_reachable", [])),
            }
        return updated

    def get_last_messages(self) -> Dict[str, list]:
        return self._last_messages

    def get_last_mesh(self) -> Dict[str, list]:
        return self._last_mesh

    @staticmethod
    def _enrich_network_snapshot(network: Dict[str, dict]) -> Dict[str, dict]:
        enriched: Dict[str, dict] = {}
        for uid, entry in network.items():
            enriched[uid] = {
                "schema_version": COMM_NETWORK_SCHEMA_VERSION,
                **entry,
            }
        return enriched

    def get_link_monitor(self) -> CommLinkMonitor:
        return self._link_monitor

    def get_datalink(self) -> TeamDatalink:
        return self._datalink

    def get_udp_bridge(self) -> CommUdpBridge:
        return self._udp_bridge
