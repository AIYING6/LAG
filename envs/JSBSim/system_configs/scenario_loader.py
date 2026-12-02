import os
from typing import Any, Dict, Iterable, Optional

from .aircraft_config import AIRCRAFT_PRESETS, AircraftConfig, list_aircraft_models, list_aircraft_presets, resolve_aircraft_config
from .combat_config import CombatConfig
from .config_manager import ConfigManager
from .missile_config import MISSILE_PRESETS, MissileConfig
from .radar_config import RadarConfig


def _register_radar_presets(manager: ConfigManager, *, reload_module: bool = False) -> None:
    """Register radar presets; reload radar_config when the backend started before new models."""
    import importlib

    from . import radar_config as radar_mod

    mod = importlib.reload(radar_mod) if reload_module else radar_mod
    manager.register_config_class("radar", mod.RadarConfig)
    for preset_model, preset in mod.RADAR_PRESETS.items():
        if not manager.has("radar", preset_model):
            manager.register("radar", preset_model, mod.RadarConfig(**preset))


COMBAT_SCENARIO_KEYS = (
    "sim_freq",
    "agent_interaction_steps",
    "max_steps",
    "altitude_limit",
    "acceleration_limit_x",
    "acceleration_limit_y",
    "acceleration_limit_z",
    "max_attack_angle",
    "max_attack_distance",
    "min_attack_interval",
    "enable_sensor_system",
    "enable_communication",
    "enable_situation_awareness",
    "enable_sensor_fusion",
    "recognition_enabled",
    "eo_identification_range_m",
    "comm_packet_loss",
    "comm_latency_ms",
    "comm_shared_track_ttl_s",
    "comm_jamming",
    "comm_latency_mode",
    "comm_high_latency_ms",
    "comm_low_latency_ms",
    "comm_datalink_type",
    "comm_udp_enabled",
    "comm_udp_host",
    "comm_udp_port",
    "enable_comm_mesh",
    "enable_ground_station_link",
    "ground_station_link_down",
    "comm_rtb_on_link_down_s",
    "radar_on_at_start",
    "enable_measurement_noise",
    "max_air_tracks",
    "detection_min_range_m",
    "position_error_horizontal_m",
    "position_error_vertical_m",
    "velocity_error_mps",
    "measurement_noise_seed",
    "enable_formation_system",
    "formation_target_spacing_m",
    "formation_spacing_tolerance_m",
    "formation_heading_tolerance_deg",
    "formation_auto_adjust",
    "enable_dynamic_formation",
    "formation_switch_cooldown_s",
    "enable_formation_split_merge",
    "enable_formation_auto_merge",
    "enable_formation_datalink",
    "formation_return_evade_min_s",
    "enable_command_decision",
    "command_decision_interval",
    "enable_task_plan_output",
    "command_plan_default_phase_duration_s",
    "auto_reposition_enabled",
    "command_tracking_mode",
    "command_path_planning_linkage",
    "command_ack_timeout_sec",
    "command_min_threat_engage",
    "command_critical_threat",
    "command_low_health_threshold",
    "engagement_rule",
    "comm_max_range_m",
    "enable_auto_command_execution",
    "enable_rl_shoot_with_auto_command",
    "enable_action_blender",
    "command_execution_interval",
    "command_execute_for_leader",
    "action_high_level_weight",
    "mission_guidance_heading_gain",
    "mission_guidance_altitude_gain",
    "mission_guidance_altitude_scale",
    "mission_guidance_throttle",
    "mission_guidance_rotary_heading_gain",
    "mission_guidance_rotary_altitude_gain",
    "mission_guidance_rotary_altitude_scale",
    "mission_guidance_rotary_throttle",
    "enable_mission_guidance",
    "mission_guidance_mode",
    "mission_guidance_weight",
    "mission_guidance_min_autonomy",
    "use_low_altitude_termination",
    "use_extreme_state_termination",
    "use_overload_termination",
    "enable_fuel_termination",
    "fuel_threshold",
    "max_fuel_lbs",
    "fuel_burn_lbs_per_sec",
    "enable_path_planning",
    "path_planning_mode",
    "path_grid_resolution",
    "path_max_iterations",
    "path_threat_margin",
    "path_distance_weight",
    "path_threat_weight",
    "path_altitude_weight",
    "path_heading_weight",
    "path_smooth_iterations",
    "path_smooth_factor",
    "path_replan_threat_threshold",
    "path_waypoint_radius",
    "path_replan_interval",
    "path_use_situation_threats",
    "avoidance_use_situation_threats",
    "enable_threat_assessment",
    "threat_critical_distance_m",
    "threat_high_distance_m",
    "threat_medium_distance_m",
    "threat_max_distance_m",
    "threat_min_target_speed_mps",
    "threat_max_closing_speed_mps",
    "threat_w_distance",
    "threat_w_angle",
    "threat_w_velocity",
    "threat_w_weapon",
    "threat_w_situation",
    "enable_battlefield_assessment",
    "battlefield_history",
    "battlefield_update_interval_s",
    "bf_force_weight",
    "bf_position_weight",
    "bf_threat_weight",
    "bf_resource_weight",
    "command_use_battlefield_assessment",
    "command_battlefield_withdraw_score",
    "enable_effectiveness_eval",
    "effectiveness_report_interval",
    "effectiveness_track_sa",
    "enable_cluster_snapshot",
    "enable_cluster_control",
    "cluster_preset",
    "cluster_decision_mode",
    "flight_mode",
    "avoidance_path_algorithm",
    "strike_tracking_algorithm",
    "avoidance_form_up_timeout_steps",
    "avoidance_formation_stable_steps",
    "avoidance_max_formation_dispersion_m",
    "avoidance_goal_arrival_radius_m",
    "avoidance_takeoff_altitude_m",
    "avoidance_replan_cooldown_steps",
    "avoidance_replan_min_interval_steps",
    "avoidance_replan_emergency_lookahead_m",
    "avoidance_dynamic_replan_trigger_distance_m",
    "avoidance_safety_margin_m",
    "avoidance_tracking_error_margin_m",
    "avoidance_formation_radius_m",
    "avoidance_formation_radius_cap_m",
    "avoidance_grid_resolution_m",
    "avoidance_max_iterations",
    "avoidance_planning_padding_m",
    "avoidance_prediction_horizon_s",
    "avoidance_prediction_samples",
    "avoidance_blue_track_use_truth",
    "avoidance_blue_detect_range_m",
    "avoidance_air_threat_radius_m",
    "avoidance_missile_threat_radius_m",
)


def _object_to_dict(config: Any) -> Dict[str, Any]:
    if isinstance(config, dict):
        return config
    if hasattr(config, "to_dict") and callable(config.to_dict):
        return config.to_dict()
    return {
        key: getattr(config, key)
        for key in dir(config)
        if not key.startswith("_") and not callable(getattr(config, key, None))
    }


def _pick_scenario_values(config: Any, keys: Iterable[str]) -> Dict[str, Any]:
    values = {}
    for key in keys:
        if hasattr(config, key):
            values[key] = getattr(config, key)
    return values


class SystemConfigBundle:
    """Resolved system configs for one scenario instance."""

    def __init__(self, manager: ConfigManager):
        self.manager = manager

    @classmethod
    def from_scenario(
        cls,
        scenario_config: Any,
        overrides: Optional[Dict[str, Any]] = None,
        overrides_file: Optional[str] = None,
    ) -> "SystemConfigBundle":
        manager = ConfigManager()
        manager.register_config_class("combat", CombatConfig)
        manager.register_config_class("missile", MissileConfig)
        manager.register_config_class("radar", RadarConfig)
        manager.register_config_class("aircraft", AircraftConfig)

        combat_values = _pick_scenario_values(scenario_config, COMBAT_SCENARIO_KEYS)
        if overrides:
            combat_values.update(overrides.get("combat", overrides))

        combat = CombatConfig(**combat_values)
        manager.register("combat", "scenario", combat)

        for model, preset in MISSILE_PRESETS.items():
            manager.register("missile", model, MissileConfig(**preset))

        _register_radar_presets(manager)

        aircraft_configs = getattr(scenario_config, "aircraft_configs", {}) or {}
        for uid, aircraft_cfg in aircraft_configs.items():
            aircraft_dict = _object_to_dict(aircraft_cfg)
            manager.register("aircraft", uid, resolve_aircraft_config(uid, aircraft_dict))

        bundle = cls(manager)
        if overrides_file:
            bundle.load_overrides_file(overrides_file)
        return bundle

    def load_overrides_file(self, filepath: str) -> None:
        if not os.path.isabs(filepath):
            from ..utils.utils import get_root_dir
            filepath = os.path.join(get_root_dir(), filepath)
        errors = self.manager.load_from_file(filepath, merge=True)
        if errors:
            raise ValueError(f"Failed to load system config overrides: {errors[0]}")

    def get_combat(self) -> CombatConfig:
        config = self.manager.get("combat", "scenario")
        if config is None:
            raise KeyError("Combat config missing")
        return config

    def get_missile(self, model: str = "PN") -> MissileConfig:
        config = self.manager.get("missile", model)
        if config is None:
            raise KeyError(f"Missile config missing: {model}")
        return config

    def get_radar(self, model: str = "GENERIC") -> RadarConfig:
        canonical = str(model or "GENERIC").strip().upper()
        if canonical == "GENERIC":
            pass
        else:
            registered = self.manager.get_all("radar")
            for key in registered:
                if str(key).upper() == canonical:
                    canonical = str(key)
                    break
        config = self.manager.get("radar", canonical)
        if config is None:
            _register_radar_presets(self.manager)
            config = self.manager.get("radar", canonical)
        if config is None:
            _register_radar_presets(self.manager, reload_module=True)
            config = self.manager.get("radar", canonical)
        if config is None:
            available = sorted(self.manager.get_all("radar").keys())
            raise KeyError(f"Radar config missing: {model} (registered: {available})")
        return config

    def get_aircraft(self, uid: str) -> AircraftConfig:
        config = self.manager.get("aircraft", uid)
        if config is None:
            raise KeyError(f"Aircraft config missing: {uid}")
        return config

    def get_aircraft_preset(self, preset_key: str) -> AircraftConfig:
        preset = AIRCRAFT_PRESETS.get(preset_key)
        if preset is None:
            raise KeyError(f"Aircraft preset missing: {preset_key}")
        return AircraftConfig(uid=preset_key, **preset)

    def list_aircraft_presets(self) -> Dict[str, Dict[str, Any]]:
        return list_aircraft_presets()

    def list_aircraft_models(self) -> Dict[str, Dict[str, Any]]:
        return list_aircraft_models()

    def export_json(self) -> Dict[str, Any]:
        return self.manager.export_all()


def load_system_configs(
    scenario_config: Any,
    overrides: Optional[Dict[str, Any]] = None,
    overrides_file: Optional[str] = None,
) -> SystemConfigBundle:
    raw_overrides_file = overrides_file
    if raw_overrides_file is None:
        raw_overrides_file = getattr(scenario_config, "system_configs_file", None)
    return SystemConfigBundle.from_scenario(
        scenario_config,
        overrides=overrides,
        overrides_file=raw_overrides_file,
    )
