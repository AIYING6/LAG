import logging
import math
import os
import random
import threading
import time
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from app.api.v1.websocket import broadcast_battlefield_state, broadcast_sync
from app.services.cluster_comm_fusion import (
    merge_local_tracks_into_pool,
    pool_fusion_summary,
    prune_stale_tracks,
)
from app.services.cluster_mission_progress import (
    coverage_grid_cells,
    coverage_summary,
    effective_search_scan_range_m,
    init_coverage_grid,
    mark_coverage_along_segment,
    mark_coverage_at_point,
    mark_coverage_sensor_sector,
    strike_bda_summary,
    uncovered_cell_center,
)
from app.services.cluster_strike_allocator import allocate_strike_targets
from envs.JSBSim.envs.multiplecombat_env import MultipleCombatEnv
from envs.JSBSim.systems.cluster_control.execution_strategy import ClusterExecutionStrategyResolver
from envs.JSBSim.systems.cluster_control.mission_decision_behaviors import get_mission_decision_behavior
from envs.JSBSim.systems.cluster_control.mission_profiles import friendly_coalition_for_preset, normalize_decision_mode
from envs.JSBSim.systems.formation import FormationType
from envs.JSBSim.systems.mission_planning.path_planner import PathPlanner, PathPlannerMode, ThreatZone as PlannerThreatZone

logger = logging.getLogger(__name__)

_DEFAULT_SCENARIO_NAME = "2v2/ShootMissile/Selfplay"
_FORMATION_SPACING_DEG = 0.01
_MPS_TO_FPS = 1.0 / 0.3048
_FIXED_WING_INIT_SPEED_MPS = 150.0
_ROTARY_INIT_SPEED_MPS = 80.0
_ROTARY_INIT_SPEED_FPS = _ROTARY_INIT_SPEED_MPS * _MPS_TO_FPS
_CLUSTER_PATROL_SPEED_FPS = _FIXED_WING_INIT_SPEED_MPS * _MPS_TO_FPS
_CLUSTER_DEFAULT_SPACING_M = 25.0  # target inter-aircraft spacing (~20–30 m)
# Search patrol band — must match overlay.py / frontend SEARCH_PATROL_ALTITUDE_M.
_SEARCH_PATROL_ALT_M = 800.0
_SEARCH_PATROL_ALT_FT = _SEARCH_PATROL_ALT_M / 0.3048
_LEGACY_JET_PATROL_ALT_M = 6500.0
_DEFAULT_SPAWN_ALT_FT = 20000.0
_MIN_SPAWN_ALT_FT = 5000.0
_ROTARY_MIN_SPAWN_ALT_FT = 1800.0  # ~550 m; rotary search spawns at ~800 m (2625 ft)
ClusterExecutionMode = str


@dataclass
class ClusterRuntimeState:
    task_id: int
    mission_id: str
    formation_type: str
    execution_mode: ClusterExecutionMode
    time_scale: float
    patrol_waypoints: List[Dict[str, float]]
    home_positions: Dict[str, Dict[str, float]]
    blue_uids: List[str]
    red_uids: List[str]
    rtb_arrived: Set[str] = field(default_factory=set)
    phase: str = "patrol"
    task_state: str = "running"
    engage_command: str = "strike"
    patrol_index: int = 0
    episode: int = 1
    current_step: int = 0
    last_state: Dict[str, Any] = field(default_factory=dict)
    done: bool = False
    # Fire control constraints
    max_attack_angle: float = 45.0
    max_attack_distance: float = 14000.0
    min_attack_interval: int = 125
    last_shoot_time: Dict[str, float] = field(default_factory=dict)
    operational_bbox: Dict[str, float] = field(default_factory=dict)
    preset_mission_type: str = "search"
    decision_mode: str = "software_closed"
    threat_zones: List[Dict[str, Any]] = field(default_factory=list)
    auto_avoid_threat_zones: bool = True
    engage_approved: bool = False
    planned_route: List[Dict[str, float]] = field(default_factory=list)
    uses_avoidance_planner: bool = False
    converge_target: Optional[Dict[str, float]] = None
    converge_uid: Optional[str] = None
    converge_until_step: int = -1
    route_replan_pending: Optional[Dict[str, Any]] = None
    route_replan_approved: bool = False
    last_detected_count: int = 0
    coverage_grid: Optional[Dict[str, Any]] = None
    coverage_rebalance_uid: Optional[str] = None
    coverage_rebalance_until_step: int = -1
    destroyed_red_ids: List[str] = field(default_factory=list)
    restrike_pending: bool = False
    last_red_alive_count: int = 0
    last_strike_step: int = -1
    comm_shared_tracks: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    strike_assignments: Dict[str, str] = field(default_factory=dict)
    strike_allocation_method: str = "WEIGHTED"
    bda_windows: List[Dict[str, Any]] = field(default_factory=list)
    detection_enabled: bool = True
    recognition_enabled: bool = True
    auto_reposition_enabled: bool = True
    cluster_config: Any = None
    comm_rtb_triggered: bool = False
    last_alive_blue_count: int = 0
    patrol_direction: int = 1
    last_boundary_reverse_step: int = -999
    red_patrol_direction: int = -1
    agent_travel_heading: Dict[str, float] = field(default_factory=dict)
    formations_plan: List[Dict[str, Any]] = field(default_factory=list)
    formation_patrol_index: Dict[str, int] = field(default_factory=dict)
    formation_patrol_direction: Dict[str, int] = field(default_factory=dict)
    formation_recovery_until_step: Dict[str, int] = field(default_factory=dict)
    nav_targets_by_uid: Dict[str, Dict[str, float]] = field(default_factory=dict)
    uses_hierarchical_baseline: bool = False
    flight_control_mode: str = "mission_guidance"


@dataclass
class ClusterSimulationWorker:
    runtime: ClusterRuntimeState
    env: MultipleCombatEnv
    thread: threading.Thread
    stop_event: threading.Event
    pause_event: threading.Event
    lock: threading.Lock = field(default_factory=threading.Lock)
    started_at: float = field(default_factory=time.time)


class ClusterJSBSimRunner:
    def __init__(self) -> None:
        self._workers: Dict[int, ClusterSimulationWorker] = {}
        self._lock = threading.Lock()
        self._strategy_resolver = ClusterExecutionStrategyResolver()
        self._terminal_callback = None

    def set_terminal_callback(self, callback) -> None:
        """callback(task_id: int, state: str, phase: Optional[str]) -> None"""
        self._terminal_callback = callback

    def _notify_terminal(self, task_id: int, state: str, phase: Optional[str] = None) -> None:
        cb = self._terminal_callback
        if cb is None:
            return
        try:
            cb(int(task_id), str(state), phase)
        except Exception:
            logger.debug("terminal callback failed task=%s state=%s", task_id, state, exc_info=True)

    @staticmethod
    def _cluster_preset_supports_detection(preset_mission_type: str) -> bool:
        return str(preset_mission_type or "search").lower() in ("search", "track_strike")

    @staticmethod
    def _runtime_behavior(runtime: ClusterRuntimeState):
        return get_mission_decision_behavior(runtime.preset_mission_type, runtime.decision_mode)

    @staticmethod
    def _runtime_uses_closed_loop_feedback(runtime: ClusterRuntimeState) -> bool:
        return bool(get_mission_decision_behavior(
            runtime.preset_mission_type, runtime.decision_mode,
        ).allow_runtime_feedback)

    @staticmethod
    def _normalize_execution_mode(value: Optional[str]) -> str:
        normalized = str(value or "hybrid").strip().lower()
        if normalized not in ("rule", "algorithm", "hybrid"):
            return "hybrid"
        return normalized

    def _resolve_runtime_strategy(self, runtime: ClusterRuntimeState) -> Any:
        return self._strategy_resolver.resolve(
            execution_mode=runtime.execution_mode,
            current_phase=runtime.phase,
            current_formation_type=runtime.formation_type,
            preset_type=runtime.preset_mission_type,
            decision_mode=runtime.decision_mode,
            cluster_config=runtime.cluster_config,
        )

    @staticmethod
    def _is_rotary_model(model: str) -> bool:
        text = str(model or "fighter").strip().lower()
        return text in {"rotary_wing", "rotarywing", "rotary-wing", "helicopter", "helo", "ah1s"}

    @staticmethod
    def _spawn_alt_limits_ft(model: str) -> tuple[float, float]:
        """Return (min_ft, default_ft) for model-specific spawn altitude."""
        if ClusterJSBSimRunner._is_rotary_model(model):
            return _ROTARY_MIN_SPAWN_ALT_FT, _SEARCH_PATROL_ALT_FT
        return _MIN_SPAWN_ALT_FT, _DEFAULT_SPAWN_ALT_FT

    @staticmethod
    def _default_nav_alt_m(preset_mission_type: Optional[str] = None) -> float:
        preset = str(preset_mission_type or "search").strip().lower()
        if preset in ("search", "track_strike", "cluster_avoidance"):
            return _SEARCH_PATROL_ALT_M
        return _LEGACY_JET_PATROL_ALT_M

    @staticmethod
    def _normalize_aircraft_init_state(
        init_state: Optional[Dict[str, Any]],
        *,
        model: str = "fighter",
        default_speed_fps: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Ensure spawn altitude/speed are valid for airborne cluster flight.

        Search/UAV patrol intentionally uses ~800 m (~2625 ft). That is below the
        legacy jet combat floor (5000 ft) and must NOT be bumped to 20000 ft —
        doing so desyncs hold altitude vs guidance and destabilizes the F-16.
        """
        state = dict(init_state or {})
        min_alt_ft, default_alt_ft = ClusterJSBSimRunner._spawn_alt_limits_ft(model)
        try:
            alt_ft = float(state.get("ic_h_sl_ft", 0.0) or 0.0)
        except (TypeError, ValueError):
            alt_ft = 0.0
        search_band_lo = _SEARCH_PATROL_ALT_FT * 0.70
        search_band_hi = _SEARCH_PATROL_ALT_FT * 1.35
        in_search_patrol_band = search_band_lo <= alt_ft <= search_band_hi
        if alt_ft < min_alt_ft and not in_search_patrol_band:
            state["ic_h_sl_ft"] = default_alt_ft
        speed_default = float(default_speed_fps or _CLUSTER_PATROL_SPEED_FPS)
        try:
            speed_fps = float(state.get("ic_u_fps", 0.0) or 0.0)
        except (TypeError, ValueError):
            speed_fps = 0.0
        if speed_fps < speed_default * 0.45:
            state["ic_u_fps"] = speed_default
        if ClusterJSBSimRunner._is_rotary_model(model):
            rotary_max_fps = _ROTARY_INIT_SPEED_FPS * 1.15
            if speed_fps > rotary_max_fps:
                state["ic_u_fps"] = _ROTARY_INIT_SPEED_FPS
        return state

    @staticmethod
    def _order_aircraft_configs_blue_first(
        aircraft_configs: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Dict[str, Any]]:
        """Blue keys first so env ego team matches the controlled coalition."""
        blue = {
            uid: cfg
            for uid, cfg in aircraft_configs.items()
            if str(cfg.get("color", "")).lower() == "blue"
        }
        other = {
            uid: cfg
            for uid, cfg in aircraft_configs.items()
            if str(cfg.get("color", "")).lower() != "blue"
        }
        return {**blue, **other}

    @staticmethod
    def _baseline_model_path() -> str:
        from envs.JSBSim.utils.utils import get_root_dir

        return os.path.join(get_root_dir(), "model", "baseline_model.pt")

    @classmethod
    def _cluster_flight_stack_available(cls) -> bool:
        """True when hierarchical baseline weights and torch backend are usable."""
        if not os.path.isfile(cls._baseline_model_path()):
            return False
        try:
            from importlib import import_module
            import_module("torch")
        except Exception:
            return False
        return True

    @classmethod
    def _resolve_cluster_flight_stack(cls) -> Dict[str, Any]:
        """
        Layered flight control for cluster simulation.

        Preferred stack:
          high-level nav (cluster runner) -> BaselineActor (baseline_model.pt) -> JSBSim
        Fallback when weights/torch unavailable:
          high-level nav -> mission_guidance override -> JSBSim
        """
        if cls._cluster_flight_stack_available():
            return {
                "uses_hierarchical_baseline": True,
                "flight_control_mode": "hierarchical_baseline",
                "task": "hierarchical_multiplecombat_shoot",
                "use_baseline": True,
                "baseline_type": "maneuver",
                "enable_mission_guidance": False,
            }
        model_path = cls._baseline_model_path()
        logger.warning(
            "Cluster hierarchical baseline unavailable (need torch + %s); "
            "falling back to mission-guidance flight control.",
            model_path,
        )
        return {
            "uses_hierarchical_baseline": False,
            "flight_control_mode": "mission_guidance",
            "task": "multiplecombat_shoot",
            "use_baseline": False,
            "baseline_type": "straight",
            "enable_mission_guidance": True,
        }

    def _cluster_env_feature_overrides(
        self,
        preset_mission_type: str,
        *,
        execution_mode: str = "hybrid",
        decision_mode: str = "software_closed",
        detection_enabled: bool = True,
        cluster_config: Any = None,
    ) -> Dict[str, Any]:
        """JSBSim feature toggles derived from preset task + execution/decision mode."""
        preset = str(preset_mission_type or "search").lower()
        needs_detection = self._cluster_preset_supports_detection(preset) and bool(detection_enabled)
        needs_comm = needs_detection and preset in ("search", "track_strike")
        strategy = self._strategy_resolver.resolve(
            execution_mode=execution_mode,
            current_phase="patrol",
            current_formation_type="wedge",
            preset_type=preset,
            decision_mode=decision_mode,
            cluster_config=cluster_config,
        )
        return {
            "cluster_control_mode": True,
            "enable_coordination": False,
            "enable_sensor_system": needs_detection,
            "enable_comm_system": needs_comm,
            "enable_situation_awareness": strategy.command_decision_enabled,
            "enable_command_decision": False,
            "enable_auto_command_execution": False,
            "enable_path_planning": strategy.path_planning_enabled,
            "path_apply_guidance": strategy.path_planning_enabled,
            "enable_task_formation_policy": strategy.auto_formation_change_enabled,
            "enable_tactics_module": False,
            "enable_mission_guidance": True,
            "use_tactical_obs": False,
            "use_mission_obs": strategy.mission_planner_enabled,
            "use_path_obs": strategy.path_planning_enabled,
            "use_formation_obs": strategy.auto_formation_change_enabled,
            "use_comm_obs": needs_comm,
        }

    def _cluster_runtime_subsystem_flags(self, runtime: ClusterRuntimeState) -> Dict[str, bool]:
        """Runtime toggles for expensive per-step subsystem updates."""
        preset = str(runtime.preset_mission_type or "search").lower()
        phase = str(runtime.phase or "patrol").lower()
        sensor = (
            self._cluster_preset_supports_detection(preset)
            and bool(runtime.detection_enabled)
        )
        engage = preset == "track_strike" and phase == "engage"
        comm = (
            self._cluster_preset_supports_detection(preset)
            and bool(runtime.detection_enabled)
        )
        return {
            "sensor": sensor,
            "comm": comm,
            "sa": False,
            "weapon": engage,
            "countermeasures": engage,
        }

    @staticmethod
    def _cluster_detection_range_m(cfg: Any) -> float:
        if cfg is None:
            return 200.0
        range_m = getattr(cfg, "detection_range_m", None)
        if range_m is not None and float(range_m) > 0:
            return float(range_m)
        range_km = getattr(cfg, "detection_range_km", None)
        if range_km is not None and float(range_km) > 0:
            return float(range_km) * 1000.0
        return 200.0

    def _apply_cluster_detection_range(self, env: MultipleCombatEnv, runtime: ClusterRuntimeState) -> None:
        range_m = self._cluster_detection_range_m(runtime.cluster_config)
        for uid in runtime.blue_uids:
            sim = env.agents.get(uid)
            if sim is None:
                continue
            ss = getattr(sim, "sensor_system", None)
            if ss is None:
                continue
            radar = getattr(ss, "radar", None)
            if radar is None:
                continue
            config = getattr(radar, "config", None) or getattr(radar, "_config", None)
            if config is not None:
                config.max_range = range_m
                if hasattr(config, "max_range_look_down"):
                    config.max_range_look_down = range_m
                if hasattr(config, "lock_range"):
                    config.lock_range = min(float(getattr(config, "lock_range", range_m) or range_m), range_m)
                min_range = float(getattr(config, "min_range", 500.0) or 500.0)
                if min_range >= range_m:
                    config.min_range = max(1.0, range_m * 0.1)

    def _apply_cluster_subsystem_flags(self, env: MultipleCombatEnv, runtime: ClusterRuntimeState) -> None:
        flags = self._cluster_runtime_subsystem_flags(runtime)
        strategy = self._resolve_runtime_strategy(runtime)
        blue_set = set(runtime.blue_uids or [])
        for uid, sim in env.agents.items():
            is_blue = uid in blue_set
            sim._cluster_control_aircraft = True
            sim._cluster_lightweight_sim = True
            sim._cluster_skip_sensor_update = not (flags["sensor"] and is_blue)
            sim._cluster_skip_comm_update = not flags["comm"]
            sim._cluster_skip_sa_update = not (flags["sa"] or strategy.command_decision_enabled)
            sim._cluster_skip_weapon_update = not (flags["weapon"] and is_blue)
            sim._cluster_skip_countermeasures = not (flags["countermeasures"] and is_blue)
            sim._cluster_skip_command_loop = True
            sim._cluster_skip_tactics = True
            sim._cluster_skip_path_planning = not strategy.path_planning_enabled
            sim._cluster_skip_formation_policy = not strategy.auto_formation_change_enabled
            sim._cluster_skip_auto_tactics = True
            sim._cluster_skip_shapley = True

    def _sync_cluster_sim_subsystems(self, worker: ClusterSimulationWorker) -> None:
        with worker.lock:
            runtime = worker.runtime
        self._apply_cluster_subsystem_flags(worker.env, runtime)

    def start_task(
        self,
        *,
        task_id: int,
        mission_id: str,
        formation_type: str,
        execution_mode: str,
        preset_mission_type: str = "search",
        decision_mode: str = "software_closed",
        time_scale: float,
        patrol_waypoints: List[Dict[str, float]],
        operational_bbox: Dict[str, float],
        aircraft_configs: Optional[Dict[str, Dict[str, Any]]],
        force_config: Optional[Dict[str, Any]],
        threat_zones: Optional[List[Dict[str, Any]]] = None,
        auto_avoid_threat_zones: bool = True,
        cluster_config: Any = None,
        formations_plan: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        preset = str(preset_mission_type or "search").lower()
        from clustercontrol.config import assert_cluster_preset_uses_session_runner

        assert_cluster_preset_uses_session_runner(preset)
        self.stop_task(task_id)
        try:
            from app.services.cluster_trajectory_service import cluster_trajectory_service

            cluster_trajectory_service.reset(task_id)
        except Exception:
            logger.debug("trajectory reset failed task=%s", task_id, exc_info=True)
        env, runtime = self._build_env_and_runtime(
            task_id=task_id,
            mission_id=mission_id,
            formation_type=formation_type,
            execution_mode=execution_mode,
            preset_mission_type=preset_mission_type,
            decision_mode=decision_mode,
            time_scale=max(0.25, min(8.0, float(time_scale or 1.0))),
            patrol_waypoints=patrol_waypoints,
            operational_bbox=operational_bbox,
            aircraft_configs=aircraft_configs,
            force_config=force_config or {},
            threat_zones=threat_zones or [],
            auto_avoid_threat_zones=auto_avoid_threat_zones,
            cluster_config=cluster_config,
            formations_plan=formations_plan,
        )
        stop_event = threading.Event()
        pause_event = threading.Event()
        pause_event.set()
        worker = ClusterSimulationWorker(
            runtime=runtime,
            env=env,
            thread=threading.Thread(
                target=self._run_loop,
                args=(task_id,),
                name=f"cluster-jsbsim-{task_id}",
                daemon=True,
            ),
            stop_event=stop_event,
            pause_event=pause_event,
        )
        with self._lock:
            self._workers[task_id] = worker
        worker.thread.start()

    def stop_task(self, task_id: int) -> None:
        with self._lock:
            worker = self._workers.pop(task_id, None)
        if worker is None:
            return
        worker.stop_event.set()
        if worker.thread.is_alive():
            worker.thread.join(timeout=2.0)
        try:
            worker.env.close()
        except Exception:
            logger.debug("Failed to close cluster env for task %s", task_id, exc_info=True)

    def stop_all_tasks(self, *, join_timeout: float = 2.0) -> None:
        with self._lock:
            task_ids = list(self._workers.keys())
        for task_id in task_ids:
            self.stop_task(task_id)

    def has_active_worker(self, task_id: int) -> bool:
        worker = self._get_worker(task_id)
        return worker is not None and worker.thread.is_alive()

    def pause_task(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            worker.runtime.task_state = "paused"
        worker.pause_event.clear()

    def resume_task(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            if worker.runtime.task_state not in ("completed", "cancelled", "failed"):
                worker.runtime.task_state = "running"
        worker.pause_event.set()

    def set_time_scale(self, task_id: int, time_scale: float) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        clamped = max(0.25, min(8.0, float(time_scale or 1.0)))
        with worker.lock:
            worker.runtime.time_scale = clamped

    def set_phase(
        self,
        task_id: int,
        phase: str,
        engage_command: Optional[str] = None,
        engage_approved: bool = False,
    ) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            worker.runtime.phase = phase
            if engage_command:
                worker.runtime.engage_command = engage_command
            if phase == "engage":
                worker.runtime.engage_approved = bool(engage_approved)
            elif phase != "engage":
                worker.runtime.engage_approved = False
        self._sync_cluster_sim_subsystems(worker)

    def set_engage_approved(self, task_id: int, engage_command: str = "strike") -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            worker.runtime.phase = "engage"
            worker.runtime.engage_command = engage_command
            worker.runtime.engage_approved = True
            worker.runtime.restrike_pending = False
        self._sync_cluster_sim_subsystems(worker)

    def approve_restrike(self, task_id: int) -> None:
        self.set_engage_approved(task_id, engage_command="strike")

    def set_detection_enabled(self, task_id: int, enabled: bool) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            worker.runtime.detection_enabled = bool(enabled)
        self._sync_cluster_sim_subsystems(worker)

    def set_recognition_enabled(self, task_id: int, enabled: bool) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            worker.runtime.recognition_enabled = bool(enabled)

    def update_formation(self, task_id: int, formation_type: str, formation_id: Optional[str] = None) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        normalized = FormationType.normalized_name(formation_type)
        with worker.lock:
            worker.runtime.formation_type = normalized
        env = worker.env
        if not hasattr(env, "formation_manager") or env.formation_manager is None:
            return
        try:
            spacing_by_id: Dict[str, float] = {}
            with worker.lock:
                for group in worker.runtime.formations_plan:
                    gid = str(group.get("formation_id") or group.get("sub_id") or "")
                    if gid:
                        spacing_by_id[gid] = float(group.get("spacing_m") or _CLUSTER_DEFAULT_SPACING_M)
            for fid, formation in env.formation_manager.formations.items():
                if formation_id is not None and fid != formation_id:
                    continue
                friendly = self._friendly_coalition(worker.runtime)
                if formation.leader and getattr(formation.leader, "color", "Red").lower() == friendly:
                    spacing = spacing_by_id.get(fid, float(getattr(formation, "spacing", 50.0) or 50.0))
                    formation.set_formation_type(formation_type, spacing=spacing)
                    formation._dynamic_formation_enabled = False
                    for group in worker.runtime.formations_plan:
                        gid = str(group.get("formation_id") or group.get("sub_id") or "")
                        if gid == fid or (formation_id is None and len(worker.runtime.formations_plan) <= 1):
                            group["formation_type"] = normalized
        except Exception:
            logger.debug("Failed to update JSBSim formation for task %s", task_id, exc_info=True)

    def apply_formations_plan(self, task_id: int, plan: List[Dict[str, Any]]) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        env = worker.env
        if not hasattr(env, "formation_manager") or env.formation_manager is None:
            return
        with worker.lock:
            worker.runtime.formations_plan = deepcopy(plan)
            for group in plan:
                fid = str(group.get("formation_id") or group.get("sub_id") or "")
                if fid and fid not in worker.runtime.formation_patrol_index:
                    worker.runtime.formation_patrol_index[fid] = worker.runtime.patrol_index
                    worker.runtime.formation_patrol_direction[fid] = worker.runtime.patrol_direction
        env.formation_manager.apply_formations_plan(
            env.agents,
            plan,
            coalition=friendly_coalition_for_preset(worker.runtime.preset_mission_type),
        )
        self._stabilize_cluster_formations(
            env,
            friendly_coalition_for_preset(worker.runtime.preset_mission_type),
        )

    def latest_state(self, task_id: int) -> Dict[str, Any]:
        worker = self._get_worker(task_id)
        if worker is None:
            return {}
        with worker.lock:
            return deepcopy(worker.runtime.last_state)

    def _get_worker(self, task_id: int) -> Optional[ClusterSimulationWorker]:
        with self._lock:
            return self._workers.get(task_id)

    @staticmethod
    def _is_operational_bbox_valid(bbox: Dict[str, float]) -> bool:
        try:
            min_lat = float(bbox["min_lat"])
            min_lon = float(bbox["min_lon"])
            max_lat = float(bbox["max_lat"])
            max_lon = float(bbox["max_lon"])
            return min_lat < max_lat and min_lon < max_lon
        except (KeyError, TypeError, ValueError):
            return False

    @staticmethod
    def _clamp_lat_lon(lat: float, lon: float, bbox: Dict[str, float]) -> Tuple[float, float]:
        return (
            max(float(bbox["min_lat"]), min(float(bbox["max_lat"]), float(lat))),
            max(float(bbox["min_lon"]), min(float(bbox["max_lon"]), float(lon))),
        )

    def _clamp_target_to_bbox(self, target: Dict[str, float], bbox: Dict[str, float]) -> Dict[str, float]:
        if not self._is_operational_bbox_valid(bbox):
            return target
        lat, lon = self._clamp_lat_lon(float(target.get("lat", 0.0)), float(target.get("lon", 0.0)), bbox)
        return {**target, "lat": lat, "lon": lon}

    def _clamp_waypoints_to_bbox(
        self,
        waypoints: List[Dict[str, float]],
        bbox: Dict[str, float],
    ) -> List[Dict[str, float]]:
        if not self._is_operational_bbox_valid(bbox):
            return waypoints
        clamped: List[Dict[str, float]] = []
        for wp in waypoints:
            lat, lon = self._clamp_lat_lon(float(wp.get("lat", 0.0)), float(wp.get("lon", 0.0)), bbox)
            clamped.append({**wp, "lat": lat, "lon": lon})
        return clamped

    def _pull_target_inward_from_edges(
        self,
        lat: float,
        lon: float,
        bbox: Dict[str, float],
        inset_ratio: float = 0.012,
    ) -> Tuple[float, float]:
        min_lat = float(bbox["min_lat"])
        max_lat = float(bbox["max_lat"])
        min_lon = float(bbox["min_lon"])
        max_lon = float(bbox["max_lon"])
        lat_span = max(max_lat - min_lat, 1e-6)
        lon_span = max(max_lon - min_lon, 1e-6)
        ilat = lat_span * inset_ratio
        ilon = lon_span * inset_ratio
        if lat <= min_lat + ilat:
            lat = min_lat + ilat
        elif lat >= max_lat - ilat:
            lat = max_lat - ilat
        if lon <= min_lon + ilon:
            lon = min_lon + ilon
        elif lon >= max_lon - ilon:
            lon = max_lon - ilon
        return lat, lon

    def _neu_to_geodetic(self, sim: Any, neu: Any) -> Tuple[float, float, float]:
        from envs.JSBSim.utils.utils import NEU2LLA

        lon0 = float(getattr(sim, "lon0", 0.0))
        lat0 = float(getattr(sim, "lat0", 0.0))
        alt0 = float(getattr(sim, "alt0", 0.0))
        lon, lat, alt = NEU2LLA(float(neu[0]), float(neu[1]), float(neu[2]), lon0, lat0, alt0)
        return float(lon), float(lat), float(alt)

    def _geodetic_to_neu(self, sim: Any, lat: float, lon: float, alt: float) -> np.ndarray:
        from envs.JSBSim.utils.utils import LLA2NEU

        lon0 = float(getattr(sim, "lon0", 0.0))
        lat0 = float(getattr(sim, "lat0", 0.0))
        alt0 = float(getattr(sim, "alt0", 0.0))
        neu = LLA2NEU(float(lon), float(lat), float(alt), lon0, lat0, alt0)
        return np.asarray(neu, dtype=float)

    def _clamp_neu_to_bbox_inset(
        self,
        sim: Any,
        neu: Any,
        bbox: Dict[str, float],
        inset_ratio: float = 0.04,
    ) -> np.ndarray:
        if not self._is_operational_bbox_valid(bbox):
            return np.asarray(neu, dtype=float)
        lon, lat, alt = self._neu_to_geodetic(sim, neu)
        lat, lon = self._pull_target_inward_from_edges(lat, lon, bbox, inset_ratio=inset_ratio)
        return self._geodetic_to_neu(sim, lat, lon, alt)

    def _formation_spacing_target(self, formation: Any) -> float:
        return float(getattr(formation, "spacing", _CLUSTER_DEFAULT_SPACING_M) or _CLUSTER_DEFAULT_SPACING_M)

    def _formation_spacing_tolerance(self, formation: Any) -> float:
        """Max allowed slot deviation before the leader must hold for wingmen (~25 m target)."""
        return self._formation_spacing_target(formation) * 1.05

    def _formation_cohesion_limit(self, formation: Any) -> float:
        return max(8.0, self._formation_spacing_target(formation) * 0.50)

    def _formation_should_use_column_slots(self, formation: Any, runtime: ClusterRuntimeState) -> bool:
        if getattr(formation, "_cluster_tight_column", False):
            return True
        max_dev = self._formation_max_slot_deviation_m(formation, runtime)
        spacing = self._formation_spacing_target(formation)
        return max_dev > spacing * 0.55

    def _formation_leader_must_hold(
        self,
        leader: Any,
        leader_target: Dict[str, float],
        formation: Any,
        runtime: ClusterRuntimeState,
        bbox: Optional[Dict[str, float]] = None,
    ) -> bool:
        max_dev = self._formation_max_slot_deviation_m(formation, runtime)
        spacing = self._formation_spacing_target(formation)
        along_lag = self._formation_along_track_lag_m(formation, runtime)
        is_search = str(runtime.preset_mission_type or "").lower() == "search"
        tol_scale = 1.25 if is_search else 1.0
        lag_scale = 0.80 if is_search else 0.55
        dev_scale = 0.65 if is_search else 0.50
        edge_dev_scale = 0.60 if is_search else 0.45
        edge_lag_scale = 0.50 if is_search else 0.35
        edge_prox_threshold = 0.50 if is_search else 0.30
        if bbox and self._is_operational_bbox_valid(bbox):
            try:
                lon, lat, _ = [float(v) for v in leader.get_geodetic()]
                edge_prox = self._bbox_edge_proximity(lat, lon, bbox, band_ratio=0.09)
                if edge_prox > 0.38:
                    return False
            except Exception:
                pass
        if max_dev > self._formation_spacing_tolerance(formation) * tol_scale:
            return True
        if along_lag > spacing * lag_scale:
            return True
        if max_dev > spacing * dev_scale:
            if abs(self._heading_error_deg(leader, leader_target)) > (6.0 if is_search else 4.0):
                return True
        if bbox and self._is_operational_bbox_valid(bbox):
            try:
                lon, lat, _ = [float(v) for v in leader.get_geodetic()]
                if self._bbox_edge_proximity(lat, lon, bbox, band_ratio=0.09) > edge_prox_threshold:
                    return max_dev > spacing * edge_dev_scale or along_lag > spacing * edge_lag_scale
            except Exception:
                pass
        return False

    def _leader_speed_for_formation(
        self,
        patrol_speed_mps: float,
        formation: Any,
        runtime: ClusterRuntimeState,
    ) -> float:
        max_dev = self._formation_max_slot_deviation_m(formation, runtime)
        spacing = self._formation_spacing_target(formation)
        along_lag = self._formation_along_track_lag_m(formation, runtime)
        speed = float(patrol_speed_mps)
        leader = getattr(formation, "leader", None)
        if leader is not None:
            try:
                min_wspd = float(np.linalg.norm(leader.get_velocity()[:2]))
                for wingman in list(getattr(formation, "wingmen", None) or []):
                    if wingman is None or not getattr(wingman, "is_alive", True):
                        continue
                    wspd = float(np.linalg.norm(wingman.get_velocity()[:2]))
                    min_wspd = min(min_wspd, wspd)
                if max_dev > spacing * 0.35 or along_lag > spacing * 0.35:
                    speed = min(speed, min_wspd + spacing * 0.20)
            except Exception:
                pass
        if max_dev > self._formation_spacing_tolerance(formation) or along_lag > spacing * 0.65:
            return speed * 0.55
        if max_dev > spacing * 0.55 or along_lag > spacing * 0.45:
            return speed * 0.72
        if max_dev > spacing * 0.35:
            return speed * 0.88
        return speed

    def _formation_min_offset_scale(self, formation: Any) -> float:
        """Minimum leader-relative offset scale when clamping slots near bbox edges."""
        spacing = float(getattr(formation, "spacing", _CLUSTER_DEFAULT_SPACING_M) or _CLUSTER_DEFAULT_SPACING_M)
        if spacing <= 35.0:
            return 0.96
        if spacing <= 50.0:
            return 0.90
        return 0.82

    def _mark_formation_recovery(self, runtime: ClusterRuntimeState, formation_id: str, steps: int = 100) -> None:
        runtime.formation_recovery_until_step[formation_id] = int(runtime.current_step) + max(20, steps)

    def _formation_in_recovery(
        self,
        runtime: ClusterRuntimeState,
        formation_id: str,
        formation: Optional[Any] = None,
    ) -> bool:
        until = int(runtime.formation_recovery_until_step.get(formation_id, 0) or 0)
        if runtime.current_step >= until:
            runtime.formation_recovery_until_step.pop(formation_id, None)
            return False
        if formation is not None and self._formation_max_slot_deviation_m(formation, runtime) <= self._formation_cohesion_limit(formation):
            runtime.formation_recovery_until_step.pop(formation_id, None)
            return False
        return True

    def _leader_hold_course_target(self, sim: Any, fallback: Dict[str, float]) -> Dict[str, float]:
        """Keep leader on current heading when wingmen are not ready for a patrol reversal."""
        try:
            from envs.JSBSim.utils.utils import NEU2LLA

            pos = sim.get_position()
            vel = sim.get_velocity()
            if pos is None:
                return fallback
            horiz = vel[:2]
            speed = float(np.linalg.norm(horiz))
            if speed < 15.0:
                _, _, yaw = sim.get_rpy()
                fwd = np.array([math.cos(float(yaw)), math.sin(float(yaw))], dtype=float)
                ahead = np.asarray(pos, dtype=float).copy()
                ahead[0] += float(fwd[0]) * 350.0
                ahead[1] += float(fwd[1]) * 350.0
            else:
                fwd = horiz / speed
                ahead = np.asarray(pos, dtype=float).copy()
                ahead[0] += float(fwd[0]) * 350.0
                ahead[1] += float(fwd[1]) * 350.0
            lon0 = float(getattr(sim, "lon0", 0.0))
            lat0 = float(getattr(sim, "lat0", 0.0))
            alt0 = float(getattr(sim, "alt0", 0.0))
            lon, lat, alt = NEU2LLA(float(ahead[0]), float(ahead[1]), float(ahead[2]), lon0, lat0, alt0)
            return {"lat": float(lat), "lon": float(lon), "alt": float(fallback.get("alt", alt))}
        except Exception:
            return fallback

    def _leader_nudge_inward_target(
        self,
        sim: Any,
        bbox: Dict[str, float],
        fallback: Dict[str, float],
        *,
        pull_ratio: float = 0.35,
    ) -> Dict[str, float]:
        """Steer leader toward bbox center when stuck at an edge (avoids hold-course tangential sliding)."""
        if not self._is_operational_bbox_valid(bbox):
            return fallback
        try:
            lon, lat, _ = [float(v) for v in sim.get_geodetic()]
        except Exception:
            return fallback
        center_lat = (float(bbox["min_lat"]) + float(bbox["max_lat"])) / 2.0
        center_lon = (float(bbox["min_lon"]) + float(bbox["max_lon"])) / 2.0
        nudge_lat = lat + (center_lat - lat) * pull_ratio
        nudge_lon = lon + (center_lon - lon) * pull_ratio
        p_lat, p_lon = self._pull_target_inward_from_edges(
            nudge_lat, nudge_lon, bbox, inset_ratio=0.14,
        )
        return {"lat": p_lat, "lon": p_lon, "alt": float(fallback.get("alt", 6500.0))}

    def _boundary_safe_target(
        self,
        sim: Any,
        bbox: Dict[str, float],
        raw_target: Dict[str, float],
    ) -> Dict[str, float]:
        """Keep patrol navigation inside bbox without flipping route or hold-course loops."""
        alt = float(raw_target.get("alt", 6500.0))
        raw_lat = float(raw_target.get("lat", 0.0))
        raw_lon = float(raw_target.get("lon", 0.0))
        try:
            lon, lat, _ = [float(v) for v in sim.get_geodetic()]
        except Exception:
            return raw_target
        p_lat, p_lon = self._pull_target_inward_from_edges(
            raw_lat, raw_lon, bbox, inset_ratio=0.10,
        )
        if not self._should_reverse_at_boundary(lat, lon, p_lat, p_lon, bbox, margin_ratio=0.04):
            return {"lat": p_lat, "lon": p_lon, "alt": alt}
        return self._leader_nudge_inward_target(sim, bbox, raw_target)

    def _bounded_formation_slot_neu(
        self,
        sim: Any,
        formation: Any,
        leader: Any,
        bbox: Optional[Dict[str, float]] = None,
        prediction_time: float = 0.45,
        runtime: Optional[ClusterRuntimeState] = None,
    ) -> np.ndarray:
        """Return wingman slot inside bbox; translate formation rigidly before shrinking offsets."""
        if runtime is not None:
            slot = self._compute_wingman_slot_neu(formation, sim, runtime, prediction_time=prediction_time)
        else:
            slot = formation.get_wingman_desired_world_position(sim, prediction_time=prediction_time)
        if slot is None:
            current = sim.get_position()
            return np.asarray(current if current is not None else np.zeros(3), dtype=float)
        if not bbox or not self._is_operational_bbox_valid(bbox):
            return np.asarray(slot, dtype=float)

        lon, lat, _ = self._neu_to_geodetic(sim, slot)
        if self._is_inside_bbox_with_inset(lat, lon, bbox, inset_ratio=0.02):
            return np.asarray(slot, dtype=float)

        leader_pos = leader.get_position() if leader is not None else None
        if leader_pos is None:
            return self._clamp_neu_to_bbox_inset(sim, slot, bbox, inset_ratio=0.02)
        offset = np.asarray(slot, dtype=float) - np.asarray(leader_pos, dtype=float)

        # Keep leader-relative offset; shift the whole formation inward as a rigid body.
        try:
            l_lon, l_lat, l_alt = [float(v) for v in leader.get_geodetic()]
        except Exception:
            l_lon, l_lat, l_alt = self._neu_to_geodetic(sim, leader_pos)
        if not self._is_inside_bbox_with_inset(l_lat, l_lon, bbox, inset_ratio=0.02):
            l_lat, l_lon = self._pull_target_inward_from_edges(l_lat, l_lon, bbox, inset_ratio=0.02)
            shifted_leader = self._geodetic_to_neu(sim, l_lat, l_lon, l_alt)
            trial = shifted_leader + offset
            t_lon, t_lat, _ = self._neu_to_geodetic(sim, trial)
            if self._is_inside_bbox_with_inset(t_lat, t_lon, bbox, inset_ratio=0.02):
                return trial

        horiz = offset[:2]
        dist = float(np.linalg.norm(horiz))
        min_scale = self._formation_min_offset_scale(formation)
        if dist < 1.0:
            return self._clamp_neu_to_bbox_inset(sim, slot, bbox, inset_ratio=0.02)
        for inset_ratio in (0.10, 0.12, 0.14):
            try:
                l_lon, l_lat, l_alt = [float(v) for v in leader.get_geodetic()]
            except Exception:
                break
            p_lat, p_lon = self._pull_target_inward_from_edges(l_lat, l_lon, bbox, inset_ratio=inset_ratio)
            shifted_leader = self._geodetic_to_neu(sim, p_lat, p_lon, l_alt)
            trial = np.asarray(shifted_leader, dtype=float) + offset
            t_lon, t_lat, _ = self._neu_to_geodetic(sim, trial)
            if self._is_inside_bbox_with_inset(t_lat, t_lon, bbox, inset_ratio=0.02):
                return trial
        for scale in (1.0, 0.98, 0.96):
            scale = max(scale, min_scale)
            trial = np.asarray(leader_pos, dtype=float).copy()
            trial[:2] = leader_pos[:2] + horiz * scale
            tlon, tlat, _ = self._neu_to_geodetic(sim, trial)
            if self._is_inside_bbox_with_inset(tlat, tlon, bbox, inset_ratio=0.02):
                return trial
        fallback = np.asarray(leader_pos, dtype=float).copy()
        fallback[:2] = leader_pos[:2] + horiz * min_scale
        return self._clamp_neu_to_bbox_inset(sim, fallback, bbox, inset_ratio=0.02)

    def _wingman_near_bbox_edge(self, sim: Any, bbox: Dict[str, float], band_ratio: float = 0.06) -> bool:
        if not self._is_operational_bbox_valid(bbox):
            return False
        try:
            lon, lat, _ = [float(v) for v in sim.get_geodetic()]
        except Exception:
            return False
        return not self._is_inside_bbox_with_inset(lat, lon, bbox, inset_ratio=0.025)

    def _wingman_leader_track_waypoint(self, sim: Any, leader: Any, bbox: Dict[str, float]) -> np.ndarray:
        """When boxed in at the operational boundary, follow the leader's course instead of lateral slots."""
        current = sim.get_position()
        if current is None:
            current = np.zeros(3, dtype=float)
        leader_pos = leader.get_position()
        leader_vel = leader.get_velocity()
        speed = float(np.linalg.norm(leader_vel[:2])) if leader_vel is not None else 0.0
        if speed >= 25.0:
            forward = leader_vel[:2] / speed
        else:
            try:
                _, _, yaw = leader.get_rpy()
                forward = np.array([math.cos(yaw), math.sin(yaw)], dtype=float)
            except Exception:
                forward = np.array([1.0, 0.0], dtype=float)
        ahead_m = max(70.0, min(speed * 0.55, 160.0))
        pursuit = np.asarray(current, dtype=float).copy()
        pursuit[0] += float(forward[0]) * ahead_m
        pursuit[1] += float(forward[1]) * ahead_m
        if leader_pos is not None:
            lateral = current[:2] - leader_pos[:2]
            lateral_norm = float(np.linalg.norm(lateral))
            if lateral_norm > 120.0:
                pull = min(0.35, (lateral_norm - 80.0) / 400.0)
                pursuit[0] = pursuit[0] * (1.0 - pull) + leader_pos[0] * pull
                pursuit[1] = pursuit[1] * (1.0 - pull) + leader_pos[1] * pull
        return self._clamp_neu_to_bbox_inset(sim, pursuit, bbox, inset_ratio=0.05)

    def _scale_formation_spacing_for_bbox(
        self,
        formation: Any,
        leader: Any,
        base_spacing: float,
        bbox: Dict[str, float],
    ) -> float:
        if leader is None or not self._is_operational_bbox_valid(bbox):
            return base_spacing
        try:
            lon, lat, _ = [float(v) for v in leader.get_geodetic()]
        except Exception:
            return base_spacing
        if base_spacing <= 35.0:
            return base_spacing
        proximity = self._bbox_edge_proximity(lat, lon, bbox, band_ratio=0.12)
        if proximity <= 0.08:
            return base_spacing
        return max(base_spacing * 0.85, base_spacing * (1.0 - 0.15 * proximity))

    @staticmethod
    def _uses_hierarchical_task(env: MultipleCombatEnv) -> bool:
        nvec = getattr(getattr(env, "action_space", None), "nvec", None)
        if nvec is None:
            return False
        try:
            sizes = [int(v) for v in nvec]
        except Exception:
            return False
        return len(sizes) <= 4 and sizes[0] <= 5 and sizes[1] <= 5

    def _plan_group_for_formation(self, runtime: ClusterRuntimeState, formation: Any) -> Optional[Dict[str, Any]]:
        formation_id = str(getattr(formation, "formation_id", "") or "")
        for group in runtime.formations_plan or []:
            gid = str(group.get("formation_id") or group.get("sub_id") or "")
            if gid and gid == formation_id:
                return group
        return None

    def _ensure_formation_members_from_plan(
        self,
        env: MultipleCombatEnv,
        formation: Any,
        runtime: ClusterRuntimeState,
    ) -> None:
        group = self._plan_group_for_formation(runtime, formation)
        if group is None:
            return
        member_ids = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in env.agents]
        if not member_ids:
            return
        leader_id = str(group.get("leader_id") or member_ids[0])
        leader = env.agents.get(leader_id)
        if leader is None:
            return
        formation.leader = leader
        formation.wingmen = [
            env.agents[uid]
            for uid in member_ids
            if uid != leader_id and uid in env.agents
        ]
        formation.formation_type = FormationType.from_string(
            str(group.get("formation_type") or runtime.formation_type or "wedge")
        )
        formation.spacing = self._spacing_for_formation_group(group)

    def _wingman_index_in_formation(
        self,
        formation: Any,
        wingman: Any,
        runtime: ClusterRuntimeState,
    ) -> Optional[int]:
        wingmen = list(getattr(formation, "wingmen", None) or [])
        try:
            return wingmen.index(wingman)
        except ValueError:
            wingman_uid = getattr(wingman, "uid", None)
            if wingman_uid is None:
                return None
            for idx, candidate in enumerate(wingmen):
                if getattr(candidate, "uid", None) == wingman_uid:
                    return idx
            group = self._plan_group_for_formation(runtime, formation)
            if group is None:
                group = self._plan_group_for_agent(runtime, wingman_uid)
            if group is None:
                return None
            member_ids = [str(uid) for uid in (group.get("member_ids") or [])]
            leader_id = str(group.get("leader_id") or (member_ids[0] if member_ids else ""))
            wingmen_ids = [uid for uid in member_ids if uid != leader_id]
            try:
                return wingmen_ids.index(str(wingman_uid))
            except ValueError:
                return None

    def _formation_course_heading_neu(
        self,
        formation: Any,
        runtime: ClusterRuntimeState,
        leader: Any,
    ) -> np.ndarray:
        """Blend route bearing with leader velocity so slots track turns."""
        formation_id = str(getattr(formation, "formation_id", "") or "")
        route_heading = None
        route = self._active_route_waypoints(runtime, runtime.patrol_waypoints)
        if route:
            bearing = getattr(formation, "_cluster_route_bearing_deg", None)
            if bearing is None:
                patrol_index = self._get_formation_patrol_index(runtime, formation_id)
                bearing = self._route_bearing_deg_at_index(route, patrol_index)
                formation._cluster_route_bearing_deg = float(bearing)
            rad = math.radians(float(bearing))
            route_heading = np.array([math.cos(rad), math.sin(rad), 0.0], dtype=float)

        velocity_heading = None
        try:
            leader_vel = leader.get_velocity()
            horiz_speed = float(np.linalg.norm(np.asarray(leader_vel[:2], dtype=float)))
            if horiz_speed >= 15.0:
                velocity_heading = np.array(
                    [leader_vel[0] / horiz_speed, leader_vel[1] / horiz_speed, 0.0],
                    dtype=float,
                )
        except Exception:
            pass
        if velocity_heading is None:
            try:
                _, _, yaw = leader.get_rpy()
                velocity_heading = np.array([math.cos(yaw), math.sin(yaw), 0.0], dtype=float)
            except Exception:
                velocity_heading = None

        if route_heading is None:
            if velocity_heading is not None:
                return velocity_heading
            return np.array([1.0, 0.0, 0.0], dtype=float)
        if velocity_heading is None:
            return route_heading

        align = float(np.clip(np.dot(route_heading[:2], velocity_heading[:2]), -1.0, 1.0))
        vel_weight = float(np.clip(1.0 - align, 0.0, 1.0))
        try:
            _, _, yaw = leader.get_rpy()
            prev_yaw = getattr(formation, "_nav_prev_yaw", yaw)
            dyaw = abs(float(yaw - prev_yaw))
            if dyaw > math.pi:
                dyaw = 2.0 * math.pi - dyaw
            if dyaw > 0.02:
                vel_weight = max(vel_weight, min(1.0, dyaw / 0.12))
        except Exception:
            pass
        vel_weight = min(1.0, vel_weight * 1.1)
        route_weight = 1.0 - vel_weight
        blended = route_heading[:2] * route_weight + velocity_heading[:2] * vel_weight
        norm = float(np.linalg.norm(blended))
        if norm < 1e-6:
            return velocity_heading
        blended /= norm
        return np.array([blended[0], blended[1], 0.0], dtype=float)

    def _compute_wingman_slot_neu(
        self,
        formation: Any,
        wingman: Any,
        runtime: ClusterRuntimeState,
        prediction_time: float = 0.45,
        *,
        force_baseline_slots: bool = False,
    ) -> np.ndarray:
        leader = getattr(formation, "leader", None)
        if leader is None:
            current = wingman.get_position()
            return np.asarray(current if current is not None else np.zeros(3), dtype=float)
        wingman_index = self._wingman_index_in_formation(formation, wingman, runtime)
        if wingman_index is None:
            slot = formation.get_wingman_desired_world_position(wingman, prediction_time=prediction_time)
            return np.asarray(slot if slot is not None else wingman.get_position(), dtype=float)
        spacing = self._formation_spacing_target(formation)
        use_column = (
            False
            if force_baseline_slots
            else self._formation_should_use_column_slots(formation, runtime)
        )
        if use_column:
            relative = np.array([-(wingman_index + 1) * spacing, 0.0, 0.0], dtype=float)
            try:
                leader_vel = leader.get_velocity()
                horiz_speed = float(np.linalg.norm(np.asarray(leader_vel[:2], dtype=float)))
                if horiz_speed >= 12.0:
                    heading = np.array(
                        [leader_vel[0] / horiz_speed, leader_vel[1] / horiz_speed, 0.0],
                        dtype=float,
                    )
                else:
                    _, _, yaw = leader.get_rpy()
                    heading = np.array([math.cos(yaw), math.sin(yaw), 0.0], dtype=float)
            except Exception:
                heading = self._formation_course_heading_neu(formation, runtime, leader)
        else:
            relative = formation.get_desired_position(wingman_index)
            heading = self._formation_course_heading_neu(formation, runtime, leader)
        leader_pos = leader.get_position()
        leader_vel = leader.get_velocity()
        along_speed = float(np.dot(np.asarray(leader_vel[:2], dtype=float), heading[:2]))
        predict_t = 0.20 if use_column else prediction_time
        predicted_leader_pos = np.asarray(leader_pos, dtype=float).copy()
        predicted_leader_pos[:2] += heading[:2] * along_speed * predict_t
        world_offset = formation._world_offset_from_relative(relative, heading)
        return np.asarray(predicted_leader_pos + world_offset, dtype=float)

    def _is_inside_bbox_with_inset(
        self,
        lat: float,
        lon: float,
        bbox: Dict[str, float],
        inset_ratio: float = 0.015,
    ) -> bool:
        min_lat = float(bbox["min_lat"])
        max_lat = float(bbox["max_lat"])
        min_lon = float(bbox["min_lon"])
        max_lon = float(bbox["max_lon"])
        lat_span = max(max_lat - min_lat, 1e-6)
        lon_span = max(max_lon - min_lon, 1e-6)
        ilat = lat_span * inset_ratio
        ilon = lon_span * inset_ratio
        return (
            min_lat + ilat <= lat <= max_lat - ilat
            and min_lon + ilon <= lon <= max_lon - ilon
        )

    def _bbox_edge_proximity(self, lat: float, lon: float, bbox: Dict[str, float], band_ratio: float = 0.10) -> float:
        """0 = deep inside, 1 = on or beyond bbox edge within the band."""
        min_lat = float(bbox["min_lat"])
        max_lat = float(bbox["max_lat"])
        min_lon = float(bbox["min_lon"])
        max_lon = float(bbox["max_lon"])
        lat_span = max(max_lat - min_lat, 1e-6)
        lon_span = max(max_lon - min_lon, 1e-6)
        band_lat = lat_span * band_ratio
        band_lon = lon_span * band_ratio
        lat_prox = max(
            max(0.0, (min_lat + band_lat - lat) / band_lat),
            max(0.0, (lat - (max_lat - band_lat)) / band_lat),
        )
        lon_prox = max(
            max(0.0, (min_lon + band_lon - lon) / band_lon),
            max(0.0, (lon - (max_lon - band_lon)) / band_lon),
        )
        return min(1.0, max(lat_prox, lon_prox))

    @staticmethod
    def _is_formation_wingman(sim: Any, env: Any = None) -> bool:
        """True when a blue aircraft should follow a leader instead of independent bbox nav."""
        if str(getattr(sim, "color", "")).lower() != "blue":
            return False
        fm = getattr(env, "formation_manager", None) if env is not None else None
        if fm is not None:
            try:
                formation = fm.get_aircraft_formation(sim)
                leader = getattr(formation, "leader", None) if formation is not None else None
                if leader is not None and getattr(leader, "uid", None) != getattr(sim, "uid", None):
                    return True
            except Exception:
                pass
        formation = getattr(sim, "formation", None)
        if formation is None or getattr(formation, "leader", None) is None:
            return False
        if getattr(formation.leader, "uid", None) == getattr(sim, "uid", None):
            return False
        wingmen = getattr(formation, "wingmen", None) or []
        if sim in wingmen:
            return True
        role = getattr(sim, "formation_role", None)
        role_name = str(getattr(role, "name", role) or "").lower()
        return "wingman" in role_name

    def _get_formation_for_agent(self, env: MultipleCombatEnv, sim: Any) -> Any:
        fm = getattr(env, "formation_manager", None)
        if fm is not None and sim is not None:
            try:
                formation = fm.get_aircraft_formation(sim)
                if formation is not None and getattr(formation, "leader", None) is not None:
                    return formation
            except Exception:
                pass
        return getattr(sim, "formation", None)

    def _plan_group_for_agent(self, runtime: ClusterRuntimeState, uid: str) -> Optional[Dict[str, Any]]:
        for group in runtime.formations_plan or []:
            member_ids = [str(mid) for mid in (group.get("member_ids") or [])]
            if str(uid) in member_ids:
                return group
        return None

    def _build_layout_from_plan_group(self, group: Dict[str, Any]) -> Any:
        from envs.JSBSim.systems.formation import Formation

        return Formation(
            formation_id=str(group.get("formation_id") or group.get("sub_id") or "blue_main"),
            formation_type=FormationType.from_string(str(group.get("formation_type") or "wedge")),
            spacing=self._spacing_for_formation_group(group),
        )

    def _attach_plan_layout_to_env_agents(
        self,
        env: MultipleCombatEnv,
        group: Dict[str, Any],
    ) -> Any:
        layout = self._build_layout_from_plan_group(group)
        member_ids = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in env.agents]
        leader_id = str(group.get("leader_id") or (member_ids[0] if member_ids else ""))
        leader = env.agents.get(leader_id)
        if leader is None:
            return layout
        layout.leader = leader
        layout.wingmen = [
            env.agents[uid]
            for uid in member_ids
            if uid != leader_id and uid in env.agents
        ]
        return layout

    def _apply_bbox_center_guard(
        self,
        sim: Any,
        target: Dict[str, float],
        bbox: Dict[str, float],
        runtime: Optional[ClusterRuntimeState] = None,
    ) -> Dict[str, float]:
        """Blend navigation target toward bbox center when near edges."""
        if runtime is not None and not self._runtime_uses_closed_loop_feedback(runtime):
            return target
        if not self._is_operational_bbox_valid(bbox):
            return target
        try:
            lon, lat, _ = [float(v) for v in sim.get_geodetic()]
        except Exception:
            return target
        proximity = self._bbox_edge_proximity(lat, lon, bbox, band_ratio=0.10)
        if proximity <= 0.65:
            return target
        raw_lat = float(target.get("lat", lat))
        raw_lon = float(target.get("lon", lon))
        if not self._should_reverse_at_boundary(lat, lon, raw_lat, raw_lon, bbox, margin_ratio=0.04):
            return target
        alt = float(target.get("alt", 6500.0))
        center_lat = (float(bbox["min_lat"]) + float(bbox["max_lat"])) / 2.0
        center_lon = (float(bbox["min_lon"]) + float(bbox["max_lon"])) / 2.0
        blend = min(0.45, (proximity - 0.65) * 1.2)
        out_lat = raw_lat * (1.0 - blend) + center_lat * blend
        out_lon = raw_lon * (1.0 - blend) + center_lon * blend
        out_lat, out_lon = self._pull_target_inward_from_edges(out_lat, out_lon, bbox, inset_ratio=0.10)
        return {"lat": out_lat, "lon": out_lon, "alt": alt}

    def _scaled_formation_offsets(
        self,
        count: int,
        formation_type: str,
        bbox: Dict[str, float],
    ) -> List[Tuple[float, float]]:
        offsets = self._build_formation_offsets(count, formation_type)
        if not self._is_operational_bbox_valid(bbox) or count <= 1:
            return offsets
        span = min(
            float(bbox["max_lat"]) - float(bbox["min_lat"]),
            float(bbox["max_lon"]) - float(bbox["min_lon"]),
        )
        max_offset = max(span * 0.035, 1e-6)
        max_abs = max((max(abs(dx), abs(dy)) for dx, dy in offsets), default=_FORMATION_SPACING_DEG)
        scale = min(1.0, max_offset / max(max_abs, 1e-9))
        return [(dx * scale, dy * scale) for dx, dy in offsets]

    def _normalize_patrol_waypoints_inset(
        self,
        waypoints: List[Dict[str, float]],
        bbox: Dict[str, float],
    ) -> List[Dict[str, float]]:
        """Ensure patrol waypoints sit comfortably inside the operational bbox."""
        clamped = self._clamp_waypoints_to_bbox(list(waypoints), bbox)
        if not self._is_operational_bbox_valid(bbox):
            return clamped
        normalized: List[Dict[str, float]] = []
        for wp in clamped:
            lat, lon = self._pull_target_inward_from_edges(
                float(wp.get("lat", 0.0)),
                float(wp.get("lon", 0.0)),
                bbox,
                inset_ratio=0.18,
            )
            normalized.append({**wp, "lat": lat, "lon": lon})
        return normalized

    def _navigate_agent_target_with_bbox(
        self,
        sim: Any,
        bbox: Dict[str, float],
        raw_target: Dict[str, float],
    ) -> Dict[str, float]:
        if not self._is_operational_bbox_valid(bbox):
            return raw_target
        try:
            lon, lat, _ = [float(v) for v in sim.get_geodetic()]
        except Exception:
            return raw_target
        raw_lat = float(raw_target.get("lat", lat))
        raw_lon = float(raw_target.get("lon", lon))
        alt = float(raw_target.get("alt", 6500.0))
        if self._should_reverse_at_boundary(lat, lon, raw_lat, raw_lon, bbox, margin_ratio=0.06):
            return self._boundary_safe_target(sim, bbox, raw_target)
        p_lat, p_lon = self._pull_target_inward_from_edges(raw_lat, raw_lon, bbox, inset_ratio=0.06)
        return {"lat": p_lat, "lon": p_lon, "alt": alt}

    def _resolve_red_agent_target(
        self,
        worker: ClusterSimulationWorker,
        sim: Any,
        uid: str,
    ) -> Dict[str, float]:
        runtime = worker.runtime
        bbox = runtime.operational_bbox
        try:
            lon, lat, alt = [float(v) for v in sim.get_geodetic()]
        except Exception:
            return {"lat": 0.0, "lon": 0.0, "alt": 6500.0}
        if not self._is_operational_bbox_valid(bbox):
            heading_deg = runtime.agent_travel_heading.get(uid)
            if heading_deg is None:
                heading_deg = float(np.rad2deg(sim.get_rpy()[2]))
            rad = math.radians(heading_deg)
            cos_lat = max(math.cos(math.radians(lat)), 0.01)
            return {
                "lat": lat + (320.0 / 111320.0) * math.cos(rad),
                "lon": lon + (320.0 / (111320.0 * cos_lat)) * math.sin(rad),
                "alt": float(alt),
            }
        center_lat = (float(bbox["min_lat"]) + float(bbox["max_lat"])) / 2.0
        center_lon = (float(bbox["min_lon"]) + float(bbox["max_lon"])) / 2.0
        proximity = self._bbox_edge_proximity(lat, lon, bbox, band_ratio=0.10)
        outward = (
            lat < float(bbox["min_lat"])
            or lat > float(bbox["max_lat"])
            or lon < float(bbox["min_lon"])
            or lon > float(bbox["max_lon"])
        )
        if outward or proximity > 0.10:
            pull = min(0.40, 0.18 + proximity * 0.30)
            target = {
                "lat": lat + (center_lat - lat) * pull,
                "lon": lon + (center_lon - lon) * pull,
                "alt": float(alt),
            }
            runtime.agent_travel_heading[uid] = self._bearing_deg(
                lat, lon, float(target["lat"]), float(target["lon"]),
            )
            return self._boundary_safe_target(sim, bbox, target)
        heading_deg = runtime.agent_travel_heading.get(uid)
        if heading_deg is None:
            heading_deg = self._bearing_deg(lat, lon, center_lat, center_lon)
            runtime.agent_travel_heading[uid] = heading_deg
        step_m = 320.0
        rad = math.radians(heading_deg)
        cos_lat = max(math.cos(math.radians(lat)), 0.01)
        target = {
            "lat": lat + (step_m / 111320.0) * math.cos(rad),
            "lon": lon + (step_m / (111320.0 * cos_lat)) * math.sin(rad),
            "alt": float(alt),
        }
        if self._should_reverse_at_boundary(
            lat, lon, float(target["lat"]), float(target["lon"]), bbox, margin_ratio=0.05,
        ):
            runtime.agent_travel_heading[uid] = self._bearing_deg(lat, lon, center_lat, center_lon)
            target = {
                "lat": lat + (center_lat - lat) * 0.22,
                "lon": lon + (center_lon - lon) * 0.22,
                "alt": float(alt),
            }
            return self._boundary_safe_target(sim, bbox, target)
        return self._boundary_safe_target(sim, bbox, target)

    def _should_reverse_at_boundary(
        self,
        cur_lat: float,
        cur_lon: float,
        target_lat: float,
        target_lon: float,
        bbox: Dict[str, float],
        margin_ratio: float = 0.06,
    ) -> bool:
        min_lat = float(bbox["min_lat"])
        max_lat = float(bbox["max_lat"])
        min_lon = float(bbox["min_lon"])
        max_lon = float(bbox["max_lon"])
        if (
            target_lat < min_lat
            or target_lat > max_lat
            or target_lon < min_lon
            or target_lon > max_lon
        ):
            return True
        lat_span = max(max_lat - min_lat, 1e-6)
        lon_span = max(max_lon - min_lon, 1e-6)
        margin_lat = lat_span * margin_ratio
        margin_lon = lon_span * margin_ratio
        inward_eps = 1e-9
        at_east = cur_lon >= max_lon - margin_lon
        at_west = cur_lon <= min_lon + margin_lon
        at_north = cur_lat >= max_lat - margin_lat
        at_south = cur_lat <= min_lat + margin_lat
        if not (at_east or at_west or at_north or at_south):
            return False
        if at_east and target_lon > cur_lon + inward_eps:
            return True
        if at_west and target_lon < cur_lon - inward_eps:
            return True
        if at_north and target_lat > cur_lat + inward_eps:
            return True
        if at_south and target_lat < cur_lat - inward_eps:
            return True
        return False

    def _reverse_target_at_bbox_boundary(
        self,
        cur_lat: float,
        cur_lon: float,
        raw_target_lat: float,
        raw_target_lon: float,
        bbox: Dict[str, float],
        alt: float,
    ) -> Dict[str, float]:
        """Reflect navigation target to fly back inward when the bbox boundary is reached."""
        min_lat = float(bbox["min_lat"])
        max_lat = float(bbox["max_lat"])
        min_lon = float(bbox["min_lon"])
        max_lon = float(bbox["max_lon"])
        lat_span = max(max_lat - min_lat, 1e-6)
        lon_span = max(max_lon - min_lon, 1e-6)
        margin_lat = lat_span * 0.06
        margin_lon = lon_span * 0.06
        center_lat = (min_lat + max_lat) / 2.0
        center_lon = (min_lon + max_lon) / 2.0
        delta_lat = raw_target_lat - cur_lat
        delta_lon = raw_target_lon - cur_lon
        near_lon_edge = cur_lon >= max_lon - margin_lon or cur_lon <= min_lon + margin_lon
        near_lat_edge = cur_lat >= max_lat - margin_lat or cur_lat <= min_lat + margin_lat
        tangential = (
            near_lon_edge
            and abs(delta_lon) < max(abs(delta_lat) * 0.35, 1e-12)
        ) or (
            near_lat_edge
            and abs(delta_lat) < max(abs(delta_lon) * 0.35, 1e-12)
        )
        if tangential or (abs(delta_lat) < 1e-12 and abs(delta_lon) < 1e-12):
            rev_lat = cur_lat + (center_lat - cur_lat) * 0.28
            rev_lon = cur_lon + (center_lon - cur_lon) * 0.28
        else:
            rev_lat = cur_lat - delta_lat * 2.0
            rev_lon = cur_lon - delta_lon * 2.0
        rev_lat, rev_lon = self._clamp_lat_lon(rev_lat, rev_lon, bbox)
        rev_lat, rev_lon = self._pull_target_inward_from_edges(rev_lat, rev_lon, bbox, inset_ratio=0.10)
        return {"lat": rev_lat, "lon": rev_lon, "alt": alt}

    def _flip_patrol_at_boundary(
        self,
        worker: ClusterSimulationWorker,
        route_waypoints: List[Dict[str, float]],
    ) -> None:
        cooldown_steps = 8
        with worker.lock:
            runtime = worker.runtime
            if runtime.current_step - runtime.last_boundary_reverse_step < cooldown_steps:
                return
            runtime.patrol_direction *= -1
            count = max(1, len(route_waypoints))
            next_idx = runtime.patrol_index + runtime.patrol_direction
            runtime.patrol_index = max(0, min(count - 1, next_idx))
            runtime.last_boundary_reverse_step = runtime.current_step

    def _navigate_leader_target_with_bbox(
        self,
        worker: ClusterSimulationWorker,
        leader_uid: Optional[str],
        raw_target: Dict[str, float],
        bbox: Dict[str, float],
        route_waypoints: List[Dict[str, float]],
    ) -> Dict[str, float]:
        if leader_uid is None or not self._is_operational_bbox_valid(bbox):
            return raw_target
        sim = worker.env.agents.get(leader_uid)
        if sim is None:
            return raw_target
        try:
            lon, lat, _ = [float(v) for v in sim.get_geodetic()]
        except Exception:
            return raw_target
        raw_lat = float(raw_target.get("lat", lat))
        raw_lon = float(raw_target.get("lon", lon))
        alt = float(raw_target.get("alt", 6500.0))
        if not self._should_reverse_at_boundary(lat, lon, raw_lat, raw_lon, bbox, margin_ratio=0.06):
            p_lat, p_lon = self._pull_target_inward_from_edges(raw_lat, raw_lon, bbox, inset_ratio=0.06)
            return {"lat": p_lat, "lon": p_lon, "alt": alt}
        return self._boundary_safe_target(sim, bbox, raw_target)

    def _constrain_navigation_target(
        self,
        sim: Any,
        target: Dict[str, float],
        bbox: Dict[str, float],
    ) -> Dict[str, float]:
        if not self._is_operational_bbox_valid(bbox):
            return target

        raw_lat = float(target.get("lat", 0.0))
        raw_lon = float(target.get("lon", 0.0))
        alt = float(target.get("alt", 6500.0))
        try:
            lon, lat, _ = [float(v) for v in sim.get_geodetic()]
        except Exception:
            clamped_lat, clamped_lon = self._clamp_lat_lon(raw_lat, raw_lon, bbox)
            return {"lat": clamped_lat, "lon": clamped_lon, "alt": alt}

        if self._should_reverse_at_boundary(lat, lon, raw_lat, raw_lon, bbox):
            return self._reverse_target_at_bbox_boundary(lat, lon, raw_lat, raw_lon, bbox, alt)
        return {"lat": raw_lat, "lon": raw_lon, "alt": alt}

    def _hard_correct_sim_inward(
        self,
        sim: Any,
        lon: float,
        lat: float,
        alt: float,
        heading_deg: float,
        speed_mps: float,
    ) -> None:
        """Reset JSBSim position, heading, and forward speed toward the bbox interior."""
        from envs.JSBSim.core.catalog import Catalog
        from envs.JSBSim.utils.utils import LLA2NEU

        speed_mps = max(float(speed_mps), 120.0)
        speed_fps = speed_mps * 3.28084
        h_ft = float(alt) / 0.3048
        heading_deg = float(heading_deg) % 360.0
        init_patch = {
            Catalog.ic_lat_geod_deg: float(lat),
            Catalog.ic_long_gc_deg: float(lon),
            Catalog.ic_h_sl_ft: h_ft,
            Catalog.ic_psi_true_deg: heading_deg,
            Catalog.ic_u_fps: speed_fps,
            Catalog.ic_v_fps: 0.0,
            Catalog.ic_w_fps: 0.0,
        }
        for prop, value in init_patch.items():
            try:
                sim.set_property_value(prop, value)
            except Exception:
                pass
        try:
            if getattr(sim, "jsbsim_exec", None) is not None:
                sim.jsbsim_exec.run_ic()
        except Exception:
            logger.debug("run_ic failed during bbox hard correction", exc_info=True)
        sim._geodetic[:] = (float(lon), float(lat), float(alt))
        sim._position[:] = LLA2NEU(float(lon), float(lat), float(alt), sim.lon0, sim.lat0, sim.alt0)
        rad = math.radians(heading_deg)
        sim._posture[2] = rad
        sim._velocity[:] = (speed_mps * math.cos(rad), speed_mps * math.sin(rad), 0.0)

    def _sync_sim_geodetic_position(self, sim: Any, lon: float, lat: float, alt: float) -> None:
        """Write clamped geodetic position back into JSBSim and cached kinematics."""
        from envs.JSBSim.core.catalog import Catalog
        from envs.JSBSim.utils.utils import LLA2NEU

        jsbsim_exec = getattr(sim, "jsbsim_exec", None)
        if jsbsim_exec is not None:
            try:
                jsbsim_exec.set_property_value("position/lat-geod-deg", float(lat))
                jsbsim_exec.set_property_value("position/long-gc-deg", float(lon))
                jsbsim_exec.set_property_value("position/h-sl-m", float(alt))
            except Exception:
                try:
                    sim.set_property_value(Catalog.position_long_gc_deg, float(lon))
                    sim.set_property_value(Catalog.position_lat_gc_deg, float(lat))
                except Exception:
                    pass
        else:
            try:
                sim.set_property_value(Catalog.position_long_gc_deg, float(lon))
                sim.set_property_value(Catalog.position_lat_gc_deg, float(lat))
            except Exception:
                pass
        sim._geodetic[:] = (float(lon), float(lat), float(alt))
        sim._position[:] = LLA2NEU(float(lon), float(lat), float(alt), sim.lon0, sim.lat0, sim.alt0)

    def _enforce_operational_bbox(self, worker: ClusterSimulationWorker) -> None:
        runtime = worker.runtime
        bbox = runtime.operational_bbox
        if not self._is_operational_bbox_valid(bbox):
            return

        center_lat = (float(bbox["min_lat"]) + float(bbox["max_lat"])) / 2.0
        center_lon = (float(bbox["min_lon"]) + float(bbox["max_lon"])) / 2.0
        min_lat = float(bbox["min_lat"])
        max_lat = float(bbox["max_lat"])
        min_lon = float(bbox["min_lon"])
        max_lon = float(bbox["max_lon"])

        env = worker.env
        for uid, sim in env.agents.items():
            if not getattr(sim, "is_alive", True):
                continue
            try:
                lon, lat, alt = [float(v) for v in sim.get_geodetic()]
            except Exception:
                continue
            is_blue = str(getattr(sim, "color", "")).lower() == "blue"
            if is_blue:
                if self._is_inside_bbox_with_inset(lat, lon, bbox, inset_ratio=0.02):
                    continue
                if lat >= min_lat and lat <= max_lat and lon >= min_lon and lon <= max_lon:
                    continue
                inward_lat, inward_lon = self._pull_target_inward_from_edges(
                    lat, lon, bbox, inset_ratio=0.10,
                )
                heading_deg = self._bearing_deg(lat, lon, inward_lat, inward_lon)
                speed_mps = float(np.linalg.norm(sim.get_velocity()))
                self._hard_correct_sim_inward(
                    sim, inward_lon, inward_lat, alt, heading_deg, speed_mps,
                )
                continue
            if self._is_inside_bbox_with_inset(lat, lon, bbox, inset_ratio=0.04):
                continue
            outward = (
                lat < min_lat or lat > max_lat or lon < min_lon or lon > max_lon
            )
            proximity = self._bbox_edge_proximity(lat, lon, bbox, band_ratio=0.10)
            if not outward and proximity < 0.55:
                continue
            inward_lat, inward_lon = self._pull_target_inward_from_edges(
                lat, lon, bbox, inset_ratio=0.12,
            )
            heading_deg = self._bearing_deg(lat, lon, inward_lat, inward_lon)
            speed_mps = max(float(np.linalg.norm(sim.get_velocity())), 120.0)
            self._hard_correct_sim_inward(
                sim, inward_lon, inward_lat, alt, heading_deg, speed_mps,
            )
            runtime.agent_travel_heading[uid] = heading_deg

    def _build_env_and_runtime(
        self,
        *,
        task_id: int,
        mission_id: str,
        formation_type: str,
        execution_mode: str,
        preset_mission_type: str = "search",
        decision_mode: str = "software_closed",
        time_scale: float,
        patrol_waypoints: List[Dict[str, float]],
        operational_bbox: Dict[str, float],
        aircraft_configs: Optional[Dict[str, Dict[str, Any]]],
        force_config: Dict[str, Any],
        threat_zones: Optional[List[Dict[str, Any]]] = None,
        auto_avoid_threat_zones: bool = True,
        cluster_config: Any = None,
        formations_plan: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[MultipleCombatEnv, ClusterRuntimeState]:
        normalized_bbox = {
            "min_lat": float(operational_bbox.get("min_lat", 30.0)),
            "min_lon": float(operational_bbox.get("min_lon", 116.0)),
            "max_lat": float(operational_bbox.get("max_lat", 40.0)),
            "max_lon": float(operational_bbox.get("max_lon", 122.0)),
        }
        patrol_waypoints = self._normalize_patrol_waypoints_inset(list(patrol_waypoints), normalized_bbox)
        bbox_center_lon = (
            float(operational_bbox.get("min_lon", 120.0)) + float(operational_bbox.get("max_lon", 120.0))
        ) / 2.0
        bbox_center_lat = (
            float(operational_bbox.get("min_lat", 60.0)) + float(operational_bbox.get("max_lat", 60.0))
        ) / 2.0
        preset = str(preset_mission_type or "search").lower()
        is_avoidance = preset == "cluster_avoidance"
        blue_cfg = force_config.get("blue", {}) if isinstance(force_config, dict) else {}
        red_cfg = force_config.get("red", {}) if isinstance(force_config, dict) else {}
        # 突防允许蓝方为 0（仅静态威胁）；≥1 时作为动态 keep-out 来源。
        blue_default = 0 if is_avoidance else 12
        blue_count = max(0 if is_avoidance else 1, int(blue_cfg.get("aircraft_count", blue_default) or blue_default))
        red_count = max(1, int(red_cfg.get("aircraft_count", 12) or 12))
        home_origin = patrol_waypoints[0] if patrol_waypoints else {"lat": bbox_center_lat - 0.05, "lon": bbox_center_lon}
        enemy_origin = patrol_waypoints[-1] if patrol_waypoints else {"lat": bbox_center_lat + 0.05, "lon": bbox_center_lon}
        if isinstance(aircraft_configs, dict) and aircraft_configs:
            blue_uids = [uid for uid, cfg in aircraft_configs.items() if str(cfg.get("color", "")).lower() == "blue"]
            red_uids = [uid for uid, cfg in aircraft_configs.items() if str(cfg.get("color", "")).lower() == "red"]
            aircraft_configs_norm = {
                uid: {
                    "color": str(cfg.get("color", "Blue") or "Blue").title(),
                    "model": self._normalize_model_name(str(cfg.get("model", "fighter") or "fighter")),
                    "aircraft_type": str(cfg.get("aircraft_type") or self._airframe_type_from_model(str(cfg.get("model", "fighter") or "fighter"))),
                    "formation_role": cfg.get("formation_role") or ("leader" if idx == 0 else "wingman"),
                    "formation_id": cfg.get("formation_id") or ("blue_main" if str(cfg.get("color", "")).lower() == "blue" else "red_main"),
                    "missile": int(cfg.get("missile", 2) or 2),
                    "init_state": dict(cfg.get("init_state", {})),
                }
                for idx, (uid, cfg) in enumerate(aircraft_configs.items())
            }
            if blue_uids and red_uids:
                _, _, generated_configs, home_positions = self._build_aircraft_configs_from_full_configs(aircraft_configs_norm)
                blue_uids = [uid for uid in aircraft_configs_norm.keys() if str(aircraft_configs_norm[uid].get("color", "")).lower() == "blue"]
                red_uids = [uid for uid in aircraft_configs_norm.keys() if str(aircraft_configs_norm[uid].get("color", "")).lower() == "red"]
                aircraft_configs = generated_configs
            elif red_uids and (is_avoidance or not blue_uids):
                # Red-only fleet (avoidance default) — do not auto-spawn blue enemies.
                _, _, generated_configs, home_positions = self._build_aircraft_configs_from_full_configs(aircraft_configs_norm)
                blue_uids = []
                red_uids = [
                    uid for uid in generated_configs.keys()
                    if str(generated_configs[uid].get("color", "")).lower() == "red"
                ]
                aircraft_configs = {
                    uid: cfg for uid, cfg in generated_configs.items() if uid in red_uids
                }
                home_positions = {uid: pos for uid, pos in home_positions.items() if uid in red_uids}
            elif blue_uids:
                _, _, generated_configs, home_positions = self._build_aircraft_configs_from_full_configs(aircraft_configs_norm)
                blue_uids = [uid for uid in generated_configs.keys() if str(generated_configs[uid].get("color", "")).lower() == "blue"]
                _, red_uids, red_configs, red_home = self._build_aircraft_configs(
                    blue_count=0,
                    red_count=red_count,
                    blue_origin=home_origin,
                    red_origin=enemy_origin,
                    blue_model=str(blue_cfg.get("aircraft_type", "fighter") or "fighter"),
                    red_model=str(red_cfg.get("aircraft_type", "fighter") or "fighter"),
                    formation_type=formation_type,
                    enemy_formation_type=str(red_cfg.get("formation_type", "line") or "line"),
                )
                aircraft_configs = self._order_aircraft_configs_blue_first({**generated_configs, **red_configs})
                home_positions = {**home_positions, **red_home}
            else:
                aircraft_configs = None
        else:
            aircraft_configs = None
        if aircraft_configs is None:
            blue_uids, red_uids, aircraft_configs, home_positions = self._build_aircraft_configs(
                blue_count=blue_count,
                red_count=red_count,
                blue_origin=home_origin,
                red_origin=enemy_origin,
                blue_model=str(blue_cfg.get("aircraft_type", "fighter") or "fighter"),
                red_model=str(red_cfg.get("aircraft_type", "fighter") or "fighter"),
                formation_type=formation_type,
                enemy_formation_type=str(red_cfg.get("formation_type", "line") or "line"),
            )
        else:
            blue_uids = [uid for uid in aircraft_configs.keys() if str(aircraft_configs[uid].get("color", "")).lower() == "blue"]
            red_uids = [uid for uid in aircraft_configs.keys() if str(aircraft_configs[uid].get("color", "")).lower() == "red"]
            home_positions = {
                uid: {
                    "lon": float(cfg.get("init_state", {}).get("ic_long_gc_deg", bbox_center_lon)),
                    "lat": float(cfg.get("init_state", {}).get("ic_lat_geod_deg", bbox_center_lat)),
                    "alt": float(cfg.get("init_state", {}).get("ic_h_sl_ft", _DEFAULT_SPAWN_ALT_FT)) * 0.3048,
                }
                for uid, cfg in aircraft_configs.items()
            }
        aircraft_configs = self._order_aircraft_configs_blue_first(aircraft_configs or {})
        if patrol_waypoints and aircraft_configs:
            friendly_coalition = friendly_coalition_for_preset(preset)
            friendly_uids = red_uids if friendly_coalition == "red" else blue_uids
            preliminary_plan = list(formations_plan or [])
            if not preliminary_plan and friendly_uids:
                preliminary_plan = self._build_default_formations_plan(
                    friendly_uids,
                    aircraft_configs or {},
                    formation_type,
                    default_group_id="red_a" if friendly_coalition == "red" else "blue_main",
                )
            ordered_blue_uids = self._order_blue_uids_by_plan(blue_uids, preliminary_plan)
            aircraft_configs, home_positions = self._reposition_aircraft_configs_to_patrol_origins(
                aircraft_configs=aircraft_configs,
                blue_uids=ordered_blue_uids,
                red_uids=red_uids,
                patrol_waypoints=patrol_waypoints,
                operational_bbox=operational_bbox,
                formation_type=formation_type,
                enemy_formation_type=str(red_cfg.get("formation_type", "line") or "line"),
                formations_plan=preliminary_plan,
                preset_mission_type=preset,
            )
            for uid in blue_uids:
                cfg = aircraft_configs.get(uid)
                if cfg is None:
                    continue
                init_state = dict(cfg.get("init_state", {}))
                model_name = self._normalize_model_name(str(cfg.get("model", "fighter") or "fighter"))
                init_state["ic_u_fps"] = self._cluster_patrol_speed_fps(cluster_config, model=model_name)
                cfg["init_state"] = init_state
        max_attack_angle = float(getattr(cluster_config, "max_attack_angle", 45.0) or 45.0)
        max_attack_distance = float(getattr(cluster_config, "max_attack_distance", 14000.0) or 14000.0)
        min_attack_interval = int(getattr(cluster_config, "min_attack_interval", 125) or 125)
        preset = str(preset_mission_type or "search").lower()
        normalized_execution = self._normalize_execution_mode(execution_mode)
        normalized_decision = normalize_decision_mode(decision_mode)
        detection_default = self._cluster_preset_supports_detection(preset)
        flight_stack = self._resolve_cluster_flight_stack()
        cluster_features = self._cluster_env_feature_overrides(
            preset,
            execution_mode=normalized_execution,
            decision_mode=normalized_decision,
            detection_enabled=detection_default,
            cluster_config=cluster_config,
        )
        cluster_features["enable_mission_guidance"] = bool(flight_stack["enable_mission_guidance"])
        config_overrides: Dict[str, Any] = {
            "task": flight_stack["task"],
            "battle_field_center": [bbox_center_lon, bbox_center_lat, 0.0],
            "aircraft_configs": aircraft_configs,
            "use_baseline": bool(flight_stack["use_baseline"]),
            "baseline_type": flight_stack["baseline_type"],
            **cluster_features,
        }
        if flight_stack["uses_hierarchical_baseline"]:
            config_overrides.update({
                "mission_guidance_mode": "blend",
                "mission_guidance_weight": 0.0,
                "mission_guidance_min_autonomy": 0,
            })
        else:
            config_overrides.update({
                "mission_guidance_mode": "override",
                "mission_guidance_heading_gain": 2.2,
                "mission_guidance_altitude_gain": 1.4,
                "mission_guidance_weight": 1.0,
                "mission_guidance_min_autonomy": 0,
            })
        config_overrides.update({
            "use_low_altitude_termination": False,
            "use_extreme_state_termination": False,
            "use_overload_termination": False,
            "sim_freq": int(getattr(cluster_config, "sim_freq", 30) or 30),
            "agent_interaction_steps": int(
                getattr(cluster_config, "agent_interaction_steps", 4) or 4
            ),
            "max_steps": int(getattr(cluster_config, "max_steps", 1800) or 1800),
            "max_attack_angle": max_attack_angle,
            "max_attack_distance": max_attack_distance,
            "min_attack_interval": min_attack_interval,
            "default_missile_model": str(getattr(cluster_config, "default_missile_model", "AIM-9L") or "AIM-9L"),
        })
        env = MultipleCombatEnv(_DEFAULT_SCENARIO_NAME, config_overrides=config_overrides)
        env.reset()
        effective_plan = list(formations_plan or [])
        coalition = friendly_coalition_for_preset(preset)
        if not effective_plan:
            friendly_uids = red_uids if coalition == "red" else blue_uids
            effective_plan = self._build_default_formations_plan(
                friendly_uids,
                aircraft_configs or {},
                formation_type,
                default_group_id="red_a" if coalition == "red" else "blue_main",
            )
        if hasattr(env, "formation_manager") and env.formation_manager is not None:
            env.formation_manager.apply_formations_plan(env.agents, effective_plan, coalition=coalition)
            self._stabilize_cluster_formations(env, coalition)
        formation_patrol_index = {
            str(group.get("formation_id") or group.get("sub_id") or f"{friendly_coalition_for_preset(preset)}_{idx}"): 0
            for idx, group in enumerate(effective_plan)
        }
        formation_patrol_direction = {fid: 1 for fid in formation_patrol_index}
        use_avoidance_planner = (
            preset == "cluster_avoidance"
            and normalized_execution in ("algorithm", "hybrid")
        )
        if use_avoidance_planner:
            planned_route = self._initialize_planned_route(
                env, patrol_waypoints, normalized_bbox, threat_zones or [], preset,
            )
        else:
            planned_route = list(patrol_waypoints)
        runtime = ClusterRuntimeState(
            task_id=task_id,
            mission_id=mission_id,
            formation_type=FormationType.normalized_name(formation_type),
            execution_mode=normalized_execution,
            time_scale=max(0.25, min(8.0, float(time_scale or 1.0))),
            patrol_waypoints=patrol_waypoints,
            home_positions=home_positions,
            blue_uids=blue_uids,
            red_uids=red_uids,
            max_attack_angle=max_attack_angle,
            max_attack_distance=max_attack_distance,
            min_attack_interval=min_attack_interval,
            last_shoot_time={uid: -min_attack_interval for uid in blue_uids},
            operational_bbox=normalized_bbox,
            preset_mission_type=preset,
            decision_mode=normalized_decision,
            threat_zones=list(threat_zones or []),
            auto_avoid_threat_zones=bool(auto_avoid_threat_zones),
            engage_approved=False,
            planned_route=planned_route,
            uses_avoidance_planner=use_avoidance_planner,
            detection_enabled=detection_default,
            recognition_enabled=detection_default,
            auto_reposition_enabled=bool(getattr(cluster_config, "auto_reposition_enabled", True)),
            cluster_config=cluster_config,
            last_alive_blue_count=len(red_uids if coalition == "red" else blue_uids),
            formations_plan=effective_plan,
            formation_patrol_index=formation_patrol_index,
            formation_patrol_direction=formation_patrol_direction,
            coverage_grid=init_coverage_grid(normalized_bbox) if preset == "search" else None,
            last_red_alive_count=len(red_uids),
            uses_hierarchical_baseline=bool(flight_stack["uses_hierarchical_baseline"]),
            flight_control_mode=str(flight_stack["flight_control_mode"]),
        )
        logger.info(
            "Cluster task %s flight control: %s (task=%s, baseline=%s)",
            task_id,
            flight_stack["flight_control_mode"],
            flight_stack["task"],
            flight_stack["baseline_type"] if flight_stack["use_baseline"] else "off",
        )
        self._apply_cluster_subsystem_flags(env, runtime)
        self._apply_cluster_detection_range(env, runtime)
        return env, runtime

    def _reposition_aircraft_configs_to_patrol_origins(
        self,
        *,
        aircraft_configs: Dict[str, Dict[str, Any]],
        blue_uids: List[str],
        red_uids: List[str],
        patrol_waypoints: List[Dict[str, float]],
        operational_bbox: Dict[str, float],
        formation_type: str,
        enemy_formation_type: str,
        formations_plan: Optional[List[Dict[str, Any]]] = None,
        preset_mission_type: str = "search",
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, float]]]:
        """Place configured aircraft at patrol origins so map markers match the operational area."""
        from envs.JSBSim.systems.formation import Formation

        bbox_center_lon = (
            float(operational_bbox.get("min_lon", 120.0)) + float(operational_bbox.get("max_lon", 120.0))
        ) / 2.0
        bbox_center_lat = (
            float(operational_bbox.get("min_lat", 60.0)) + float(operational_bbox.get("max_lat", 60.0))
        ) / 2.0
        # Friendly spawns at route start; enemy at route end (search/avoidance/track_strike = red friendly).
        friendly_origin = patrol_waypoints[0] if patrol_waypoints else {"lat": bbox_center_lat - 0.05, "lon": bbox_center_lon}
        enemy_origin = patrol_waypoints[-1] if patrol_waypoints else {"lat": bbox_center_lat + 0.05, "lon": bbox_center_lon}

        updated = deepcopy(aircraft_configs)
        home_positions: Dict[str, Dict[str, float]] = {}
        friendly_origin_lat = float(friendly_origin.get("lat", bbox_center_lat))
        friendly_origin_lon = float(friendly_origin.get("lon", bbox_center_lon))
        enemy_origin_lat = float(enemy_origin.get("lat", bbox_center_lat))
        enemy_origin_lon = float(enemy_origin.get("lon", bbox_center_lon))
        preset = str(preset_mission_type or "search").lower()
        nav_alt_m = self._default_nav_alt_m(preset)
        friendly_coalition = friendly_coalition_for_preset(preset)
        friendly_uids = list(red_uids if friendly_coalition == "red" else blue_uids)
        enemy_uids = list(blue_uids if friendly_coalition == "red" else red_uids)
        enemy_offsets = self._scaled_formation_offsets(len(enemy_uids), enemy_formation_type, operational_bbox)
        route_heading = 0.0
        if patrol_waypoints:
            second = patrol_waypoints[1] if len(patrol_waypoints) > 1 else patrol_waypoints[0]
            route_heading = self._bearing_deg(
                friendly_origin_lat,
                friendly_origin_lon,
                float(second.get("lat", friendly_origin_lat)),
                float(second.get("lon", friendly_origin_lon)),
            )

        plan_groups = list(formations_plan or [])
        default_group_id = "red_a" if friendly_coalition == "red" else "blue_main"
        if not plan_groups and friendly_uids:
            plan_groups = [{
                "formation_id": default_group_id,
                "formation_type": formation_type,
                "member_ids": list(friendly_uids),
                "leader_id": friendly_uids[0],
                "spacing_m": _CLUSTER_DEFAULT_SPACING_M,
            }]
        formation_count = len(plan_groups)

        for group_index, group in enumerate(plan_groups):
            member_ids = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in updated]
            if not member_ids:
                continue
            leader_id = str(group.get("leader_id") or member_ids[0])
            group_type = str(group.get("formation_type") or formation_type)
            spacing = self._spacing_for_formation_group(group)
            layout = Formation(
                formation_id=str(group.get("formation_id") or f"{default_group_id}_{group_index}"),
                formation_type=FormationType.from_string(group_type),
                spacing=spacing,
            )
            lane_target = self._offset_leader_target_for_formation_group(
                {
                    "lat": friendly_origin_lat,
                    "lon": friendly_origin_lon,
                    "alt": nav_alt_m,
                    "_route_bearing_deg": route_heading,
                },
                group_index,
                formation_count,
                layout,
            )
            leader_lat = float(lane_target.get("lat", friendly_origin_lat))
            leader_lon = float(lane_target.get("lon", friendly_origin_lon))
            wingmen_ids = [uid for uid in member_ids if uid != leader_id]
            for uid in member_ids:
                if uid == leader_id:
                    lat, lon = leader_lat, leader_lon
                else:
                    wingman_index = wingmen_ids.index(uid)
                    rel = layout.get_desired_position(wingman_index)
                    lat, lon = self._spawn_lat_lon_from_formation_offset(leader_lat, leader_lon, route_heading, rel)
                lat, lon = self._pull_target_inward_from_edges(lat, lon, operational_bbox, inset_ratio=0.12)
                model_name = self._normalize_model_name(str(updated[uid].get("model", "fighter") or "fighter"))
                init_state = self._normalize_aircraft_init_state(
                    dict(updated[uid].get("init_state", {})),
                    model=model_name,
                    default_speed_fps=self._default_init_speed_fps(model_name),
                )
                init_state["ic_long_gc_deg"] = lon
                init_state["ic_lat_geod_deg"] = lat
                init_state["ic_psi_true_deg"] = route_heading
                updated[uid]["init_state"] = init_state
                home_positions[uid] = {
                    "lon": lon,
                    "lat": lat,
                    "alt": float(init_state.get("ic_h_sl_ft", _DEFAULT_SPAWN_ALT_FT)) * 0.3048,
                    "heading_deg": float(route_heading),
                }

        # Place hostile aircraft at route end; never overwrite friendly spawn from the plan above.
        enemy_heading = (route_heading + 180.0) % 360.0
        for idx, uid in enumerate(enemy_uids):
            if uid in home_positions:
                continue
            offset = enemy_offsets[idx] if idx < len(enemy_offsets) else (0.0, 0.0)
            if idx == 0:
                lon, lat = enemy_origin_lon, enemy_origin_lat
            else:
                offset_target = self._offset_target(
                    {"lat": enemy_origin_lat, "lon": enemy_origin_lon, "alt": nav_alt_m},
                    enemy_heading,
                    offset,
                )
                lon = float(offset_target["lon"])
                lat = float(offset_target["lat"])
            lat, lon = self._pull_target_inward_from_edges(lat, lon, operational_bbox, inset_ratio=0.12)
            model_name = self._normalize_model_name(str(updated[uid].get("model", "fighter") or "fighter"))
            init_state = self._normalize_aircraft_init_state(
                dict(updated[uid].get("init_state", {})),
                model=model_name,
                default_speed_fps=self._default_init_speed_fps(model_name),
            )
            init_state["ic_long_gc_deg"] = lon
            init_state["ic_lat_geod_deg"] = lat
            init_state["ic_psi_true_deg"] = self._bearing_deg(lat, lon, bbox_center_lat, bbox_center_lon)
            updated[uid]["init_state"] = init_state
            home_positions[uid] = {
                "lon": lon,
                "lat": lat,
                "alt": float(init_state.get("ic_h_sl_ft", _DEFAULT_SPAWN_ALT_FT)) * 0.3048,
                "heading_deg": float(init_state.get("ic_psi_true_deg", enemy_heading)),
            }

        return updated, home_positions

    def _build_aircraft_configs_from_full_configs(
        self,
        aircraft_configs: Dict[str, Dict[str, Any]],
    ) -> Tuple[List[str], List[str], Dict[str, Dict[str, Any]], Dict[str, Dict[str, float]]]:
        blue_uids: List[str] = []
        red_uids: List[str] = []
        home_positions: Dict[str, Dict[str, float]] = {}
        normalized: Dict[str, Dict[str, Any]] = {}
        for idx, (uid, cfg) in enumerate(aircraft_configs.items()):
            color = str(cfg.get("color", "Blue")).title()
            if color == "Blue":
                blue_uids.append(uid)
            else:
                red_uids.append(uid)
            init_state = dict(cfg.get("init_state", {}))
            model_name = self._normalize_model_name(str(cfg.get("model", "fighter") or "fighter"))
            default_speed = self._default_init_speed_fps(model_name)
            init_state = self._normalize_aircraft_init_state(
                init_state, model=model_name, default_speed_fps=default_speed,
            )
            normalized[uid] = {
                "color": color,
                "model": model_name,
                "aircraft_type": str(cfg.get("aircraft_type") or self._airframe_type_from_model(str(cfg.get("model", model_name)))),
                "formation_role": cfg.get("formation_role") or (
                    "leader"
                    if (color == "Blue" and len(blue_uids) == 1) or (color == "Red" and len(red_uids) == 1)
                    else "wingman"
                ),
                "formation_id": cfg.get("formation_id") or ("blue_main" if color == "Blue" else "red_main"),
                "missile": int(cfg.get("missile", 2) or 2),
                "init_state": {
                    "ic_long_gc_deg": float(init_state.get("ic_long_gc_deg", 0.0)),
                    "ic_lat_geod_deg": float(init_state.get("ic_lat_geod_deg", 0.0)),
                    "ic_h_sl_ft": float(init_state.get("ic_h_sl_ft", _DEFAULT_SPAWN_ALT_FT)),
                    "ic_psi_true_deg": float(init_state.get("ic_psi_true_deg", 0.0 if color == "Blue" else 180.0)),
                    "ic_u_fps": float(init_state.get("ic_u_fps", default_speed)),
                },
            }
            home_positions[uid] = {
                "lon": float(init_state.get("ic_long_gc_deg", 0.0)),
                "lat": float(init_state.get("ic_lat_geod_deg", 0.0)),
                "alt": float(init_state.get("ic_h_sl_ft", _DEFAULT_SPAWN_ALT_FT)) * 0.3048,
                "heading_deg": float(init_state.get("ic_psi_true_deg", 0.0 if color == "Blue" else 180.0)),
            }
        return blue_uids, red_uids, normalized, home_positions

    def _build_aircraft_configs(
        self,
        *,
        blue_count: int,
        red_count: int,
        blue_origin: Dict[str, float],
        red_origin: Dict[str, float],
        blue_model: str,
        red_model: str,
        formation_type: str,
        enemy_formation_type: str,
    ) -> Tuple[List[str], List[str], Dict[str, Dict[str, Any]], Dict[str, Dict[str, float]]]:
        blue_offsets = self._build_formation_offsets(blue_count, formation_type)
        red_offsets = self._build_formation_offsets(red_count, enemy_formation_type)
        aircraft_configs: Dict[str, Dict[str, Any]] = {}
        home_positions: Dict[str, Dict[str, float]] = {}
        blue_uids: List[str] = []
        red_uids: List[str] = []
        for idx in range(blue_count):
            uid = f"B{idx + 1:04d}"
            offset = blue_offsets[idx] if idx < len(blue_offsets) else (0.0, 0.0)
            lon = float(blue_origin["lon"]) + offset[0]
            lat = float(blue_origin["lat"]) + offset[1]
            blue_model_name = self._normalize_model_name(blue_model)
            blue_speed = self._default_init_speed_fps(blue_model_name)
            aircraft_configs[uid] = {
                "color": "Blue",
                "model": blue_model_name,
                "aircraft_type": self._airframe_type_from_model(blue_model),
                "formation_role": "leader" if idx == 0 else "wingman",
                "formation_id": "blue_main",
                "missile": 2,
                "init_state": {
                    "ic_long_gc_deg": lon,
                    "ic_lat_geod_deg": lat,
                    "ic_h_sl_ft": 20000,
                    "ic_psi_true_deg": 0.0,
                    "ic_u_fps": blue_speed,
                },
            }
            home_positions[uid] = {"lon": lon, "lat": lat, "alt": 6500.0, "heading_deg": 0.0}
            blue_uids.append(uid)
        for idx in range(red_count):
            uid = f"A{idx + 1:04d}"
            offset = red_offsets[idx] if idx < len(red_offsets) else (0.0, 0.0)
            lon = float(red_origin["lon"]) + offset[0]
            lat = float(red_origin["lat"]) + offset[1]
            red_model_name = self._normalize_model_name(red_model)
            red_speed = self._default_init_speed_fps(red_model_name)
            aircraft_configs[uid] = {
                "color": "Red",
                "model": red_model_name,
                "aircraft_type": self._airframe_type_from_model(red_model),
                "formation_role": "leader" if idx == 0 else "wingman",
                "formation_id": "red_main",
                "missile": 2,
                "init_state": {
                    "ic_long_gc_deg": lon,
                    "ic_lat_geod_deg": lat,
                    "ic_h_sl_ft": 20000,
                    "ic_psi_true_deg": 180.0,
                    "ic_u_fps": red_speed,
                },
            }
            home_positions[uid] = {"lon": lon, "lat": lat, "alt": 6500.0, "heading_deg": 180.0}
            red_uids.append(uid)
        return blue_uids, red_uids, aircraft_configs, home_positions

    def _run_loop(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        env = worker.env
        runtime = worker.runtime
        try:
            self._publish_state(worker, force=True)
            while not worker.stop_event.is_set():
                if not worker.pause_event.is_set():
                    self._publish_state(worker)
                    time.sleep(0.1)
                    continue
                with worker.lock:
                    phase = runtime.phase
                # Update JSBSim advanced modules for blue team
                self._update_advanced_modules(worker)
                self._check_cluster_resilience(worker)
                self._apply_decision_mode_behaviors(worker)
                self._update_comm_shared_detection(worker)
                self._sync_cluster_sim_subsystems(worker)
                self._ensure_blue_formations_before_step(worker)
                with worker.lock:
                    runtime.current_step = int(env.current_step)
                action, nav_targets = self._build_action_batch(worker)
                if not runtime.uses_hierarchical_baseline:
                    self._apply_cluster_nav_waypoints(worker, nav_targets)
                env.step(action)
                if runtime.preset_mission_type != "search":
                    self._enforce_operational_bbox(worker)
                with worker.lock:
                    runtime.current_step = int(env.current_step)
                if runtime.preset_mission_type == "search":
                    self._update_search_coverage(worker)
                self._publish_state(worker)
                if (
                    runtime.preset_mission_type == "cluster_avoidance"
                    and phase == "patrol"
                    and self._is_avoidance_route_complete(worker)
                ):
                    with worker.lock:
                        runtime.phase = "rtb"
                    self._publish_state(worker, force=True)
                elif phase == "rtb" and self._all_friendly_home(worker):
                    with worker.lock:
                        runtime.phase = "completed"
                        runtime.task_state = "completed"
                        runtime.done = True
                    self._publish_state(worker, force=True)
                    self._notify_terminal(task_id, "completed", "completed")
                    break
                with worker.lock:
                    time_scale = max(0.25, min(8.0, float(runtime.time_scale or 1.0)))
                # Prefer advancing multiple physics steps at higher scales; sleep alone
                # cannot catch up when a single env.step already dominates wall time.
                extra_steps = max(0, int(round(time_scale)) - 1) if time_scale >= 1.0 else 0
                for _ in range(extra_steps):
                    if worker.stop_event.is_set() or not worker.pause_event.is_set():
                        break
                    self._update_advanced_modules(worker)
                    self._check_cluster_resilience(worker)
                    self._apply_decision_mode_behaviors(worker)
                    self._update_comm_shared_detection(worker)
                    self._sync_cluster_sim_subsystems(worker)
                    self._ensure_blue_formations_before_step(worker)
                    action, nav_targets = self._build_action_batch(worker)
                    if not runtime.uses_hierarchical_baseline:
                        self._apply_cluster_nav_waypoints(worker, nav_targets)
                    env.step(action)
                    if runtime.preset_mission_type != "search":
                        self._enforce_operational_bbox(worker)
                    with worker.lock:
                        runtime.current_step = int(env.current_step)
                    if runtime.preset_mission_type == "search":
                        self._update_search_coverage(worker)
                if extra_steps:
                    self._publish_state(worker)
                base_sleep = max(0.01, float(env.time_interval) * 0.5)
                if time_scale >= 1.0:
                    # One wall tick after a batch of ~time_scale steps.
                    time.sleep(base_sleep)
                else:
                    time.sleep(base_sleep / time_scale)
        except Exception:
            logger.exception("Cluster JSBSim runner failed for task %s", task_id)
            with worker.lock:
                runtime.task_state = "failed"
                runtime.done = True
                failed_phase = runtime.phase
            self._publish_state(worker, force=True)
            self._notify_terminal(task_id, "failed", failed_phase)
        finally:
            try:
                env.close()
            except Exception:
                logger.debug("Failed to close env for task %s", task_id, exc_info=True)

    def _publish_state(self, worker: ClusterSimulationWorker, force: bool = False) -> None:
        state = worker.env.get_web_simulation_state()
        with worker.lock:
            runtime = worker.runtime
            phase = runtime.phase
            preset = runtime.preset_mission_type
        detection_summary = None
        if phase in ("detect", "engage"):
            detection_summary = self._get_detection_summary(worker)
        with worker.lock:
            runtime = worker.runtime
            state["step"] = runtime.current_step
            state["episode"] = runtime.episode
            state["sim_time"] = runtime.current_step * float(state.get("time_interval", worker.env.time_interval))
            state["cluster_phase"] = runtime.phase
            state["cluster_task_state"] = runtime.task_state
            state["cluster_execution_mode"] = runtime.execution_mode
            state["cluster_time_scale"] = runtime.time_scale
            state["cluster_paused"] = runtime.task_state == "paused"
            state["cluster_formation_type"] = runtime.formation_type
            state["cluster_patrol_index"] = runtime.patrol_index
            state["cluster_patrol_waypoints"] = runtime.patrol_waypoints
            state["cluster_preset_mission_type"] = runtime.preset_mission_type
            state["cluster_decision_mode"] = runtime.decision_mode
            state["cluster_flight_control_mode"] = runtime.flight_control_mode
            behavior = self._runtime_behavior(runtime)
            state["cluster_decision_behavior"] = behavior.to_dict()
            if runtime.route_replan_pending:
                state["cluster_route_replan_pending"] = dict(runtime.route_replan_pending)
            if runtime.converge_uid and runtime.converge_target:
                state["cluster_converge_status"] = {
                    "uid": runtime.converge_uid,
                    "target": dict(runtime.converge_target),
                    "until_step": runtime.converge_until_step,
                }
            state["cluster_restrike_pending"] = bool(runtime.restrike_pending)
            if runtime.coverage_grid:
                state["cluster_coverage_grid_cells"] = coverage_grid_cells(runtime.coverage_grid)
            if runtime.comm_shared_tracks:
                state["cluster_comm_fusion"] = pool_fusion_summary(runtime.comm_shared_tracks)
            if runtime.strike_assignments:
                state["cluster_strike_assignments"] = dict(runtime.strike_assignments)
            state["cluster_operational_bbox"] = dict(runtime.operational_bbox)
            if detection_summary is not None:
                state["cluster_detection_summary"] = detection_summary
            if runtime.preset_mission_type == "cluster_avoidance" and runtime.planned_route:
                state["cluster_planned_route"] = runtime.planned_route
                state["cluster_route_index"] = runtime.patrol_index
            state["cluster_detection_enabled"] = runtime.detection_enabled
            state["cluster_recognition_enabled"] = runtime.recognition_enabled
            detection_specs = self._detection_config_specs(runtime)
            state["cluster_detection_range_m"] = detection_specs["detection_range_m"]
            state["cluster_mesh_status"] = self.get_mesh_network_status(runtime.task_id)
            strategy = self._strategy_resolver.resolve(
                execution_mode=runtime.execution_mode,
                current_phase=runtime.phase,
                current_formation_type=runtime.formation_type,
                preset_type=runtime.preset_mission_type,
                decision_mode=runtime.decision_mode,
            )
            state["cluster_execution_strategy"] = strategy.to_dict()
            state["cluster_mission_progress"] = self._build_mission_progress(worker)
            state["cluster_aircraft_gantt"] = self._build_aircraft_gantt_state(worker)

            # Add formation status if available
            if hasattr(worker.env, 'formation_manager') and worker.env.formation_manager is not None:
                formations = []
                for formation_id, formation in self._iter_friendly_formations(worker.env, runtime):
                    payload = self._serialize_env_formation(formation_id, formation)
                    member_ids = payload["member_ids"]
                    formations.append({
                        'formation_id': formation_id,
                        'formation_type': payload["formation_type"],
                        'leader_id': payload["leader_id"],
                        'member_ids': member_ids,
                        'member_count': len(member_ids),
                        'spacing_m': float(getattr(formation, 'spacing', _CLUSTER_DEFAULT_SPACING_M) or _CLUSTER_DEFAULT_SPACING_M),
                        'patrol_index': runtime.formation_patrol_index.get(formation_id, runtime.patrol_index),
                        'max_slot_deviation_m': self._formation_max_slot_deviation_m(formation, runtime),
                    })
                if not formations:
                    formations = [
                        {
                            **entry,
                            'member_count': len(entry.get('member_ids') or []),
                            'spacing_m': _CLUSTER_DEFAULT_SPACING_M,
                            'patrol_index': runtime.formation_patrol_index.get(
                                entry['formation_id'],
                                runtime.patrol_index,
                            ),
                            'max_slot_deviation_m': 0.0,
                        }
                        for entry in self._serialize_runtime_formations_plan(runtime)
                    ]
                state["cluster_formations"] = formations
            
            # Add detection status if available
            leader_uid = runtime.blue_uids[0] if runtime.blue_uids else None
            if leader_uid:
                sim = worker.env.agents.get(leader_uid)
                if sim and hasattr(sim, 'sensor_system') and sim.sensor_system is not None:
                    ss = sim.sensor_system
                    detection_status = {
                        'radar_active': hasattr(ss, 'radar') and ss.radar is not None,
                        'tracked_count': 0,
                    }
                    if hasattr(ss, 'radar') and ss.radar is not None:
                        if hasattr(ss.radar, 'get_tracked_targets'):
                            tracked = ss.radar.get_tracked_targets()
                            detection_status['tracked_count'] = len(tracked) if tracked else 0
                        elif hasattr(ss.radar, 'tracked_targets'):
                            detection_status['tracked_count'] = len(ss.radar.tracked_targets) if ss.radar.tracked_targets else 0
                    state["cluster_detection_status"] = detection_status
            
            # Convert event timestamps from seconds to milliseconds for frontend compatibility
            events = state.get("events", [])
            if isinstance(events, list):
                for evt in events:
                    if isinstance(evt, dict) and "timestamp" in evt:
                        ts = evt["timestamp"]
                        if isinstance(ts, (int, float)):
                            evt["timestamp"] = int(ts * 1000)
            runtime.last_state = deepcopy(state)
            mission_id = runtime.mission_id
            task_id = runtime.task_id
        state["runtime_task_id"] = task_id
        try:
            from app.services.cluster_trajectory_service import cluster_trajectory_service

            cluster_trajectory_service.record_from_ws_state(task_id, state, force=force)
        except Exception:
            logger.warning("trajectory record failed task=%s", task_id, exc_info=True)
        broadcast_sync(broadcast_battlefield_state(mission_id, state))

    def _update_advanced_modules(self, worker: ClusterSimulationWorker) -> None:
        """集群任务由 runner 规则导航驱动，不启用内部指挥决策循环（避免与航线控制冲突）。"""
        return

    @staticmethod
    def _stabilize_cluster_formations(env: MultipleCombatEnv, coalition: str = "blue") -> None:
        """Lock cluster formations to user-selected types (disable auto tactical reshaping)."""
        fm = getattr(env, "formation_manager", None)
        if fm is None:
            return
        target = str(coalition or "blue").lower()
        for formation in fm.formations.values():
            leader = getattr(formation, "leader", None)
            if leader is None:
                continue
            if str(getattr(leader, "color", "")).lower() == target:
                formation._dynamic_formation_enabled = False
                formation.auto_adjust_formation = False

    def _formation_max_slot_deviation_m(
        self,
        formation: Any,
        runtime: Optional[ClusterRuntimeState] = None,
    ) -> float:
        """Max horizontal slot deviation among wingmen (route-aligned when runtime is available)."""
        max_dev = 0.0
        for wingman in list(getattr(formation, "wingmen", None) or []):
            if wingman is None or not getattr(wingman, "is_alive", True):
                continue
            try:
                if runtime is not None:
                    desired = self._compute_wingman_slot_neu(
                        formation,
                        wingman,
                        runtime,
                        prediction_time=0.0,
                        force_baseline_slots=True,
                    )
                else:
                    desired = formation.get_wingman_desired_world_position(wingman, prediction_time=0.0)
                current = wingman.get_position()
                if desired is None or current is None:
                    continue
                dev = float(np.linalg.norm((np.asarray(desired) - np.asarray(current))[:2]))
                max_dev = max(max_dev, dev)
            except Exception:
                continue
        return round(max_dev, 1)

    def _formation_along_track_lag_m(self, formation: Any, runtime: ClusterRuntimeState) -> float:
        """Positive when wingmen trail the leader along the route heading."""
        leader = getattr(formation, "leader", None)
        if leader is None:
            return 0.0
        try:
            leader_pos = leader.get_position()
            if leader_pos is None:
                return 0.0
            heading = self._formation_course_heading_neu(formation, runtime, leader)
            h2 = heading[:2]
            h_norm = float(np.linalg.norm(h2))
            if h_norm < 1e-6:
                return 0.0
            h2 = h2 / h_norm
            max_lag = 0.0
            for wingman in list(getattr(formation, "wingmen", None) or []):
                if wingman is None or not getattr(wingman, "is_alive", True):
                    continue
                pos = wingman.get_position()
                if pos is None:
                    continue
                rel = np.asarray(pos[:2], dtype=float) - np.asarray(leader_pos[:2], dtype=float)
                max_lag = max(max_lag, -float(np.dot(rel, h2)))
            return max(0.0, max_lag)
        except Exception:
            return 0.0

    def _sync_blue_formations_from_plan(self, worker: ClusterSimulationWorker) -> None:
        """Keep spacing / type aligned with the runtime formations plan."""
        from envs.JSBSim.systems.formation.formation_role import FormationRole

        env = worker.env
        fm = getattr(env, "formation_manager", None)
        if fm is None:
            return
        with worker.lock:
            plan = list(worker.runtime.formations_plan or [])
            bbox = dict(worker.runtime.operational_bbox or {})
        if not plan:
            return
        for group in plan:
            formation_id = str(group.get("formation_id") or group.get("sub_id") or "")
            if not formation_id:
                continue
            formation = fm.get_formation(formation_id)
            if formation is None:
                continue
            base_spacing = self._spacing_for_formation_group(group)
            formation.formation_type = FormationType.from_string(
                str(group.get("formation_type") or "wedge")
            )
            member_ids = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in env.agents]
            leader_id = str(group.get("leader_id") or (member_ids[0] if member_ids else ""))
            leader = env.agents.get(leader_id)
            if leader is not None:
                formation.spacing = base_spacing
                formation.leader = leader
                formation.wingmen = [
                    env.agents[uid]
                    for uid in member_ids
                    if uid != leader_id and uid in env.agents
                ]
                fm._aircraft_to_formation[leader.uid] = formation_id
                for wingman in formation.wingmen:
                    fm._aircraft_to_formation[wingman.uid] = formation_id
                    fm._set_aircraft_formation_attrs(wingman, formation, FormationRole.WINGMAN)
                fm._set_aircraft_formation_attrs(leader, formation, FormationRole.LEADER)
            else:
                formation.spacing = base_spacing

    def _blue_formations_match_plan(
        self,
        env: MultipleCombatEnv,
        plan: List[Dict[str, Any]],
        coalition: str = "blue",
    ) -> bool:
        """Return True when JSBSim formations for ``coalition`` mirror the runtime plan."""
        fm = getattr(env, "formation_manager", None)
        if fm is None:
            return False
        if not plan:
            return bool(list(self._iter_coalition_formations(env, coalition)))

        coalition_uids = {
            uid
            for uid, sim in env.agents.items()
            if str(getattr(sim, "color", "")).lower() == coalition and getattr(sim, "is_alive", True)
        }
        assigned: set = set()
        for group in plan:
            formation_id = str(group.get("formation_id") or group.get("sub_id") or "")
            member_ids = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in env.agents]
            if not member_ids:
                continue
            leader_id = str(group.get("leader_id") or member_ids[0])
            if leader_id not in member_ids:
                leader_id = member_ids[0]
            formation = fm.get_formation(formation_id)
            if formation is None or formation.leader is None:
                return False
            if str(formation.leader.uid) != leader_id:
                return False
            expected_wingmen = {uid for uid in member_ids if uid != leader_id}
            actual_wingmen = {w.uid for w in (formation.wingmen or [])}
            if actual_wingmen != expected_wingmen:
                return False
            assigned.update(member_ids)
        return assigned == coalition_uids

    def _iter_coalition_formations(self, env: MultipleCombatEnv, coalition: str):
        fm = getattr(env, "formation_manager", None)
        if fm is None:
            return
        target = str(coalition or "blue").lower()
        for formation_id, formation in fm.formations.items():
            if formation.leader and getattr(formation.leader, "color", "Red").lower() == target:
                yield formation_id, formation

    def _ensure_blue_formations_before_step(self, worker: ClusterSimulationWorker) -> None:
        """Ensure JSBSim formation objects exist before navigation (do not advance physics here)."""
        env = worker.env
        fm = getattr(env, "formation_manager", None)
        if fm is None:
            return
        coalition = friendly_coalition_for_preset(worker.runtime.preset_mission_type)
        with worker.lock:
            plan = list(worker.runtime.formations_plan or [])
        self._sync_blue_formations_from_plan(worker)
        if plan and self._blue_formations_match_plan(env, plan, coalition):
            return
        if not plan:
            if list(self._iter_coalition_formations(env, coalition)):
                return
            return
        created = fm.apply_formations_plan(env.agents, plan, coalition=coalition)
        self._stabilize_cluster_formations(env, coalition)
        if created:
            logger.info(
                "Re-applied formations plan for task %s (%d groups)",
                worker.runtime.task_id,
                len(created),
            )
        else:
            logger.warning(
                "Failed to rebuild blue formations for task %s; member_ids may not match sim agents",
                worker.runtime.task_id,
            )

    @staticmethod
    def _spacing_for_formation_group(group: Dict[str, Any]) -> float:
        try:
            return max(10.0, float(group.get("spacing_m") or _CLUSTER_DEFAULT_SPACING_M))
        except (TypeError, ValueError):
            return _CLUSTER_DEFAULT_SPACING_M

    def _order_blue_uids_by_plan(
        self,
        blue_uids: List[str],
        formations_plan: Optional[List[Dict[str, Any]]],
    ) -> List[str]:
        if not formations_plan:
            return list(blue_uids)
        ordered: List[str] = []
        seen: set = set()
        for group in formations_plan:
            members = [str(uid) for uid in (group.get("member_ids") or []) if str(uid) in blue_uids]
            leader_id = str(group.get("leader_id") or (members[0] if members else ""))
            if leader_id and leader_id in members:
                ordered.append(leader_id)
                seen.add(leader_id)
            for uid in members:
                if uid not in seen:
                    ordered.append(uid)
                    seen.add(uid)
        for uid in blue_uids:
            if uid not in seen:
                ordered.append(uid)
        return ordered or list(blue_uids)

    @staticmethod
    def _build_default_formations_plan(
        friendly_uids: List[str],
        aircraft_configs: Dict[str, Dict[str, Any]],
        default_formation_type: str,
        *,
        default_group_id: str = "blue_main",
    ) -> List[Dict[str, Any]]:
        if not friendly_uids:
            return []
        groups: Dict[str, List[str]] = {}
        for uid in friendly_uids:
            cfg = aircraft_configs.get(uid, {})
            fid = str(cfg.get("formation_id") or default_group_id)
            groups.setdefault(fid, []).append(uid)
        plan: List[Dict[str, Any]] = []
        for fid, member_ids in groups.items():
            leader_id = None
            for uid in member_ids:
                if str(aircraft_configs.get(uid, {}).get("formation_role", "")).lower() == "leader":
                    leader_id = uid
                    break
            if leader_id is None:
                leader_id = member_ids[0]
            plan.append({
                "formation_id": fid,
                "formation_type": FormationType.normalized_name(default_formation_type),
                "member_ids": [leader_id] + [uid for uid in member_ids if uid != leader_id],
                "leader_id": leader_id,
                "spacing_m": _CLUSTER_DEFAULT_SPACING_M,
            })
        return plan

    @staticmethod
    def _friendly_coalition(runtime: ClusterRuntimeState) -> str:
        return friendly_coalition_for_preset(runtime.preset_mission_type)

    @classmethod
    def _friendly_uids(cls, runtime: ClusterRuntimeState) -> List[str]:
        return list(runtime.red_uids if cls._friendly_coalition(runtime) == "red" else runtime.blue_uids)

    @classmethod
    def _enemy_uids(cls, runtime: ClusterRuntimeState) -> List[str]:
        return list(runtime.blue_uids if cls._friendly_coalition(runtime) == "red" else runtime.red_uids)

    @classmethod
    def _default_formation_group_id(cls, runtime: ClusterRuntimeState) -> str:
        return "red_a" if cls._friendly_coalition(runtime) == "red" else "blue_main"

    def _iter_coalition_formations(self, env: MultipleCombatEnv, coalition: str):
        fm = getattr(env, "formation_manager", None)
        if fm is None:
            return
        target = str(coalition or "blue").lower()
        for formation_id, formation in fm.formations.items():
            if formation.leader and getattr(formation.leader, "color", "Red").lower() == target:
                yield formation_id, formation

    def _iter_friendly_formations(self, env: MultipleCombatEnv, runtime: ClusterRuntimeState):
        yield from self._iter_coalition_formations(env, self._friendly_coalition(runtime))

    def _iter_blue_formations(self, env: MultipleCombatEnv):
        yield from self._iter_coalition_formations(env, "blue")

    @staticmethod
    def _serialize_env_formation(formation_id: str, formation: Any) -> Dict[str, Any]:
        member_ids: List[str] = []
        leader_id = None
        if formation.leader:
            leader_id = formation.leader.uid
            member_ids.append(leader_id)
        for wingman in list(getattr(formation, "wingmen", None) or []):
            if wingman is not None:
                member_ids.append(wingman.uid)
        formation_type = FormationType.normalized_name(
            formation.formation_type.name if hasattr(formation.formation_type, "name") else str(formation.formation_type)
        )
        return {
            "sub_id": formation_id,
            "formation_id": formation_id,
            "formation_type": formation_type,
            "member_ids": member_ids,
            "leader_id": leader_id,
            "spacing_m": float(getattr(formation, "spacing", _CLUSTER_DEFAULT_SPACING_M) or _CLUSTER_DEFAULT_SPACING_M),
        }

    def _serialize_runtime_formations_plan(self, runtime: ClusterRuntimeState) -> List[Dict[str, Any]]:
        serialized: List[Dict[str, Any]] = []
        for group in list(runtime.formations_plan or []):
            member_ids = list(group.get("member_ids") or [])
            if not member_ids:
                continue
            formation_id = str(group.get("formation_id") or group.get("sub_id") or "")
            if not formation_id:
                continue
            serialized.append({
                "sub_id": formation_id,
                "formation_id": formation_id,
                "formation_type": FormationType.normalized_name(
                    str(group.get("formation_type") or runtime.formation_type or "wedge")
                ),
                "member_ids": member_ids,
                "leader_id": group.get("leader_id") or member_ids[0],
                "spacing_m": float(group.get("spacing_m") or group.get("spacing") or _CLUSTER_DEFAULT_SPACING_M),
            })
        return serialized

    def _get_formation_patrol_index(self, runtime: ClusterRuntimeState, formation_id: str) -> int:
        if formation_id in runtime.formation_patrol_index:
            return int(runtime.formation_patrol_index[formation_id])
        return int(runtime.patrol_index)

    def _get_formation_patrol_direction(self, runtime: ClusterRuntimeState, formation_id: str) -> int:
        if formation_id in runtime.formation_patrol_direction:
            return int(runtime.formation_patrol_direction[formation_id] or 1)
        return int(runtime.patrol_direction or 1)

    @staticmethod
    def _patrol_destination_index(segment_index: int, direction: int, count: int) -> int:
        """Waypoint index the leader should fly toward on the current route segment."""
        if count <= 1:
            return 0
        idx = min(max(segment_index, 0), count - 1)
        if direction >= 0:
            return min(idx + 1, count - 1)
        return max(idx - 1, 0)

    def _offset_lat_lon_by_meters(self, lat: float, lon: float, north_m: float, east_m: float) -> Tuple[float, float]:
        lat_rad = math.radians(lat)
        d_lat = north_m / 111000.0
        d_lon = east_m / (111000.0 * max(math.cos(lat_rad), 1e-6))
        return lat + d_lat, lon + d_lon

    def _spawn_lat_lon_from_formation_offset(
        self,
        lat: float,
        lon: float,
        heading_deg: float,
        relative_pos: Any,
    ) -> Tuple[float, float]:
        h = math.radians(heading_deg)
        heading_n = math.cos(h)
        heading_e = math.sin(h)
        right_n = math.sin(h)
        right_e = -math.cos(h)
        north_m = float(relative_pos[0]) * heading_n + float(relative_pos[1]) * right_n
        east_m = float(relative_pos[0]) * heading_e + float(relative_pos[1]) * right_e
        return self._offset_lat_lon_by_meters(lat, lon, north_m, east_m)

    def _route_bearing_deg_at_index(
        self,
        route_waypoints: List[Dict[str, float]],
        patrol_index: int,
    ) -> float:
        if len(route_waypoints) < 2:
            return 90.0
        idx = min(max(patrol_index, 0), len(route_waypoints) - 1)
        if idx < len(route_waypoints) - 1:
            from_wp = route_waypoints[idx]
            to_wp = route_waypoints[idx + 1]
        else:
            from_wp = route_waypoints[idx - 1]
            to_wp = route_waypoints[idx]
        return self._bearing_deg(
            float(from_wp.get("lat", 0.0)),
            float(from_wp.get("lon", 0.0)),
            float(to_wp.get("lat", 0.0)),
            float(to_wp.get("lon", 0.0)),
        )

    def _offset_leader_target_for_formation_group(
        self,
        target: Dict[str, float],
        formation_index: int,
        formation_count: int,
        formation: Any,
    ) -> Dict[str, float]:
        if formation_count <= 1:
            return target
        spacing = float(getattr(formation, "spacing", 50.0) or 50.0) if formation is not None else 50.0
        lane_gap_m = max(spacing * 4.0, 150.0)
        lane_index = formation_index - (formation_count - 1) / 2.0
        lateral_m = lane_index * lane_gap_m
        if abs(lateral_m) < 1.0:
            return target
        lat = float(target.get("lat", 0.0))
        lon = float(target.get("lon", 0.0))
        route_bearing = float(target.get("_route_bearing_deg", 90.0))
        perp_rad = math.radians((route_bearing + 90.0) % 360.0)
        north_m = lateral_m * math.cos(perp_rad)
        east_m = lateral_m * math.sin(perp_rad)
        out_lat, out_lon = self._offset_lat_lon_by_meters(lat, lon, north_m, east_m)
        return {**target, "lat": out_lat, "lon": out_lon}

    def _formation_wingman_target(
        self,
        env: MultipleCombatEnv,
        formation: Any,
        wingman: Any,
        bbox: Optional[Dict[str, float]] = None,
        runtime: Optional[ClusterRuntimeState] = None,
    ) -> Dict[str, float]:
        try:
            from envs.JSBSim.utils.utils import NEU2LLA

            pos = self._bounded_formation_slot_neu(
                wingman, formation, getattr(formation, "leader", None), bbox=bbox, runtime=runtime,
            )
            lon0 = float(getattr(wingman, "lon0", getattr(env, "center_lon", 0.0)))
            lat0 = float(getattr(wingman, "lat0", getattr(env, "center_lat", 0.0)))
            alt0 = float(getattr(wingman, "alt0", 0.0))
            lon, lat, alt = NEU2LLA(float(pos[0]), float(pos[1]), float(pos[2]), lon0, lat0, alt0)
            leader = getattr(formation, "leader", None)
            if leader is not None:
                try:
                    _, _, leader_alt = [float(v) for v in leader.get_geodetic()]
                    alt = float(leader_alt)
                except Exception:
                    pass
            return {"lat": float(lat), "lon": float(lon), "alt": float(alt)}
        except Exception:
            logger.debug("Failed to compute wingman formation target for %s", getattr(wingman, "uid", "?"), exc_info=True)
            try:
                lon, lat, alt = [float(v) for v in wingman.get_geodetic()]
                return {"lat": lat, "lon": lon, "alt": alt}
            except Exception:
                return {"lat": float(env.center_lat), "lon": float(env.center_lon), "alt": 6500.0}

    def _resolve_wingman_target(
        self,
        env: MultipleCombatEnv,
        runtime: ClusterRuntimeState,
        wingman: Any,
        formation: Any,
        leader: Any,
        leader_target: Dict[str, float],
        bbox: Dict[str, float],
    ) -> Dict[str, float]:
        layout = formation
        if layout is not None:
            target = self._formation_wingman_target(env, layout, wingman, bbox=bbox, runtime=runtime)
            if layout.leader is not None and getattr(layout.leader, "uid", None) != getattr(wingman, "uid", None):
                return target
        group = self._plan_group_for_agent(runtime, wingman.uid)
        if group is not None:
            plan_layout = self._attach_plan_layout_to_env_agents(env, group)
            if plan_layout.leader is not None and wingman.uid != plan_layout.leader.uid:
                return self._formation_wingman_target(env, plan_layout, wingman, bbox=bbox, runtime=runtime)
        wingman_target = dict(leader_target)
        wingman_target = self._navigate_agent_target_with_bbox(wingman, bbox, wingman_target)
        return self._apply_bbox_center_guard(wingman, wingman_target, bbox, runtime)

    def _advance_formation_patrol_index(
        self,
        worker: ClusterSimulationWorker,
        formation_id: str,
        route_waypoints: List[Dict[str, float]],
        leader: Any,
        leader_target: Dict[str, float],
        phase: str,
        formation: Any = None,
    ) -> None:
        if phase not in ("takeoff", "patrol", "detect") or not route_waypoints or leader is None:
            return
        if formation is None:
            formation = self._get_formation_for_agent(worker.env, leader)
        has_wingmen = formation is not None and bool(list(getattr(formation, "wingmen", None) or []))
        if has_wingmen:
            runtime = worker.runtime
            direction = self._get_formation_patrol_direction(runtime, formation_id)
            if direction == 0:
                direction = 1
            count = max(1, len(route_waypoints))
            current_idx = self._get_formation_patrol_index(runtime, formation_id)
            dest_idx = self._patrol_destination_index(current_idx, direction, count)
            wp = route_waypoints[dest_idx]
            fixed_target = {
                "lat": float(wp.get("lat", leader_target.get("lat", 0.0))),
                "lon": float(wp.get("lon", leader_target.get("lon", 0.0))),
                "alt": float(leader_target.get("alt", 6500.0)),
            }
            capture_radius = max(350.0, self._formation_spacing_tolerance(formation) * 6.0)
            if not self._is_close_to_target(leader, fixed_target, radius_m=capture_radius):
                return
            if self._formation_max_slot_deviation_m(formation, worker.runtime) > self._formation_spacing_tolerance(formation):
                return
        elif not self._is_close_to_target(
            leader, leader_target, radius_m=self._formation_cohesion_limit(formation or leader) * 2.5,
        ):
            return
        elif formation is not None:
            if self._formation_max_slot_deviation_m(formation, worker.runtime) > self._formation_cohesion_limit(formation):
                return
        with worker.lock:
            runtime = worker.runtime
            direction = self._get_formation_patrol_direction(runtime, formation_id)
            if direction == 0:
                direction = 1
            count = max(1, len(route_waypoints))
            current_idx = self._get_formation_patrol_index(runtime, formation_id)
            next_idx = current_idx + direction
            if next_idx >= count:
                next_idx = count - 2 if count > 1 else 0
                direction = -1
            elif next_idx < 0:
                next_idx = 1 if count > 1 else 0
                direction = 1
            runtime.formation_patrol_index[formation_id] = max(0, min(count - 1, next_idx))
            runtime.formation_patrol_direction[formation_id] = direction
            if formation is not None and route_waypoints:
                formation._cluster_route_bearing_deg = float(
                    self._route_bearing_deg_at_index(route_waypoints, runtime.formation_patrol_index[formation_id])
                )
            self._mark_formation_recovery(runtime, formation_id, steps=120)
            if len(runtime.formation_patrol_index) <= 1:
                runtime.patrol_index = runtime.formation_patrol_index[formation_id]
                runtime.patrol_direction = direction

    def _flip_patrol_at_boundary_for_formation(
        self,
        worker: ClusterSimulationWorker,
        formation_id: str,
        route_waypoints: List[Dict[str, float]],
    ) -> None:
        cooldown_steps = 24
        with worker.lock:
            runtime = worker.runtime
            if runtime.current_step - runtime.last_boundary_reverse_step < cooldown_steps:
                return
            direction = self._get_formation_patrol_direction(runtime, formation_id) * -1
            runtime.formation_patrol_direction[formation_id] = direction
            count = max(1, len(route_waypoints))
            current_idx = self._get_formation_patrol_index(runtime, formation_id)
            next_idx = max(0, min(count - 1, current_idx + direction))
            runtime.formation_patrol_index[formation_id] = next_idx
            runtime.last_boundary_reverse_step = runtime.current_step
            self._mark_formation_recovery(runtime, formation_id, steps=180)
            if len(runtime.formation_patrol_index) <= 1:
                runtime.patrol_direction = direction
                runtime.patrol_index = next_idx

    def _navigate_leader_target_with_bbox_for_formation(
        self,
        worker: ClusterSimulationWorker,
        formation_id: str,
        leader_uid: Optional[str],
        raw_target: Dict[str, float],
        bbox: Dict[str, float],
        route_waypoints: List[Dict[str, float]],
    ) -> Dict[str, float]:
        if leader_uid is None or not self._is_operational_bbox_valid(bbox):
            return raw_target
        sim = worker.env.agents.get(leader_uid)
        if sim is None:
            return raw_target
        try:
            lon, lat, _ = [float(v) for v in sim.get_geodetic()]
        except Exception:
            return raw_target
        raw_lat = float(raw_target.get("lat", lat))
        raw_lon = float(raw_target.get("lon", lon))
        alt = float(raw_target.get("alt", 6500.0))
        runtime = worker.runtime
        if not self._runtime_uses_closed_loop_feedback(runtime):
            return raw_target
        formation = self._get_formation_for_agent(worker.env, sim)
        has_wingmen = formation is not None and bool(list(getattr(formation, "wingmen", None) or []))
        proximity = self._bbox_edge_proximity(lat, lon, bbox, band_ratio=0.09)
        should_reverse = self._should_reverse_at_boundary(lat, lon, raw_lat, raw_lon, bbox, margin_ratio=0.05)

        if has_wingmen and formation is not None:
            self._ensure_formation_members_from_plan(worker.env, formation, runtime)
            max_dev = self._formation_max_slot_deviation_m(formation, runtime)
            spacing_tol = self._formation_spacing_tolerance(formation)
            if proximity > 0.28 or should_reverse:
                formation._cluster_tight_column = max_dev > spacing_tol * 0.85
                if max_dev > spacing_tol:
                    self._mark_formation_recovery(runtime, formation_id, steps=90)
                return self._boundary_safe_target(sim, bbox, raw_target)
            formation._cluster_tight_column = False

        if proximity > 0.28 or should_reverse:
            return self._boundary_safe_target(sim, bbox, raw_target)
        p_lat, p_lon = self._pull_target_inward_from_edges(raw_lat, raw_lon, bbox, inset_ratio=0.06)
        return {"lat": p_lat, "lon": p_lon, "alt": alt}

    def _apply_wingman_slot_waypoint(
        self,
        env: MultipleCombatEnv,
        sim: Any,
        formation: Any,
        bbox: Optional[Dict[str, float]] = None,
        runtime: Optional[ClusterRuntimeState] = None,
        patrol_speed_mps: Optional[float] = None,
    ) -> bool:
        """Drive wingmen toward formation slots using NEU lead-pursuit waypoints."""
        if formation is None or getattr(formation, "leader", None) is None:
            return False
        if runtime is not None:
            self._ensure_formation_members_from_plan(env, formation, runtime)
        leader = formation.leader
        if getattr(leader, "uid", None) == getattr(sim, "uid", None):
            return False
        wingmen = list(getattr(formation, "wingmen", None) or [])
        if sim not in wingmen:
            wingman_uid = getattr(sim, "uid", None)
            if wingman_uid is None or not any(getattr(w, "uid", None) == wingman_uid for w in wingmen):
                if runtime is None:
                    return False
        try:
            leader_speed = float(np.linalg.norm(leader.get_velocity()[:2]))
            predict_t = 0.35
            try:
                _, _, yaw = leader.get_rpy()
                prev_yaw = getattr(formation, "_nav_prev_yaw", yaw)
                dyaw = abs(float(yaw - prev_yaw))
                if dyaw > math.pi:
                    dyaw = 2.0 * math.pi - dyaw
                formation._nav_prev_yaw = float(yaw)
                if dyaw > 0.035:
                    predict_t = 0.15
                elif leader_speed >= 40.0:
                    predict_t = float(np.clip(0.30 + leader_speed / 500.0, 0.30, 0.50))
            except Exception:
                predict_t = 0.35
            slot = self._bounded_formation_slot_neu(
                sim, formation, leader, bbox=bbox, runtime=runtime, prediction_time=predict_t,
            )
            current = sim.get_position()
            if current is None or slot is None:
                return False
            delta = slot - current
            horiz_err = float(np.linalg.norm(delta[:2]))
            sim._cluster_nav_slot_error_m = horiz_err
            spacing = float(getattr(formation, "spacing", _CLUSTER_DEFAULT_SPACING_M) or _CLUSTER_DEFAULT_SPACING_M)
            tight_pursuit = horiz_err <= max(spacing * 1.25, 16.0)
            if horiz_err > spacing * 2.5:
                pursuit_wp = slot
            elif horiz_err > 4.0:
                pursuit_dist = min(max(horiz_err * (0.95 if tight_pursuit else 0.88), spacing * 0.5), spacing * 3.0)
                pursuit_wp = current + delta * (pursuit_dist / horiz_err)
            else:
                pursuit_wp = slot
            sim.mission_waypoint = np.asarray(pursuit_wp, dtype=float)
            sim.mission_waypoint_type = "cluster_nav"
            along_lag = self._formation_along_track_lag_m(formation, runtime) if runtime is not None else 0.0
            base_speed = float(patrol_speed_mps or _FIXED_WING_INIT_SPEED_MPS)
            target_speed = base_speed
            if horiz_err > spacing * 0.45 or along_lag > spacing * 0.40:
                target_speed = min(
                    base_speed + min(6.0, horiz_err * 0.06),
                    base_speed + 8.0,
                )
            vel = sim.get_velocity()
            if horiz_err > 1.0 and vel is not None:
                to_slot = delta[:2] / horiz_err
                closing = float(np.dot(vel[:2], to_slot))
                if closing < -6.0:
                    target_speed = min(target_speed, base_speed * 0.92)
                elif closing < 0.0:
                    target_speed = min(target_speed, float(np.linalg.norm(vel[:2])) * 0.95)
            sim._cluster_nav_target_speed_mps = target_speed
            gain_boost = min(8.0, horiz_err / max(spacing * 0.4, 6.0))
            sim._mission_guidance_heading_gain = 6.0 + gain_boost
            sim._mission_guidance_altitude_gain = 2.0 + min(2.0, horiz_err / 40.0)
            return True
        except Exception:
            logger.debug("Failed wingman slot waypoint for %s", getattr(sim, "uid", "?"), exc_info=True)
            return False

    def _apply_cluster_nav_waypoints(
        self,
        worker: ClusterSimulationWorker,
        nav_targets: Dict[str, Dict[str, float]],
    ) -> None:
        """Set per-aircraft mission waypoints so JSBSim guidance steers toward geodetic targets."""
        if not nav_targets:
            return
        from envs.JSBSim.utils.utils import LLA2NEU

        env = worker.env
        bbox = worker.runtime.operational_bbox
        runtime = worker.runtime
        default_alt_m = self._default_nav_alt_m(runtime.preset_mission_type)
        for uid, target in nav_targets.items():
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            if getattr(sim, "_rtb_parked", False) or str(uid) in getattr(runtime, "rtb_arrived", set()):
                apply = getattr(sim, "_apply_parked_state", None)
                if callable(apply):
                    apply()
                sim.mission_waypoint = None
                continue
            patrol_speed_mps = self._cluster_patrol_speed_mps(runtime, sim=sim)
            formation = self._get_formation_for_agent(env, sim)
            if formation is None:
                group = self._plan_group_for_agent(worker.runtime, uid)
                if group is not None:
                    formation = self._attach_plan_layout_to_env_agents(env, group)
            # RTB is per-aircraft home navigation — never redirect wingmen to formation slots.
            if (
                runtime.phase not in ("rtb", "completed")
                and formation is not None
                and self._is_formation_wingman(sim, env)
            ):
                if self._apply_wingman_slot_waypoint(
                    env, sim, formation, bbox=bbox, runtime=worker.runtime,
                    patrol_speed_mps=patrol_speed_mps,
                ):
                    continue
            try:
                lon0 = float(getattr(sim, "lon0", getattr(env, "center_lon", 0.0)))
                lat0 = float(getattr(sim, "lat0", getattr(env, "center_lat", 0.0)))
                alt0 = float(getattr(sim, "alt0", 0.0))
                lon = float(target.get("lon", lon0))
                lat = float(target.get("lat", lat0))
                alt = float(target.get("alt", default_alt_m))
                neu = LLA2NEU(lon, lat, alt, lon0, lat0, alt0)
                sim.mission_waypoint = np.asarray(neu, dtype=float)
                sim.mission_waypoint_type = "cluster_nav"
                sim._cluster_nav_slot_error_m = 0.0
                if runtime.phase in ("rtb", "completed"):
                    # Direct home — stronger heading gain than formation cruise.
                    sim._mission_guidance_heading_gain = 5.5
                    sim._mission_guidance_altitude_gain = 1.6
                    arrived = str(uid) in getattr(runtime, "rtb_arrived", set())
                    sim._cluster_nav_target_speed_mps = 45.0 if arrived else min(patrol_speed_mps, 90.0)
                    continue
                sim._mission_guidance_heading_gain = 2.4
                sim._mission_guidance_altitude_gain = 1.4
                sim._cluster_nav_target_speed_mps = patrol_speed_mps
                formation = self._get_formation_for_agent(env, sim)
                has_wingmen = formation is not None and bool(list(getattr(formation, "wingmen", None) or []))
                if formation is not None and formation.leader is not None and formation.leader.uid == uid:
                    dev = self._formation_max_slot_deviation_m(formation, runtime)
                    sim._cluster_nav_slot_error_m = dev
                    leader_speed = self._leader_speed_for_formation(patrol_speed_mps, formation, runtime)
                    try:
                        pos = sim.get_position()
                        delta = np.asarray(neu, dtype=float) - np.asarray(pos, dtype=float)
                        _, _, yaw = sim.get_rpy()
                        desired = math.atan2(float(delta[1]), float(delta[0]))
                        from envs.JSBSim.utils.utils import in_range_rad
                        hdg_err = abs(float(in_range_rad(desired - yaw)))
                    except Exception:
                        hdg_err = 0.0
                    spacing_tol = self._formation_spacing_tolerance(formation)
                    if has_wingmen and dev > spacing_tol:
                        leader_speed = min(leader_speed, patrol_speed_mps * 0.65)
                        sim._mission_guidance_heading_gain = 1.4
                    elif has_wingmen and dev > self._formation_spacing_target(formation) * 0.65:
                        leader_speed = min(leader_speed, patrol_speed_mps * 0.78)
                        sim._mission_guidance_heading_gain = 1.6
                    elif has_wingmen and hdg_err > 0.22 and dev > self._formation_spacing_target(formation) * 0.35:
                        leader_speed = min(leader_speed, patrol_speed_mps * 0.62)
                        sim._mission_guidance_heading_gain = min(
                            float(getattr(sim, "_mission_guidance_heading_gain", 2.0) or 2.0),
                            1.35,
                        )
                    try:
                        lon, lat, _ = [float(v) for v in sim.get_geodetic()]
                        edge_prox = self._bbox_edge_proximity(lat, lon, bbox, band_ratio=0.09)
                        if has_wingmen and edge_prox > 0.40:
                            leader_speed = min(leader_speed, patrol_speed_mps * 0.68)
                            sim._mission_guidance_heading_gain = min(
                                float(getattr(sim, "_mission_guidance_heading_gain", 2.0) or 2.0),
                                1.5,
                            )
                    except Exception:
                        edge_prox = 0.0
                    if has_wingmen and hdg_err > 0.35 and dev > self._formation_spacing_target(formation) * 0.5:
                        leader_speed = min(leader_speed, patrol_speed_mps * 0.72)
                        sim._mission_guidance_heading_gain = min(
                            float(getattr(sim, "_mission_guidance_heading_gain", 2.0) or 2.0),
                            1.5,
                        )
                    elif hdg_err > 0.45:
                        leader_speed = min(leader_speed, patrol_speed_mps * 0.82)
                        sim._mission_guidance_heading_gain = 1.8
                    elif hdg_err > 0.30:
                        leader_speed = min(leader_speed, patrol_speed_mps * 0.92)
                        sim._mission_guidance_heading_gain = 2.0
                    sim._cluster_nav_target_speed_mps = min(leader_speed, patrol_speed_mps)
            except Exception:
                logger.debug("Failed to set nav waypoint for %s", uid, exc_info=True)

        fallback = self._default_cluster_nav_target(runtime, env)
        for uid in list(runtime.blue_uids or []) + list(runtime.red_uids or []):
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            if getattr(sim, "mission_waypoint", None) is not None:
                continue
            target = nav_targets.get(uid) or fallback
            try:
                lon0 = float(getattr(sim, "lon0", getattr(env, "center_lon", 0.0)))
                lat0 = float(getattr(sim, "lat0", getattr(env, "center_lat", 0.0)))
                alt0 = float(getattr(sim, "alt0", 0.0))
                lon = float(target.get("lon", lon0))
                lat = float(target.get("lat", lat0))
                alt = float(target.get("alt", 6500.0))
                neu = LLA2NEU(lon, lat, alt, lon0, lat0, alt0)
                sim.mission_waypoint = np.asarray(neu, dtype=float)
                sim.mission_waypoint_type = "cluster_nav"
                sim._cluster_nav_target_speed_mps = patrol_speed_mps
                sim._mission_guidance_heading_gain = 2.4
                sim._mission_guidance_altitude_gain = 1.4
            except Exception:
                logger.debug("Failed fallback nav waypoint for %s", uid, exc_info=True)

    def _default_cluster_nav_target(
        self,
        runtime: ClusterRuntimeState,
        env: MultipleCombatEnv,
    ) -> Dict[str, float]:
        route = self._active_route_waypoints(runtime, list(runtime.patrol_waypoints))
        if route:
            wp = route[0]
            return {
                "lat": float(wp.get("lat", env.center_lat)),
                "lon": float(wp.get("lon", env.center_lon)),
                "alt": float(wp.get("alt", 6500.0)),
            }
        return {"lat": env.center_lat, "lon": env.center_lon, "alt": 6500.0}

    def _fill_missing_agent_controls(
        self,
        *,
        worker: ClusterSimulationWorker,
        phase: str,
        engage_command: str,
        action_dim: int,
        action_by_uid: Dict[str, np.ndarray],
        nav_targets: Dict[str, Dict[str, float]],
        cluster_patrol_speed: Optional[float],
    ) -> None:
        """Ensure every tracked sim agent receives nav targets and discrete actions."""
        env = worker.env
        runtime = worker.runtime
        bbox = runtime.operational_bbox
        fallback = self._default_cluster_nav_target(runtime, env)
        friendly = set(self._friendly_uids(runtime))
        for uid in list(runtime.blue_uids or []) + list(runtime.red_uids or []):
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            if uid not in nav_targets:
                target = dict(fallback)
                if uid in friendly:
                    if phase == "rtb":
                        home = runtime.home_positions.get(uid)
                        if home is not None:
                            target = dict(home)
                    else:
                        formation = self._get_formation_for_agent(env, sim)
                        group = self._plan_group_for_agent(runtime, uid)
                        leader = getattr(formation, "leader", None) if formation is not None else None
                        if leader is None and group is not None:
                            leader = env.agents.get(str(group.get("leader_id") or ""))
                        if leader is not None and leader.uid != uid and getattr(leader, "is_alive", True):
                            leader_target = nav_targets.get(leader.uid) or fallback
                            target = self._resolve_wingman_target(
                                env, runtime, sim, formation, leader, leader_target, bbox,
                            )
                nav_targets[uid] = dict(target)
            if uid in action_by_uid:
                continue
            target = nav_targets[uid]
            is_friendly = uid in friendly
            is_wingman = (
                phase != "rtb"
                and is_friendly
                and self._is_formation_wingman(sim, env)
            )
            leader = None
            if is_wingman:
                formation = self._get_formation_for_agent(env, sim)
                leader = getattr(formation, "leader", None) if formation is not None else None
            action_by_uid[uid] = self._build_agent_action(
                sim,
                target,
                phase if is_friendly else "patrol",
                engage_command,
                action_dim,
                runtime,
                uid,
                formation_follow=is_wingman,
                speed_reference=leader if is_wingman else None,
                cluster_speed_mps=cluster_patrol_speed if is_friendly else None,
            )

    def _park_sim_at_home(self, sim: Any, home: Dict[str, float]) -> None:
        """Snap a JSBSim agent to exact birth lat/lon/alt/heading and freeze."""
        from envs.JSBSim.utils.utils import LLA2NEU

        try:
            lon0 = float(getattr(sim, "lon0", 0.0))
            lat0 = float(getattr(sim, "lat0", 0.0))
            alt0 = float(getattr(sim, "alt0", 0.0))
            lon = float(home["lon"])
            lat = float(home["lat"])
            alt = float(home.get("alt", 6500.0))
            neu = LLA2NEU(lon, lat, alt, lon0, lat0, alt0)
            heading_deg = float(home.get("heading_deg", 0.0) or 0.0)
            try:
                _, _, yaw = sim.get_rpy()
                if "heading_deg" not in home:
                    heading_deg = float(yaw) * 180.0 / math.pi
            except Exception:
                pass
            heading_rad = math.radians(heading_deg % 360.0)
            park = getattr(sim, "park_at_pose", None)
            if callable(park):
                park(neu, heading_rad)
            else:
                setattr(sim, "_rtb_parked", True)
                setattr(sim, "_rtb_home_reached", True)
            setattr(sim, "_rtb_home_reached", True)
            sim.mission_waypoint = None
        except Exception:
            logger.debug("Failed to park %s at home", getattr(sim, "uid", "?"), exc_info=True)

    def _build_independent_rtb_actions(
        self,
        worker: ClusterSimulationWorker,
        home_positions: Dict[str, Dict[str, float]],
        action_dim: int,
        engage_command: str,
    ) -> Tuple[np.ndarray, Dict[str, Dict[str, float]]]:
        """RTB: each friendly homes independently to birth pose, then parks/stops."""
        env = worker.env
        runtime = worker.runtime
        action_by_uid: Dict[str, np.ndarray] = {}
        nav_targets: Dict[str, Dict[str, float]] = {}
        fallback = {"lat": float(env.center_lat), "lon": float(env.center_lon), "alt": 6500.0}
        friendly_uids = self._friendly_uids(runtime)
        enemy_uids = self._enemy_uids(runtime)
        zero = np.zeros(action_dim, dtype=np.int32)

        for uid in list(friendly_uids):
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            home = deepcopy(home_positions.get(uid) or fallback)
            uid_s = str(uid)
            already = uid_s in runtime.rtb_arrived or bool(getattr(sim, "_rtb_parked", False))
            if already or self._is_close_to_target(sim, home, radius_m=280.0):
                self._park_sim_at_home(sim, home)
                with worker.lock:
                    runtime.rtb_arrived.add(uid_s)
                action_by_uid[uid] = zero.copy()
                nav_targets[uid] = dict(home)
                continue
            action_by_uid[uid] = self._build_agent_action(
                sim,
                home,
                "rtb",
                engage_command,
                action_dim,
                runtime,
                uid,
                formation_follow=False,
            )
            nav_targets[uid] = dict(home)

        for uid in enemy_uids:
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            enemy_target = self._resolve_red_agent_target(worker, sim, uid)
            enemy_target = self._boundary_safe_target(sim, runtime.operational_bbox, enemy_target)
            action_by_uid[uid] = self._build_agent_action(
                sim, enemy_target, "patrol", engage_command, action_dim, runtime, uid,
            )
            nav_targets[uid] = dict(enemy_target)

        self._fill_missing_agent_controls(
            worker=worker,
            phase="rtb",
            engage_command=engage_command,
            action_dim=action_dim,
            action_by_uid=action_by_uid,
            nav_targets=nav_targets,
            cluster_patrol_speed=None,
        )

        ordered_uids = (list(env.ego_ids) + [uid for uid in env.enm_ids if uid not in env.ego_ids])[: env.num_agents]
        actions = [action_by_uid.get(uid, zero) for uid in ordered_uids]
        with worker.lock:
            worker.runtime.nav_targets_by_uid = deepcopy(nav_targets)
        if not actions:
            return np.zeros((env.num_agents, action_dim), dtype=np.int32), nav_targets
        return np.stack(actions, axis=0).astype(np.int32), nav_targets

    def _build_action_batch(self, worker: ClusterSimulationWorker) -> Tuple[np.ndarray, Dict[str, Dict[str, float]]]:
        env = worker.env
        runtime = worker.runtime
        action_dim = int(len(env.action_space.nvec))
        with worker.lock:
            phase = runtime.phase
            engage_command = runtime.engage_command
            patrol_waypoints = list(runtime.patrol_waypoints)
            home_positions = deepcopy(runtime.home_positions)
        if phase == "rtb":
            return self._build_independent_rtb_actions(
                worker, home_positions, action_dim, engage_command,
            )
        route_waypoints = self._active_route_waypoints(runtime, patrol_waypoints)
        bbox = runtime.operational_bbox
        action_by_uid: Dict[str, np.ndarray] = {}
        nav_targets: Dict[str, Dict[str, float]] = {}
        friendly_uids = self._friendly_uids(runtime)
        enemy_uids = self._enemy_uids(runtime)
        default_group_id = self._default_formation_group_id(runtime)

        friendly_formations = list(self._iter_friendly_formations(env, runtime))
        if not friendly_formations and runtime.formations_plan:
            friendly_formations = [
                (
                    str(group.get("formation_id") or group.get("sub_id") or f"{default_group_id}_{idx}"),
                    self._attach_plan_layout_to_env_agents(env, group),
                )
                for idx, group in enumerate(runtime.formations_plan)
                if group.get("member_ids")
            ]
        if not friendly_formations and friendly_uids:
            fallback_group = {
                "formation_id": default_group_id,
                "formation_type": runtime.formation_type,
                "member_ids": list(friendly_uids),
                "leader_id": friendly_uids[0],
                "spacing_m": _CLUSTER_DEFAULT_SPACING_M,
            }
            friendly_formations = [
                (default_group_id, self._attach_plan_layout_to_env_agents(env, fallback_group)),
            ]

        formation_count = max(1, len(friendly_formations))
        cluster_patrol_speed = (
            self._cluster_patrol_speed_mps(runtime)
            if phase in ("takeoff", "patrol", "detect")
            else None
        )

        for formation_index, (formation_id, formation) in enumerate(friendly_formations):
            if formation is None:
                leader_uid = friendly_uids[0] if friendly_uids else None
                leader = env.agents.get(leader_uid) if leader_uid else None
                wingmen = [
                    env.agents[uid]
                    for uid in friendly_uids[1:]
                    if env.agents.get(uid) is not None
                ]
            else:
                leader = formation.leader
                leader_uid = leader.uid if leader else None
                wingmen = list(formation.wingmen or [])

            if leader is None or not getattr(leader, "is_alive", True):
                continue

            patrol_index = self._get_formation_patrol_index(runtime, formation_id)
            route_bearing = self._route_bearing_deg_at_index(route_waypoints, patrol_index)
            raw_leader_target = self._resolve_leader_target(
                worker=worker,
                phase=phase,
                patrol_waypoints=patrol_waypoints,
                patrol_index=patrol_index,
                home_positions=home_positions,
                leader_uid=leader_uid,
                formation_id=formation_id,
            )
            raw_leader_target = {
                **raw_leader_target,
                "_route_bearing_deg": route_bearing,
            }
            raw_leader_target = self._offset_leader_target_for_formation_group(
                raw_leader_target,
                formation_index,
                formation_count,
                formation,
            )
            leader_target = self._navigate_leader_target_with_bbox_for_formation(
                worker,
                formation_id,
                leader_uid,
                raw_leader_target,
                bbox,
                route_waypoints,
            )
            cohesion = self._formation_cohesion_limit(formation)
            max_dev = self._formation_max_slot_deviation_m(formation, runtime)
            has_wingmen = formation is not None and bool(list(getattr(formation, "wingmen", None) or []))
            leader_cluster_speed = None
            if has_wingmen and formation is not None and cluster_patrol_speed is not None:
                leader_cluster_speed = self._leader_speed_for_formation(
                    cluster_patrol_speed, formation, runtime,
                )
                if self._formation_leader_must_hold(leader, leader_target, formation, runtime, bbox):
                    leader_target = self._leader_hold_course_target(leader, leader_target)
                    formation._cluster_tight_column = True
                    self._mark_formation_recovery(runtime, formation_id, steps=90)
                elif max_dev <= self._formation_spacing_target(formation) * 0.55:
                    formation._cluster_tight_column = False
            if not has_wingmen:
                if self._formation_in_recovery(runtime, formation_id, formation) and max_dev <= cohesion:
                    leader_target = self._leader_hold_course_target(leader, leader_target)
                else:
                    try:
                        _, _, yaw = leader.get_rpy()
                        prev = getattr(formation, "_leader_prev_yaw", yaw)
                        dyaw = abs(float(yaw - prev))
                        if dyaw > math.pi:
                            dyaw = 2.0 * math.pi - dyaw
                        formation._leader_prev_yaw = float(yaw)
                        if dyaw > 0.03 and max_dev <= cohesion:
                            leader_target = self._leader_hold_course_target(leader, leader_target)
                            self._mark_formation_recovery(runtime, formation_id, steps=60)
                    except Exception:
                        pass
            if not (formation is not None and list(getattr(formation, "wingmen", None) or [])):
                leader_target = self._apply_bbox_center_guard(leader, leader_target, bbox, runtime)
            else:
                leader_target = dict(leader_target)
            self._advance_formation_patrol_index(
                worker, formation_id, route_waypoints, leader, leader_target, phase, formation=formation,
            )

            action_by_uid[leader.uid] = self._build_agent_action(
                leader, leader_target, phase, engage_command, action_dim, runtime, leader.uid,
                cluster_speed_mps=leader_cluster_speed,
            )
            nav_targets[leader.uid] = dict(leader_target)

            for wingman in wingmen:
                if wingman is None or not getattr(wingman, "is_alive", True):
                    continue
                if (
                    runtime.converge_uid == wingman.uid
                    and runtime.converge_target
                    and runtime.current_step <= runtime.converge_until_step
                ):
                    wingman_target = dict(runtime.converge_target)
                elif (
                    runtime.coverage_rebalance_uid == wingman.uid
                    and runtime.converge_target
                    and runtime.current_step <= runtime.coverage_rebalance_until_step
                ):
                    wingman_target = dict(runtime.converge_target)
                else:
                    wingman_target = self._resolve_wingman_target(
                        env, runtime, wingman, formation, leader, leader_target, bbox,
                    )
                uses_formation_slot = formation is not None or self._plan_group_for_agent(runtime, wingman.uid) is not None
                wingman_speed = cluster_patrol_speed
                if uses_formation_slot and formation is not None and cluster_patrol_speed is not None:
                    wingman_speed = self._leader_speed_for_formation(
                        cluster_patrol_speed, formation, runtime,
                    )
                action_by_uid[wingman.uid] = self._build_agent_action(
                    wingman,
                    wingman_target,
                    phase,
                    engage_command,
                    action_dim,
                    runtime,
                    wingman.uid,
                    formation_follow=uses_formation_slot,
                    speed_reference=leader if uses_formation_slot else None,
                    cluster_speed_mps=wingman_speed if uses_formation_slot else None,
                )
                nav_targets[wingman.uid] = dict(wingman_target)

        for uid in friendly_uids:
            if uid not in action_by_uid:
                sim = env.agents.get(uid)
                if sim is None or not getattr(sim, "is_alive", True):
                    continue
                formation = self._get_formation_for_agent(env, sim)
                group = self._plan_group_for_agent(runtime, uid)
                leader = getattr(formation, "leader", None) if formation is not None else None
                if leader is None and group is not None:
                    leader_id = str(group.get("leader_id") or "")
                    leader = env.agents.get(leader_id)
                if leader is not None and leader.uid != uid:
                    wingman_target = self._resolve_wingman_target(
                        env, runtime, sim, formation, leader,
                        {"lat": float(env.center_lat), "lon": float(env.center_lon), "alt": 6500.0},
                        bbox,
                    )
                    action_by_uid[uid] = self._build_agent_action(
                        sim, wingman_target, phase, engage_command, action_dim, runtime, uid,
                        formation_follow=True, speed_reference=leader,
                        cluster_speed_mps=cluster_patrol_speed,
                    )
                    nav_targets[uid] = dict(wingman_target)
                    continue
                fallback = {"lat": env.center_lat, "lon": env.center_lon, "alt": 6500.0}
                action_by_uid[uid] = self._build_agent_action(
                    sim, fallback, phase, engage_command, action_dim, runtime, uid,
                )
                nav_targets[uid] = fallback

        # Hostile side keeps wandering inside the bbox; never overwrite friendly route targets.
        for uid in enemy_uids:
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            enemy_target = self._resolve_red_agent_target(worker, sim, uid)
            enemy_target = self._boundary_safe_target(sim, bbox, enemy_target)
            action_by_uid[uid] = self._build_agent_action(
                sim, enemy_target, "patrol", engage_command, action_dim, runtime, uid,
            )
            nav_targets[uid] = dict(enemy_target)

        self._fill_missing_agent_controls(
            worker=worker,
            phase=phase,
            engage_command=engage_command,
            action_dim=action_dim,
            action_by_uid=action_by_uid,
            nav_targets=nav_targets,
            cluster_patrol_speed=cluster_patrol_speed,
        )

        zero = np.zeros(action_dim, dtype=np.int32)
        ordered_uids = (list(env.ego_ids) + [uid for uid in env.enm_ids if uid not in env.ego_ids])[: env.num_agents]
        actions = [action_by_uid.get(uid, zero) for uid in ordered_uids]

        with worker.lock:
            worker.runtime.nav_targets_by_uid = deepcopy(nav_targets)

        if not actions:
            return np.zeros((env.num_agents, action_dim), dtype=np.int32), nav_targets
        return np.stack(actions, axis=0).astype(np.int32), nav_targets

    def _resolve_leader_target(
        self,
        *,
        worker: ClusterSimulationWorker,
        phase: str,
        patrol_waypoints: List[Dict[str, float]],
        patrol_index: int,
        home_positions: Dict[str, Dict[str, float]],
        leader_uid: Optional[str] = None,
        formation_id: Optional[str] = None,
    ) -> Dict[str, float]:
        env = worker.env
        runtime = worker.runtime
        if leader_uid is None:
            friendly = self._friendly_uids(runtime)
            leader_uid = friendly[0] if friendly else None
        if leader_uid is None:
            return {"lat": env.center_lat, "lon": env.center_lon, "alt": 6500.0}
        if (
            runtime.converge_uid == leader_uid
            and runtime.converge_target
            and runtime.current_step <= runtime.converge_until_step
        ):
            return dict(runtime.converge_target)
        if (
            runtime.coverage_rebalance_uid == leader_uid
            and runtime.converge_target
            and runtime.current_step <= runtime.coverage_rebalance_until_step
        ):
            return dict(runtime.converge_target)
        if phase == "rtb":
            return deepcopy(home_positions.get(leader_uid, {"lat": env.center_lat, "lon": env.center_lon, "alt": 6500.0}))
        if phase == "engage":
            assigned_red = runtime.strike_assignments.get(leader_uid or "")
            if assigned_red:
                red_sim = env.agents.get(assigned_red)
                if red_sim is not None and getattr(red_sim, "is_alive", True):
                    try:
                        lon, lat, alt = [float(v) for v in red_sim.get_geodetic()]
                        return {"lat": lat, "lon": lon, "alt": float(alt)}
                    except Exception:
                        pass
            target = self._nearest_enemy_target(env, leader_uid)
            if target is not None:
                return target
        route_waypoints = self._active_route_waypoints(runtime, patrol_waypoints)
        if route_waypoints:
            count = len(route_waypoints)
            idx = min(max(patrol_index, 0), count - 1)
            direction = runtime.patrol_direction or 1
            if formation_id:
                direction = self._get_formation_patrol_direction(runtime, formation_id)
            dest_idx = self._patrol_destination_index(idx, direction, count)
            wp = route_waypoints[dest_idx]
            target_lat = float(wp.get("lat", env.center_lat))
            target_lon = float(wp.get("lon", env.center_lon))
            default_alt = self._default_nav_alt_m(runtime.preset_mission_type)
            target = {
                "lat": target_lat,
                "lon": target_lon,
                "alt": float(wp.get("alt", default_alt) or default_alt),
            }
            if not runtime.uses_avoidance_planner:
                target = self._apply_threat_avoidance(target, runtime, runtime.operational_bbox)
            return target
        return {
            "lat": env.center_lat,
            "lon": env.center_lon,
            "alt": self._default_nav_alt_m(runtime.preset_mission_type),
        }

    @staticmethod
    def _active_route_waypoints(runtime: ClusterRuntimeState, patrol_waypoints: List[Dict[str, float]]) -> List[Dict[str, float]]:
        if runtime.uses_avoidance_planner and runtime.planned_route:
            return runtime.planned_route
        return patrol_waypoints

    def _initialize_planned_route(
        self,
        env: MultipleCombatEnv,
        patrol_waypoints: List[Dict[str, float]],
        operational_bbox: Dict[str, float],
        threat_zones: List[Dict[str, Any]],
        preset_mission_type: str,
    ) -> List[Dict[str, float]]:
        if preset_mission_type != "cluster_avoidance" or not patrol_waypoints:
            return list(patrol_waypoints)
        if not threat_zones:
            return list(patrol_waypoints)
        try:
            from envs.JSBSim.utils.utils import LLA2NEU, NEU2LLA

            lon0 = float(getattr(env, "center_lon", operational_bbox.get("min_lon", 120.0)))
            lat0 = float(getattr(env, "center_lat", operational_bbox.get("min_lat", 30.0)))
            alt0 = 0.0
            planner = PathPlanner()
            planner.mode = PathPlannerMode.THREAT_AVOIDANCE
            planner.set_threat_zones([
                PlannerThreatZone(
                    center=np.array(LLA2NEU(
                        float(zone.get("lon", lon0)),
                        float(zone.get("lat", lat0)),
                        float(zone.get("alt", 6500.0)),
                        lon0,
                        lat0,
                        alt0,
                    ), dtype=float),
                    radius=float(zone.get("radius", 100.0)),
                    threat_level=float(zone.get("threat_level", 0.8)),
                    source_id=str(zone.get("id", "")),
                )
                for zone in threat_zones
            ])
            route: List[Dict[str, float]] = []
            points = list(patrol_waypoints)
            for idx in range(len(points) - 1):
                start_wp = points[idx]
                goal_wp = points[idx + 1]
                start_neu = np.array(LLA2NEU(
                    float(start_wp.get("lon", lon0)),
                    float(start_wp.get("lat", lat0)),
                    float(start_wp.get("alt", 6500.0)),
                    lon0,
                    lat0,
                    alt0,
                ), dtype=float)
                goal_neu = np.array(LLA2NEU(
                    float(goal_wp.get("lon", lon0)),
                    float(goal_wp.get("lat", lat0)),
                    float(goal_wp.get("alt", 6500.0)),
                    lon0,
                    lat0,
                    alt0,
                ), dtype=float)
                planned = planner.plan(start_neu, goal_neu)
                for waypoint in planned.waypoints:
                    n, e, u = [float(v) for v in waypoint.position[:3]]
                    lon, lat, alt = NEU2LLA(n, e, u, lon0, lat0, alt0)
                    point = {"lat": round(float(lat), 6), "lon": round(float(lon), 6), "alt": round(float(alt), 1)}
                    if route and self._meters_between_points(route[-1]["lat"], route[-1]["lon"], point["lat"], point["lon"]) < 300.0:
                        continue
                    route.append(point)
            if not route:
                return list(patrol_waypoints)
            last = points[-1]
            route.append({
                "lat": float(last.get("lat", lat0)),
                "lon": float(last.get("lon", lon0)),
                "alt": float(last.get("alt", 6500.0)),
            })
            return route
        except Exception:
            logger.debug("Failed to initialize planned avoidance route", exc_info=True)
            return list(patrol_waypoints)

    def _is_avoidance_route_complete(self, worker: ClusterSimulationWorker) -> bool:
        runtime = worker.runtime
        route = runtime.planned_route or runtime.patrol_waypoints
        if not route:
            return False
        friendly = self._friendly_uids(runtime)
        # Skip aircraft forced offline by a single-node damage (comm-loss / RTB):
        # the damaged leader flies home and never reaches the penetration goal, so
        # evaluating the completion gate against it would pin the phase in
        # "patrol" forever (the sim appears stuck). Use the first active member.
        leader_uid = None
        for uid in friendly:
            sim = worker.env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            if bool(getattr(sim, "_comm_loss_rtb", False)) or bool(getattr(sim, "_comm_forced_down", False)):
                continue
            leader_uid = uid
            break
        if leader_uid is None:
            # Every friendly aircraft is offline — avoid a dead-end patrol phase.
            return bool(friendly)
        sim = worker.env.agents.get(leader_uid)
        if sim is None:
            return False
        last_wp = route[-1]
        return self._is_close_to_target(sim, last_wp, radius_m=6000.0)

    def _detection_config_specs(self, runtime: ClusterRuntimeState) -> Dict[str, Any]:
        cfg = runtime.cluster_config
        pos_range = list(getattr(cfg, "position_error_range", [-1.0, 1.0]) or [-1.0, 1.0])
        fine_range = list(getattr(cfg, "fine_position_error_range", [-0.5, 0.5]) or [-0.5, 0.5])
        vel_range = list(getattr(cfg, "velocity_error_range", [-0.5, 0.5]) or [-0.5, 0.5])
        range_m = self._cluster_detection_range_m(cfg)
        return {
            "detection_range_m": range_m,
            "detection_range_km": range_m / 1000.0,
            "detection_capacity": int(getattr(cfg, "detection_capacity", 10) or 10),
            "position_error_spec": {"min": float(pos_range[0]), "max": float(pos_range[1]), "unit": "m"},
            "fine_position_error_spec": {"min": float(fine_range[0]), "max": float(fine_range[1]), "unit": "m"},
            "velocity_error_spec": {"min": float(vel_range[0]), "max": float(vel_range[1]), "unit": "m/s"},
            "pos_range": pos_range,
            "fine_range": fine_range,
            "vel_range": vel_range,
        }

    def _compute_measurement_errors(self, specs: Dict[str, Any]) -> Dict[str, Dict[str, float]]:
        pos_range = specs["pos_range"]
        fine_range = specs["fine_range"]
        vel_range = specs["vel_range"]
        return {
            "position_error": {
                "x": round(random.uniform(float(pos_range[0]), float(pos_range[1])), 3),
                "y": round(random.uniform(float(pos_range[0]), float(pos_range[1])), 3),
            },
            "fine_position_error": {
                "z": round(random.uniform(float(fine_range[0]), float(fine_range[1])), 3),
            },
            "velocity_error": {
                "vx": round(random.uniform(float(vel_range[0]), float(vel_range[1])), 3),
                "vy": round(random.uniform(float(vel_range[0]), float(vel_range[1])), 3),
                "vz": round(random.uniform(float(vel_range[0]), float(vel_range[1])), 3),
            },
        }

    def _update_comm_shared_detection(self, worker: ClusterSimulationWorker) -> None:
        with worker.lock:
            runtime = worker.runtime
            if runtime.preset_mission_type not in ("search", "track_strike"):
                return
            if not runtime.detection_enabled:
                return
            current_step = runtime.current_step
            pool = runtime.comm_shared_tracks
        env = worker.env
        for uid in runtime.blue_uids:
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            local: List[Any] = []
            ss = getattr(sim, "sensor_system", None)
            if ss is not None:
                radar = getattr(ss, "radar", None)
                if radar is not None:
                    if hasattr(radar, "get_tracked_targets"):
                        local = list(radar.get_tracked_targets() or [])
                    elif hasattr(radar, "tracked_targets"):
                        local = list(radar.tracked_targets or [])
            merge_local_tracks_into_pool(
                pool, source_uid=uid, tracks=local, current_step=current_step,
            )
        prune_stale_tracks(pool, current_step, max_age_steps=120)

    def _refresh_strike_assignments(self, worker: ClusterSimulationWorker) -> None:
        with worker.lock:
            runtime = worker.runtime
            if runtime.preset_mission_type != "track_strike":
                return
            if runtime.phase not in ("detect", "engage"):
                return
            strategy = self._resolve_runtime_strategy(runtime)
            method = str(strategy.allocation_method.name if hasattr(strategy, "allocation_method") else "WEIGHTED")
        env = worker.env
        blue_sims = [
            env.agents[uid] for uid in runtime.blue_uids
            if uid in env.agents and getattr(env.agents[uid], "is_alive", True)
        ]
        red_sims = [
            env.agents[uid] for uid in runtime.red_uids
            if uid in env.agents and getattr(env.agents[uid], "is_alive", True)
        ]
        assignments, used_method = allocate_strike_targets(
            blue_sims=blue_sims,
            red_sims=red_sims,
            allocation_method=method,
        )
        with worker.lock:
            runtime.strike_assignments = assignments
            runtime.strike_allocation_method = used_method

    def _append_bda_window(self, runtime: ClusterRuntimeState, target_id: str, position: Dict[str, float]) -> None:
        task_id = runtime.task_id
        window = {
            "window_id": f"bda_{task_id}_{target_id}_{runtime.current_step}",
            "target_id": target_id,
            "target_type": "destroyed",
            "confidence": 0.96,
            "recognized": True,
            "bda": True,
            "position": dict(position),
            "video_feed_url": f"/api/v1/cluster/tasks/{task_id}/video/{target_id}",
            "thumbnail_url": f"/api/v1/cluster/tasks/{task_id}/thumbnail/{target_id}",
            "captured_at_step": runtime.current_step,
        }
        runtime.bda_windows.append(window)
        max_bda = int(getattr(runtime.cluster_config, "recognition_window_max_count", 8) or 8)
        if len(runtime.bda_windows) > max_bda:
            runtime.bda_windows = runtime.bda_windows[-max_bda:]

    def _collect_tracked_targets(self, env: MultipleCombatEnv, runtime: ClusterRuntimeState) -> List[Any]:
        tracked: List[Any] = []
        seen_ids = set()
        max_capacity = int(self._detection_config_specs(runtime)["detection_capacity"])
        for uid in runtime.blue_uids:
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            ss = getattr(sim, "sensor_system", None)
            if ss is None:
                continue
            local_targets: List[Any] = []
            radar = getattr(ss, "radar", None)
            if radar is not None:
                if hasattr(radar, "get_tracked_targets"):
                    local_targets = list(radar.get_tracked_targets() or [])
                elif hasattr(radar, "tracked_targets"):
                    local_targets = list(radar.tracked_targets or [])
            fusion = getattr(ss, "fusion", None)
            if fusion is not None and hasattr(fusion, "tracks") and fusion.tracks:
                local_targets = list(fusion.tracks)
            for target in local_targets:
                target_id = getattr(target, "uid", str(id(target)))
                if target_id in seen_ids:
                    continue
                seen_ids.add(target_id)
                tracked.append(target)
                if len(tracked) >= max_capacity:
                    return tracked
        for item in runtime.comm_shared_tracks.values():
            ref = item.get("track_ref")
            if ref is None:
                continue
            target_id = str(item.get("target_id", ""))
            if target_id in seen_ids:
                continue
            seen_ids.add(target_id)
            tracked.append(ref)
            if len(tracked) >= max_capacity:
                break
        return tracked

    def _check_cluster_resilience(self, worker: ClusterSimulationWorker) -> None:
        env = worker.env
        runtime = worker.runtime
        if runtime.phase in ("completed", "rtb") and runtime.comm_rtb_triggered:
            return

        alive_friendly: List[str] = []
        for uid in self._friendly_uids(runtime):
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            if bool(getattr(sim, "_comm_loss_rtb", False)):
                continue
            alive_friendly.append(uid)

        # During RTB each aircraft homes independently — do not reshuffle formation slots.
        if (
            runtime.auto_reposition_enabled
            and runtime.phase not in ("rtb", "completed")
            and len(alive_friendly) < runtime.last_alive_blue_count
        ):
            self._fill_formation_gaps(worker, alive_friendly)
        runtime.last_alive_blue_count = len(alive_friendly)

        # Single-aircraft datalink loss must NOT force whole-fleet RTB.
        # Fleet RTB is reserved for mission completion / explicit RTB command / mass fuel loss.
        fuel_threshold = float(getattr(runtime.cluster_config, "auto_rtb_fuel_threshold", 0.15) or 0.15)
        low_fuel_count = 0
        for uid in alive_friendly:
            sim = env.agents.get(uid)
            if sim is None:
                continue
            try:
                max_fuel = float(getattr(sim, "max_fuel_lbs", 1.0) or 1.0)
                cur_fuel = float(sim.get_property_value("propulsion/total-fuel-lbs"))
                if max_fuel > 0 and cur_fuel / max_fuel < fuel_threshold:
                    low_fuel_count += 1
            except Exception:
                pass

        if low_fuel_count >= max(1, len(alive_friendly) // 2) and runtime.phase not in ("rtb", "completed"):
            runtime.phase = "rtb"

    def _fill_formation_gaps(self, worker: ClusterSimulationWorker, alive_friendly: List[str]) -> None:
        """Re-slot remaining friendly wingmen onto formation positions (no teleport)."""
        env = worker.env
        if not alive_friendly:
            return

        from envs.JSBSim.systems.command.task_assignment import AssignedTask

        alive_set = {str(uid) for uid in alive_friendly}
        for _formation_id, formation in self._iter_friendly_formations(env, worker.runtime):
            leader = getattr(formation, "leader", None)
            if leader is None or str(getattr(leader, "uid", "")) not in alive_set:
                continue
            for wingman in list(getattr(formation, "wingmen", []) or []):
                if wingman is None or not getattr(wingman, "is_alive", True):
                    continue
                uid = str(getattr(wingman, "uid", ""))
                if uid not in alive_set or bool(getattr(wingman, "_comm_loss_rtb", False)):
                    continue
                try:
                    wingman.assigned_task = AssignedTask.FOLLOW
                    wingman.assigned_target = None
                    wingman.assigned_target_id = None
                    if hasattr(formation, "get_wingman_desired_world_position"):
                        slot = formation.get_wingman_desired_world_position(wingman)
                        if slot is not None:
                            wingman.mission_waypoint = slot
                except Exception:
                    logger.debug("Failed to re-slot wingman %s", uid, exc_info=True)

    def inject_comm_loss(self, task_id: int, agent_uid: Optional[str] = None) -> Dict[str, Any]:
        """Force one aircraft offline: that aircraft RTBs; remaining auto-fill slots."""
        worker = self._get_worker(task_id)
        if worker is None:
            return {"ok": False, "error": "cluster runner not active"}
        from clustercontrol.search_override import inject_comm_loss as _inject

        with worker.lock:
            result = _inject(worker.env, {"agent_uid": agent_uid} if agent_uid else {})
            if isinstance(result, dict) and result.get("ok"):
                lost_uid = str(result.get("agent_uid") or "")
                remaining = [
                    uid
                    for uid in self._friendly_uids(worker.runtime)
                    if uid != lost_uid
                    and (sim := worker.env.agents.get(uid)) is not None
                    and getattr(sim, "is_alive", True)
                    and not bool(getattr(sim, "_comm_loss_rtb", False))
                ]
                if remaining:
                    self._fill_formation_gaps(worker, remaining)
                    worker.runtime.last_alive_blue_count = len(remaining)
                worker.runtime.auto_reposition_enabled = True
        return result if isinstance(result, dict) else {"ok": False, "error": "inject_comm_loss_failed"}

    def get_mesh_network_status(self, task_id: int) -> Dict[str, Any]:
        worker = self._get_worker(task_id)
        if worker is None:
            return {
                "task_id": task_id,
                "mesh_mode": "decentralized",
                "active_nodes": 0,
                "active_links": 0,
                "avg_latency_ms": 0.0,
                "datalink_loss_count": 0,
                "auto_reposition_enabled": True,
            }
        env = worker.env
        runtime = worker.runtime
        active_nodes = 0
        active_links = 0
        latency_samples: List[float] = []
        datalink_loss_count = 0
        for uid in self._friendly_uids(runtime):
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            active_nodes += 1
            comm = getattr(sim, "comm_system", None)
            if comm is None:
                continue
            if not bool(getattr(comm, "is_active", True)) or bool(getattr(sim, "_comm_forced_down", False)):
                datalink_loss_count += 1
                continue
            datalink = getattr(comm, "datalink", None)
            if datalink is not None:
                active_links += 1
                latency = float(getattr(datalink, "effective_latency", 0.0) or 0.0)
                if latency > 0:
                    latency_samples.append(latency * 1000.0)
        avg_latency = sum(latency_samples) / len(latency_samples) if latency_samples else 0.0
        return {
            "task_id": task_id,
            "mesh_mode": "decentralized",
            "active_nodes": active_nodes,
            "active_links": max(0, active_links - 1),
            "avg_latency_ms": round(avg_latency, 1),
            "datalink_loss_count": datalink_loss_count,
            "auto_reposition_enabled": bool(runtime.auto_reposition_enabled),
        }

    def _get_detection_summary(self, worker: ClusterSimulationWorker) -> Dict[str, Any]:
        task_id = worker.runtime.task_id
        info = self.get_detection_info(task_id)
        return {
            "detected_count": int(info.get("detected_count", 0) or 0),
            "targets": [
                {
                    "target_id": target.get("target_id"),
                    "target_type": target.get("target_type"),
                    "confidence": target.get("confidence"),
                    "recognized": target.get("recognized"),
                }
                for target in info.get("targets", [])[:8]
            ],
        }

    def _apply_threat_avoidance(
        self,
        target: Dict[str, float],
        runtime: ClusterRuntimeState,
        operational_bbox: Optional[Dict[str, float]] = None,
    ) -> Dict[str, float]:
        if not self._runtime_uses_closed_loop_feedback(runtime):
            return target
        if not runtime.auto_avoid_threat_zones or not runtime.threat_zones:
            return target
        lat = float(target.get("lat", 0.0))
        lon = float(target.get("lon", 0.0))
        for zone in runtime.threat_zones:
            zone_lat = float(zone.get("lat", 0.0))
            zone_lon = float(zone.get("lon", 0.0))
            radius_m = float(zone.get("radius", 100.0))
            distance = self._meters_between_points(lat, lon, zone_lat, zone_lon)
            if distance >= radius_m * 0.85:
                continue
            bearing = self._bearing_deg(lat, lon, zone_lat, zone_lon)
            push_deg = max(0.01, radius_m / 111000.0)
            lat += push_deg * math.cos(math.radians(bearing + 180.0))
            lon += push_deg * math.sin(math.radians(bearing + 180.0))
        adjusted = {**target, "lat": lat, "lon": lon}
        if operational_bbox is not None and self._is_operational_bbox_valid(operational_bbox):
            lat, lon = self._pull_target_inward_from_edges(lat, lon, operational_bbox, inset_ratio=0.08)
            adjusted = {**adjusted, "lat": lat, "lon": lon}
        return adjusted

    def _build_agent_action(
        self,
        sim: Any,
        target: Dict[str, float],
        phase: str,
        engage_command: str,
        action_dim: int,
        runtime: ClusterRuntimeState,
        uid: str,
        *,
        formation_follow: bool = False,
        speed_reference: Any = None,
        cluster_speed_mps: Optional[float] = None,
    ) -> np.ndarray:
        bbox = runtime.operational_bbox
        near_boundary = False
        try:
            lon, lat, _ = [float(v) for v in sim.get_geodetic()]
            if self._is_operational_bbox_valid(bbox):
                near_boundary = not self._is_inside_bbox_with_inset(lat, lon, bbox, inset_ratio=0.08)
        except Exception:
            pass

        heading_error = self._heading_error_deg(sim, target)
        altitude_error = float(target.get("alt", 6500.0)) - float(sim.get_geodetic()[2])
        speed = float(np.linalg.norm(sim.get_velocity()))
        desired_speed = self._desired_speed_mps(sim, phase)
        if cluster_speed_mps is not None:
            desired_speed = float(cluster_speed_mps)
            if formation_follow:
                slot_err = float(getattr(sim, "_cluster_nav_slot_error_m", 0.0) or 0.0)
                if slot_err > 26.0:
                    desired_speed = min(desired_speed + min(5.0, slot_err * 0.03), desired_speed * 1.06)
        elif formation_follow and speed_reference is not None:
            try:
                leader_speed = float(np.linalg.norm(speed_reference.get_velocity()))
                if leader_speed >= 80.0:
                    desired_speed = leader_speed
            except Exception:
                pass
        speed_error = desired_speed - speed
        altitude_idx = 0 if altitude_error > 250.0 else 2 if altitude_error < -250.0 else 1
        if formation_follow:
            if heading_error < -6.0:
                heading_idx = 0
            elif heading_error < -1.0:
                heading_idx = 1
            elif heading_error > 6.0:
                heading_idx = 4
            elif heading_error > 1.0:
                heading_idx = 3
            else:
                heading_idx = 2
            velocity_idx = 0 if speed_error > 4.0 else 2 if speed_error < -4.0 else 1
            if cluster_speed_mps is not None and speed > float(cluster_speed_mps) + 6.0:
                velocity_idx = 2
            elif cluster_speed_mps is not None and speed > float(cluster_speed_mps) + 2.0:
                velocity_idx = 2 if speed_error < 2.0 else velocity_idx
            if abs(altitude_error) > 120.0:
                altitude_idx = 0 if altitude_error > 0 else 2
            else:
                altitude_idx = 1
        elif near_boundary:
            if heading_error < -4.0:
                heading_idx = 0
            elif heading_error > 4.0:
                heading_idx = 4
            else:
                heading_idx = 2
            velocity_idx = 0 if speed_error > 18.0 else 2 if speed_error < -18.0 else 1
        elif heading_error < -20.0:
            heading_idx = 0
            velocity_idx = 0 if speed_error > 18.0 else 2 if speed_error < -18.0 else 1
        elif heading_error < -6.0:
            heading_idx = 1
            velocity_idx = 0 if speed_error > 18.0 else 2 if speed_error < -18.0 else 1
        elif heading_error > 20.0:
            heading_idx = 4
            velocity_idx = 0 if speed_error > 18.0 else 2 if speed_error < -18.0 else 1
        elif heading_error > 6.0:
            heading_idx = 3
            velocity_idx = 0 if speed_error > 18.0 else 2 if speed_error < -18.0 else 1
        else:
            heading_idx = 2
            velocity_idx = 0 if speed_error > 18.0 else 2 if speed_error < -18.0 else 1
            if cluster_speed_mps is not None and speed > float(cluster_speed_mps) + 6.0:
                velocity_idx = 2
            elif cluster_speed_mps is not None and speed > float(cluster_speed_mps) + 2.0:
                velocity_idx = 2 if speed_error < 4.0 else velocity_idx
        shoot_flag = 0
        if phase == "engage":
            behavior = self._runtime_behavior(runtime)
            can_fire = not (
                (behavior.require_engage_approval and not runtime.engage_approved)
                or runtime.preset_mission_type == "search"
            )
            enemy = self._nearest_enemy_target_from_sim(sim) if can_fire else None
            if enemy is not None:
                distance = self._meters_between_points(
                    float(sim.get_geodetic()[1]),
                    float(sim.get_geodetic()[0]),
                    float(enemy["lat"]),
                    float(enemy["lon"]),
                )
                # Apply fire control constraints
                attack_angle = abs(heading_error)
                last_shoot = runtime.last_shoot_time.get(uid, -runtime.min_attack_interval)
                shoot_interval = runtime.current_step - last_shoot
                angle_ok = attack_angle <= runtime.max_attack_angle
                distance_ok = distance <= runtime.max_attack_distance
                interval_ok = shoot_interval >= runtime.min_attack_interval
                if engage_command == "track":
                    shoot_flag = 0
                elif engage_command == "encircle":
                    shoot_flag = 1 if (distance < 12000.0 and angle_ok and distance_ok and interval_ok) else 0
                else:
                    shoot_flag = 1 if (distance < 15000.0 and angle_ok and distance_ok and interval_ok) else 0
                if shoot_flag == 1:
                    runtime.last_shoot_time[uid] = runtime.current_step
                    runtime.last_strike_step = runtime.current_step
                    if self._runtime_behavior(runtime).require_engage_approval:
                        runtime.engage_approved = False

        # Hierarchical baseline: high-level [alt, hdg, spd, shoot] -> BaselineActor low-level control.
        # Mission-guidance fallback: neutral stick + mission_guidance override steers aircraft.
        use_high_level_action = (
            getattr(runtime, "uses_hierarchical_baseline", False)
            or action_dim < 5
        )
        if not use_high_level_action:
            stick_center = 20
            throttle_center = 20
            action = [stick_center, stick_center, stick_center, throttle_center, shoot_flag]
            while len(action) < action_dim:
                action.append(0)
            return np.asarray(action[:action_dim], dtype=np.int32)

        action = [altitude_idx, heading_idx, velocity_idx]
        if action_dim >= 4:
            action.append(shoot_flag)
        while len(action) < action_dim:
            action.append(0)
        return np.asarray(action[:action_dim], dtype=np.int32)

    def _all_friendly_home(self, worker: ClusterSimulationWorker) -> bool:
        """True when every alive friendly has reached its own birth/home point (sticky)."""
        env = worker.env
        runtime = worker.runtime
        alive = 0
        arrived = 0
        for uid in self._friendly_uids(runtime):
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            alive += 1
            uid_s = str(uid)
            if uid_s in runtime.rtb_arrived:
                arrived += 1
                continue
            home = runtime.home_positions.get(uid)
            if home is None:
                continue
            if self._is_close_to_target(sim, home, radius_m=280.0) or bool(
                getattr(sim, "_rtb_parked", False)
            ):
                self._park_sim_at_home(sim, home)
                with worker.lock:
                    runtime.rtb_arrived.add(uid_s)
                arrived += 1
        return alive > 0 and arrived == alive

    # Backward-compatible alias for older callers / tests.
    def _all_blue_home(self, worker: ClusterSimulationWorker) -> bool:
        return self._all_friendly_home(worker)

    def _rtb_progress_ratio(self, worker: ClusterSimulationWorker) -> float:
        env = worker.env
        runtime = worker.runtime
        alive = 0
        arrived = 0
        for uid in self._friendly_uids(runtime):
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            alive += 1
            if str(uid) in runtime.rtb_arrived:
                arrived += 1
                continue
            home = runtime.home_positions.get(uid)
            if home is not None and (
                bool(getattr(sim, "_rtb_parked", False))
                or self._is_close_to_target(sim, home, radius_m=280.0)
            ):
                arrived += 1
        if alive <= 0:
            return 0.0
        return float(arrived) / float(alive)

    def _nearest_enemy_target(self, env: MultipleCombatEnv, leader_uid: str) -> Optional[Dict[str, float]]:
        sim = env.agents.get(leader_uid)
        if sim is None:
            return None
        return self._nearest_enemy_target_from_sim(sim)

    def _nearest_enemy_target_from_sim(self, sim: Any) -> Optional[Dict[str, float]]:
        own_lon, own_lat, _ = sim.get_geodetic()
        nearest: Optional[Dict[str, float]] = None
        nearest_distance = math.inf
        for enemy in list(getattr(sim, "enemies", []) or []):
            if not getattr(enemy, "is_alive", True):
                continue
            lon, lat, alt = enemy.get_geodetic()
            distance = self._meters_between_points(float(own_lat), float(own_lon), float(lat), float(lon))
            if distance < nearest_distance:
                nearest_distance = distance
                nearest = {"lat": float(lat), "lon": float(lon), "alt": float(alt)}
        return nearest

    def _is_close_to_target(self, sim: Any, target: Dict[str, float], radius_m: float = 1800.0) -> bool:
        lon, lat, _ = sim.get_geodetic()
        distance = self._meters_between_points(float(lat), float(lon), float(target["lat"]), float(target["lon"]))
        return distance <= radius_m

    def _desired_heading_for_target(self, sim: Any, target: Dict[str, float]) -> float:
        lon, lat, _ = sim.get_geodetic()
        return self._bearing_deg(float(lat), float(lon), float(target["lat"]), float(target["lon"]))

    def _heading_error_deg(self, sim: Any, target: Dict[str, float]) -> float:
        desired = self._desired_heading_for_target(sim, target)
        heading = float(np.rad2deg(sim.get_rpy()[2]))
        return ((desired - heading + 540.0) % 360.0) - 180.0

    def _offset_target(self, leader_target: Dict[str, float], leader_heading_deg: float, offset: Tuple[float, float]) -> Dict[str, float]:
        rad = math.radians(leader_heading_deg)
        dx, dy = offset
        d_lon = dx * math.cos(rad) - dy * math.sin(rad)
        d_lat = dx * math.sin(rad) + dy * math.cos(rad)
        return {
            "lat": float(leader_target["lat"]) + d_lat,
            "lon": float(leader_target["lon"]) + d_lon,
            "alt": float(leader_target.get("alt", 6500.0)),
        }

    def _build_formation_offsets(self, count: int, formation_type: str) -> List[Tuple[float, float]]:
        if count <= 0:
            return []
        key = str(formation_type or "line").lower().replace("-", "_")
        spacing = _FORMATION_SPACING_DEG
        offsets: List[Tuple[float, float]] = [(0.0, 0.0)]
        if key in {"line", "line_abreast", "abreast", "spread"}:
            for idx in range(1, count):
                side = -1 if idx % 2 else 1
                rank = (idx + 1) // 2
                offsets.append((0.0, side * rank * spacing))
            return offsets
        if key in {"column", "line_astern", "astern", "trail"}:
            for idx in range(1, count):
                offsets.append((-idx * spacing, 0.0))
            return offsets
        if key == "diamond":
            diamond_slots = [
                (-spacing, -spacing),
                (-spacing, spacing),
                (-2.0 * spacing, 0.0),
            ]
            for idx in range(1, count):
                wing = idx - 1
                if wing < len(diamond_slots):
                    offsets.append(diamond_slots[wing])
                else:
                    extra = wing - 2
                    side = -1.0 if extra % 2 == 0 else 1.0
                    rank = extra // 2 + 2
                    offsets.append((-rank * spacing, side * spacing))
            return offsets
        if key in {"square", "box"}:
            for idx in range(1, count):
                row = idx // 2
                col = idx % 2
                offsets.append((-row * spacing, col * spacing))
            return offsets
        # Legacy wedge / combat_spread fallback.
        for idx in range(1, count):
            side = -1 if idx % 2 else 1
            rank = (idx + 1) // 2
            offsets.append((-rank * spacing, side * rank * spacing))
        return offsets

    def _normalize_model_name(self, aircraft_type: str) -> str:
        text = str(aircraft_type or "fighter").strip().lower()
        if text in {"fixed_wing", "fixedwing", "fixed-wing", "fighter", "f16"}:
            return "f16"
        if text in {"rotary_wing", "rotarywing", "rotary-wing", "helicopter", "helo", "ah1s"}:
            return "ah1s"
        return text or "f16"

    def _airframe_type_from_model(self, model: str) -> str:
        return "rotary_wing" if self._normalize_model_name(model) == "ah1s" else "fixed_wing"

    def _cluster_patrol_speed_fps(self, cluster_config: Any = None, *, model: Optional[str] = None) -> float:
        if model and self._is_rotary_model(model):
            return _ROTARY_INIT_SPEED_FPS
        try:
            return max(120.0, float(getattr(cluster_config, "cluster_patrol_speed_fps", _CLUSTER_PATROL_SPEED_FPS) or _CLUSTER_PATROL_SPEED_FPS))
        except (TypeError, ValueError):
            return _CLUSTER_PATROL_SPEED_FPS

    def _cluster_patrol_speed_mps(
        self,
        runtime: Optional[ClusterRuntimeState] = None,
        *,
        sim: Any = None,
    ) -> float:
        model = str(getattr(sim, "model", "") or "") if sim is not None else None
        fps = self._cluster_patrol_speed_fps(
            getattr(runtime, "cluster_config", None) if runtime is not None else None,
            model=model,
        )
        return fps * 0.3048

    def _default_init_speed_fps(self, model: str) -> float:
        """旋翼初始速度需低于固定翼，避免 JSBSim 初始化失败或失稳。"""
        if self._normalize_model_name(model) == "ah1s":
            return _ROTARY_INIT_SPEED_MPS * _MPS_TO_FPS
        return _FIXED_WING_INIT_SPEED_MPS * _MPS_TO_FPS

    def _desired_speed_mps(self, sim: Any, phase: str) -> float:
        original = getattr(sim, "_original_model", getattr(sim, "model", "f16"))
        if self._normalize_model_name(str(original)) == "ah1s":
            return 55.0 if phase != "rtb" else 45.0
        return 240.0 if phase != "rtb" else 210.0

    def _bearing_deg(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        d_lon = math.radians(lon2 - lon1)
        y = math.sin(d_lon) * math.cos(phi2)
        x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lon)
        bearing = math.degrees(math.atan2(y, x))
        return (bearing + 360.0) % 360.0

    def _meters_between_points(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        earth_radius = 6371000.0
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        d_phi = math.radians(lat2 - lat1)
        d_lambda = math.radians(lon2 - lon1)
        a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
        return 2.0 * earth_radius * math.atan2(math.sqrt(a), math.sqrt(max(1e-12, 1.0 - a)))

    def get_detection_info(self, task_id: int) -> Dict[str, Any]:
        """Get real detection info from JSBSim sensor system."""
        worker = self._get_worker(task_id)
        if worker is None:
            return self._fallback_detection_info(task_id)

        env = worker.env
        runtime = worker.runtime
        specs = self._detection_config_specs(runtime)
        base_response = {
            "task_id": task_id,
            "detection_enabled": bool(runtime.detection_enabled),
            "recognition_enabled": bool(runtime.recognition_enabled),
            "detection_range_m": specs["detection_range_m"],
            "detection_range_km": specs["detection_range_km"],
            "detection_capacity": specs["detection_capacity"],
            "position_error_spec": specs["position_error_spec"],
            "fine_position_error_spec": specs["fine_position_error_spec"],
            "velocity_error_spec": specs["velocity_error_spec"],
            "detected_count": 0,
            "targets": [],
        }
        if not runtime.detection_enabled:
            return base_response

        tracked_targets = self._collect_tracked_targets(env, runtime)
        if not tracked_targets:
            leader_uid = runtime.blue_uids[0] if runtime.blue_uids else None
            leader = env.agents.get(leader_uid) if leader_uid else None
            if leader is not None:
                enemy = self._nearest_enemy_target_from_sim(leader)
                if enemy is not None:
                    for red_uid in runtime.red_uids:
                        red_sim = env.agents.get(red_uid)
                        if red_sim is not None and getattr(red_sim, "is_alive", True):
                            tracked_targets.append(red_sim)
                            break

        targets = []
        for target in tracked_targets[: specs["detection_capacity"]]:
            try:
                target_id = getattr(target, "uid", str(id(target)))
                if hasattr(target, "get_geodetic"):
                    lon, lat, alt = target.get_geodetic()
                elif hasattr(target, "position"):
                    pos = target.position
                    lat = float(pos[1]) if len(pos) > 1 else 0.0
                    lon = float(pos[0]) if len(pos) > 0 else 0.0
                    alt = float(pos[2]) if len(pos) > 2 else 6500.0
                else:
                    continue

                if hasattr(target, "get_velocity"):
                    vel = target.get_velocity()
                    speed = float(np.linalg.norm(vel))
                    vx = float(vel[0]) if len(vel) > 0 else 0.0
                    vy = float(vel[1]) if len(vel) > 1 else 0.0
                elif hasattr(target, "velocity"):
                    vel = target.velocity
                    speed = float(np.linalg.norm(vel))
                    vx = float(vel[0]) if len(vel) > 0 else 0.0
                    vy = float(vel[1]) if len(vel) > 1 else 0.0
                else:
                    speed = 200.0
                    vx = 0.0
                    vy = 0.0

                errors = self._compute_measurement_errors(specs)
                target_type = "unknown"
                if hasattr(target, "aircraft_type"):
                    target_type = str(target.aircraft_type).lower()
                elif hasattr(target, "model"):
                    target_type = str(target.model).lower()

                confidence = round(random.uniform(0.72, 0.98), 2)
                recognized = runtime.recognition_enabled and confidence >= 0.75

                targets.append({
                    "target_id": target_id,
                    "position": {"lat": round(float(lat), 6), "lon": round(float(lon), 6), "alt": round(float(alt), 1)},
                    "velocity": {"vx": round(vx, 2), "vy": round(vy, 2), "speed": round(speed, 2)},
                    "position_error": errors["position_error"],
                    "fine_position_error": errors["fine_position_error"],
                    "velocity_error": errors["velocity_error"],
                    "target_type": target_type,
                    "confidence": confidence,
                    "recognized": recognized,
                })
            except Exception:
                logger.debug("Failed to process target for detection info", exc_info=True)
                continue

        base_response["detected_count"] = len(targets)
        base_response["targets"] = targets
        return base_response

    def _fallback_detection_info(self, task_id: int) -> Dict[str, Any]:
        """Fallback detection info when JSBSim is not available."""
        return {
            "task_id": task_id,
            "detection_enabled": True,
            "recognition_enabled": True,
            "detection_range_m": 10000.0,
            "detection_range_km": 10.0,
            "detection_capacity": 10,
            "position_error_spec": {"min": -1.0, "max": 1.0, "unit": "m"},
            "fine_position_error_spec": {"min": -0.5, "max": 0.5, "unit": "m"},
            "velocity_error_spec": {"min": -0.5, "max": 0.5, "unit": "m/s"},
            "detected_count": 0,
            "targets": [],
        }

    def get_sub_formations(self, task_id: int) -> List[Dict[str, Any]]:
        """Get real sub-formation info from JSBSim FormationManager."""
        worker = self._get_worker(task_id)
        if worker is None:
            return self._fallback_sub_formations(task_id)

        env = worker.env
        runtime = worker.runtime

        if not hasattr(env, 'formation_manager') or env.formation_manager is None:
            return self._fallback_sub_formations(task_id)

        sub_formations = [
            self._serialize_env_formation(formation_id, formation)
            for formation_id, formation in self._iter_friendly_formations(env, runtime)
        ]

        if not sub_formations:
            sub_formations = self._serialize_runtime_formations_plan(runtime)

        if not sub_formations:
            friendly_uids = self._friendly_uids(runtime)
            if friendly_uids:
                sub_formations.append({
                    'sub_id': self._default_formation_group_id(runtime),
                    'formation_type': runtime.formation_type,
                    'member_ids': list(friendly_uids),
                    'leader_id': friendly_uids[0],
                })

        return sub_formations

    def _fallback_sub_formations(self, task_id: int) -> List[Dict[str, Any]]:
        """Fallback sub-formations when JSBSim is not available."""
        worker = self._get_worker(task_id)
        if worker is None:
            return []
        with worker.lock:
            runtime = worker.runtime
            plan = self._serialize_runtime_formations_plan(runtime)
            if plan:
                return plan
            friendly_uids = self._friendly_uids(runtime)
            if not friendly_uids:
                return []
            return [{
                'sub_id': self._default_formation_group_id(runtime),
                'formation_type': runtime.formation_type,
                'member_ids': list(friendly_uids),
                'leader_id': friendly_uids[0],
            }]

    def split_formation(self, task_id: int, group_plan: List[Dict[str, Any]]) -> None:
        """Split formation in JSBSim FormationManager."""
        plan = []
        for group in group_plan:
            member_ids = list(group.get("member_ids") or [])
            leader_id = group.get("leader_id") or (member_ids[0] if member_ids else None)
            plan.append({
                "formation_id": group.get("sub_id") or group.get("formation_id"),
                "sub_id": group.get("sub_id"),
                "member_ids": member_ids,
                "leader_id": leader_id,
                "formation_type": group.get("formation_type", "wedge"),
            })
        self.apply_formations_plan(task_id, plan)

    def combine_formations(self, task_id: int, formation_type: str, leader_id: Optional[str] = None) -> None:
        """Combine all friendly sub-formations into a single formation."""
        worker = self._get_worker(task_id)
        if worker is None:
            return
        runtime = worker.runtime
        member_ids = self._friendly_uids(runtime)
        if not member_ids:
            return
        effective_leader = leader_id if leader_id in member_ids else member_ids[0]
        plan = [{
            "formation_id": self._default_formation_group_id(runtime),
            "member_ids": member_ids,
            "leader_id": effective_leader,
            "formation_type": FormationType.normalized_name(formation_type),
        }]
        self.apply_formations_plan(task_id, plan)
        with worker.lock:
            runtime.formation_type = FormationType.normalized_name(formation_type)

    def get_recognition_windows(self, task_id: int) -> List[Dict[str, Any]]:
        """Get recognition windows from JSBSim sensor fusion system."""
        worker = self._get_worker(task_id)
        if worker is None:
            return self._fallback_recognition_windows(task_id)

        runtime = worker.runtime
        if not runtime.recognition_enabled:
            return []

        info = self.get_detection_info(task_id)
        windows = []
        for window in runtime.bda_windows:
            windows.append(dict(window))
        for idx, target in enumerate(info.get("targets", [])):
            if not target.get("recognized"):
                continue
            if idx >= int(getattr(runtime.cluster_config, "recognition_window_max_count", 8) or 8):
                break
            target_id = str(target.get("target_id", f"target_{idx}"))
            windows.append({
                "window_id": f"rw_{task_id}_{idx}",
                "target_id": target_id,
                "target_type": target.get("target_type", "unknown"),
                "confidence": target.get("confidence", 0.0),
                "recognized": True,
                "position": target.get("position", {}),
                "video_feed_url": f"/api/v1/cluster/tasks/{task_id}/video/{target_id}",
                "thumbnail_url": f"/api/v1/cluster/tasks/{task_id}/thumbnail/{target_id}",
            })
        return windows

    def _fallback_recognition_windows(self, task_id: int) -> List[Dict[str, Any]]:
        """Fallback recognition windows when JSBSim is not available."""
        return []

    def apply_route_replan(self, task_id: int) -> bool:
        worker = self._get_worker(task_id)
        if worker is None:
            return False
        with worker.lock:
            pending = worker.runtime.route_replan_pending
            if not pending:
                return False
            proposed = pending.get("proposed_route") or []
        if not proposed:
            return False
        with worker.lock:
            worker.runtime.planned_route = list(proposed)
            worker.runtime.patrol_index = 0
            worker.runtime.route_replan_pending = None
            worker.runtime.route_replan_approved = False
            worker.runtime.uses_avoidance_planner = True
            for fid in worker.runtime.formation_patrol_index:
                worker.runtime.formation_patrol_index[fid] = 0
        self._publish_state(worker, force=True)
        return True

    def _blue_leader_ids(self, runtime: ClusterRuntimeState) -> set:
        """Leader ids for friendly gantt rows (name kept for callers)."""
        leaders: set = set()
        for group in runtime.formations_plan or []:
            leader_id = group.get("leader_id")
            if leader_id:
                leaders.add(str(leader_id))
        friendly = self._friendly_uids(runtime)
        if friendly:
            leaders.add(str(friendly[0]))
        return leaders

    def _resolve_aircraft_assignment(
        self,
        runtime: ClusterRuntimeState,
        uid: str,
        *,
        is_leader: bool,
        sim: Any = None,
    ) -> Tuple[str, str, str]:
        """Return (assignment_label, stage, stage_status) for one friendly aircraft."""
        if sim is not None and bool(getattr(sim, "_comm_loss_rtb", False)):
            return "通信中断返航", "rtb", "running"

        preset = str(runtime.preset_mission_type or "search").lower()
        phase = str(runtime.phase or "idle").lower()
        current_step = int(runtime.current_step or 0)

        if (
            runtime.coverage_rebalance_uid == uid
            and current_step <= int(runtime.coverage_rebalance_until_step or -1)
        ):
            return "漏扫补位", "gap_fill", "running"
        if (
            runtime.converge_uid == uid
            and runtime.converge_target
            and current_step <= int(runtime.converge_until_step or -1)
        ):
            return "目标复核", "target_verify", "running"

        strike_target = runtime.strike_assignments.get(uid)
        if preset == "track_strike" and strike_target:
            if phase == "engage":
                return f"打击 {strike_target}", "engage", "running"
            if phase in ("detect", "engage"):
                return f"追踪 {strike_target}", "track_target", "running"

        if phase == "takeoff":
            return "起飞并下达航线", "takeoff_with_route", "running"
        if phase == "rtb":
            return "返航", "rtb", "running"
        if phase == "completed":
            return "任务完成", "rtb", "done"
        if phase == "idle":
            return "等待", "wait", "pending"

        if preset == "search":
            if phase == "patrol":
                label = "带队区域搜索" if is_leader else "编队跟随搜索"
                return label, "area_search", "running"
            if phase == "detect":
                return "探测识别", "detect", "running"
        elif preset == "cluster_avoidance":
            if phase == "patrol":
                label = "带队追踪" if is_leader else "编队协同追踪"
                return label, "patrol", "running"
        elif preset == "track_strike":
            if phase == "patrol":
                label = "带队区域搜索" if is_leader else "编队跟随搜索"
                return label, "area_search", "running"
            if phase == "detect":
                if strike_target:
                    return f"追踪 {strike_target}", "track_target", "running"
                return "探测识别", "detect", "running"
            if phase == "engage":
                if strike_target:
                    return f"打击 {strike_target}", "engage", "running"
                return "待分配目标", "engage", "blocked"

        return "待命", "wait", "pending"

    def _estimate_aircraft_block_eta(
        self,
        worker: ClusterSimulationWorker,
        uid: str,
        stage: str,
        stage_status: str,
    ) -> Tuple[Optional[float], Optional[float]]:
        """Return (estimated_duration_s, eta_remaining_s) for the current gantt block."""
        if stage_status not in ("running", "blocked"):
            return None, None
        runtime = worker.runtime
        current_step = int(runtime.current_step or 0)
        dt = float(getattr(worker.env, "time_interval", 0.2) or 0.2)
        stage_key = str(stage or "").strip().lower()

        if (
            stage_key == "gap_fill"
            and runtime.coverage_rebalance_uid == uid
        ):
            until = int(runtime.coverage_rebalance_until_step or current_step)
            remaining = max(0.0, (until - current_step) * dt)
            planned = max(remaining, 120 * dt)
            return planned, remaining
        if (
            stage_key == "target_verify"
            and runtime.converge_uid == uid
            and runtime.converge_target
        ):
            until = int(runtime.converge_until_step or current_step)
            remaining = max(0.0, (until - current_step) * dt)
            planned = max(remaining, 180 * dt)
            return planned, remaining

        if (
            str(runtime.preset_mission_type or "").strip().lower() == "cluster_avoidance"
            and stage_key in {"patrol", "rtb"}
        ):
            return self._estimate_avoidance_route_eta(worker, uid, stage_key)

        preset = str(runtime.preset_mission_type or "").strip().lower()
        if preset in {"search", "track_strike"}:
            return self._estimate_search_strike_block_eta(worker, uid, stage_key)

        return None, None

    def _eta_cruise_speed_mps(
        self,
        runtime: ClusterRuntimeState,
        sim: Any = None,
        *,
        default_mps: float = 150.0,
    ) -> float:
        """Prefer live airspeed / patrol target over a conservative cruise default."""
        cfg = runtime.cluster_config
        configured = float(
            getattr(cfg, "search_cruise_speed_mps", None)
            or getattr(cfg, "avoidance_cruise_speed_mps", None)
            or 0.0
        )
        patrol = self._cluster_patrol_speed_mps(runtime, sim=sim)
        cruise = max(float(default_mps), patrol, configured if configured > 1.0 else 0.0)
        if sim is not None:
            try:
                actual = float(np.linalg.norm(sim.get_velocity()[:2]))
                if actual > 1.0:
                    cruise = max(cruise, actual)
            except Exception:
                pass
        return max(cruise, 1.0)

    def _estimate_search_strike_block_eta(
        self,
        worker: ClusterSimulationWorker,
        uid: str,
        stage_key: str,
    ) -> Tuple[Optional[float], Optional[float]]:
        """Realtime ETA for search / track-strike blocks from route / coverage / BDA."""
        runtime = worker.runtime
        sim = worker.env.agents.get(uid)
        cruise = self._eta_cruise_speed_mps(runtime, sim)
        dt = float(getattr(worker.env, "time_interval", 0.2) or 0.2)
        sim_time = float(runtime.current_step or 0) * dt
        preset = str(runtime.preset_mission_type or "").strip().lower()

        if stage_key == "rtb":
            return self._estimate_avoidance_route_eta(worker, uid, "rtb")

        if stage_key in {"gap_fill", "target_verify"}:
            return None, None

        if stage_key in {"area_search", "patrol", "search"}:
            path_planned: Optional[float] = None
            path_remaining: Optional[float] = None
            route = list(runtime.patrol_waypoints or [])
            if len(route) >= 2 and sim is not None:
                total_m = 0.0
                for i in range(len(route) - 1):
                    total_m += self._meters_between_points(
                        float(route[i]["lat"]), float(route[i]["lon"]),
                        float(route[i + 1]["lat"]), float(route[i + 1]["lon"]),
                    )
                idx = max(0, min(int(runtime.patrol_index or 0), len(route) - 1))
                remaining_m = 0.0
                try:
                    lon, lat, _ = [float(v) for v in sim.get_geodetic()]
                    remaining_m += self._meters_between_points(
                        lat, lon, float(route[idx]["lat"]), float(route[idx]["lon"]),
                    )
                except Exception:
                    pass
                for i in range(idx, len(route) - 1):
                    remaining_m += self._meters_between_points(
                        float(route[i]["lat"]), float(route[i]["lon"]),
                        float(route[i + 1]["lat"]), float(route[i + 1]["lon"]),
                    )
                if remaining_m > 1.0:
                    path_planned = max(total_m, remaining_m) / cruise
                    path_remaining = remaining_m / cruise

            cov_planned: Optional[float] = None
            cov_remaining: Optional[float] = None
            if runtime.coverage_grid and preset == "search":
                summary = coverage_summary(runtime.coverage_grid, target_ratio=0.85)
                ratio = float(summary.get("coverage_ratio") or 0.0)
                target = float(summary.get("target_ratio") or 0.85)
                if ratio >= target and sim_time >= 1.0:
                    return max(sim_time, 1.0), 0.0
                if ratio >= 0.03 and sim_time >= 1.0 and ratio < target:
                    rate = ratio / sim_time
                    if rate > 1e-9:
                        cov_planned = target / rate
                        cov_remaining = max(0.0, (target - ratio) / rate)

            # Search leaves patrol when coverage hits target, often long before
            # the full route is complete — take the nearer bound.
            if preset == "search" or stage_key in {"area_search", "search"}:
                if cov_remaining is not None and path_remaining is not None:
                    return (
                        min(float(cov_planned or cov_remaining), float(path_planned or path_remaining)),
                        min(float(cov_remaining), float(path_remaining)),
                    )
                if cov_remaining is not None:
                    return cov_planned, cov_remaining
                if path_remaining is not None:
                    return path_planned, path_remaining
                return None, None

            if path_remaining is not None:
                return path_planned, path_remaining
            if cov_remaining is not None:
                return cov_planned, cov_remaining
            return None, None

        if stage_key in {"detect", "track_target", "engage"}:
            target_id = runtime.strike_assignments.get(uid)
            if target_id and sim is not None:
                enemy = worker.env.agents.get(target_id)
                if enemy is not None and getattr(enemy, "is_alive", True):
                    try:
                        lon, lat, _ = [float(v) for v in sim.get_geodetic()]
                        elon, elat, _ = [float(v) for v in enemy.get_geodetic()]
                        rem = self._meters_between_points(lat, lon, elat, elon)
                        pad = 8.0 * cruise if stage_key == "engage" else 0.0
                        return (rem + pad) / cruise, (rem + pad) / cruise
                    except Exception:
                        pass
            if stage_key == "engage":
                destroyed = float(len(runtime.destroyed_red_ids or []))
                total = float(len(runtime.red_uids or []) or 0)
                if total > 0 and destroyed >= 0.03 * total and sim_time >= 1.0 and destroyed < total:
                    rate = destroyed / sim_time
                    if rate > 1e-9:
                        return total / rate, max(0.0, (total - destroyed) / rate)
            return None, None

        if stage_key == "takeoff_with_route" and sim is not None:
            try:
                _, _, alt = [float(v) for v in sim.get_geodetic()]
            except Exception:
                return None, None
            target_alt = 2500.0
            if alt >= target_alt:
                return max(sim_time, 1.0), 0.0
            rem = max(0.0, (target_alt - alt) / 20.0)
            return rem + max(sim_time, 0.0), rem

        return None, None

    def _estimate_avoidance_route_eta(
        self,
        worker: ClusterSimulationWorker,
        uid: str,
        stage_key: str,
    ) -> Tuple[Optional[float], Optional[float]]:
        """ETA from remaining polyline length / cruise speed; updates after replan."""
        runtime = worker.runtime
        sim = worker.env.agents.get(uid)
        cruise = self._eta_cruise_speed_mps(runtime, sim, default_mps=160.0)
        if stage_key == "rtb":
            home = None
            homes = getattr(runtime, "home_positions", None) or {}
            if isinstance(homes, dict):
                home = homes.get(uid)
            if not isinstance(home, dict):
                route = list(runtime.patrol_waypoints or [])
                home = route[0] if route else None
            if sim is None or not isinstance(home, dict):
                return None, None
            try:
                lon, lat, _ = [float(v) for v in sim.get_geodetic()]
            except Exception:
                return None, None
            remaining_m = self._meters_between_points(
                lat, lon, float(home.get("lat", lat)), float(home.get("lon", lon)),
            )
            return remaining_m / cruise, remaining_m / cruise

        route = list(self._active_route_waypoints(runtime, list(runtime.patrol_waypoints or [])))
        if len(route) < 2:
            return None, None
        total_m = 0.0
        for i in range(len(route) - 1):
            total_m += self._meters_between_points(
                float(route[i]["lat"]), float(route[i]["lon"]),
                float(route[i + 1]["lat"]), float(route[i + 1]["lon"]),
            )
        idx = max(0, min(int(runtime.patrol_index or 0), len(route) - 1))
        remaining_m = 0.0
        if sim is not None:
            try:
                lon, lat, _ = [float(v) for v in sim.get_geodetic()]
                remaining_m += self._meters_between_points(
                    lat, lon, float(route[idx]["lat"]), float(route[idx]["lon"]),
                )
            except Exception:
                pass
        for i in range(idx, len(route) - 1):
            remaining_m += self._meters_between_points(
                float(route[i]["lat"]), float(route[i]["lon"]),
                float(route[i + 1]["lat"]), float(route[i + 1]["lon"]),
            )
        if total_m <= 1.0:
            return None, None
        return total_m / cruise, max(0.0, remaining_m) / cruise

    def _build_aircraft_gantt_state(self, worker: ClusterSimulationWorker) -> List[Dict[str, Any]]:
        runtime = worker.runtime
        leaders = self._blue_leader_ids(runtime)
        rows: List[Dict[str, Any]] = []
        for uid in self._friendly_uids(runtime):
            sim = worker.env.agents.get(uid)
            if sim is not None and not getattr(sim, "is_alive", True):
                rows.append({
                    "aircraft_id": uid,
                    "role": "leader" if uid in leaders else "wingman",
                    "assignment": "已损失",
                    "stage": "wait",
                    "stage_status": "failed",
                    "target_id": runtime.strike_assignments.get(uid),
                })
                continue
            is_leader = uid in leaders
            assignment, stage, stage_status = self._resolve_aircraft_assignment(
                runtime, uid, is_leader=is_leader, sim=sim,
            )
            estimated_duration_s, eta_remaining_s = self._estimate_aircraft_block_eta(
                worker, uid, stage, stage_status,
            )
            row: Dict[str, Any] = {
                "aircraft_id": uid,
                "role": "leader" if is_leader else "wingman",
                "assignment": assignment,
                "stage": stage,
                "stage_status": stage_status,
                "target_id": runtime.strike_assignments.get(uid),
            }
            if sim is not None and bool(getattr(sim, "_comm_loss_rtb", False)):
                failed_stage = getattr(sim, "_comm_loss_failed_stage", None)
                if failed_stage:
                    row["failed_stage"] = str(failed_stage)
                row["comm_loss_rtb"] = True
            if estimated_duration_s is not None:
                row["estimated_duration_s"] = float(estimated_duration_s)
            if eta_remaining_s is not None:
                row["eta_remaining_s"] = float(eta_remaining_s)
            rows.append(row)
        return rows

    def _build_mission_progress(self, worker: ClusterSimulationWorker) -> Dict[str, Any]:
        runtime = worker.runtime
        preset = runtime.preset_mission_type
        progress: Dict[str, Any] = {"preset_type": preset}
        if preset == "search" and runtime.coverage_grid:
            search_summary = coverage_summary(runtime.coverage_grid, target_ratio=0.85)
            progress["search"] = search_summary
            friendly = self._friendly_uids(runtime)
            leader_uid = friendly[0] if friendly else None
            stage_key = "rtb" if runtime.phase in ("rtb", "completed") else "area_search"
            if leader_uid:
                planned, remaining = self._estimate_search_strike_block_eta(worker, leader_uid, stage_key)
                if planned is not None:
                    progress["search"]["estimated_duration_s"] = round(float(planned), 2)
                    progress["estimated_duration_s"] = round(float(planned), 2)
                if remaining is not None:
                    progress["search"]["eta_remaining_s"] = round(float(remaining), 2)
                    progress["eta_remaining_s"] = round(float(remaining), 2)
            if runtime.phase in ("rtb", "completed"):
                progress["rtb_progress"] = round(self._rtb_progress_ratio(worker), 4)
        if preset == "cluster_avoidance":
            route = runtime.planned_route or runtime.patrol_waypoints
            total = max(1, len(route) - 1)
            progress_ratio = round(min(1.0, runtime.patrol_index / total), 4)
            avoidance_progress: Dict[str, Any] = {
                "route_index": runtime.patrol_index,
                "route_total": len(route),
                "route_progress": progress_ratio,
            }
            friendly = self._friendly_uids(runtime)
            leader_uid = friendly[0] if friendly else None
            if leader_uid:
                planned, remaining = self._estimate_avoidance_route_eta(
                    worker, leader_uid, "rtb" if runtime.phase in ("rtb", "completed") else "patrol",
                )
                if planned is not None:
                    avoidance_progress["estimated_duration_s"] = round(float(planned), 2)
                if remaining is not None:
                    avoidance_progress["eta_remaining_s"] = round(float(remaining), 2)
            progress["avoidance"] = avoidance_progress
            if runtime.phase in ("rtb", "completed"):
                progress["rtb_progress"] = round(self._rtb_progress_ratio(worker), 4)
        if preset == "track_strike":
            alive_map = {}
            for uid in runtime.red_uids:
                sim = worker.env.agents.get(uid)
                alive_map[uid] = sim is not None and getattr(sim, "is_alive", True)
            progress["strike"] = strike_bda_summary(
                red_uids=runtime.red_uids,
                alive_by_uid=alive_map,
                destroyed_ids=runtime.destroyed_red_ids,
                restrike_pending=runtime.restrike_pending,
            )
            progress["strike"]["allocation_method"] = runtime.strike_allocation_method
            progress["strike"]["assignments"] = dict(runtime.strike_assignments)
            friendly = self._friendly_uids(runtime)
            leader_uid = friendly[0] if friendly else None
            if runtime.phase in ("rtb", "completed"):
                # JSBSim runner track-strike uses blue as ego for some configs; prefer blue home ratio.
                progress["rtb_progress"] = round(self._rtb_progress_ratio(worker), 4)
                stage_key = "rtb"
            elif runtime.phase == "engage":
                stage_key = "engage"
            elif runtime.phase == "detect":
                stage_key = "detect"
            else:
                stage_key = "area_search"
            if leader_uid:
                planned, remaining = self._estimate_search_strike_block_eta(worker, leader_uid, stage_key)
                if planned is not None:
                    progress["strike"]["estimated_duration_s"] = round(float(planned), 2)
                    progress["estimated_duration_s"] = round(float(planned), 2)
                if remaining is not None:
                    progress["strike"]["eta_remaining_s"] = round(float(remaining), 2)
                    progress["eta_remaining_s"] = round(float(remaining), 2)
        if runtime.comm_shared_tracks:
            progress["comm_fusion"] = pool_fusion_summary(runtime.comm_shared_tracks)
        return progress

    def _search_coverage_sensor_params(self, sim: Any, runtime: ClusterRuntimeState) -> Tuple[float, float]:
        specs = self._detection_config_specs(runtime)
        range_m = float(specs["detection_range_m"])
        azimuth_fov = 120.0
        ss = getattr(sim, "sensor_system", None)
        if ss is not None:
            radar = getattr(ss, "radar", None)
            if radar is not None:
                radar_config = getattr(radar, "config", None) or getattr(radar, "_config", None)
                azimuth_fov = float(getattr(radar_config, "azimuth_fov", azimuth_fov) or azimuth_fov)
        return range_m, azimuth_fov

    def _update_search_coverage(self, worker: ClusterSimulationWorker) -> None:
        with worker.lock:
            runtime = worker.runtime
            grid = runtime.coverage_grid
            if runtime.preset_mission_type != "search" or not grid:
                return
            phase = runtime.phase
            current_step = runtime.current_step
        if "last_positions" not in grid:
            grid["last_positions"] = {}
        last_positions: Dict[str, Tuple[float, float]] = grid["last_positions"]
        env = worker.env
        for uid in runtime.red_uids:
            sim = env.agents.get(uid)
            if sim is None or not getattr(sim, "is_alive", True):
                continue
            try:
                lon, lat, _ = [float(v) for v in sim.get_geodetic()]
                heading_deg = float(np.rad2deg(sim.get_rpy()[2])) % 360.0
                range_m, azimuth_fov = self._search_coverage_sensor_params(sim, runtime)
                range_m = effective_search_scan_range_m(grid, range_m)
            except Exception:
                continue
            prev = last_positions.get(uid)
            if prev is not None:
                mark_coverage_along_segment(
                    grid,
                    prev[0],
                    prev[1],
                    lat,
                    lon,
                    heading_deg=heading_deg,
                    range_m=range_m,
                    azimuth_fov_deg=azimuth_fov,
                    sample_spacing_m=max(40.0, min(120.0, range_m * 0.35)),
                )
            else:
                mark_coverage_sensor_sector(
                    grid,
                    lat,
                    lon,
                    heading_deg=heading_deg,
                    range_m=range_m,
                    azimuth_fov_deg=azimuth_fov,
                )
                mark_coverage_at_point(grid, lat, lon, radius_cells=1)
            last_positions[uid] = (lat, lon)
        behavior = self._runtime_behavior(runtime)
        ratio = coverage_summary(grid)["coverage_ratio"]
        with worker.lock:
            if (
                behavior.allow_coverage_rebalance
                and ratio < 0.85
                and current_step >= runtime.coverage_rebalance_until_step
                and runtime.converge_until_step < current_step
            ):
                gap = uncovered_cell_center(grid)
                if gap is not None:
                    rebalance_uid = self._pick_converge_agent(worker, gap["lat"], gap["lon"])
                    runtime.coverage_rebalance_uid = rebalance_uid
                    runtime.converge_target = dict(gap)
                    runtime.coverage_rebalance_until_step = current_step + 120
            if (
                behavior.allow_runtime_feedback
                and phase == "patrol"
                and ratio >= 0.85
            ):
                runtime.phase = "detect"

    def _update_strike_bda(self, worker: ClusterSimulationWorker) -> None:
        with worker.lock:
            runtime = worker.runtime
            if runtime.preset_mission_type != "track_strike":
                return
            phase = runtime.phase
            current_step = runtime.current_step
        env = worker.env
        alive_map: Dict[str, bool] = {}
        for uid in runtime.red_uids:
            sim = env.agents.get(uid)
            alive_map[uid] = sim is not None and getattr(sim, "is_alive", True)
        alive_count = sum(1 for alive in alive_map.values() if alive)
        behavior = self._runtime_behavior(runtime)
        with worker.lock:
            if alive_count < runtime.last_red_alive_count:
                for uid in runtime.red_uids:
                    if not alive_map.get(uid, False) and uid not in runtime.destroyed_red_ids:
                        runtime.destroyed_red_ids.append(uid)
                        sim = worker.env.agents.get(uid)
                        pos = {"lat": 0.0, "lon": 0.0, "alt": 6500.0}
                        if sim is not None:
                            try:
                                lon, lat, alt = [float(v) for v in sim.get_geodetic()]
                                pos = {"lat": lat, "lon": lon, "alt": alt}
                            except Exception:
                                pass
                        self._append_bda_window(runtime, uid, pos)
            runtime.last_red_alive_count = alive_count
            if phase != "engage":
                return
            if alive_count == 0 and runtime.red_uids:
                runtime.restrike_pending = False
                runtime.phase = "rtb"
                runtime.engage_approved = False
                return
            if (
                behavior.require_engage_approval
                and runtime.last_strike_step >= 0
                and current_step - runtime.last_strike_step >= runtime.min_attack_interval
                and alive_count > 0
                and not runtime.engage_approved
            ):
                runtime.restrike_pending = True
            elif behavior.allow_auto_restrike:
                runtime.restrike_pending = False
                runtime.engage_approved = True

    def approve_route_replan(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            pending = worker.runtime.route_replan_pending
            if not pending:
                worker.runtime.route_replan_approved = True
                return
            proposed = list(pending.get("proposed_route") or [])
        if proposed:
            with worker.lock:
                worker.runtime.planned_route = proposed
                worker.runtime.patrol_index = 0
                worker.runtime.uses_avoidance_planner = True
                worker.runtime.route_replan_pending = None
                worker.runtime.route_replan_approved = False
                for fid in worker.runtime.formation_patrol_index:
                    worker.runtime.formation_patrol_index[fid] = 0
            self._publish_state(worker, force=True)
        else:
            with worker.lock:
                worker.runtime.route_replan_approved = True

    def clear_route_replan_pending(self, task_id: int) -> None:
        worker = self._get_worker(task_id)
        if worker is None:
            return
        with worker.lock:
            worker.runtime.route_replan_pending = None
            worker.runtime.route_replan_approved = False

    def _pick_converge_agent(self, worker: ClusterSimulationWorker, lat: float, lon: float) -> str:
        env = worker.env
        runtime = worker.runtime
        candidates = [uid for uid in runtime.blue_uids[1:] or runtime.blue_uids if env.agents.get(uid)]
        if not candidates:
            return runtime.blue_uids[0]
        best_uid = candidates[0]
        best_dist = float("inf")
        for uid in candidates:
            sim = env.agents.get(uid)
            if sim is None:
                continue
            try:
                slon, slat, _ = [float(v) for v in sim.get_geodetic()]
                dist = self._meters_between_points(slat, slon, lat, lon)
                if dist < best_dist:
                    best_dist = dist
                    best_uid = uid
            except Exception:
                continue
        return best_uid

    def _leader_in_threat_zone(self, worker: ClusterSimulationWorker) -> bool:
        runtime = worker.runtime
        if not runtime.threat_zones:
            return False
        leader_uid = runtime.blue_uids[0] if runtime.blue_uids else None
        if leader_uid is None:
            return False
        sim = worker.env.agents.get(leader_uid)
        if sim is None:
            return False
        try:
            lon, lat, _ = [float(v) for v in sim.get_geodetic()]
        except Exception:
            return False
        for zone in runtime.threat_zones:
            zone_lat = float(zone.get("lat", 0.0))
            zone_lon = float(zone.get("lon", 0.0))
            radius_m = float(zone.get("radius", 100.0))
            if self._meters_between_points(lat, lon, zone_lat, zone_lon) < radius_m * 0.75:
                return True
        return False

    def _replan_avoidance_route(self, worker: ClusterSimulationWorker) -> None:
        runtime = worker.runtime
        if runtime.preset_mission_type != "cluster_avoidance":
            return
        proposed = self._initialize_planned_route(
            worker.env,
            runtime.patrol_waypoints,
            runtime.operational_bbox,
            runtime.threat_zones,
            runtime.preset_mission_type,
        )
        if not proposed:
            return
        with worker.lock:
            runtime.planned_route = proposed
            runtime.patrol_index = 0
            runtime.uses_avoidance_planner = True
            for fid in runtime.formation_patrol_index:
                runtime.formation_patrol_index[fid] = 0

    def _clear_converge_if_arrived(self, worker: ClusterSimulationWorker) -> None:
        with worker.lock:
            runtime = worker.runtime
            converge_uid = runtime.converge_uid
            converge_target = runtime.converge_target
            if not converge_uid or not converge_target:
                return
        sim = worker.env.agents.get(converge_uid)
        if sim is None or not getattr(sim, "is_alive", True):
            with worker.lock:
                runtime.converge_uid = None
                runtime.converge_target = None
                runtime.coverage_rebalance_uid = None
            return
        if self._is_close_to_target(sim, converge_target, radius_m=450.0):
            with worker.lock:
                runtime.converge_uid = None
                runtime.converge_target = None
                if runtime.coverage_rebalance_uid == converge_uid:
                    runtime.coverage_rebalance_uid = None

    def _apply_decision_mode_behaviors(self, worker: ClusterSimulationWorker) -> None:
        with worker.lock:
            runtime = worker.runtime
            preset = runtime.preset_mission_type
            phase = runtime.phase
            task_id = runtime.task_id
            current_step = runtime.current_step
        behavior = self._runtime_behavior(runtime)

        self._clear_converge_if_arrived(worker)

        if runtime.preset_mission_type == "track_strike":
            self._update_strike_bda(worker)
            self._refresh_strike_assignments(worker)

        if behavior.allow_target_converge and preset == "search" and phase in ("patrol", "detect"):
            info = self.get_detection_info(task_id)
            count = int(info.get("detected_count", 0) or 0)
            with worker.lock:
                prev_count = runtime.last_detected_count
            if count > prev_count and count > 0:
                targets = info.get("targets") or []
                if targets:
                    pos = (targets[0].get("position") or {})
                    lat = pos.get("lat")
                    lon = pos.get("lon")
                    if lat is not None and lon is not None:
                        converge_uid = self._pick_converge_agent(worker, float(lat), float(lon))
                        with worker.lock:
                            runtime.converge_uid = converge_uid
                            runtime.converge_target = {
                                "lat": float(lat),
                                "lon": float(lon),
                                "alt": 6500.0,
                            }
                            runtime.converge_until_step = current_step + 180
            with worker.lock:
                runtime.last_detected_count = count

        if behavior.allow_dynamic_replan and preset == "cluster_avoidance" and phase == "patrol":
            if not self._leader_in_threat_zone(worker):
                return
            if behavior.decision_mode == "human_in_loop":
                proposed = self._initialize_planned_route(
                    worker.env,
                    runtime.patrol_waypoints,
                    runtime.operational_bbox,
                    runtime.threat_zones,
                    preset,
                )
                with worker.lock:
                    if proposed and not runtime.route_replan_pending:
                        runtime.route_replan_pending = {
                            "action": "route_replan",
                            "reason": "leader_entered_threat_zone",
                            "proposed_route": proposed,
                        }
                    if runtime.route_replan_approved and runtime.route_replan_pending:
                        runtime.planned_route = list(
                            runtime.route_replan_pending.get("proposed_route") or proposed
                        )
                        runtime.patrol_index = 0
                        runtime.uses_avoidance_planner = True
                        runtime.route_replan_pending = None
                        runtime.route_replan_approved = False
                        for fid in runtime.formation_patrol_index:
                            runtime.formation_patrol_index[fid] = 0
            else:
                self._replan_avoidance_route(worker)

    def auto_reposition(self, task_id: int) -> None:
        """Auto reposition based on threat assessment and path replanning."""
        worker = self._get_worker(task_id)
        if worker is None:
            return
        
        env = worker.env
        runtime = worker.runtime
        leader_uid = runtime.blue_uids[0] if runtime.blue_uids else None
        if leader_uid is None:
            return
        
        sim = env.agents.get(leader_uid)
        if sim is None:
            return
        
        with worker.lock:
            # Get threat assessment if available
            threat_level = 0
            if hasattr(sim, 'threat_assessment') and sim.threat_assessment is not None:
                try:
                    # Get overall threat level
                    threat_level = getattr(sim.threat_assessment, 'overall_threat_level', 0)
                except Exception:
                    pass
            
            # If threat level is high, replan patrol waypoints
            if threat_level >= 3:  # High threat threshold
                # Replan patrol waypoints to avoid threats
                new_waypoints = self._replan_patrol_waypoints(worker, threat_level)
                if new_waypoints:
                    runtime.patrol_waypoints = new_waypoints
                    runtime.patrol_index = 0
                    
                    # Sync to JSBSim formation path planner if available
                    if hasattr(env, 'formation_manager') and env.formation_manager is not None:
                        for formation_id, formation in self._iter_friendly_formations(env, runtime):
                            if hasattr(formation, 'path_planner') and formation.path_planner is not None:
                                try:
                                    formation.path_planner.replan_path(new_waypoints)
                                except Exception:
                                    logger.debug("Failed to replan formation path", exc_info=True)
    
    def _replan_patrol_waypoints(self, worker: ClusterSimulationWorker, threat_level: int) -> List[Dict[str, float]]:
        """Replan patrol waypoints based on threat level."""
        env = worker.env
        runtime = worker.runtime
        
        if not runtime.patrol_waypoints:
            return []
        
        # Simple replanning: shift waypoints away from center based on threat level
        new_waypoints = []
        bbox_center_lon = env.center_lon
        bbox_center_lat = env.center_lat
        
        # Shift factor increases with threat level
        shift_factor = 0.01 * threat_level  # 0.01 degrees per threat level
        
        for wp in runtime.patrol_waypoints:
            lat = float(wp.get('lat', bbox_center_lat))
            lon = float(wp.get('lon', bbox_center_lon))
            
            # Shift away from center
            if lat > bbox_center_lat:
                lat += shift_factor
            else:
                lat -= shift_factor
            
            if lon > bbox_center_lon:
                lon += shift_factor
            else:
                lon -= shift_factor
            
            new_waypoints.append({
                'lat': round(lat, 6),
                'lon': round(lon, 6),
            })

        return self._normalize_patrol_waypoints_inset(new_waypoints, runtime.operational_bbox)
