import logging
from typing import Dict, Optional

from ...system_configs.scenario_loader import SystemConfigBundle
from ...utils.spatial_index import SpatialIndex
from ..communication.coordinator import CommunicationCoordinator
from .assessment import SituationAssessment
from .fusion import SensorFusion
from .fusion_inputs import build_fusion_measurements
from .measurement import enrich_sensor_snapshot, resolve_target
from .sensors import SensorSystem
from .situation import SituationPictureBuilder


logger = logging.getLogger(__name__)


class PerceptionCoordinator:
    """Environment-level perception: radar, datalink, fusion, EO, and situation assessment."""

    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs
        self._sensor_systems: Dict[str, SensorSystem] = {}
        self._fusion_by_agent: Dict[str, SensorFusion] = {}
        self._spatial_index = SpatialIndex()
        self._communication = CommunicationCoordinator(system_configs)
        self._situation = SituationAssessment()
        self._picture_builder = SituationPictureBuilder()

    @property
    def enabled(self) -> bool:
        return bool(self.system_configs.get_combat().enable_sensor_system)

    @property
    def communication_enabled(self) -> bool:
        return self._communication.enabled

    @property
    def situation_enabled(self) -> bool:
        combat = self.system_configs.get_combat()
        if not self.enabled:
            return False
        return bool(getattr(combat, "enable_situation_awareness", False))

    @classmethod
    def from_system_configs(cls, system_configs: SystemConfigBundle) -> "PerceptionCoordinator":
        return cls(system_configs)

    def reset(self, env) -> None:
        self._sensor_systems.clear()
        self._fusion_by_agent.clear()
        self._communication.reset(env)
        if not self.enabled:
            for agent in env.agents.values():
                if hasattr(agent, "sensor_system"):
                    delattr(agent, "sensor_system")
            return

        combat = self.system_configs.get_combat()
        radar_on_at_start = bool(getattr(combat, "radar_on_at_start", True))
        max_tracks = int(getattr(combat, "max_air_tracks", 10))
        eo_range = float(getattr(combat, "eo_identification_range_m", 30000.0))

        for uid, agent in env.agents.items():
            aircraft_cfg = self.system_configs.get_aircraft(uid)
            if not aircraft_cfg.radar_enabled:
                if hasattr(agent, "sensor_system"):
                    delattr(agent, "sensor_system")
                continue
            radar_config = self.system_configs.get_radar(aircraft_cfg.radar_model)
            detection_spec_m = float(getattr(combat, "detection_min_range_m", 0.0))
            if detection_spec_m > 0.0 and radar_config.max_range < detection_spec_m:
                logger.warning(
                    "Radar %s max_range %.0fm is below detection_min_range_m %.0fm for %s",
                    aircraft_cfg.radar_model,
                    radar_config.max_range,
                    detection_spec_m,
                    uid,
                )
            sensor_system = SensorSystem(
                agent,
                radar_config,
                radar_on=radar_on_at_start,
                eo_enabled=bool(getattr(aircraft_cfg, "eo_enabled", False)),
                eo_identification_range_m=eo_range,
                max_air_tracks=max_tracks,
            )
            self._sensor_systems[uid] = sensor_system
            agent.sensor_system = sensor_system
            if self.situation_enabled and bool(getattr(combat, "enable_sensor_fusion", True)):
                self._fusion_by_agent[uid] = SensorFusion(agent, max_tracks=max_tracks)

    def get_sensor_system(self, agent_uid: str) -> Optional[SensorSystem]:
        return self._sensor_systems.get(agent_uid)

    def update(self, env, ctx, event_bus) -> None:
        if not self.enabled:
            return

        from ...core.event_bus import SimEventType

        self._spatial_index.rebuild(env.agents, env._tempsims)
        dt = env.time_interval
        combat = self.system_configs.get_combat()
        sensor_snapshot = {}
        situation_snapshot = {}
        unified_snapshot = {}
        recognition_enabled = bool(getattr(combat, "recognition_enabled", False))

        for uid, sensor_system in self._sensor_systems.items():
            agent = env.agents[uid]
            radar = sensor_system.radar
            max_range = radar.config.max_range if radar is not None else 0.0
            aircraft_candidates = self._spatial_index.query_hostiles(agent, max_range)
            missile_candidates = self._spatial_index.query_hostile_missiles(agent, max_range)
            prev_detected = set(sensor_system.get_detected_target_uids())
            sensor_system.update(dt, aircraft_candidates, missile_candidates, ctx.step_index)
            sensor_system.update_recognition(
                env,
                recognition_enabled=recognition_enabled,
                resolve_target=resolve_target,
            )
            sensor_snapshot[uid] = enrich_sensor_snapshot(
                env,
                uid,
                sensor_system,
                combat,
                step_index=ctx.step_index,
            )

            for target_uid in sensor_system.get_detected_target_uids():
                if target_uid not in prev_detected:
                    event_bus.emit(
                        SimEventType.TARGET_DETECTED,
                        step=ctx.step_index,
                        observer_uid=uid,
                        target_uid=target_uid,
                        sensor="radar",
                    )

        comm_network, comm_messages = self._communication.update(env, ctx, self._sensor_systems)
        if comm_network:
            for uid, sensor_system in self._sensor_systems.items():
                sensor_system.update_recognition(
                    env,
                    recognition_enabled=recognition_enabled,
                    resolve_target=resolve_target,
                )
                sensor_snapshot[uid] = enrich_sensor_snapshot(
                    env,
                    uid,
                    sensor_system,
                    combat,
                    step_index=ctx.step_index,
                )

        if self.situation_enabled:
            use_fusion = bool(getattr(combat, "enable_sensor_fusion", True))
            for uid, sensor_system in self._sensor_systems.items():
                agent = env.agents[uid]
                fusion = self._fusion_by_agent.get(uid) if use_fusion else None
                if fusion is not None:
                    measurements = build_fusion_measurements(
                        env,
                        uid,
                        sensor_system,
                        combat,
                        step_index=ctx.step_index,
                    )
                    fusion.update(dt, measurements)
                    picture = self._picture_builder.build(
                        agent,
                        sensor_system,
                        fusion,
                        combat,
                        ctx.step_index,
                    )
                    situation_snapshot[uid] = picture["situation"]
                    unified_snapshot[uid] = picture["unified_picture"]
                else:
                    situation_snapshot[uid] = self._situation.assess(
                        agent,
                        sensor_system,
                        combat,
                        ctx.step_index,
                    )

        ctx.info["sensors"] = sensor_snapshot
        if situation_snapshot:
            ctx.info["situation"] = situation_snapshot
        if unified_snapshot:
            ctx.info["unified_picture"] = unified_snapshot
        if comm_network:
            ctx.info["comm_network"] = comm_network
        if comm_messages:
            ctx.info["comm_messages"] = comm_messages
        self._communication.apply_link_policy(env, ctx)

    def finalize_comm_messages(self, env, ctx, event_bus=None) -> None:
        if not self._communication.enabled:
            return
        self._communication.finalize_messages(
            env,
            ctx,
            self._sensor_systems,
            event_bus=event_bus,
        )
