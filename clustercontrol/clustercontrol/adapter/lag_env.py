"""LAG environment factory — search missions use envs.JSBSim.search_mission."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..config import ClusterControlSettings, apply_cluster_settings, validate_preset_mode
from .paths import ensure_lag_import_path


def create_env(scenario_name: str, env_class_name: str = "MultipleCombat", session_overlay=None) -> "BaseEnv":
    ensure_lag_import_path()
    from envs.JSBSim.search_mission.factory import create_search_env, should_use_search_env

    if should_use_search_env(scenario_name, session_overlay, env_class_name=env_class_name):
        return create_search_env(scenario_name, session_overlay=session_overlay)
    if env_class_name not in ("MultipleCombat", ""):
        raise ValueError(f"Unsupported env_class: {env_class_name}")
    from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv

    return MultipleCombatEnv(scenario_name, session_overlay=session_overlay)


def open_scenario(
    scenario_name: str,
    preset: str,
    decision_mode: str,
    *,
    env_class: str = "MultipleCombat",
    seed: int = 0,
    session_overlay=None,
):
    ensure_lag_import_path()
    preset_v, mode_v = validate_preset_mode(preset, decision_mode)
    overlay = dict(session_overlay or {})
    skip_preset = bool(overlay.pop("_skip_preset_mission_requirements", False))
    overlay.setdefault("cluster_preset", preset_v)
    overlay.setdefault("cluster_decision_mode", mode_v)
    overlay.setdefault("enable_cluster_control", True)
    overlay.setdefault("enable_cluster_snapshot", True)
    env = create_env(scenario_name, env_class, session_overlay=overlay)
    settings = ClusterControlSettings(
        enable_cluster_control=True,
        cluster_preset=preset_v,
        cluster_decision_mode=mode_v,
        enable_cluster_snapshot=True,
    )
    combat = env.system_configs.get_combat()
    apply_cluster_settings(combat, settings, skip_preset_mission_requirements=skip_preset)
    if session_overlay:
        if "enable_path_planning" in session_overlay:
            combat.enable_path_planning = bool(session_overlay["enable_path_planning"])
        if "path_planning_mode" in session_overlay:
            combat.path_planning_mode = str(session_overlay["path_planning_mode"])
        if "command_path_planning_linkage" in session_overlay:
            combat.command_path_planning_linkage = bool(
                session_overlay["command_path_planning_linkage"]
            )
        if "command_tracking_mode" in session_overlay:
            combat.command_tracking_mode = str(session_overlay["command_tracking_mode"])
        if "enable_sensor_system" in session_overlay:
            combat.enable_sensor_system = bool(session_overlay["enable_sensor_system"])
        if "enable_mission_guidance" in session_overlay:
            combat.enable_mission_guidance = bool(session_overlay["enable_mission_guidance"])
            if not hasattr(combat, "mission_guidance_mode") or not session_overlay.get("mission_guidance_mode"):
                combat.mission_guidance_mode = "override"
            combat.mission_guidance_weight = float(
                session_overlay.get("mission_guidance_weight", 1.0) or 1.0
            )
        if "mission_guidance_mode" in session_overlay:
            combat.mission_guidance_mode = str(session_overlay["mission_guidance_mode"])
        if "engagement_rule" in session_overlay:
            combat.engagement_rule = str(session_overlay["engagement_rule"])
        for avoid_key in (
            "avoidance_path_algorithm",
            "avoidance_replan_cooldown_steps",
            "avoidance_replan_min_interval_steps",
            "avoidance_replan_emergency_lookahead_m",
            "avoidance_dynamic_replan_trigger_distance_m",
            "avoidance_formation_stable_steps",
            "avoidance_form_up_timeout_steps",
            "avoidance_max_formation_dispersion_m",
            "avoidance_goal_arrival_radius_m",
            "avoidance_takeoff_altitude_m",
        ):
            if avoid_key in session_overlay:
                setattr(combat, avoid_key, session_overlay[avoid_key])
        if "strike_tracking_algorithm" in session_overlay:
            combat.strike_tracking_algorithm = str(
                session_overlay["strike_tracking_algorithm"] or "lead_pursuit"
            )
    # Mirror scenario yaml avoidance knobs onto combat when present.
    cfg = getattr(env, "config", None)
    if cfg is not None:
        for avoid_key in (
            "avoidance_path_algorithm",
            "avoidance_replan_cooldown_steps",
            "avoidance_replan_min_interval_steps",
            "avoidance_replan_emergency_lookahead_m",
            "avoidance_dynamic_replan_trigger_distance_m",
            "avoidance_formation_stable_steps",
            "avoidance_form_up_timeout_steps",
            "avoidance_max_formation_dispersion_m",
        ):
            if hasattr(cfg, avoid_key) and not (
                session_overlay and avoid_key in session_overlay
            ):
                setattr(combat, avoid_key, getattr(cfg, avoid_key))
        if hasattr(cfg, "strike_tracking_algorithm") and not (
            session_overlay and "strike_tracking_algorithm" in session_overlay
        ):
            combat.strike_tracking_algorithm = getattr(cfg, "strike_tracking_algorithm")
    env.seed(seed)
    return env, settings
