from .base_config import BaseConfig, ConfigField


class CombatConfig(BaseConfig):
    """Scenario-level combat and simulation parameters."""

    _field_metadata = {
        "sim_freq": ConfigField("sim_freq", int, 60, min_value=1, max_value=1000),
        "agent_interaction_steps": ConfigField("agent_interaction_steps", int, 12, min_value=1, max_value=1000),
        "max_steps": ConfigField("max_steps", int, 1000, min_value=1, max_value=100000),
        "altitude_limit": ConfigField("altitude_limit", float, 2500.0, min_value=0.0),
        "acceleration_limit_x": ConfigField("acceleration_limit_x", float, 10.0, min_value=0.0),
        "acceleration_limit_y": ConfigField("acceleration_limit_y", float, 10.0, min_value=0.0),
        "acceleration_limit_z": ConfigField("acceleration_limit_z", float, 10.0, min_value=0.0),
        "max_attack_angle": ConfigField("max_attack_angle", float, 180.0, min_value=0.0, max_value=180.0),
        "max_attack_distance": ConfigField("max_attack_distance", float, 14000.0, min_value=0.0),
        "min_attack_interval": ConfigField("min_attack_interval", int, 125, min_value=0),
        "enable_sensor_system": ConfigField("enable_sensor_system", bool, False),
        "enable_communication": ConfigField("enable_communication", bool, False),
        "enable_situation_awareness": ConfigField("enable_situation_awareness", bool, False),
        "enable_sensor_fusion": ConfigField("enable_sensor_fusion", bool, True),
        "recognition_enabled": ConfigField("recognition_enabled", bool, False),
        "eo_identification_range_m": ConfigField("eo_identification_range_m", float, 30000.0, min_value=0.0),
        "comm_packet_loss": ConfigField("comm_packet_loss", float, 0.0, min_value=0.0, max_value=1.0),
        "comm_latency_ms": ConfigField("comm_latency_ms", float, 50.0, min_value=0.0),
        "comm_shared_track_ttl_s": ConfigField("comm_shared_track_ttl_s", float, 10.0, min_value=0.0),
        "comm_jamming": ConfigField("comm_jamming", bool, False),
        "comm_latency_mode": ConfigField("comm_latency_mode", str, "low"),
        "comm_high_latency_ms": ConfigField("comm_high_latency_ms", float, 500.0, min_value=0.0),
        "comm_low_latency_ms": ConfigField("comm_low_latency_ms", float, 50.0, min_value=0.0),
        "comm_datalink_type": ConfigField("comm_datalink_type", str, ""),
        "comm_udp_enabled": ConfigField("comm_udp_enabled", bool, False),
        "comm_udp_host": ConfigField("comm_udp_host", str, "127.0.0.1"),
        "comm_udp_port": ConfigField("comm_udp_port", int, 17777, min_value=1, max_value=65535),
        "enable_comm_mesh": ConfigField("enable_comm_mesh", bool, True),
        "enable_ground_station_link": ConfigField("enable_ground_station_link", bool, True),
        "ground_station_link_down": ConfigField("ground_station_link_down", bool, False),
        "comm_rtb_on_link_down_s": ConfigField("comm_rtb_on_link_down_s", float, 0.0, min_value=0.0),
        "radar_on_at_start": ConfigField("radar_on_at_start", bool, True),
        "enable_measurement_noise": ConfigField("enable_measurement_noise", bool, False),
        "max_air_tracks": ConfigField("max_air_tracks", int, 10, min_value=1, max_value=100),
        "detection_min_range_m": ConfigField("detection_min_range_m", float, 10000.0, min_value=0.0),
        "position_error_horizontal_m": ConfigField("position_error_horizontal_m", float, 1.0, min_value=0.0),
        "position_error_vertical_m": ConfigField("position_error_vertical_m", float, 0.5, min_value=0.0),
        "velocity_error_mps": ConfigField("velocity_error_mps", float, 0.5, min_value=0.0),
        "measurement_noise_seed": ConfigField("measurement_noise_seed", int, 0, min_value=0),
        "enable_formation_system": ConfigField("enable_formation_system", bool, False),
        "formation_target_spacing_m": ConfigField("formation_target_spacing_m", float, 1000.0, min_value=0.0),
        "formation_spacing_tolerance_m": ConfigField("formation_spacing_tolerance_m", float, 500.0, min_value=0.0),
        "formation_heading_tolerance_deg": ConfigField("formation_heading_tolerance_deg", float, 45.0, min_value=0.0, max_value=180.0),
        "formation_auto_adjust": ConfigField("formation_auto_adjust", bool, True),
        "enable_dynamic_formation": ConfigField("enable_dynamic_formation", bool, False),
        "formation_switch_cooldown_s": ConfigField("formation_switch_cooldown_s", float, 5.0, min_value=0.0),
        "enable_formation_split_merge": ConfigField("enable_formation_split_merge", bool, True),
        "enable_formation_auto_merge": ConfigField("enable_formation_auto_merge", bool, True),
        "enable_formation_datalink": ConfigField("enable_formation_datalink", bool, True),
        "formation_return_evade_min_s": ConfigField("formation_return_evade_min_s", float, 2.0, min_value=0.0),
        "enable_command_decision": ConfigField("enable_command_decision", bool, False),
        "command_decision_interval": ConfigField("command_decision_interval", float, 1.0, min_value=0.0),
        "enable_task_plan_output": ConfigField("enable_task_plan_output", bool, True),
        "command_plan_default_phase_duration_s": ConfigField(
            "command_plan_default_phase_duration_s", float, 60.0, min_value=1.0
        ),
        "auto_reposition_enabled": ConfigField("auto_reposition_enabled", bool, False),
        "command_tracking_mode": ConfigField("command_tracking_mode", str, "preset_route"),
        "command_path_planning_linkage": ConfigField("command_path_planning_linkage", bool, False),
        "command_ack_timeout_sec": ConfigField("command_ack_timeout_sec", float, 30.0, min_value=0.0),
        "command_min_threat_engage": ConfigField("command_min_threat_engage", float, 0.3, min_value=0.0, max_value=1.0),
        "command_critical_threat": ConfigField("command_critical_threat", int, 4, min_value=0, max_value=10),
        "command_low_health_threshold": ConfigField("command_low_health_threshold", float, 0.3, min_value=0.0, max_value=1.0),
        "engagement_rule": ConfigField("engagement_rule", str, "WEAPONS_FREE"),
        "comm_max_range_m": ConfigField("comm_max_range_m", float, 200000.0, min_value=0.0),
        "enable_auto_command_execution": ConfigField("enable_auto_command_execution", bool, False),
        "enable_rl_shoot_with_auto_command": ConfigField("enable_rl_shoot_with_auto_command", bool, False),
        "enable_action_blender": ConfigField("enable_action_blender", bool, False),
        "command_execution_interval": ConfigField("command_execution_interval", float, 1.0, min_value=0.0),
        "command_execute_for_leader": ConfigField("command_execute_for_leader", bool, False),
        "action_high_level_weight": ConfigField("action_high_level_weight", float, 0.4, min_value=0.0, max_value=1.0),
        "mission_guidance_heading_gain": ConfigField("mission_guidance_heading_gain", float, 1.2, min_value=0.0),
        "mission_guidance_altitude_gain": ConfigField("mission_guidance_altitude_gain", float, 0.8, min_value=0.0),
        "mission_guidance_altitude_scale": ConfigField("mission_guidance_altitude_scale", float, 1000.0, min_value=1.0),
        "mission_guidance_throttle": ConfigField("mission_guidance_throttle", float, 0.7, min_value=0.4, max_value=0.9),
        "mission_guidance_rotary_heading_gain": ConfigField("mission_guidance_rotary_heading_gain", float, 4.0, min_value=0.0),
        "mission_guidance_rotary_altitude_gain": ConfigField("mission_guidance_rotary_altitude_gain", float, 1.4, min_value=0.0),
        "mission_guidance_rotary_altitude_scale": ConfigField("mission_guidance_rotary_altitude_scale", float, 350.0, min_value=1.0),
        "mission_guidance_rotary_throttle": ConfigField("mission_guidance_rotary_throttle", float, 0.58, min_value=0.4, max_value=0.9),
        "enable_mission_guidance": ConfigField("enable_mission_guidance", bool, False),
        "missile_guaranteed_hit": ConfigField("missile_guaranteed_hit", bool, False),
        "mission_guidance_mode": ConfigField("mission_guidance_mode", str, "override"),
        "mission_guidance_weight": ConfigField("mission_guidance_weight", float, 1.0, min_value=0.0, max_value=1.0),
        "mission_guidance_min_autonomy": ConfigField("mission_guidance_min_autonomy", int, 0, min_value=0),
        "use_low_altitude_termination": ConfigField("use_low_altitude_termination", bool, True),
        "use_extreme_state_termination": ConfigField("use_extreme_state_termination", bool, True),
        "use_overload_termination": ConfigField("use_overload_termination", bool, True),
        "enable_fuel_termination": ConfigField("enable_fuel_termination", bool, False),
        "fuel_threshold": ConfigField("fuel_threshold", float, 0.05, min_value=0.0, max_value=1.0),
        "max_fuel_lbs": ConfigField("max_fuel_lbs", float, 6000.0, min_value=1.0),
        "fuel_burn_lbs_per_sec": ConfigField("fuel_burn_lbs_per_sec", float, 2.0, min_value=0.0),
        "enable_path_planning": ConfigField("enable_path_planning", bool, False),
        "path_planning_mode": ConfigField("path_planning_mode", str, "threat_avoidance"),
        "path_grid_resolution": ConfigField("path_grid_resolution", float, 2000.0, min_value=100.0),
        "path_max_iterations": ConfigField("path_max_iterations", int, 5000, min_value=100),
        "path_threat_margin": ConfigField("path_threat_margin", float, 1000.0, min_value=0.0),
        "path_distance_weight": ConfigField("path_distance_weight", float, 1.0, min_value=0.0),
        "path_threat_weight": ConfigField("path_threat_weight", float, 5.0, min_value=0.0),
        "path_altitude_weight": ConfigField("path_altitude_weight", float, 0.5, min_value=0.0),
        "path_heading_weight": ConfigField("path_heading_weight", float, 0.3, min_value=0.0),
        "path_smooth_iterations": ConfigField("path_smooth_iterations", int, 3, min_value=0),
        "path_smooth_factor": ConfigField("path_smooth_factor", float, 0.3, min_value=0.0, max_value=1.0),
        "path_replan_threat_threshold": ConfigField("path_replan_threat_threshold", float, 0.7, min_value=0.0, max_value=1.0),
        "path_waypoint_radius": ConfigField("path_waypoint_radius", float, 500.0, min_value=50.0),
        "path_replan_interval": ConfigField("path_replan_interval", float, 1.0, min_value=0.0),
        "path_use_situation_threats": ConfigField("path_use_situation_threats", bool, True),
        "avoidance_use_situation_threats": ConfigField(
            # Default on for closed/human; open_loop is hard-gated off in ThreatManager.
            "avoidance_use_situation_threats", bool, True
        ),
        "enable_threat_assessment": ConfigField("enable_threat_assessment", bool, False),
        "threat_critical_distance_m": ConfigField("threat_critical_distance_m", float, 5000.0, min_value=0.0),
        "threat_high_distance_m": ConfigField("threat_high_distance_m", float, 15000.0, min_value=0.0),
        "threat_medium_distance_m": ConfigField("threat_medium_distance_m", float, 30000.0, min_value=0.0),
        "threat_max_distance_m": ConfigField("threat_max_distance_m", float, 50000.0, min_value=0.0),
        "threat_min_target_speed_mps": ConfigField("threat_min_target_speed_mps", float, 10.0, min_value=0.0),
        "threat_max_closing_speed_mps": ConfigField("threat_max_closing_speed_mps", float, 500.0, min_value=0.0),
        "threat_w_distance": ConfigField("threat_w_distance", float, 0.25, min_value=0.0, max_value=1.0),
        "threat_w_angle": ConfigField("threat_w_angle", float, 0.20, min_value=0.0, max_value=1.0),
        "threat_w_velocity": ConfigField("threat_w_velocity", float, 0.15, min_value=0.0, max_value=1.0),
        "threat_w_weapon": ConfigField("threat_w_weapon", float, 0.20, min_value=0.0, max_value=1.0),
        "threat_w_situation": ConfigField("threat_w_situation", float, 0.20, min_value=0.0, max_value=1.0),
        "enable_battlefield_assessment": ConfigField("enable_battlefield_assessment", bool, False),
        "battlefield_history": ConfigField("battlefield_history", int, 20, min_value=1, max_value=200),
        "battlefield_update_interval_s": ConfigField("battlefield_update_interval_s", float, 1.0, min_value=0.0),
        "bf_force_weight": ConfigField("bf_force_weight", float, 0.35, min_value=0.0, max_value=1.0),
        "bf_position_weight": ConfigField("bf_position_weight", float, 0.30, min_value=0.0, max_value=1.0),
        "bf_threat_weight": ConfigField("bf_threat_weight", float, 0.25, min_value=0.0, max_value=1.0),
        "bf_resource_weight": ConfigField("bf_resource_weight", float, 0.10, min_value=0.0, max_value=1.0),
        "command_use_battlefield_assessment": ConfigField("command_use_battlefield_assessment", bool, False),
        "command_battlefield_withdraw_score": ConfigField(
            "command_battlefield_withdraw_score", float, -0.3, min_value=-1.0, max_value=1.0
        ),
        "enable_effectiveness_eval": ConfigField("enable_effectiveness_eval", bool, False),
        "effectiveness_report_interval": ConfigField(
            "effectiveness_report_interval", int, 0, min_value=0, max_value=100000
        ),
        "effectiveness_track_sa": ConfigField("effectiveness_track_sa", bool, True),
        "enable_cluster_snapshot": ConfigField("enable_cluster_snapshot", bool, False),
        "enable_cluster_control": ConfigField("enable_cluster_control", bool, False),
        "cluster_preset": ConfigField("cluster_preset", str, ""),
        "cluster_decision_mode": ConfigField("cluster_decision_mode", str, "software_closed"),
        "flight_mode": ConfigField("flight_mode", str, "rule_only"),
        "avoidance_path_algorithm": ConfigField(
            "avoidance_path_algorithm", str, "weighted_astar"
        ),
        "strike_tracking_algorithm": ConfigField(
            "strike_tracking_algorithm", str, "lead_pursuit"
        ),
        "avoidance_grid_resolution_m": ConfigField(
            "avoidance_grid_resolution_m", float, 1000.0, min_value=100.0
        ),
        "avoidance_max_iterations": ConfigField(
            "avoidance_max_iterations", int, 12000, min_value=100
        ),
        "avoidance_safety_margin_m": ConfigField(
            "avoidance_safety_margin_m", float, 800.0, min_value=0.0
        ),
        "avoidance_tracking_error_margin_m": ConfigField(
            "avoidance_tracking_error_margin_m", float, 400.0, min_value=0.0
        ),
        "avoidance_formation_radius_m": ConfigField(
            "avoidance_formation_radius_m", float, None
        ),
        "avoidance_formation_radius_cap_m": ConfigField(
            "avoidance_formation_radius_cap_m", float, 1500.0, min_value=0.0
        ),
        "avoidance_planning_padding_m": ConfigField(
            "avoidance_planning_padding_m", float, 10000.0, min_value=1000.0
        ),
        "avoidance_prediction_horizon_s": ConfigField(
            "avoidance_prediction_horizon_s", float, 8.0, min_value=0.0
        ),
        "avoidance_prediction_samples": ConfigField(
            # Multi-sample swept keep-out along dynamic threat velocity (Phase A).
            "avoidance_prediction_samples", int, 5, min_value=1, max_value=21
        ),
        "avoidance_blue_track_use_truth": ConfigField(
            # When True, fold all alive blue aircraft into keep-out (demo-safe with radar off).
            "avoidance_blue_track_use_truth", bool, True
        ),
        "avoidance_blue_detect_range_m": ConfigField(
            # Blue search→track lock-on range for SearchPursueAgent.
            "avoidance_blue_detect_range_m", float, 15000.0, min_value=500.0
        ),
        "avoidance_replan_cooldown_steps": ConfigField(
            "avoidance_replan_cooldown_steps", int, 90, min_value=0
        ),
        "avoidance_replan_min_interval_steps": ConfigField(
            # Bound closed-loop planner work even when dynamic threat versions
            # change on consecutive simulation ticks.  Imminent conflicts may
            # still bypass this interval.
            "avoidance_replan_min_interval_steps", int, 30, min_value=0
        ),
        "avoidance_replan_emergency_lookahead_m": ConfigField(
            # A blocked segment inside this distance bypasses the replan
            # interval; it is a safety guard, not a performance knob.
            "avoidance_replan_emergency_lookahead_m", float, 800.0, min_value=0.0
        ),
        "avoidance_dynamic_replan_trigger_distance_m": ConfigField(
            # Moving threats only trigger a new global route once they are near
            # the formation.  Static keep-outs remain active for the full path.
            "avoidance_dynamic_replan_trigger_distance_m", float, 2500.0, min_value=0.0
        ),
        "avoidance_cruise_speed_mps": ConfigField(
            "avoidance_cruise_speed_mps", float, 160.0, min_value=20.0
        ),
        "avoidance_min_turn_radius_m": ConfigField(
            "avoidance_min_turn_radius_m", float, 1200.0, min_value=100.0
        ),
        "avoidance_max_climb_rate_mps": ConfigField(
            "avoidance_max_climb_rate_mps", float, 20.0, min_value=1.0
        ),
        "avoidance_max_descent_rate_mps": ConfigField(
            "avoidance_max_descent_rate_mps", float, 25.0, min_value=1.0
        ),
        "avoidance_takeoff_altitude_m": ConfigField(
            "avoidance_takeoff_altitude_m", float, 250.0, min_value=0.0
        ),
        "avoidance_formation_stable_steps": ConfigField(
            "avoidance_formation_stable_steps", int, 15, min_value=1
        ),
        "avoidance_form_up_timeout_steps": ConfigField(
            "avoidance_form_up_timeout_steps", int, 600, min_value=1
        ),
        "avoidance_max_formation_dispersion_m": ConfigField(
            "avoidance_max_formation_dispersion_m", float, 3000.0, min_value=100.0
        ),
        "avoidance_goal_arrival_radius_m": ConfigField(
            "avoidance_goal_arrival_radius_m", float, 1000.0, min_value=100.0
        ),
        "avoidance_max_threat_exposure_s": ConfigField(
            "avoidance_max_threat_exposure_s", float, 5.0, min_value=0.0
        ),
        "avoidance_missile_threat_radius_m": ConfigField(
            "avoidance_missile_threat_radius_m", float, 800.0, min_value=100.0
        ),
        "avoidance_air_threat_radius_m": ConfigField(
            "avoidance_air_threat_radius_m", float, 800.0, min_value=100.0
        ),
        "avoidance_random_seed": ConfigField(
            "avoidance_random_seed", int, 0, min_value=0
        ),
    }
