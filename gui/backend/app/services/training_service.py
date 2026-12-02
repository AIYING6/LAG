"""
训练服务
"""
import subprocess
import os
import re
import json
import sys
import yaml
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any, List, Set, Tuple

from fastapi import HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from sqlalchemy import func
from loguru import logger

from app.models.training import TrainingTask, TrainingEpisode, TrainingEpisodeResult, Checkpoint
from app.models.tactic_stats import TacticStat
from app.schemas.training import (
    TaskCreate, TaskStats, LogEntry, CheckpointDetail, RuntimeStatus,
    EvalRenderRequest, EvalRenderStatus, TacticsStatsResponse, BattleStatsResponse,
)
from app.core.config import settings
from app.api.v1.websocket import (
    broadcast_training_progress,
    broadcast_training_status,
    broadcast_training_log,
    broadcast_global_training_update,
    broadcast_sync,
)


class TrainingService:
    """训练任务服务，负责任务生命周期、进程与渲染管理。"""
    
    _running_tasks: Dict[int, subprocess.Popen] = {}
    _direct_render_task_id_seed: int = -1

    # Extract episode id from checkpoint filename patterns
    _CHECKPOINT_EP_PATTERNS = (
        re.compile(r"(?:ep|episode|checkpoint|actor|critic|policy|model)[_-]?(\d+)", re.IGNORECASE),
        re.compile(r"[_-](\d+)$", re.IGNORECASE),
        re.compile(r"(\d+)$", re.IGNORECASE),
    )
    _RADAR_GUIDED_MISSILE_MODELS: Set[str] = {
        "AIM-7M",
        "AIM-7F",
        "PL-11",
        "AIM-120A",
        "AIM-120C",
        "AIM-120D",
        "PL-12",
        "PL-15",
    }
    _SUPPORTED_ALGORITHMS: Set[str] = {"ppo", "mappo", "sac", "td3", "masac", "matd3"}
    _ENV_SCENARIO_OWNER_KEYS: Set[str] = {
        "enable_sensor_system",
        "enable_situation_awareness",
        "enable_command_decision",
        "enable_tactics_module",
        "use_formation_rewards",
        "enable_shapley_analysis",
    }
    _ENV_ADVANCED_OVERRIDE_KEYS: Set[str] = {
        "enable_sensor_system",
        "enable_situation_awareness",
        "enable_command_decision",
        "enable_tactics_module",
        "use_formation_rewards",
        "enable_shapley_analysis",
        "use_sensor_obs",
        "sensor_fusion_enabled",
        "radar_detection_range",
        "use_situation_obs",
        "system_configs_file",
        "enable_auto_command_execution",
        "enable_task_formation_policy",
        "enable_tactic_discovery",
        "use_custom_tactics",
        "force_switch_on_threat",
        "enable_battlefield_assessment",
        "tactics_mode",
        "tactics_config",
        "tactics_fixed",
        "tactics_recommend_top_k",
        "tactic_switch_cooldown",
        "tactics_update_interval",
        "custom_tactics_db",
        "use_tactical_obs",
        "use_formation_obs",
        "use_comm_obs",
        "FormationKeepingReward_scale",
        "LeadershipReward_scale",
        "CoordinatedAttackReward_scale",
        "CommunicationReward_scale",
        "shapley_num_samples",
        "shapley_obs_dim",
        "shapley_batch_size",
        "shapley_use_running_baseline",
        "shapley_max_history",
        "shapley_value_source",
        "use_mission_obs",
        "enable_mission_guidance",
        "enable_path_planning",
        "use_path_obs",
    }
    
    def __init__(self, db: Session):
        self.db = db

    @classmethod
    def _next_render_stream_task_id(cls) -> int:
        next_id = cls._direct_render_task_id_seed
        cls._direct_render_task_id_seed -= 1
        return next_id

    @classmethod
    def _next_direct_render_task_id(cls) -> int:
        return cls._next_render_stream_task_id()
    
    def create_task(self, user_id: int, task_in: TaskCreate) -> TrainingTask:
        """创建训练任务。"""
        algorithm_name = str(task_in.algorithm or "").strip().lower() or "ppo"
        task_config = task_in.config if isinstance(task_in.config, dict) else {}
        self._validate_algorithm_task_compatibility(algorithm_name, task_config)

        task = TrainingTask(
            name=task_in.name,
            description=task_in.description,
            algorithm=algorithm_name,
            scenario_id=task_in.scenario_id,
            config=task_in.config,
            total_episodes=task_in.total_episodes,
            user_id=user_id,
            status="pending",
        )
        
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)
        
        logger.info(f"\u521b\u5efa\u8bad\u7ec3\u4efb\u52a1: {task.id} - {task.name}")
        return task
    
    def start_task(
        self, 
        task_id: int, 
        user_id: int,
        background_tasks: BackgroundTasks
    ) -> TrainingTask:
        """启动训练任务并准备后台运行。"""
        task = self._get_task(task_id, user_id)
        
        if task.status == "running":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="\u4efb\u52a1\u5df2\u5728\u8fd0\u884c\u4e2d",
            )
        
        if task.status == "completed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="\u4efb\u52a1\u5df2\u5b8c\u6210\uff0c\u8bf7\u521b\u5efa\u65b0\u4efb\u52a1",
            )


        self._validate_task_config_preconditions(task)
        
        old_episode_count = self.db.query(TrainingEpisode).filter(
            TrainingEpisode.task_id == task_id
        ).delete(synchronize_session=False)
        if old_episode_count > 0:
            logger.info(f"\u4efb\u52a1 {task_id} \u91cd\u542f\u6e05\u7406\uff1a\u5220\u9664 {old_episode_count} \u6761\u65e7 episode \u8bb0\u5f55")

        old_episode_result_count = self.db.query(TrainingEpisodeResult).filter(
            TrainingEpisodeResult.task_id == task_id
        ).delete(synchronize_session=False)
        if old_episode_result_count > 0:
            logger.info(
                f"\u4efb\u52a1 {task_id} \u91cd\u542f\u6e05\u7406\uff1a\u5220\u9664 {old_episode_result_count} \u6761\u65e7 episode result \u8bb0\u5f55"
            )


        old_checkpoints = (
            self.db.query(Checkpoint)
            .filter(Checkpoint.task_id == task_id)
            .all()
        )
        removed_checkpoint_files = 0
        for cp in old_checkpoints:
            try:
                cp_path = Path(cp.file_path)
                if cp_path.exists() and cp_path.is_file():
                    cp_path.unlink()
                    removed_checkpoint_files += 1
            except Exception as e:
                logger.warning(f"\u5220\u9664\u65e7 checkpoint \u6587\u4ef6\u5931\u8d25 (task {task_id}, path={cp.file_path}): {e}")

        old_checkpoint_count = len(old_checkpoints)
        if old_checkpoint_count > 0:
            self.db.query(Checkpoint).filter(
                Checkpoint.task_id == task_id
            ).delete(synchronize_session=False)
            logger.info(
                f"\u4efb\u52a1 {task_id} \u91cd\u542f\u6e05\u7406\uff1a\u5220\u9664 {old_checkpoint_count} \u6761 checkpoint \u8bb0\u5f55\uff0c"
                f"\u5220\u9664 {removed_checkpoint_files} \u4e2a checkpoint \u6587\u4ef6"
            )


        removed_render_states = 0
        for rid, state in list(self._render_tasks.items()):
            if state.get("task_id") == task_id:
                self._render_tasks.pop(rid, None)
                removed_render_states += 1
        if removed_render_states > 0:
            logger.info(f"\u4efb\u52a1 {task_id} \u91cd\u542f\u6e05\u7406\uff1a\u5220\u9664 {removed_render_states} \u6761\u6e32\u67d3\u72b6\u6001")


        log_path = self._get_log_path(task_id)
        if log_path.exists():
            try:
                log_path.unlink()
                logger.info(f"\u4efb\u52a1 {task_id} \u91cd\u542f\u6e05\u7406\uff1a\u5220\u9664\u65e7\u65e5\u5fd7\u6587\u4ef6 {log_path}")
            except Exception as e:
                logger.warning(f"\u6e05\u7406\u65e7\u65e5\u5fd7\u6587\u4ef6\u5931\u8d25: {e}")


        task.status = "starting"
        task.started_at = datetime.utcnow()
        task.finished_at = None
        task.error_message = None
        task.current_episode = 0
        task.progress_percent = 0.0
        task.best_reward = None
        task.avg_reward = None
        task.win_rate = None
        task.checkpoint_path = None
        task.process_id = None
        
        self.db.commit()
        self.db.refresh(task)
        
        
        background_tasks.add_task(self._run_training, task_id)
        
        
        broadcast_sync(broadcast_training_status(task_id, "starting", user_id))
        broadcast_sync(broadcast_global_training_update(task_id, {"status": "starting"}))
        
        logger.info(f"\u542f\u52a8\u8bad\u7ec3\u4efb\u52a1: {task_id}")
        return task

    @classmethod
    def _is_radar_guided_missile_model(cls, model: Optional[str]) -> bool:
        if not model:
            return False
        return str(model).strip().upper() in cls._RADAR_GUIDED_MISSILE_MODELS

    def _load_scenario_config_from_yaml(self, scenario_name: str) -> Optional[Dict[str, Any]]:
        if not scenario_name:
            return None

        scenario_rel_path = str(scenario_name).strip().replace("\\", "/")
        if not scenario_rel_path:
            return None
        if not scenario_rel_path.lower().endswith(".yaml"):
            scenario_rel_path = f"{scenario_rel_path}.yaml"

        scenario_root = settings.PROJECT_ROOT / "envs" / "JSBSim" / "configs"
        scenario_path = scenario_root / scenario_rel_path

        try:
            scenario_path.resolve().relative_to(scenario_root.resolve())
        except ValueError:
            logger.warning(f"\u573a\u666f\u8def\u5f84\u8d8a\u754c\uff0c\u8df3\u8fc7\u96f7\u8fbe\u6821\u9a8c: {scenario_path}")
            return None

        if not scenario_path.exists():
            return None

        try:
            with open(scenario_path, "r", encoding="utf-8") as f:
                loaded = yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning(f"\u8bfb\u53d6\u573a\u666f\u914d\u7f6e\u5931\u8d25\uff0c\u8df3\u8fc7\u96f7\u8fbe\u6821\u9a8c: path={scenario_path}, error={e}")
            return None

        if not isinstance(loaded, dict):
            return None
        return loaded

    def _resolve_scenario_config_for_task(self, task: TrainingTask) -> Dict[str, Any]:
        task_config = task.config if isinstance(task.config, dict) else {}
        env_overrides = self._extract_env_config_overrides(task_config)
        scenario_config: Dict[str, Any] = {}


        aircraft_configs_inline = task_config.get("aircraft_configs")
        if isinstance(aircraft_configs_inline, dict):
            scenario_config = dict(task_config)
        else:
            scenario_name = str(task_config.get("scenario_name") or "").strip()
            loaded = self._load_scenario_config_from_yaml(scenario_name)
            if isinstance(loaded, dict):
                scenario_config = loaded

        if env_overrides:
            merged = dict(scenario_config)
            merged.update(env_overrides)
            return merged

        return scenario_config

    @classmethod
    def _extract_env_config_overrides(cls, task_config: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(task_config, dict):
            return {}

        overrides: Dict[str, Any] = {}

        explicit = task_config.get("env_config_overrides")
        if isinstance(explicit, dict):
            for k, v in explicit.items():
                key = str(k)
                if v is None:
                    continue
                if key not in cls._ENV_ADVANCED_OVERRIDE_KEYS:
                    continue
                overrides[key] = v

        advanced_override_enabled = bool(task_config.get("enable_advanced_features_override", False))
        for key in cls._ENV_SCENARIO_OWNER_KEYS:
            if key in task_config:
                value = task_config.get(key)
                if value is not None:
                    overrides[key] = value

        if not advanced_override_enabled:
            return overrides

        for key in cls._ENV_ADVANCED_OVERRIDE_KEYS - cls._ENV_SCENARIO_OWNER_KEYS:
            if key in task_config:
                value = task_config.get(key)
                if value is not None:
                    overrides[key] = value
        return overrides

    @staticmethod
    def _count_aircraft_missiles(aircraft_cfg: Dict[str, Any]) -> int:
        missile_loadout = aircraft_cfg.get("missile_loadout")
        if isinstance(missile_loadout, list):
            return max(0, len(missile_loadout))

        missile_raw = aircraft_cfg.get("missile", 0)
        try:
            missile_count = int(float(missile_raw))
        except (TypeError, ValueError):
            missile_count = 0
        return max(0, missile_count)

    def _validate_task_config_preconditions(self, task: TrainingTask) -> None:
        task_config = task.config if isinstance(task.config, dict) else {}
        self._validate_algorithm_task_compatibility(task.algorithm, task_config)

        scenario_config = self._resolve_scenario_config_for_task(task)
        if not scenario_config:
            return

        self._validate_missile_task_has_missiles(scenario_config)
        self._validate_radar_missile_sensor_requirement(scenario_config)

    def _validate_missile_task_has_missiles(self, scenario_config: Dict[str, Any]) -> None:
        task_name = str(scenario_config.get("task") or "").strip().lower()
        is_missile_task = ("shoot" in task_name) or ("dodge" in task_name) or ("missile" in task_name)
        if not is_missile_task:
            return

        aircraft_configs = scenario_config.get("aircraft_configs")
        if not isinstance(aircraft_configs, dict) or not aircraft_configs:
            return

        total_missiles = 0
        for aircraft_cfg in aircraft_configs.values():
            if not isinstance(aircraft_cfg, dict):
                continue
            total_missiles += self._count_aircraft_missiles(aircraft_cfg)

        if total_missiles <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Scenario task '{task_name or 'unknown'}' is missile-related, "
                    "but total missile count is 0. Configure missile loadout before starting training."
                ),
            )
    def _validate_radar_missile_sensor_requirement(self, scenario_config: Dict[str, Any]) -> None:
        if not scenario_config:
            return

        sensor_enabled = bool(scenario_config.get("enable_sensor_system", False))
        if sensor_enabled:
            return

        aircraft_configs = scenario_config.get("aircraft_configs")
        if not isinstance(aircraft_configs, dict) or not aircraft_configs:
            return

        default_missile_model = str(scenario_config.get("default_missile_model") or "").strip()
        radar_guided_models: Set[str] = set()

        for aircraft_cfg in aircraft_configs.values():
            if not isinstance(aircraft_cfg, dict):
                continue

            missile_loadout = aircraft_cfg.get("missile_loadout")
            if isinstance(missile_loadout, list):
                for model in missile_loadout:
                    model_str = str(model).strip()
                    if self._is_radar_guided_missile_model(model_str):
                        radar_guided_models.add(model_str.upper())

            missile_count = self._count_aircraft_missiles(aircraft_cfg)
            if missile_count <= 0:
                continue

            missile_model = str(
                aircraft_cfg.get("missile_type")
                or default_missile_model
                or ""
            ).strip()
            if self._is_radar_guided_missile_model(missile_model):
                radar_guided_models.add(missile_model.upper())

        if radar_guided_models:
            models_text = ", ".join(sorted(radar_guided_models))
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "\u573a\u666f\u5305\u542b\u96f7\u8fbe\u5236\u5bfc\u5bfc\u5f39 "
                    f"({models_text})\uff0c\u4f46 enable_sensor_system \u672a\u5f00\u542f\u3002"
                    "\u8bf7\u5148\u5728\u573a\u666f/\u4efb\u52a1\u914d\u7f6e\u4e2d\u5f00\u542f\u4f20\u611f\u5668\u7cfb\u7edf\uff0c\u518d\u542f\u52a8\u8bad\u7ec3\u3002"
                ),
            )

    @staticmethod
    def _summarize_scenario_shape(scenario_config: Dict[str, Any], scenario_name: str) -> Dict[str, Any]:
        config = scenario_config if isinstance(scenario_config, dict) else {}
        env_name = str(
            config.get("env_name")
            or TrainingService._infer_env_name_from_scenario(scenario_name)
            or ""
        ).strip()
        aircraft_configs = config.get("aircraft_configs")
        blue_count = 0
        red_count = 0
        total_count = 0

        if isinstance(aircraft_configs, dict):
            for aircraft_cfg in aircraft_configs.values():
                if not isinstance(aircraft_cfg, dict):
                    continue
                total_count += 1
                color = str(aircraft_cfg.get("color") or "").strip().lower()
                if color == "blue":
                    blue_count += 1
                elif color == "red":
                    red_count += 1

        return {
            "env_name": env_name or None,
            "blue_count": blue_count,
            "red_count": red_count,
            "total_count": total_count,
        }

    def _load_required_scenario_config(self, scenario_name: str) -> Dict[str, Any]:
        normalized_scenario_name = self._normalize_scenario_name(scenario_name)
        scenario_config = self._load_scenario_config_from_yaml(normalized_scenario_name)
        if scenario_config:
            return scenario_config
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"\u8bc4\u4f30\u573a\u666f\u4e0d\u5b58\u5728\u6216\u65e0\u6cd5\u8bfb\u53d6: {normalized_scenario_name}",
        )

    def _validate_render_scenario_compatibility(
        self,
        *,
        algorithm: str,
        source_task_config: Dict[str, Any],
        source_scenario_config: Optional[Dict[str, Any]],
        target_scenario_name: str,
    ) -> None:
        normalized_target_scenario = self._normalize_scenario_name(target_scenario_name)
        if not normalized_target_scenario:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="\u8bf7\u5148\u9009\u62e9\u8bc4\u4f30\u573a\u666f",
            )

        target_scenario_config = self._load_required_scenario_config(normalized_target_scenario)

        algorithm_task_config = dict(source_task_config or {})
        algorithm_task_config["scenario_name"] = normalized_target_scenario
        algorithm_task_config.pop("env_name", None)
        self._validate_algorithm_task_compatibility(algorithm, algorithm_task_config)
        self._validate_missile_task_has_missiles(target_scenario_config)
        self._validate_radar_missile_sensor_requirement(target_scenario_config)

        if not source_scenario_config:
            return

        source_scenario_name = self._normalize_scenario_name(
            (source_task_config or {}).get("scenario_name")
        )
        source_summary = self._summarize_scenario_shape(source_scenario_config, source_scenario_name)
        target_summary = self._summarize_scenario_shape(target_scenario_config, normalized_target_scenario)

        source_env = source_summary.get("env_name")
        target_env = target_summary.get("env_name")
        if source_env and target_env and source_env != target_env:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "\u8bc4\u4f30\u6a21\u578b\u4e0e\u573a\u666f\u914d\u7f6e\u4e0d\u5339\u914d\uff1a"
                    f"\u6a21\u578b\u6765\u6e90\u4e3a {source_env}\uff0c"
                    f"\u5f53\u524d\u8bc4\u4f30\u573a\u666f\u4e3a {target_env}\u3002"
                ),
            )

        source_total = int(source_summary.get("total_count") or 0)
        target_total = int(target_summary.get("total_count") or 0)
        source_blue = int(source_summary.get("blue_count") or 0)
        target_blue = int(target_summary.get("blue_count") or 0)
        source_red = int(source_summary.get("red_count") or 0)
        target_red = int(target_summary.get("red_count") or 0)

        same_total = source_total > 0 and target_total > 0 and source_total == target_total
        side_counts_available = (
            source_blue + source_red == source_total
            and target_blue + target_red == target_total
        )
        same_side_counts = (
            side_counts_available
            and source_blue == target_blue
            and source_red == target_red
        )
        topology_matches = same_total and (same_side_counts if side_counts_available else True)
        if source_total > 0 and target_total > 0 and not topology_matches:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "\u8bc4\u4f30\u6a21\u578b\u4e0e\u573a\u666f\u5175\u529b\u89c4\u6a21\u4e0d\u5339\u914d\uff1a"
                    f"\u6a21\u578b\u6765\u6e90\u573a\u666f\u4e3a {source_blue} \u84dd / {source_red} \u7ea2\uff0c"
                    f"\u5f53\u524d\u8bc4\u4f30\u573a\u666f\u4e3a {target_blue} \u84dd / {target_red} \u7ea2\u3002"
                ),
            )

    def _ensure_no_active_render(self, user_id: int, scope: str, task_id: Optional[int] = None) -> None:
        for state in self._render_tasks.values():
            if state.get("user_id") != user_id:
                continue
            if state.get("scope") != scope:
                continue
            if state.get("status") not in {"pending", "running"}:
                continue
            if scope == "task" and state.get("task_id") != task_id:
                continue
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="\u5f53\u524d\u5df2\u6709\u8fdb\u884c\u4e2d\u7684\u8bc4\u4f30\u6e32\u67d3\uff0c\u8bf7\u7b49\u5f85\u5176\u5b8c\u6210\u540e\u518d\u6b21\u542f\u52a8\u3002",
            )
    
    def stop_task(self, task_id: int, user_id: Optional[int] = None) -> TrainingTask:
        """停止训练任务。"""
        if user_id:
            task = self._get_task(task_id, user_id)
        else:
            task = self.db.query(TrainingTask).filter(TrainingTask.id == task_id).first()
        
        if not task:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="\u4efb\u52a1\u4e0d\u5b58\u5728",
            )
        
        if task.status not in ("running", "paused", "starting"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="\u4efb\u52a1\u672a\u5728\u8fd0\u884c\u4e2d",
            )
        
        
        self._terminate_process(task_id)
        
        
        task.status = "cancelled"
        task.finished_at = datetime.utcnow()
        
        self.db.commit()
        self.db.refresh(task)
        
        
        effective_user_id = user_id or task.user_id
        broadcast_sync(broadcast_training_status(task_id, "cancelled", effective_user_id))
        broadcast_sync(broadcast_global_training_update(task_id, {"status": "cancelled"}))
        
        logger.info(f"\u505c\u6b62\u8bad\u7ec3\u4efb\u52a1: {task_id}")
        return task
    
    def pause_task(self, task_id: int, user_id: int) -> TrainingTask:
        """暂停训练任务。"""
        task = self._get_task(task_id, user_id)
        
        if task.status != "running":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="\u53ea\u80fd\u6682\u505c\u8fd0\u884c\u4e2d\u7684\u4efb\u52a1"
            )
        
        
        paused_ok = False
        if task_id in self._running_tasks:
            process = self._running_tasks[task_id]
            if process.poll() is None:
                try:
                    import psutil
                    parent = psutil.Process(process.pid)
                    for child in parent.children(recursive=True):
                        child.suspend()
                    parent.suspend()
                    paused_ok = True
                except Exception as e:
                    logger.warning(f"psutil \u6682\u505c\u8fdb\u7a0b\u5931\u8d25 (task {task_id}): {e}")
        
        task.status = "paused"
        self.db.commit()
        self.db.refresh(task)
        
        
        broadcast_sync(broadcast_training_status(task_id, "paused", user_id))
        
        logger.info(f"\u6682\u505c\u8bad\u7ec3\u4efb\u52a1: {task_id}, \u8fdb\u7a0b\u5b9e\u9645\u6682\u505c: {paused_ok}")
        return task
    
    def resume_task(
        self, 
        task_id: int, 
        user_id: int,
        background_tasks: BackgroundTasks
    ) -> TrainingTask:
        """恢复已暂停的训练任务。"""
        task = self._get_task(task_id, user_id)
        
        if task.status != "paused":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="\u53ea\u80fd\u6062\u590d\u5df2\u6682\u505c\u7684\u4efb\u52a1"
            )
        
        task.status = "running"
        self.db.commit()
        self.db.refresh(task)
        
        
        resumed_by_psutil = False
        if task_id in self._running_tasks:
            process = self._running_tasks[task_id]
            if process.poll() is None:
                try:
                    import psutil
                    parent = psutil.Process(process.pid)
                    parent.resume()
                    for child in parent.children(recursive=True):
                        child.resume()
                    resumed_by_psutil = True
                except Exception as e:
                    logger.warning(f"psutil \u6062\u590d\u8fdb\u7a0b\u5931\u8d25 (task {task_id}): {e}")
        
        
        if not resumed_by_psutil:
            background_tasks.add_task(self._run_training, task_id, resume=True)
        
        
        broadcast_sync(broadcast_training_status(task_id, "running", user_id))
        
        logger.info(f"\u6062\u590d\u8bad\u7ec3\u4efb\u52a1: {task_id}, psutil\u6062\u590d: {resumed_by_psutil}")
        return task
    
    def get_task_stats(self, task_id: int, user_id: int) -> TaskStats:
        """获取任务统计信息。"""
        task = self._get_task(task_id, user_id)
        
        
        episode_stats = self.db.query(
            func.count(TrainingEpisode.id).label("total_episodes"),
            func.avg(TrainingEpisode.reward).label("avg_reward"),
            func.max(TrainingEpisode.reward).label("max_reward"),
            func.min(TrainingEpisode.reward).label("min_reward"),
            func.avg(TrainingEpisode.length).label("avg_length"),
        ).filter(TrainingEpisode.task_id == task_id).first()
        
        
        win_count = self.db.query(func.count(TrainingEpisode.id)).filter(
            TrainingEpisode.task_id == task_id,
            TrainingEpisode.win == True
        ).scalar() or 0
        
        total_count = episode_stats.total_episodes or 0
        win_rate = (win_count / total_count * 100) if total_count > 0 else 0
        
        
        recent_episodes = self.db.query(TrainingEpisode).filter(
            TrainingEpisode.task_id == task_id
        ).order_by(TrainingEpisode.episode_num.desc()).limit(100).all()
        
        reward_history = [
            {"episode": ep.episode_num, "reward": ep.reward}
            for ep in reversed(recent_episodes)
        ]
        
        return TaskStats(
            task_id=task_id,
            total_episodes=total_count,
            completed_episodes=task.current_episode,
            avg_reward=episode_stats.avg_reward or 0,
            max_reward=episode_stats.max_reward or 0,
            min_reward=episode_stats.min_reward or 0,
            win_rate=win_rate,
            avg_episode_length=episode_stats.avg_length or 0,
            reward_history=reward_history,
        )
    
    # ================================================================
    # ================================================================

    def get_training_logs(self, task_id: int, user_id: int, limit: int = 200) -> List[LogEntry]:
        """获取训练日志并解析为结构化条目。"""
        task = self._get_task(task_id, user_id)


        task_name = task.name or f"task_{task_id}"
        config = task.config if isinstance(task.config, dict) else {}
        scenario_name = str(config.get("scenario_name") or "").strip()
        algorithm_name = str(task.algorithm or config.get("algorithm_name") or "").strip()
        env_name = str(config.get("env_name") or self._infer_env_name_from_scenario(scenario_name) or "").strip()
        result_roots = [
            settings.PROJECT_ROOT / "scripts" / "results",
            settings.PROJECT_ROOT / "results",
        ]
        env_candidates = self._dedup_non_empty([env_name, "JSBSim", "SingleControl", "SingleCombat", "MultipleCombat"])

        log_candidates = [
            self._get_log_path(task_id),                                               # web/logs/task_{id}.log
            settings.LOGS_DIR / f"task_{task_id}.log", 
        ]
        for root in result_roots:
            log_candidates.extend([
                root / task_name / "logs" / "train.log",
                root / task_name / "train.log",
            ])
            if scenario_name and algorithm_name:
                for env in env_candidates:
                    run_base = root / env / scenario_name / algorithm_name / task_name
                    log_candidates.extend([
                        run_base / "logs" / "train.log",
                        run_base / "train.log",
                    ])

        log_file = None
        for candidate in log_candidates:
            if candidate.exists() and candidate.stat().st_size > 0:
                log_file = candidate
                break

        if not log_file:
            status_msg = "\u7b49\u5f85\u8bad\u7ec3\u542f\u52a8..." if task.status == "pending" else \
                         "\u8bad\u7ec3\u8fd0\u884c\u4e2d\uff0c\u7b49\u5f85\u65e5\u5fd7\u8f93\u51fa..." if task.status == "running" else \
                         "\u8bad\u7ec3\u5df2\u7ed3\u675f\uff0c\u4f46\u672a\u627e\u5230\u65e5\u5fd7\u6587\u4ef6\u3002" if task.status in ("completed", "failed", "cancelled") else \
                         "\u6682\u65e0\u65e5\u5fd7\u3002"
            return [LogEntry(
                id=0,
                timestamp=datetime.utcnow().isoformat(),
                level="info",
                message=f"[\u7cfb\u7edf] {status_msg} (\u641c\u7d22\u8def\u5f84: {self._get_log_path(task_id)})",
            )]

        entries: List[LogEntry] = []
        try:
            with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()


            recent_lines = lines[-limit:] if len(lines) > limit else lines

            for idx, line in enumerate(recent_lines):
                line = line.rstrip("\n\r")
                if not line:
                    continue
                line = self._repair_mojibake_text(line)


                level = "info"
                timestamp = ""
                message = line

                m = re.match(
                    r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:[.,]\d+)?)\s*\|\s*(\w+)\s*\|\s*(.*)",
                    line,
                )
                if m:
                    timestamp = m.group(1)
                    level = m.group(2).lower()
                    message = m.group(3)
                else:
                    m2 = re.match(r"\[(.+?)\]\s*\[(\w+)\]\s*(.*)", line)
                    if m2:
                        timestamp = m2.group(1)
                        level = m2.group(2).lower()
                        message = m2.group(3)

                if level not in ("info", "warning", "error", "debug"):
                    level = "info"

                entries.append(LogEntry(
                    id=len(lines) - limit + idx if limit < len(lines) else idx,
                    timestamp=timestamp or datetime.utcnow().isoformat(),
                    level=level,
                    message=message,
                ))
        except Exception as e:
            logger.warning(f"\u8bfb\u53d6\u8bad\u7ec3\u65e5\u5fd7\u5931\u8d25 (task {task_id}): {e}")

        return entries

    def get_task_runtime_status(self, task_id: int, user_id: int) -> RuntimeStatus:
        """获取训练任务实时运行状态。"""
        task = self._get_task(task_id, user_id)

        running = False
        pid = task.process_id
        resource_usage: Dict[str, Any] = {}
        elapsed_time: Optional[str] = None


        if task.status == "running" and pid:
            try:
                import psutil
                if psutil.pid_exists(pid):
                    proc = psutil.Process(pid)
                    running = True
                    resource_usage = {
                        "cpu_percent": proc.cpu_percent(interval=0.1),
                        "memory_percent": round(proc.memory_percent(), 2),
                        "memory_mb": round(proc.memory_info().rss / 1024 / 1024, 1),
                    }
                    # GPU (best effort)
                    try:
                        import pynvml
                        pynvml.nvmlInit()
                        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
                        util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                        mem_info = pynvml.nvmlDeviceGetMemoryInfo(handle)
                        resource_usage["gpu_percent"] = util.gpu
                        resource_usage["gpu_memory_percent"] = round(mem_info.used / mem_info.total * 100, 2)
                        pynvml.nvmlShutdown()
                    except Exception:
                        pass
            except Exception:
                pass
        elif task.status == "running" and task_id in self._running_tasks:
            proc_obj = self._running_tasks[task_id]
            if proc_obj.poll() is None:
                running = True


        if task.started_at:
            end = task.finished_at or datetime.utcnow()
            diff = (end - task.started_at).total_seconds()
            hours = int(diff // 3600)
            minutes = int((diff % 3600) // 60)
            elapsed_time = f"{hours}h {minutes}m"

        return RuntimeStatus(
            task_id=task_id,
            running=running,
            pid=pid,
            elapsed_time=elapsed_time,
            resource_usage=resource_usage if resource_usage else None,
        )

    def scan_checkpoints(self, task_id: int, user_id: int) -> List[CheckpointDetail]:
        """Scan .pt files in output directories and sync them to checkpoint records."""
        task = self._get_task(task_id, user_id)

        search_dirs, require_name_filter = self._build_checkpoint_search_dirs(task, task_id)
        task_name = (task.name or "").strip().lower()
        task_id_tag = f"task_{task_id}".lower()

        found_files: List[Path] = []
        seen_paths: Set[str] = set()
        for directory in search_dirs:
            if not directory.exists():
                continue
            for pt_file in directory.rglob("*.pt"):
                normalized = self._normalize_checkpoint_path(pt_file)
                if normalized in seen_paths:
                    continue
                if require_name_filter:
                    path_text = str(pt_file).lower()
                    if task_name not in path_text and task_id_tag not in path_text:
                        continue
                seen_paths.add(normalized)
                found_files.append(pt_file)


        existing_checkpoints = (
            self.db.query(Checkpoint)
            .filter(Checkpoint.task_id == task_id)
            .all()
        )
        existing_by_path = {
            self._normalize_checkpoint_path(cp.file_path): cp
            for cp in existing_checkpoints
        }


        episode_nums: Set[int] = set()
        for pt_file in found_files:
            episode = self._extract_checkpoint_episode(pt_file.stem)
            if episode > 0:
                episode_nums.add(episode)
        episode_metrics: Dict[int, Dict[str, Any]] = {}
        if episode_nums:
            rows = (
                self.db.query(TrainingEpisode.episode_num, TrainingEpisode.reward, TrainingEpisode.win)
                .filter(
                    TrainingEpisode.task_id == task_id,
                    TrainingEpisode.episode_num.in_(episode_nums)
                )
                .all()
            )
            for ep_num, reward, win in rows:
                episode_metrics[int(ep_num)] = {
                    "reward": reward,
                    "win_rate": (1.0 if win else 0.0) if win is not None else None,
                }

        def _normalize_rate(v: Optional[float]) -> Optional[float]:
            if v is None:
                return None
            if v > 1:
                return max(0.0, min(1.0, v / 100.0))
            return max(0.0, min(1.0, v))

        new_count = 0
        updated_count = 0
        for pt_file in found_files:
            resolved_path = str(pt_file.resolve())
            normalized = self._normalize_checkpoint_path(resolved_path)
            stem_lower = pt_file.stem.lower()

            episode_num = self._extract_checkpoint_episode(pt_file.stem)
            if episode_num <= 0 and ("latest" in stem_lower or "best" in stem_lower) and (task.current_episode or 0) > 0:
                episode_num = task.current_episode

            reward: Optional[float] = None
            win_rate: Optional[float] = None
            if episode_num in episode_metrics:
                reward = episode_metrics[episode_num]["reward"]
                win_rate = episode_metrics[episode_num]["win_rate"]
            elif "best" in stem_lower:
                reward = task.best_reward
            if win_rate is None and ("latest" in stem_lower or "best" in stem_lower):
                win_rate = _normalize_rate(task.win_rate)

            existing = existing_by_path.get(normalized)
            if existing:
                changed = False
                if not existing.name and pt_file.stem:
                    existing.name = pt_file.stem
                    changed = True
                if existing.episode <= 0 and episode_num > 0:
                    existing.episode = episode_num
                    changed = True
                if existing.reward is None and reward is not None:
                    existing.reward = reward
                    changed = True
                if existing.win_rate is None and win_rate is not None:
                    existing.win_rate = win_rate
                    changed = True
                if not existing.is_best and "best" in stem_lower:
                    existing.is_best = True
                    changed = True
                if changed:
                    updated_count += 1
                continue

            cp = Checkpoint(
                task_id=task_id,
                name=pt_file.stem,
                file_path=resolved_path,
                episode=max(0, episode_num),
                reward=reward,
                win_rate=win_rate,
                is_best="best" in stem_lower,
            )
            self.db.add(cp)
            new_count += 1

        if new_count > 0 or updated_count > 0:
            self.db.commit()
            logger.info(f"\u4efb\u52a1 {task_id} \u626b\u63cf\u68c0\u67e5\u70b9\u5b8c\u6210: new={new_count}, updated={updated_count}")

        return self.get_checkpoints(task_id, user_id)

    def get_checkpoints(self, task_id: int, user_id: int) -> List[CheckpointDetail]:
        """Get all checkpoints for a task (including file size)."""
        self._get_task(task_id, user_id) 

        checkpoints = (
            self.db.query(Checkpoint)
            .filter(Checkpoint.task_id == task_id)
            .order_by(Checkpoint.episode.desc(), Checkpoint.created_at.desc(), Checkpoint.id.desc())
            .all()
        )

        result: List[CheckpointDetail] = []
        for cp in checkpoints:
            size_str = None
            try:
                p = Path(cp.file_path)
                if p.exists():
                    sz = p.stat().st_size
                    if sz >= 1024 * 1024:
                        size_str = f"{sz / 1024 / 1024:.1f} MB"
                    else:
                        size_str = f"{sz / 1024:.1f} KB"
            except Exception:
                pass

            result.append(CheckpointDetail(
                id=cp.id,
                task_id=cp.task_id,
                name=cp.name,
                file_path=cp.file_path,
                episode=cp.episode,
                reward=cp.reward,
                win_rate=cp.win_rate,
                is_best=cp.is_best,
                size=size_str,
                created_at=cp.created_at,
            ))

        return result

    @staticmethod
    def _dedup_non_empty(values: List[str]) -> List[str]:
        result: List[str] = []
        seen: Set[str] = set()
        for value in values:
            if not value:
                continue
            if value in seen:
                continue
            seen.add(value)
            result.append(value)
        return result

    @staticmethod
    def _infer_env_name_from_scenario(scenario_name: str) -> Optional[str]:
        if not scenario_name:
            return None
        top = scenario_name.split("/")[0]
        if top == "1":
            return "SingleControl"
        if top == "1v1":
            return "SingleCombat"
        return "MultipleCombat"

    @staticmethod
    def _normalize_scenario_name(scenario_name: Optional[str]) -> str:
        normalized = str(scenario_name or "").strip().replace("\\", "/")
        if normalized.lower().endswith(".yaml"):
            normalized = normalized[:-5]
        return normalized

    def _validate_algorithm_task_compatibility(self, algorithm: Optional[str], config: Optional[Dict[str, Any]]) -> None:
        algo = str(algorithm or "").strip().lower()
        if not algo:
            return

        if algo not in self._SUPPORTED_ALGORITHMS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"\u4e0d\u652f\u6301\u7684\u7b97\u6cd5: {algo}\u3002\u652f\u6301: {', '.join(sorted(self._SUPPORTED_ALGORITHMS))}",
            )

        task_config = config if isinstance(config, dict) else {}
        scenario_name = self._normalize_scenario_name(task_config.get("scenario_name"))
        env_name_raw = str(task_config.get("env_name") or "").strip()
        env_name_map = {
            "singlecontrol": "SingleControl",
            "singlecombat": "SingleCombat",
            "multiplecombat": "MultipleCombat",
            "jsbsim": "JSBSim",
        }
        env_name = env_name_map.get(env_name_raw.lower(), env_name_raw)
        if not env_name or env_name == "JSBSim":
            inferred = self._infer_env_name_from_scenario(scenario_name)
            if inferred:
                env_name = inferred

        if env_name == "MultipleCombat" and algo in {"ppo", "sac", "td3"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="MultipleCombat \u4ec5\u652f\u6301 mappo / masac / matd3\uff0c\u8bf7\u66f4\u6362\u7b97\u6cd5\u3002",
            )

        if env_name in {"SingleControl", "SingleCombat"} and algo in {"mappo", "masac", "matd3"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="SingleControl/SingleCombat \u4ec5\u652f\u6301 ppo / sac / td3\uff0c\u8bf7\u66f4\u6362\u7b97\u6cd5\u3002",
            )

        if algo in {"sac", "td3"}:
            use_recurrent = task_config.get("use_recurrent_policy")
            recurrent_enabled = True if use_recurrent is None else bool(use_recurrent)
            use_per = bool(task_config.get("use_per", False))
            use_n_step = bool(task_config.get("use_n_step", False))
            if recurrent_enabled and (use_per or use_n_step):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="SAC/TD3 \u5728\u542f\u7528 RNN \u65f6\u4e0d\u652f\u6301\u540c\u65f6\u5f00\u542f PER \u6216 N-step\u3002",
                )

        if algo in {"masac", "matd3"}:
            use_per = bool(task_config.get("use_per", False))
            use_n_step = bool(task_config.get("use_n_step", False))
            if use_per or use_n_step:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="MASAC/MATD3 \u5f53\u524d\u4e0d\u652f\u6301 PER \u6216 N-step\u3002",
                )

    @staticmethod
    def _normalize_checkpoint_path(path_like: Any) -> str:
        path = Path(str(path_like))
        try:
            return str(path.resolve()).lower()
        except Exception:
            return str(path.absolute()).lower()

    @staticmethod
    def _flatten_logged_config(raw_config: Dict[str, Any]) -> Dict[str, Any]:
        flat_config: Dict[str, Any] = {}
        for key, value in (raw_config or {}).items():
            if isinstance(value, dict) and "value" in value:
                flat_config[str(key)] = value.get("value")
            else:
                flat_config[str(key)] = value
        return flat_config

    def _load_render_config_from_checkpoint_path(self, checkpoint_path: str) -> Dict[str, Any]:
        cp_path = Path(str(checkpoint_path))
        start_dir = cp_path if cp_path.is_dir() else cp_path.parent

        candidate_dirs: List[Path] = []
        for current_dir in [start_dir, *list(start_dir.parents)[:6]]:
            if current_dir not in candidate_dirs:
                candidate_dirs.append(current_dir)

        candidate_files: List[Path] = []
        for directory in candidate_dirs:
            for candidate in (
                directory / "files" / "config.yaml",
                directory / "files" / "config.yml",
                directory / "config.yaml",
                directory / "config.yml",
            ):
                if candidate not in candidate_files:
                    candidate_files.append(candidate)

        for config_path in candidate_files:
            if not config_path.exists() or not config_path.is_file():
                continue
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    loaded = yaml.safe_load(f) or {}
            except Exception as e:
                logger.warning(f"Failed to load render config from {config_path}: {e}")
                continue

            if not isinstance(loaded, dict):
                continue

            flat_config = self._flatten_logged_config(loaded)
            for path_key in ("system_configs_file", "system_config_file", "system_configs_path"):
                path_value = flat_config.get(path_key)
                if not isinstance(path_value, str) or not path_value.strip():
                    continue
                candidate_path = Path(path_value)
                if candidate_path.is_absolute():
                    continue
                flat_config[path_key] = str((config_path.parent / candidate_path).resolve())
            return flat_config

        return {}

    def _infer_algorithm_from_checkpoint_path(self, checkpoint_path: str) -> Optional[str]:
        path_text = str(checkpoint_path).replace("\\", "/").lower()
        for part in reversed([segment for segment in path_text.split("/") if segment]):
            if part in self._SUPPORTED_ALGORITHMS:
                return part
        return None

    def _get_user_checkpoint(self, checkpoint_id: int, user_id: int) -> Checkpoint:
        checkpoint = (
            self.db.query(Checkpoint)
            .join(TrainingTask, Checkpoint.task_id == TrainingTask.id)
            .filter(
                Checkpoint.id == checkpoint_id,
                TrainingTask.user_id == user_id,
            )
            .first()
        )
        if not checkpoint:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="检查点不存在",
            )
        return checkpoint

    def _find_task_for_checkpoint_path(
        self,
        checkpoint_path: str,
        user_id: int,
    ) -> Optional[TrainingTask]:
        normalized_target = self._normalize_checkpoint_path(checkpoint_path)
        try:
            target_path = Path(str(checkpoint_path))
            target_is_dir = target_path.exists() and target_path.is_dir()
        except Exception:
            target_is_dir = False

        rows = (
            self.db.query(Checkpoint.file_path, TrainingTask)
            .join(TrainingTask, Checkpoint.task_id == TrainingTask.id)
            .filter(TrainingTask.user_id == user_id)
            .all()
        )
        for file_path, task in rows:
            normalized_existing = self._normalize_checkpoint_path(file_path)
            if normalized_existing == normalized_target:
                return task
            if target_is_dir and normalized_existing.startswith(normalized_target):
                return task
        return None

    def _resolve_direct_render_context(
        self,
        user_id: int,
        checkpoint_path: str,
        requested_algorithm: Optional[str],
    ) -> Tuple[str, Dict[str, Any]]:
        matched_task = self._find_task_for_checkpoint_path(checkpoint_path, user_id)
        yaml_config = self._load_render_config_from_checkpoint_path(checkpoint_path)

        task_config: Dict[str, Any] = dict(yaml_config)
        if matched_task and isinstance(matched_task.config, dict):
            task_config.update(matched_task.config)

        algorithm = str(requested_algorithm or "").strip().lower()
        if not algorithm or algorithm == "all":
            algorithm = str(
                (matched_task.algorithm if matched_task else None)
                or task_config.get("algorithm_name")
                or task_config.get("algorithm")
                or self._infer_algorithm_from_checkpoint_path(checkpoint_path)
                or "ppo"
            ).strip().lower()

        if algorithm not in self._SUPPORTED_ALGORITHMS:
            supported = ", ".join(sorted(self._SUPPORTED_ALGORITHMS))
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"不支持的算法: {algorithm}，支持: {supported}",
            )

        self._validate_algorithm_task_compatibility(algorithm, task_config)
        return algorithm, task_config

    @staticmethod
    def _build_render_acmi_dir(task_id: Optional[int], render_id: str, scope: str) -> Path:
        if scope == "task" and task_id is not None:
            return settings.PROJECT_ROOT / "web" / "acmi" / f"task_{task_id}" / render_id
        return settings.PROJECT_ROOT / "web" / "acmi" / "direct" / render_id

    def _get_render_state_for_user(
        self,
        render_id: str,
        user_id: int,
        scope: Optional[str] = None,
    ) -> Dict[str, Any]:
        state = self._render_tasks.get(render_id)
        if not state or state.get("user_id") != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="渲染任务不存在",
            )
        if scope and state.get("scope") != scope:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="渲染任务不存在",
            )
        return state

    @classmethod
    def _extract_checkpoint_episode(cls, stem: str) -> int:
        for pattern in cls._CHECKPOINT_EP_PATTERNS:
            match = pattern.search(stem)
            if match:
                try:
                    return int(match.group(1))
                except ValueError:
                    continue
        return 0

    def _build_checkpoint_search_dirs(self, task: TrainingTask, task_id: int) -> Tuple[List[Path], bool]:
        """Return (search_dirs, needs_name_filter)."""


        task_name = (task.name or "").strip()
        config = task.config if isinstance(task.config, dict) else {}
        scenario_name = str(config.get("scenario_name") or "").strip()
        algorithm_name = str(task.algorithm or config.get("algorithm_name") or "").strip()
        env_name = str(config.get("env_name") or self._infer_env_name_from_scenario(scenario_name) or "").strip()

        result_roots = [
            settings.PROJECT_ROOT / "scripts" / "results",
            settings.PROJECT_ROOT / "results",
        ]
        env_candidates = self._dedup_non_empty([env_name, "JSBSim", "SingleControl", "SingleCombat", "MultipleCombat"])

        direct_dirs: List[Path] = []
        for root in result_roots:
            if not root.exists():
                continue
            if task_name:
                direct_task_dir = root / task_name
                if direct_task_dir.exists():
                    direct_dirs.append(direct_task_dir)
            if task_name and scenario_name and algorithm_name:
                for env in env_candidates:
                    run_base = root / env / scenario_name / algorithm_name / task_name
                    if run_base.exists():
                        direct_dirs.append(run_base)


        checkpoint_roots = [
            settings.CHECKPOINTS_DIR / f"task_{task_id}",
            settings.CHECKPOINTS_DIR / str(task_id),
        ]
        if task_name:
            checkpoint_roots.append(settings.CHECKPOINTS_DIR / task_name)
        for cp_dir in checkpoint_roots:
            if cp_dir.exists():
                direct_dirs.append(cp_dir)

        dedup_dirs: List[Path] = []
        seen_dirs: Set[Path] = set()
        for directory in direct_dirs:
            if directory in seen_dirs:
                continue
            seen_dirs.add(directory)
            dedup_dirs.append(directory)

        if dedup_dirs:
            return dedup_dirs, False

        fallback_dirs = [directory for directory in [*result_roots, settings.CHECKPOINTS_DIR] if directory.exists()]
        return fallback_dirs, True

    def _get_task(self, task_id: int, user_id: int) -> TrainingTask:
        """Get task by task id and user id."""
        task = self.db.query(TrainingTask).filter(
            TrainingTask.id == task_id,
            TrainingTask.user_id == user_id
        ).first()

        if not task:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="\u4efb\u52a1\u4e0d\u5b58\u5728"
            )

        return task

    @staticmethod
    def _get_log_path(task_id: int) -> Path:
        """Get training task log file path."""
        log_dir = settings.LOGS_DIR
        log_dir.mkdir(parents=True, exist_ok=True)
        return log_dir / f"task_{task_id}.log"

    # Regexes for parsing train logs
    _EPOCH_RE = re.compile(
        r"updates\s+(\d+)/(\d+)\s+epochs", re.IGNORECASE
    )
    _TIMESTEP_RE = re.compile(
        r"timesteps?\s+(\d+)/(\d+)", re.IGNORECASE
    )
    _AVG_REWARD_RE = re.compile(
        r"average\s+episode\s+rewards?\s+is\s+([-+]?\d*\.?\d+)", re.IGNORECASE
    )
    _AVG_LENGTH_RE = re.compile(
        r"average\s+episode\s+length\s+is\s+([-+]?\d*\.?\d+)", re.IGNORECASE
    )
    _EPISODE_EXTRA_RE = re.compile(
        r"\[EPISODE_EXTRA\]\s*(\{.*\})", re.IGNORECASE
    )
    _EPISODE_RESULT_RE = re.compile(
        r"\[EPISODE_RESULT\]\s*(\{.*\})", re.IGNORECASE
    )
    _TACTICS_SAVE_RE = re.compile(
        r"Tactics state saved to\s+(.+)$", re.IGNORECASE
    )
    _WIN_RATE_RE = re.compile(
        r"win[_\s]?rate\s*[:\s=]+\s*([-+]?\d*\.?\d+)", re.IGNORECASE
    )
    _TRAIN_METRICS_RE = re.compile(
        r"\[TRAIN_METRICS\]\s+epoch=(\d+)\s+(.*)", re.IGNORECASE
    )
    _KV_RE = re.compile(r"(\w+)=([-+]?\d*\.?\d+(?:e[-+]?\d+)?)")
    _WLT_RE = re.compile(r"W/L/T:\s*(\d+)/(\d+)/(\d+)")
    _LEGACY_EPISODE_RE = re.compile(
        r"episode\s*[:\s#=]+\s*(\d+)", re.IGNORECASE
    )
    _LEGACY_REWARD_RE = re.compile(
        r"(?:reward|return)\s*[:\s=]+\s*([-+]?\d*\.?\d+)", re.IGNORECASE
    )
    # Common mojibake hints when UTF-8 text is decoded with legacy encodings
    _MOJIBAKE_HINT_CHARS = set("锟閿脙脗脨脩")
    _MOJIBAKE_HINT_TOKENS = ("锟", "閿", "脙", "脗", "脨", "脩")

    @classmethod
    def _mojibake_score(cls, text: str) -> int:
        """Rudimentary mojibake score; higher means more likely garbled text."""
        if not text:
            return 0
        token_hits = sum(text.count(token) for token in cls._MOJIBAKE_HINT_TOKENS)
        char_hits = sum(1 for ch in text if ch in cls._MOJIBAKE_HINT_CHARS)
        # token hits are weighted higher
        return token_hits * 4 + char_hits

    @classmethod
    def _repair_mojibake_text(cls, text: str) -> str:
        """Try to repair common mojibake and keep original if not improved."""

        if not text:
            return text

        original_score = cls._mojibake_score(text)
        if original_score < 2:
            return text

        try:
            repaired = text.encode("gb18030").decode("utf-8")
        except UnicodeError:
            try:
                repaired = text.encode("gb18030", errors="ignore").decode("utf-8", errors="ignore")
            except UnicodeError:
                return text

        repaired_score = cls._mojibake_score(repaired)
        if repaired_score >= original_score:
            return text
        return repaired

    @staticmethod
    def _decode_subprocess_line(raw_line: bytes) -> str:
        """Decode subprocess output with common encodings."""
        if not raw_line:
            return ""
        for enc in ("utf-8", "gb18030", "cp936"):
            try:
                return raw_line.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw_line.decode("utf-8", errors="replace")

    @staticmethod
    def _parse_int(value, default=0) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _parse_float(value, default=0.0) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _update_global_tactics_stats(self, db: Session, extra_data: Dict[str, Any]) -> bool:
        """根据 episode extra_data 累加全局战术统计。"""
        try:
            if not isinstance(extra_data, dict):
                return False

            tactics_blob = extra_data.get("tactics")
            if not isinstance(tactics_blob, dict) or not tactics_blob:
                return False

            tactics_success = extra_data.get("tactics_success")
            tactics_reward = extra_data.get("tactics_reward")

            tactic_ids = [str(tid) for tid in tactics_blob.keys() if tid is not None]
            if not tactic_ids:
                return False

            existing = db.query(TacticStat).filter(TacticStat.tactic_id.in_(tactic_ids)).all()
            existing_map = {row.tactic_id: row for row in existing}

            updated = False

            for tid, raw_count in tactics_blob.items():
                if tid is None:
                    continue
                tid_key = str(tid)
                cnt = self._parse_int(raw_count, default=1)
                if cnt <= 0:
                    continue

                stat = existing_map.get(tid_key)
                if stat is None:
                    stat = TacticStat(
                        tactic_id=tid_key,
                        usage_count=0,
                        win_count=0,
                        outcome_count=0,
                        reward_sum=0.0,
                        reward_count=0,
                        average_reward=0.0,
                        success_rate=0.0,
                    )
                    db.add(stat)

                if stat.usage_count is None:
                    stat.usage_count = 0
                if stat.outcome_count is None:
                    stat.outcome_count = 0
                if stat.win_count is None:
                    stat.win_count = 0
                if stat.reward_sum is None:
                    stat.reward_sum = 0.0
                if stat.reward_count is None:
                    stat.reward_count = 0
                if stat.success_rate is None:
                    stat.success_rate = 0.0
                if stat.average_reward is None:
                    stat.average_reward = 0.0

                win_inc = 0
                if isinstance(tactics_success, dict):
                    if tid in tactics_success:
                        win_inc = self._parse_int(tactics_success.get(tid), default=0)
                    elif tid_key in tactics_success:
                        win_inc = self._parse_int(tactics_success.get(tid_key), default=0)
                elif extra_data.get("success") is not None:
                    win_inc = cnt if bool(extra_data.get("success")) else 0

                stat.usage_count += cnt
                stat.outcome_count += cnt
                stat.win_count += max(win_inc, 0)

                if isinstance(tactics_reward, dict):
                    reward_raw = None
                    if tid in tactics_reward:
                        reward_raw = tactics_reward.get(tid)
                    elif tid_key in tactics_reward:
                        reward_raw = tactics_reward.get(tid_key)
                    avg_reward = self._parse_float(reward_raw, default=None)
                    if avg_reward is not None:
                        stat.reward_sum += avg_reward * cnt
                        stat.reward_count += cnt

                if stat.usage_count > 0:
                    stat.success_rate = stat.win_count / stat.usage_count
                if stat.reward_count > 0:
                    stat.average_reward = stat.reward_sum / stat.reward_count

                updated = True

            return updated
        except Exception as exc:
            logger.warning(f"Update global tactics stats failed: {exc}")
            return False

    def _update_tactics_elo_from_ranking(self, db: Session, tactics_dir: str) -> bool:
        """从 tactic_ranking.json 同步战术 ELO 到全局统计。"""
        try:
            if not tactics_dir:
                return False
            ranking_path = Path(tactics_dir) / "tactic_ranking.json"
            if not ranking_path.exists():
                return False
            try:
                with open(ranking_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as exc:
                logger.warning(f"Failed to load tactic ranking: {exc}")
                return False
            if not isinstance(data, dict) or not data:
                return False

            tactic_ids: List[str] = []
            for key, entry in data.items():
                if isinstance(entry, dict):
                    tid = entry.get("tactic_id") or key
                else:
                    tid = key
                if tid:
                    tactic_ids.append(str(tid))

            if not tactic_ids:
                return False

            existing = db.query(TacticStat).filter(TacticStat.tactic_id.in_(tactic_ids)).all()
            existing_map = {row.tactic_id: row for row in existing}

            updated = False
            for key, entry in data.items():
                if isinstance(entry, dict):
                    tid = entry.get("tactic_id") or key
                    elo_raw = entry.get("elo_rating")
                else:
                    tid = key
                    elo_raw = None
                if not tid:
                    continue
                elo = self._parse_float(elo_raw, default=None)
                if elo is None:
                    continue

                stat = existing_map.get(str(tid))
                if stat is None:
                    stat = TacticStat(tactic_id=str(tid))
                    db.add(stat)
                stat.elo_rating = float(elo)
                updated = True

            return updated
        except Exception as exc:
            logger.warning(f"Update tactics elo failed: {exc}")
            return False

    def _run_training(self, task_id: int, resume: bool = False):
        """后台执行训练主流程，采集输出并同步状态。"""
        from database.session import SessionLocal
        
        db = SessionLocal()
        log_file_handle = None
        try:
            task = db.query(TrainingTask).filter(TrainingTask.id == task_id).first()
            if not task:
                return
            
            user_id = task.user_id
            logger.info(f"\u5f00\u59cb\u8bad\u7ec3\u4efb\u52a1 {task_id}: {task.name}")
            
            
            broadcast_sync(broadcast_training_status(task_id, "running", user_id))
            broadcast_sync(broadcast_training_log(task_id, f"\u8bad\u7ec3\u4efb\u52a1 {task_id} \u542f\u52a8\u4e2d...", "info"))
            
            
            cmd = self._build_training_command(task, resume)
            
            
            log_path = self._get_log_path(task_id)
            log_file_handle = open(log_path, "a", encoding="utf-8", buffering=1)
            
            
            cmd_display = " ".join(cmd)
            start_msg = f"[{datetime.utcnow().isoformat()}] [INFO] \u8bad\u7ec3\u4efb\u52a1 {task_id} \u542f\u52a8\uff0c\u547d\u4ee4: {cmd_display}\n"
            log_file_handle.write(start_msg)
            log_file_handle.flush()
            
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONLEGACYWINDOWSSTDIO"] = "0"
            env["PYTHONUTF8"] = "1"

            process = subprocess.Popen(
                cmd,
                cwd=str(settings.PROJECT_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                shell=False,
                bufsize=0,
                env=env,
            )
            
            task.process_id = process.pid
            task.status = "running" 
            self._running_tasks[task_id] = process
            db.commit()
            
            broadcast_sync(broadcast_training_status(task_id, "running", user_id))
            broadcast_sync(broadcast_global_training_update(task_id, {"status": "running"}))
            broadcast_sync(broadcast_training_log(task_id, f"\u8bad\u7ec3\u8fdb\u7a0b\u5df2\u542f\u52a8 (PID: {process.pid})", "info"))
            
            
            last_epoch = -1
            line_count = 0
            pending_epoch: Optional[int] = None
            pending_total_epochs: Optional[int] = None
            pending_timestep: Optional[int] = None
            pending_reward: Optional[float] = None
            pending_length: Optional[float] = None
            pending_metrics: Dict[str, float] = {} 
            pending_extra_by_episode: Dict[int, Dict[str, Any]] = {}
            pending_episode_results: List[Tuple[int, float, Optional[int]]] = []
            episode_results_batch_size = 10

            def _flush_episode_results() -> None:
                nonlocal pending_episode_results
                if not pending_episode_results:
                    return
                try:
                    db.add_all(
                        [
                            TrainingEpisodeResult(
                                task_id=task_id,
                                episode_num=episode_num,
                                reward=reward_val,
                                length=length_val,
                            )
                            for episode_num, reward_val, length_val in pending_episode_results
                        ]
                    )
                    db.commit()
                    pending_episode_results = []
                except Exception as e:
                    logger.warning(f"Episode result commit failed (task {task_id}): {e}")
                    db.rollback()
            if process.stdout is None:
                raise RuntimeError("Training process stdout pipe was not created")

            for raw_line in iter(process.stdout.readline, b""):
                if not raw_line:
                    break
                line = self._decode_subprocess_line(raw_line).rstrip("\n\r")
                if not line:
                    continue
                line = self._repair_mojibake_text(line)
                
                
                log_file_handle.write(line + "\n")
                log_file_handle.flush()
                line_count += 1
                
                
                if line_count % 10 == 0 or "error" in line.lower() or "warning" in line.lower():
                    level = "error" if "error" in line.lower() else \
                            "warning" if "warning" in line.lower() else "info"
                    broadcast_sync(broadcast_training_log(task_id, line, level))

                # Parse tactics state save path to sync ELO
                save_match = self._TACTICS_SAVE_RE.search(line)
                if save_match:
                    tactics_dir = save_match.group(1).strip().strip('"')
                    elo_updated = self._update_tactics_elo_from_ranking(db, tactics_dir)
                    if elo_updated:
                        try:
                            db.commit()
                        except Exception as e:
                            logger.warning(f"Tactic ELO sync commit failed (task {task_id}): {e}")
                            db.rollback()
                    continue

                # Parse per-episode reward/length payloads
                result_match = self._EPISODE_RESULT_RE.search(line)
                if result_match:
                    payload_text = result_match.group(1).strip()
                    payload = None
                    try:
                        payload = json.loads(payload_text)
                    except Exception:
                        start = payload_text.find('{')
                        end = payload_text.rfind('}')
                        if start >= 0 and end > start:
                            try:
                                payload = json.loads(payload_text[start:end+1])
                            except Exception:
                                payload = None

                    if isinstance(payload, dict):
                        ep_raw = payload.get("episode")
                        reward_raw = payload.get("reward")
                        length_raw = payload.get("length")

                        try:
                            episode_num = int(ep_raw)
                        except (TypeError, ValueError):
                            episode_num = None

                        try:
                            reward_val = float(reward_raw)
                        except (TypeError, ValueError):
                            reward_val = None

                        if episode_num is not None and reward_val is not None:
                            length_val = None
                            try:
                                if length_raw is not None:
                                    length_val = int(length_raw)
                            except (TypeError, ValueError):
                                length_val = None

                            pending_episode_results.append((episode_num, reward_val, length_val))

                            if len(pending_episode_results) >= episode_results_batch_size:
                                _flush_episode_results()
                    continue

                # Parse episode extra_data payloads
                extra_match = self._EPISODE_EXTRA_RE.search(line)
                if extra_match:
                    payload_text = extra_match.group(1).strip()
                    payload = None
                    try:
                        payload = json.loads(payload_text)
                    except Exception:
                        # Fallback: try to salvage JSON substring
                        start = payload_text.find('{')
                        end = payload_text.rfind('}')
                        if start >= 0 and end > start:
                            try:
                                payload = json.loads(payload_text[start:end+1])
                            except Exception:
                                payload = None
                    if isinstance(payload, dict):
                        ep_raw = payload.get('episode')
                        extra_data = payload.get('extra_data')
                        try:
                            ep_num = int(ep_raw)
                        except (TypeError, ValueError):
                            ep_num = None
                        if ep_num is not None and isinstance(extra_data, dict):
                            stats_updated = self._update_global_tactics_stats(db, extra_data)
                            episode_record = db.query(TrainingEpisode).filter(
                                TrainingEpisode.task_id == task_id,
                                TrainingEpisode.episode_num == ep_num
                            ).order_by(TrainingEpisode.id.desc()).first()
                            if episode_record is not None:
                                merged = dict(episode_record.extra_data or {})
                                merged.update(extra_data)
                                episode_record.extra_data = merged
                                # Sync win flag if provided in extra_data
                                if extra_data.get("draw") is True:
                                    episode_record.win = None
                                else:
                                    win_flag = extra_data.get("win")
                                    if isinstance(win_flag, bool):
                                        episode_record.win = win_flag
                                try:
                                    db.commit()
                                except Exception as e:
                                    logger.warning(f"Episode extra_data commit failed (task {task_id}, ep {ep_num}): {e}")
                                    db.rollback()
                            else:
                                pending_extra_by_episode[ep_num] = dict(extra_data)
                                if stats_updated:
                                    try:
                                        db.commit()
                                    except Exception as e:
                                        logger.warning(f"Tactic stats commit failed (task {task_id}, ep {ep_num}): {e}")
                                        db.rollback()
                    continue
                
                # 1) "updates N/M epochs, total num timesteps X/Y, FPS Z"
                
                epoch_match = self._EPOCH_RE.search(line)
                if epoch_match:
                    # Persist per-episode results frequently so the chart can keep up.
                    _flush_episode_results()
                    pending_epoch = int(epoch_match.group(1))
                    pending_total_epochs = int(epoch_match.group(2))
                    pending_reward = None
                    pending_length = None
                    pending_metrics = {}
                    ts_match = self._TIMESTEP_RE.search(line)
                    if ts_match:
                        pending_timestep = int(ts_match.group(1))
                    continue
                
                # 2) "average episode rewards is VALUE"
                
                reward_match = self._AVG_REWARD_RE.search(line)
                if reward_match:
                    pending_reward = float(reward_match.group(1))
                    continue
                
                
                length_match = self._AVG_LENGTH_RE.search(line)
                if length_match:
                    pending_length = float(length_match.group(1))
                
                # 4) "[TRAIN_METRICS] epoch=N key=val ..."
                
                metrics_match = self._TRAIN_METRICS_RE.search(line)
                if metrics_match:
                    for kv in self._KV_RE.finditer(metrics_match.group(2)):
                        pending_metrics[kv.group(1)] = float(kv.group(2))
                
                # 5) "W/L/T: 3/2/0"
                
                wlt_match = self._WLT_RE.search(line)
                if wlt_match:
                    wins = int(wlt_match.group(1))
                    losses = int(wlt_match.group(2))
                    total_games = wins + losses + int(wlt_match.group(3))
                    if total_games > 0:
                        pending_metrics['win_rate'] = wins / total_games
                
                
                if pending_epoch is None:
                    legacy_ep = self._LEGACY_EPISODE_RE.search(line)
                    if legacy_ep:
                        pending_epoch = int(legacy_ep.group(1))
                    legacy_rw = self._LEGACY_REWARD_RE.search(line)
                    if legacy_rw and pending_epoch is not None:
                        pending_reward = float(legacy_rw.group(1))
                
                
                if pending_epoch is not None and pending_reward is not None and pending_epoch > last_epoch:
                    if pending_length is not None or (epoch_match is None and length_match is None and metrics_match is None):
                        pass 
                    
                    
                    if pending_length is not None:
                        epoch_num = pending_epoch
                        last_epoch = epoch_num
                        
                        
                        episode_record = TrainingEpisode(
                            task_id=task_id,
                            episode_num=epoch_num,
                            reward=pending_reward,
                            length=int(pending_length) if pending_length else None,
                            win=None,
                            actor_loss=pending_metrics.get('policy_loss'),
                            critic_loss=pending_metrics.get('value_loss'),
                            entropy=pending_metrics.get('policy_entropy_loss'),
                        )
                        extra_payload = pending_extra_by_episode.pop(epoch_num, None)
                        if isinstance(extra_payload, dict):
                            episode_record.extra_data = extra_payload
                            if extra_payload.get("draw") is True:
                                episode_record.win = None
                            else:
                                win_flag = extra_payload.get("win")
                                if isinstance(win_flag, bool):
                                    episode_record.win = win_flag
                        db.add(episode_record)
                        
                        
                        task.current_episode = epoch_num
                        if pending_total_epochs and pending_total_epochs > 0:
                            task.progress_percent = min(
                                round(epoch_num / pending_total_epochs * 100, 1), 99.9
                            )
                        task.avg_reward = pending_reward
                        if task.best_reward is None or pending_reward > task.best_reward:
                            task.best_reward = pending_reward
                        
                        
                        wr = pending_metrics.get('win_rate')
                        if wr is not None:
                            task.win_rate = wr
                        
                        try:
                            db.commit()
                        except Exception as e:
                            logger.warning(f"Episode commit failed (task {task_id}): {e}")
                            db.rollback()
                        
                        
                        broadcast_sync(broadcast_training_progress(task_id, {
                            "episode": epoch_num,
                            "reward": pending_reward,
                            "step": pending_timestep,
                        }))
                        broadcast_sync(broadcast_global_training_update(task_id, {
                            "status": "running",
                            "episode": epoch_num,
                            "reward": pending_reward,
                        }))
                        
                        
                        pending_epoch = None
                        pending_reward = None
                        pending_length = None
                        pending_metrics = {}
            
            # Flush pending per-episode results on exit
            _flush_episode_results()

            
            process.wait()
            
            
            end_msg = f"[{datetime.utcnow().isoformat()}] [INFO] \u8bad\u7ec3\u8fdb\u7a0b\u9000\u51fa\uff0c\u8fd4\u56de\u7801: {process.returncode}\n"
            log_file_handle.write(end_msg)
            log_file_handle.flush()
            
            
            task = db.query(TrainingTask).filter(TrainingTask.id == task_id).first()
            if task:
                if process.returncode == 0:
                    task.status = "completed"
                    task.progress_percent = 100.0
                    final_status = "completed"
                else:
                    task.status = "failed"
                    final_status = "failed"
                    try:
                        with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                            lines = f.readlines()
                            error_lines = [l.strip() for l in lines[-20:] if l.strip()]
                            task.error_message = "\n".join(error_lines)[:1000]
                    except Exception:
                        task.error_message = f"\u8bad\u7ec3\u8fdb\u7a0b\u9000\u51fa\u7801: {process.returncode}"
                
                task.finished_at = datetime.utcnow()
                task.process_id = None
                db.commit()
                
                
                broadcast_sync(broadcast_training_status(task_id, final_status, user_id))
                broadcast_sync(broadcast_training_log(
                    task_id, f"\u8bad\u7ec3\u4efb\u52a1 {final_status}\uff0c\u8fd4\u56de\u7801: {process.returncode}", 
                    "info" if final_status == "completed" else "error"
                ))
                broadcast_sync(broadcast_global_training_update(task_id, {
                    "status": final_status,
                    "episode": task.current_episode,
                }))
            
            
            if task_id in self._running_tasks:
                del self._running_tasks[task_id]
            
            logger.info(f"\u8bad\u7ec3\u4efb\u52a1 {task_id} \u5b8c\u6210\uff0c\u72b6\u6001: {task.status if task else 'unknown'}")
            
        except Exception as e:
            logger.error(f"\u8bad\u7ec3\u4efb\u52a1 {task_id} \u6267\u884c\u5931\u8d25: {e}")
            if log_file_handle and not log_file_handle.closed:
                try:
                    log_file_handle.write(f"[{datetime.utcnow().isoformat()}] [ERROR] {e}\n")
                except Exception:
                    pass
            task = db.query(TrainingTask).filter(TrainingTask.id == task_id).first()
            if task:
                task.status = "failed"
                task.error_message = str(e)[:1000]
                task.finished_at = datetime.utcnow()
                db.commit()
                broadcast_sync(broadcast_training_status(task_id, "failed", task.user_id))
                broadcast_sync(broadcast_training_log(task_id, f"\u8bad\u7ec3\u5f02\u5e38: {e}", "error"))
        finally:
            if log_file_handle and not log_file_handle.closed:
                log_file_handle.close()
            db.close()
    
    def _build_training_command(self, task: TrainingTask, resume: bool = False) -> list:
        """Build training command args list safely (no shell injection surface)."""
        script_path = settings.PROJECT_ROOT / "scripts" / "train" / "train_jsbsim.py"
        algo = task.algorithm or "ppo"
        config = task.config if isinstance(task.config, dict) else {}
    
        cmd_parts = [
            sys.executable,
            str(script_path),
            "--algorithm-name",
            str(algo),
            "--experiment-name",
            str(task.name or "web_task"),
        ]
    
        def _add(flag: str, key: str, *, default=None):
            val = config.get(key)
            if val is not None and val != default:
                cmd_parts.extend([flag, str(val)])
    
        def _add_bool(flag: str, key: str):
            if config.get(key):
                cmd_parts.append(flag)

        def _add_disable(flag: str, key: str):
            if key in config and config.get(key) is False:
                cmd_parts.append(flag)
    
        scenario_name = str(config.get("scenario_name") or "").strip()
        if scenario_name:
            cmd_parts.extend(["--scenario-name", scenario_name])
    
        env_name = config.get("env_name")
        if not env_name and scenario_name:
            top_dir = scenario_name.split("/")[0] if "/" in scenario_name else scenario_name
            if top_dir == "1":
                env_name = "SingleControl"
            elif top_dir == "1v1":
                env_name = "SingleCombat"
            else:
                env_name = "MultipleCombat"
        if env_name:
            cmd_parts.extend(["--env-name", str(env_name)])
    
        _add("--num-env-steps", "num_env_steps")
        _add("--seed", "seed")
        _add_bool("--cuda", "cuda")
        _add("--n-rollout-threads", "n_rollout_threads")
        _add("--n-training-threads", "n_training_threads")
        _add("--gamma", "gamma")
        _add("--buffer-size", "buffer_size")
        _add_bool("--use-proper-time-limits", "use_proper_time_limits")
        _add_disable("--no-gae", "use_gae")
        _add("--gae-lambda", "gae_lambda")
        _add("--lr", "lr")
        _add("--critic-lr", "critic_lr")
        _add("--lr-schedule", "lr_schedule")
        _add("--final-lr", "final_lr")
        _add("--warmup-steps", "warmup_steps")
        _add("--lr-step-size", "lr_step_size")
        _add("--lr-gamma", "lr_gamma")
        _add("--hidden-size", "hidden_size")
        _add("--act-hidden-size", "act_hidden_size")
        _add("--activation-id", "activation_id")
        _add_bool("--use-feature-normalization", "use_feature_normalization")
        _add("--gain", "gain")
        _add_bool("--use-prior", "use_prior")
        _add("--prior-ego-dim", "prior_ego_dim")
        _add("--prior-other-dim", "prior_other_dim")

        if config.get("use_attention"):
            cmd_parts.append("--use-attention")
            _add("--attention-d-model", "attention_d_model")
            _add("--attention-heads", "attention_heads")
            _add("--attention-layers", "attention_layers")
            _add("--attention-ffn-dim", "attention_ffn_dim")
            _add("--attention-dropout", "attention_dropout")
            _add("--attention-ego-dim", "attention_ego_dim")
            _add("--attention-other-dim", "attention_other_dim")
            _add("--attention-n-types", "attention_n_types")
            _add("--attention-pad-sentinel", "attention_pad_sentinel")
            _add("--attention-has-missile", "attention_has_missile")
            _add_disable("--no-attention-pos-encoding", "attention_use_pos_encoding")
            _add("--attention-pos-encoding-type", "attention_pos_encoding_type")
            _add_bool("--attention-use-relative-pos", "attention_use_relative_pos")
            _add("--attention-output-mode", "attention_output_mode")
            _add_disable("--no-attention-side-aware", "attention_use_side_aware")
            _add("--attention-side-flag-index", "attention_side_flag_index")
            _add("--attention-ally-flag-value", "attention_ally_flag_value")
            _add("--attention-enemy-flag-value", "attention_enemy_flag_value")
            _add("--attention-critic-output-mode", "attention_critic_output_mode")
    
        if config.get("use_recurrent_policy") is False:
            cmd_parts.append("--no-recurrent-policy")
        else:
            _add("--recurrent-hidden-size", "recurrent_hidden_size")
            _add("--recurrent-hidden-layers", "recurrent_hidden_layers")
            _add("--data-chunk-length", "data_chunk_length")
            _add("--burn-in-length", "burn_in_length")
    
        if algo in ("ppo", "mappo"):
            _add("--ppo-epoch", "ppo_epoch")
            _add("--clip-param", "clip_param")
            _add_bool("--use-clipped-value-loss", "use_clipped_value_loss")
            _add("--num-mini-batch", "num_mini_batch")
            _add("--value-loss-coef", "value_loss_coef")
            _add("--entropy-coef", "entropy_coef")
            _add_disable("--no-max-grad-norm", "use_max_grad_norm")
            _add("--max-grad-norm", "max_grad_norm")
            _add_disable("--no-value-normalization", "use_value_normalization")
            _add_bool("--entropy-coef-decay", "entropy_coef_decay")
            _add("--final-entropy-coef", "final_entropy_coef")
            _add("--entropy-decay-schedule", "entropy_decay_schedule")
            _add_bool("--clip-decay", "clip_decay")
            _add("--final-clip-param", "final_clip_param")
            _add("--clip-decay-schedule", "clip_decay_schedule")

        if algo in ("sac", "masac"):
            _add_disable("--no-auto-entropy-tuning", "auto_entropy_tuning")
            _add("--alpha-lr", "alpha_lr")
            _add("--init-alpha", "init_alpha")

        if algo in ("td3", "matd3"):
            _add("--policy-delay", "policy_delay")
            _add("--target-noise", "target_noise")
            _add("--noise-clip", "noise_clip")
            _add("--exploration-noise", "exploration_noise")

        if algo in ("sac", "masac", "td3", "matd3"):
            _add("--offpolicy-buffer-size", "offpolicy_buffer_size")
            _add("--batch-size", "batch_size")
            _add("--gradient-steps", "gradient_steps")
            _add("--tau", "tau")
            _add("--learning-starts", "learning_starts")
            _add("--train-freq", "train_freq")
            _add("--target-update-interval", "target_update_interval")
            if config.get("use_per"):
                cmd_parts.append("--use-per")
                _add("--per-alpha", "per_alpha")
                _add("--per-beta", "per_beta")
                _add("--per-beta-increment", "per_beta_increment")
            if config.get("use_n_step"):
                cmd_parts.append("--use-n-step")
                _add("--n-steps", "n_steps")
    
        if config.get("use_selfplay"):
            cmd_parts.append("--use-selfplay")
            _add("--selfplay-algorithm", "selfplay_algorithm")
            _add("--n-choose-opponents", "n_choose_opponents")
            _add("--init-elo", "init_elo")
            _add("--init-elo-ego", "init_elo_ego")
            _add("--init-elo-enm", "init_elo_enm")
            _add("--max-pool-size", "max_pool_size")
            _add("--opponent-diversity", "opponent_diversity")
            _add("--elo-k-factor", "elo_k_factor")
            _add_bool("--dynamic-k-factor", "dynamic_k_factor")
            _add("--k-factor-decay", "k_factor_decay")
            _add("--win-threshold", "win_threshold")
            _add("--pfsp-lam", "pfsp_lam")
            _add("--pfsp-s", "pfsp_s")
            if config.get("selfplay_dual_policy"):
                cmd_parts.append("--selfplay-dual-policy")
                _add("--selfplay-train-side", "selfplay_train_side")
            if config.get("alternate_training"):
                cmd_parts.append("--alternate-training")
                _add("--alternate-interval", "alternate_interval")
            _add_disable("--no-diverse-pruning", "use_diverse_pruning")
            _add("--prune-diversity-ratio", "prune_diversity_ratio")

        if config.get("use_curriculum"):
            cmd_parts.append("--use-curriculum")
            _add("--curriculum-type", "curriculum_type")
            _add("--curriculum-config", "curriculum_config")
            _add("--curriculum-smoothing-window", "curriculum_smoothing_window")
            _add("--curriculum-advance-patience", "curriculum_advance_patience")
            _add_disable("--no-curriculum-auto-switch-env", "curriculum_auto_switch_env")
            _add("--curriculum-pool-strategy", "curriculum_pool_strategy")
            _add("--curriculum-opponent-warmup", "curriculum_opponent_warmup")

        _add("--system-configs-file", "system_configs_file")

        if config.get("enable_tactics_module"):
            cmd_parts.append("--enable-tactics-module")
            _add("--tactics-config", "tactics_config")
            _add("--tactics-mode", "tactics_mode")
            _add("--tactics-fixed", "tactics_fixed")
            _add("--tactics-recommend-top-k", "tactics_recommend_top_k")
            _add("--tactics-update-interval", "tactics_update_interval")
            _add("--tactic-switch-cooldown", "tactic_switch_cooldown")
            _add_disable("--no-force-switch-on-threat", "force_switch_on_threat")
            _add_disable("--no-battlefield-assessment", "enable_battlefield_assessment")
            _add_bool("--enable-tactic-discovery", "enable_tactic_discovery")
            _add_bool("--use-custom-tactics", "use_custom_tactics")
            _add("--custom-tactics-db", "custom_tactics_db")

        if config.get("enable_shapley_analysis"):
            cmd_parts.append("--enable-shapley-analysis")
            _add("--shapley-num-samples", "shapley_num_samples")
            _add("--shapley-obs-dim", "shapley_obs_dim")
            _add("--shapley-batch-size", "shapley_batch_size")
            _add_disable("--no-shapley-running-baseline", "shapley_use_running_baseline")
            _add("--shapley-max-history", "shapley_max_history")
            _add("--shapley-value-source", "shapley_value_source")
    
        if config.get("use_eval"):
            cmd_parts.append("--use-eval")
            _add("--n-eval-rollout-threads", "n_eval_rollout_threads")
            _add("--eval-interval", "eval_interval")
            _add("--eval-episodes", "eval_episodes")
    
        _add("--save-interval", "save_interval")
        _add("--log-interval", "log_interval")
    
        if config.get("use_swanlab"):
            cmd_parts.append("--use-swanlab")
            _add("--swanlab-mode", "swanlab_mode")
    
        env_overrides = self._extract_env_config_overrides(config)
        if env_overrides:
            cmd_parts.extend([
                "--env-config-overrides-json",
                json.dumps(env_overrides, ensure_ascii=False, separators=(",", ":")),
            ])
    
        if resume and task.checkpoint_path:
            cmd_parts.extend(["--model-dir", str(task.checkpoint_path)])
    
        cmd_parts.extend(["--task-id", str(task.id)])
        cmd_parts.extend(["--web-callback-url", f"http://localhost:{settings.PORT}"])
        web_callback_interval = config.get("web_callback_interval", 10)
        cmd_parts.extend(["--web-callback-interval", str(web_callback_interval)])
        cmd_parts.append("--enable-web-callback")
    
        return cmd_parts
    
    def _terminate_process(self, task_id: int):
        """Terminate task process tree if still running."""
        process = self._running_tasks.get(task_id)
        if not process:
            return

        if process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
            except Exception as e:
                logger.warning(f"Terminate process failed (task {task_id}): {e}")

        self._running_tasks.pop(task_id, None)

    MAX_TRAINING_DURATION_SECONDS = 0 

    # ================================================================
    # ================================================================

    _render_tasks: Dict[str, Dict[str, Any]] = {}

    def start_eval_render(
        self,
        task_id: int,
        user_id: int,
        request: EvalRenderRequest,
        background_tasks: BackgroundTasks,
    ) -> EvalRenderStatus:
        """启动评估渲染任务并生成 ACMI 文件。"""
        task = self._get_task(task_id, user_id)


        checkpoint_path = (request.checkpoint_path or "").strip() if request.checkpoint_path else ""
        if request.checkpoint_id is not None:
            checkpoint = self.db.query(Checkpoint).filter(
                Checkpoint.id == request.checkpoint_id,
                Checkpoint.task_id == task_id,
            ).first()
            if not checkpoint:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="\u68c0\u67e5\u70b9\u4e0d\u5b58\u5728",
                )
            if not Path(checkpoint.file_path).exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="\u68c0\u67e5\u70b9\u6587\u4ef6\u4e0d\u5b58\u5728\u4e8e\u78c1\u76d8",
                )
            checkpoint_path = checkpoint.file_path

        if not checkpoint_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="checkpoint_id 或 checkpoint_path 至少提供一个",
            )
        algorithm = task.algorithm or "ppo"
        model_dir, render_index = self._resolve_render_model_source(
            checkpoint_path=checkpoint_path,
            algorithm=algorithm,
            role_label="\u5df1\u65b9",
        )


        enemy_model_dir = None
        enemy_render_index = None
        if request.enemy_checkpoint_id and not request.use_selfplay:
            enemy_cp = self.db.query(Checkpoint).filter(
                Checkpoint.id == request.enemy_checkpoint_id,
                Checkpoint.task_id == task_id,
            ).first()
            if not enemy_cp:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="\u654c\u65b9\u68c0\u67e5\u70b9\u4e0d\u5b58\u5728",
                )
            if not Path(enemy_cp.file_path).exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="\u654c\u65b9\u68c0\u67e5\u70b9\u6587\u4ef6\u4e0d\u5b58\u5728\u4e8e\u78c1\u76d8",
                )
            enemy_model_dir, enemy_render_index = self._resolve_render_model_source(
                checkpoint_path=enemy_cp.file_path,
                algorithm=algorithm,
                role_label="\u654c\u65b9",
            )

        if request.use_selfplay:
            enemy_model_dir = None
            enemy_render_index = None

        import uuid
        render_id = str(uuid.uuid4())[:8]

        normalized_scenario_name = self._normalize_scenario_name(
            request.scenario_name or (task.config or {}).get("scenario_name", "")
        )

        acmi_dir = settings.PROJECT_ROOT / "web" / "acmi" / f"task_{task_id}" / render_id
        acmi_dir.mkdir(parents=True, exist_ok=True)


        self._render_tasks[render_id] = {
            "task_id": task_id,
            "scenario_name": normalized_scenario_name or None,
            "status": "pending",
            "progress": 0,
            "acmi_files": [],
            "error": None,
            "started_at": datetime.utcnow().isoformat(),
            "finished_at": None,
        }

        background_tasks.add_task(
            self._run_eval_render,
            task_id=task_id,
            render_id=render_id,
            model_dir=model_dir,
            render_index=render_index,
            enemy_model_dir=enemy_model_dir,
            enemy_render_index=enemy_render_index,
            scenario_name=normalized_scenario_name,
            algorithm=algorithm,
            task_config=task.config if isinstance(task.config, dict) else {},
            num_episodes=request.num_episodes,
            use_selfplay=request.use_selfplay,
            acmi_dir=str(acmi_dir),
        )

        logger.info(
            f"\u542f\u52a8\u8bc4\u4f30\u6e32\u67d3: task={task_id}, render={render_id}, "
            f"model_dir={model_dir}, render_index={render_index}, enemy_model_dir={enemy_model_dir}"
        )

        return EvalRenderStatus(
            task_id=task_id,
            render_id=render_id,
            scenario_name=normalized_scenario_name or None,
            status="pending",
            progress=0,
            acmi_files=[],
            started_at=self._render_tasks[render_id]["started_at"],
        )

    def start_eval_render(
        self,
        task_id: int,
        user_id: int,
        request: EvalRenderRequest,
        background_tasks: BackgroundTasks,
    ) -> EvalRenderStatus:
        """Start task-scoped eval render."""
        task = self._get_task(task_id, user_id)
        self._ensure_no_active_render(user_id, scope="task", task_id=task_id)

        checkpoint_path = (request.checkpoint_path or "").strip() if request.checkpoint_path else ""
        if request.checkpoint_id is not None:
            checkpoint = self.db.query(Checkpoint).filter(
                Checkpoint.id == request.checkpoint_id,
                Checkpoint.task_id == task_id,
            ).first()
            if not checkpoint:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="检查点不存在",
                )
            if not Path(checkpoint.file_path).exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="检查点文件不存在于磁盘",
                )
            checkpoint_path = checkpoint.file_path

        if not checkpoint_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="checkpoint_id 或 checkpoint_path 至少提供一个",
            )

        algorithm = task.algorithm or "ppo"
        model_dir, render_index = self._resolve_render_model_source(
            checkpoint_path=checkpoint_path,
            algorithm=algorithm,
            role_label="己方",
        )

        enemy_model_dir = None
        enemy_render_index = None
        if request.enemy_checkpoint_id and not request.use_selfplay:
            enemy_cp = self.db.query(Checkpoint).filter(
                Checkpoint.id == request.enemy_checkpoint_id,
                Checkpoint.task_id == task_id,
            ).first()
            if not enemy_cp:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="敌方检查点不存在",
                )
            if not Path(enemy_cp.file_path).exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="敌方检查点文件不存在于磁盘",
                )
            enemy_model_dir, enemy_render_index = self._resolve_render_model_source(
                checkpoint_path=enemy_cp.file_path,
                algorithm=algorithm,
                role_label="敌方",
            )

        if request.use_selfplay:
            enemy_model_dir = None
            enemy_render_index = None

        normalized_scenario_name = self._normalize_scenario_name(
            request.scenario_name or (task.config or {}).get("scenario_name", "")
        )
        task_config = task.config if isinstance(task.config, dict) else {}
        source_scenario_config = self._resolve_scenario_config_for_task(task)
        self._validate_render_scenario_compatibility(
            algorithm=algorithm,
            source_task_config=task_config,
            source_scenario_config=source_scenario_config,
            target_scenario_name=normalized_scenario_name,
        )

        return self._enqueue_eval_render(
            scope="task",
            task_id=task_id,
            user_id=user_id,
            background_tasks=background_tasks,
            model_dir=model_dir,
            render_index=render_index,
            enemy_model_dir=enemy_model_dir,
            enemy_render_index=enemy_render_index,
            scenario_name=normalized_scenario_name,
            algorithm=algorithm,
            task_config=task_config,
            num_episodes=request.num_episodes,
            use_selfplay=request.use_selfplay,
        )

    def start_direct_eval_render(
        self,
        user_id: int,
        request: EvalRenderRequest,
        background_tasks: BackgroundTasks,
    ) -> EvalRenderStatus:
        """Start direct eval render without a persisted training task."""
        self._ensure_no_active_render(user_id, scope="direct")
        checkpoint_path = (request.checkpoint_path or "").strip() if request.checkpoint_path else ""
        direct_task_config: Dict[str, Any] = {}
        if request.checkpoint_id is not None:
            checkpoint = self._get_user_checkpoint(request.checkpoint_id, user_id)
            if not Path(checkpoint.file_path).exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="检查点文件不存在于磁盘",
                )
            checkpoint_path = checkpoint.file_path
            task = self._get_task(checkpoint.task_id, user_id)
            if isinstance(task.config, dict):
                direct_task_config.update(task.config)
            if task.algorithm and not request.algorithm:
                request.algorithm = task.algorithm

        if not checkpoint_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="checkpoint_id 或 checkpoint_path 至少提供一个",
            )

        algorithm, inferred_task_config = self._resolve_direct_render_context(
            user_id=user_id,
            checkpoint_path=checkpoint_path,
            requested_algorithm=request.algorithm,
        )
        if inferred_task_config:
            merged_config = dict(inferred_task_config)
            merged_config.update(direct_task_config)
            direct_task_config = merged_config

        model_dir, render_index = self._resolve_render_model_source(
            checkpoint_path=checkpoint_path,
            algorithm=algorithm,
            role_label="己方",
        )

        enemy_model_dir = None
        enemy_render_index = None
        if request.enemy_checkpoint_id and not request.use_selfplay:
            enemy_cp = self._get_user_checkpoint(request.enemy_checkpoint_id, user_id)
            if not Path(enemy_cp.file_path).exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="敌方检查点文件不存在于磁盘",
                )
            enemy_model_dir, enemy_render_index = self._resolve_render_model_source(
                checkpoint_path=enemy_cp.file_path,
                algorithm=algorithm,
                role_label="敌方",
            )

        if request.use_selfplay:
            enemy_model_dir = None
            enemy_render_index = None

        normalized_scenario_name = self._normalize_scenario_name(
            request.scenario_name or direct_task_config.get("scenario_name", "")
        )
        self._validate_render_scenario_compatibility(
            algorithm=algorithm,
            source_task_config=direct_task_config,
            source_scenario_config=direct_task_config,
            target_scenario_name=normalized_scenario_name,
        )
        virtual_task_id = self._next_direct_render_task_id()

        return self._enqueue_eval_render(
            scope="direct",
            task_id=virtual_task_id,
            user_id=user_id,
            background_tasks=background_tasks,
            model_dir=model_dir,
            render_index=render_index,
            enemy_model_dir=enemy_model_dir,
            enemy_render_index=enemy_render_index,
            scenario_name=normalized_scenario_name,
            algorithm=algorithm,
            task_config=direct_task_config,
            num_episodes=request.num_episodes,
            use_selfplay=request.use_selfplay,
        )

    def _enqueue_eval_render(
        self,
        scope: str,
        task_id: int,
        user_id: int,
        background_tasks: BackgroundTasks,
        model_dir: str,
        render_index: Optional[str],
        enemy_model_dir: Optional[str],
        enemy_render_index: Optional[str],
        scenario_name: str,
        algorithm: str,
        task_config: Dict[str, Any],
        num_episodes: int,
        use_selfplay: bool,
    ) -> EvalRenderStatus:
        import uuid

        render_id = str(uuid.uuid4())[:8]
        stream_task_id = task_id if scope == "direct" else self._next_render_stream_task_id()
        acmi_dir = self._build_render_acmi_dir(task_id, render_id, scope)
        acmi_dir.mkdir(parents=True, exist_ok=True)

        started_at = datetime.utcnow().isoformat()
        self._render_tasks[render_id] = {
            "scope": scope,
            "task_id": task_id,
            "stream_task_id": stream_task_id,
            "user_id": user_id,
            "scenario_name": scenario_name or None,
            "status": "pending",
            "progress": 0,
            "acmi_files": [],
            "error": None,
            "started_at": started_at,
            "finished_at": None,
        }

        background_tasks.add_task(
            self._run_eval_render,
            task_id=task_id,
            stream_task_id=stream_task_id,
            render_id=render_id,
            model_dir=model_dir,
            render_index=render_index,
            enemy_model_dir=enemy_model_dir,
            enemy_render_index=enemy_render_index,
            scenario_name=scenario_name,
            algorithm=algorithm,
            task_config=task_config,
            num_episodes=num_episodes,
            use_selfplay=use_selfplay,
            acmi_dir=str(acmi_dir),
        )

        logger.info(
            f"启动评估渲染: scope={scope}, task={task_id}, render={render_id}, "
            f"model_dir={model_dir}, render_index={render_index}, enemy_model_dir={enemy_model_dir}"
        )

        return EvalRenderStatus(
            task_id=task_id,
            stream_task_id=stream_task_id,
            scope=scope,
            render_id=render_id,
            scenario_name=scenario_name or None,
            status="pending",
            progress=0,
            acmi_files=[],
            started_at=started_at,
        )

    @staticmethod
    def _get_render_actor_file_prefix(algorithm: str) -> str:
        algo = (algorithm or "").lower()
        if algo == "sac":
            return "sac_actor_"
        if algo == "td3":
            return "td3_actor_"
        return "actor_"

    @staticmethod
    def _is_render_policy_checkpoint(stem_lower: str) -> bool:
        if not stem_lower:
            return False
        return any(k in stem_lower for k in ("actor", "policy", "best", "latest"))

    def _resolve_render_model_source(
        self,
        checkpoint_path: str,
        algorithm: str,
        role_label: str,
    ) -> Tuple[str, Optional[str]]:
        """Resolve model_dir/render_index for render_jsbsim."""
        cp_path = Path(checkpoint_path)
        if not cp_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"{role_label}\u68c0\u67e5\u70b9\u6587\u4ef6\u4e0d\u5b58\u5728\u4e8e\u78c1\u76d8",
            )

        model_dir = cp_path if cp_path.is_dir() else cp_path.parent
        if not model_dir.exists():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{role_label}\u68c0\u67e5\u70b9\u76ee\u5f55\u4e0d\u5b58\u5728: {model_dir}",
            )

        actor_prefix = self._get_render_actor_file_prefix(algorithm)
        actor_pattern = f"{actor_prefix}*.pt"
        actor_files = sorted(model_dir.glob(actor_pattern))
        if not actor_files:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"{role_label} checkpoint directory does not contain render policy files "
                    f"matching {actor_pattern}. Select an Actor/Policy checkpoint."
                ),
            )

        render_index: Optional[str] = None
        if cp_path.is_file():
            stem = cp_path.stem
            stem_lower = stem.lower()
            if not self._is_render_policy_checkpoint(stem_lower):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Selected {role_label} checkpoint is not an Actor/Policy render file",
                )

            if "latest" in stem_lower:
                render_index = "latest"
            else:
                episode_num = self._extract_checkpoint_episode(stem)
                if episode_num > 0:
                    actor_at_episode = model_dir / f"{actor_prefix}{episode_num}.pt"
                    if actor_at_episode.exists():
                        render_index = str(episode_num)
                    else:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=(
                                f"{role_label} checkpoint policy file is missing: {actor_at_episode.name}. "
                                "Rescan checkpoints or choose an Actor/Policy file."
                            ),
                        )

        try:
            model_dir_resolved = str(model_dir.resolve())
        except Exception:
            model_dir_resolved = str(model_dir.absolute())
        return model_dir_resolved, render_index

    def get_eval_render_status(self, task_id: int, user_id: int, render_id: str) -> EvalRenderStatus:
        """Get task-scoped eval render status."""
        self._get_task(task_id, user_id)
        state = self._get_render_state_for_user(render_id, user_id, scope="task")
        if state.get("task_id") != task_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="渲染任务不存在",
            )

        return EvalRenderStatus(
            task_id=task_id,
            stream_task_id=state.get("stream_task_id"),
            scope="task",
            render_id=render_id,
            scenario_name=state.get("scenario_name"),
            status=state["status"],
            progress=state["progress"],
            acmi_files=state["acmi_files"],
            error=state.get("error"),
            started_at=state.get("started_at"),
            finished_at=state.get("finished_at"),
        )

    def get_direct_eval_render_status(self, user_id: int, render_id: str) -> EvalRenderStatus:
        """Get direct eval render status."""
        state = self._get_render_state_for_user(render_id, user_id, scope="direct")
        return EvalRenderStatus(
            task_id=state.get("task_id"),
            stream_task_id=state.get("stream_task_id"),
            scope="direct",
            render_id=render_id,
            scenario_name=state.get("scenario_name"),
            status=state["status"],
            progress=state["progress"],
            acmi_files=state["acmi_files"],
            error=state.get("error"),
            started_at=state.get("started_at"),
            finished_at=state.get("finished_at"),
        )

    def get_acmi_file_path(
        self, task_id: int, user_id: int, render_id: str, filename: str
    ) -> Optional[Path]:
        """Get ACMI path for task-scoped eval render."""
        self._get_task(task_id, user_id)
        state = self._get_render_state_for_user(render_id, user_id, scope="task")
        if state.get("task_id") != task_id:
            return None
        file_path = self._build_render_acmi_dir(task_id, render_id, "task") / filename
        if file_path.exists():
            return file_path
        return None

    def get_direct_acmi_file_path(
        self, user_id: int, render_id: str, filename: str
    ) -> Optional[Path]:
        """Get ACMI path for direct eval render."""
        self._get_render_state_for_user(render_id, user_id, scope="direct")
        file_path = self._build_render_acmi_dir(None, render_id, "direct") / filename
        if file_path.exists():
            return file_path
        return None

    def _run_eval_render(
        self,
        task_id: int,
        stream_task_id: int,
        render_id: str,
        model_dir: str,
        render_index: Optional[str],
        enemy_model_dir: Optional[str],
        enemy_render_index: Optional[str],
        scenario_name: str,
        algorithm: str,
        task_config: Dict[str, Any],
        num_episodes: int,
        use_selfplay: bool,
        acmi_dir: str,
    ):
        """后台执行评估渲染流程。"""
        try:
            self._render_tasks[render_id]["status"] = "running"
            scenario_name = self._normalize_scenario_name(scenario_name)


            render_script = settings.PROJECT_ROOT / "scripts" / "render" / "render_jsbsim.py"
            cmd_parts = [
                sys.executable, str(render_script),
                "--algorithm-name", str(algorithm),
                "--model-dir", str(model_dir),
                "--experiment-name", f"render_{task_id}_{render_id}",
                "--render-episodes", str(num_episodes),
                "--acmi-output-dir", str(acmi_dir),
                "--task-id", str(stream_task_id),
                "--web-callback-url", f"http://127.0.0.1:{settings.PORT}",
                "--enable-web-callback",
            ]
            system_configs_file = (
                (task_config or {}).get("system_configs_file")
                or (task_config or {}).get("system_config_file")
                or (task_config or {}).get("system_configs_path")
            )
            if system_configs_file:
                cmd_parts.extend(["--system-configs-file", str(system_configs_file)])
            if render_index:
                cmd_parts.extend(["--render-index", str(render_index)])
            self._append_render_model_config_args(cmd_parts, task_config)
            env_overrides = self._extract_env_config_overrides(task_config)
            if env_overrides:
                cmd_parts.extend([
                    "--env-config-overrides-json",
                    json.dumps(env_overrides, ensure_ascii=False, separators=(",", ":")),
                ])

            if scenario_name:
                cmd_parts.extend(["--scenario-name", str(scenario_name)])


                top_dir = scenario_name.split("/")[0] if "/" in scenario_name else scenario_name
                if top_dir == "1":
                    cmd_parts.extend(["--env-name", "SingleControl"])
                elif top_dir == "1v1":
                    cmd_parts.extend(["--env-name", "SingleCombat"])
                else:
                    cmd_parts.extend(["--env-name", "MultipleCombat"])

            if use_selfplay:
                cmd_parts.append("--use-selfplay")

            if enemy_model_dir:
                cmd_parts.extend(["--enemy-model-dir", str(enemy_model_dir)])
                if enemy_render_index:
                    cmd_parts.extend(["--render-opponent-index", str(enemy_render_index)])


            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUTF8"] = "1"

            process = subprocess.Popen(
                cmd_parts,
                cwd=str(settings.PROJECT_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                encoding="utf-8",
                errors="replace",
                env=env,
            )


            stdout_text, stderr_text = process.communicate()


            acmi_files = []
            acmi_path = Path(acmi_dir)
            if acmi_path.exists():
                for f in acmi_path.iterdir():
                    if f.suffix in (".acmi", ".txt") and "acmi" in f.name.lower():
                        acmi_files.append(f.name)
                if not acmi_files:
                    for f in acmi_path.iterdir():
                        if f.suffix == ".txt":
                            acmi_files.append(f.name)
            acmi_files.sort()

            if process.returncode == 0:
                self._render_tasks[render_id]["status"] = "completed"
                self._render_tasks[render_id]["progress"] = 100
            else:
                self._render_tasks[render_id]["status"] = "failed"
                error_msg = f"\u6e32\u67d3\u8fdb\u7a0b\u9000\u51fa\u7801: {process.returncode}"
                stderr_tail = self._format_render_error_tail(stderr_text, stdout_text)
                if stderr_tail:
                    error_msg = f"{error_msg} | {stderr_tail}"
                self._render_tasks[render_id]["error"] = error_msg
                logger.error(
                    f"\u8bc4\u4f30\u6e32\u67d3\u5931\u8d25: render={render_id}, returncode={process.returncode}, "
                    f"stderr_tail={stderr_tail}"
                )

            self._render_tasks[render_id]["acmi_files"] = acmi_files
            self._render_tasks[render_id]["finished_at"] = datetime.utcnow().isoformat()

            logger.info(f"\u8bc4\u4f30\u6e32\u67d3\u5b8c\u6210: render={render_id}, files={acmi_files}")
        except Exception as e:
            logger.error(f"\u8bc4\u4f30\u6e32\u67d3\u5931\u8d25: render={render_id}, error={e}")
            self._render_tasks[render_id]["status"] = "failed"
            self._render_tasks[render_id]["error"] = str(e)
            self._render_tasks[render_id]["finished_at"] = datetime.utcnow().isoformat()

    @staticmethod
    def _append_render_model_config_args(cmd_parts: List[str], config: Dict[str, Any]):
        """Append model-shape related config args to render command."""
        if not isinstance(config, dict):
            return

        def _add(flag: str, key: str):
            value = config.get(key)
            if value is None:
                return
            cmd_parts.extend([flag, str(value)])

        def _add_bool(flag: str, key: str):
            if bool(config.get(key)):
                cmd_parts.append(flag)


        _add("--hidden-size", "hidden_size")
        _add("--act-hidden-size", "act_hidden_size")
        _add("--activation-id", "activation_id")
        _add_bool("--use-feature-normalization", "use_feature_normalization")
        _add("--gain", "gain")
        _add_bool("--use-prior", "use_prior")
        _add("--prior-ego-dim", "prior_ego_dim")
        _add("--prior-other-dim", "prior_other_dim")


        if bool(config.get("use_attention")):
            cmd_parts.append("--use-attention")
            _add("--attention-d-model", "attention_d_model")
            _add("--attention-heads", "attention_heads")
            _add("--attention-layers", "attention_layers")
            _add("--attention-ffn-dim", "attention_ffn_dim")
            _add("--attention-dropout", "attention_dropout")
            _add("--attention-ego-dim", "attention_ego_dim")
            _add("--attention-other-dim", "attention_other_dim")
            _add("--attention-n-types", "attention_n_types")
            _add("--attention-pad-sentinel", "attention_pad_sentinel")
            _add("--attention-has-missile", "attention_has_missile")
            if config.get("attention_use_pos_encoding") is False:
                cmd_parts.append("--no-attention-pos-encoding")
            _add("--attention-pos-encoding-type", "attention_pos_encoding_type")
            _add_bool("--attention-use-relative-pos", "attention_use_relative_pos")
            _add("--attention-output-mode", "attention_output_mode")
            if config.get("attention_use_side_aware") is False:
                cmd_parts.append("--no-attention-side-aware")
            _add("--attention-side-flag-index", "attention_side_flag_index")
            _add("--attention-ally-flag-value", "attention_ally_flag_value")
            _add("--attention-enemy-flag-value", "attention_enemy_flag_value")
            _add("--attention-critic-output-mode", "attention_critic_output_mode")


        if config.get("use_recurrent_policy") is False:
            cmd_parts.append("--no-recurrent-policy")
        else:
            _add("--recurrent-hidden-size", "recurrent_hidden_size")
            _add("--recurrent-hidden-layers", "recurrent_hidden_layers")

    @staticmethod
    def _format_render_error_tail(stderr_text: Optional[str], stdout_text: Optional[str]) -> str:
        """Extract concise error tail for render failure diagnostics."""
        source = (stderr_text or "").strip() or (stdout_text or "").strip()
        if not source:
            return ""
        lines = [line.strip() for line in source.splitlines() if line.strip()]
        if not lines:
            return ""


        keywords = (
            "traceback", "error", "exception", "runtimeerror", "valueerror",
            "missing key", "unexpected key", "size mismatch", "not found"
        )
        focused = [
            line for line in lines
            if any(k in line.lower() for k in keywords)
        ]
        if not focused:
            focused = [
                line for line in lines
                if "| debug |" not in line.lower() and "is deleted!" not in line.lower()
            ]
        if not focused:
            focused = lines


        compact: List[str] = []
        for line in focused:
            if not compact or compact[-1] != line:
                compact.append(line)

        message = "\n".join(compact[-4:])
        return message[:500]

    def get_tactics_stats(self, task_id: int, user_id: int) -> TacticsStatsResponse:
        """Get tactics statistics from episode extra_data."""
        task = self._get_task(task_id, user_id)

        episodes = self.db.query(TrainingEpisode).filter(
            TrainingEpisode.task_id == task_id
        ).all()

        tactics_usage: Dict[str, int] = {}
        tactics_wins: Dict[str, int] = {}
        tactics_total: Dict[str, int] = {}
        maneuver_counts: Dict[str, int] = {}
        weapon_stats: Dict[str, Any] = {}
        phase_stats: Dict[str, Dict[str, Any]] = {}

        for ep in episodes:
            extra = ep.extra_data or {}


            tactics_blob = extra.get("tactics")
            tactics_success = extra.get("tactics_success")
            if isinstance(tactics_blob, dict) and tactics_blob:
                for tid, count in tactics_blob.items():
                    try:
                        cnt = int(count)
                    except (TypeError, ValueError):
                        cnt = 1
                    if cnt <= 0:
                        continue
                    tactics_usage[tid] = tactics_usage.get(tid, 0) + cnt
                    tactics_total[tid] = tactics_total.get(tid, 0) + cnt

                    win_inc = None
                    if isinstance(tactics_success, dict) and tid in tactics_success:
                        try:
                            win_inc = int(tactics_success.get(tid))
                        except (TypeError, ValueError):
                            win_inc = 1 if tactics_success.get(tid) else 0
                    elif ep.win is not None:
                        win_inc = cnt if ep.win else 0
                    elif extra.get("success") is not None:
                        win_inc = cnt if extra.get("success") else 0

                    if win_inc:
                        tactics_wins[tid] = tactics_wins.get(tid, 0) + win_inc
            else:
                tactic = extra.get("tactic_name") or extra.get("tactic")
                if tactic:
                    tactics_usage[tactic] = tactics_usage.get(tactic, 0) + 1
                    tactics_total[tactic] = tactics_total.get(tactic, 0) + 1
                    if ep.win:
                        tactics_wins[tactic] = tactics_wins.get(tactic, 0) + 1
                    elif extra.get("success") is True:
                        tactics_wins[tactic] = tactics_wins.get(tactic, 0) + 1


            maneuvers = extra.get("maneuvers", [])
            if isinstance(maneuvers, list):
                for m in maneuvers:
                    maneuver_counts[m] = maneuver_counts.get(m, 0) + 1
            elif isinstance(maneuvers, dict):
                for m, count in maneuvers.items():
                    maneuver_counts[m] = maneuver_counts.get(m, 0) + (count if isinstance(count, int) else 1)


            weapons = extra.get("weapon_stats", {})
            if isinstance(weapons, dict):
                for weapon_name, stats_data in weapons.items():
                    if weapon_name not in weapon_stats:
                        weapon_stats[weapon_name] = {"fired": 0, "hit": 0, "kills": 0}
                    if isinstance(stats_data, dict):
                        weapon_stats[weapon_name]["fired"] += stats_data.get("fired", 0)
                        weapon_stats[weapon_name]["hit"] += stats_data.get("hit", 0)
                        weapon_stats[weapon_name]["kills"] += stats_data.get("kills", 0)


            phase = extra.get("combat_phase") or extra.get("phase")
            if phase:
                if phase not in phase_stats:
                    phase_stats[phase] = {"count": 0, "total_reward": 0, "wins": 0}
                phase_stats[phase]["count"] += 1
                phase_stats[phase]["total_reward"] += ep.reward or 0
                if ep.win:
                    phase_stats[phase]["wins"] += 1


        tactics_win_rate = {}
        for tactic, total in tactics_total.items():
            wins = tactics_wins.get(tactic, 0)
            tactics_win_rate[tactic] = round(wins / total, 4) if total > 0 else 0


        for phase, stats_data in phase_stats.items():
            count = stats_data["count"]
            stats_data["avg_reward"] = round(stats_data["total_reward"] / count, 2) if count > 0 else 0
            stats_data["win_rate"] = round(stats_data["wins"] / count, 4) if count > 0 else 0


        for weapon_name in weapon_stats:
            fired = weapon_stats[weapon_name]["fired"]
            hit = weapon_stats[weapon_name]["hit"]
            weapon_stats[weapon_name]["hit_rate"] = round(hit / fired, 4) if fired > 0 else 0

        return TacticsStatsResponse(
            task_id=task_id,
            total_episodes=len(episodes),
            tactics_usage=tactics_usage,
            tactics_win_rate=tactics_win_rate,
            phase_stats=phase_stats,
            maneuver_counts=maneuver_counts,
            weapon_stats=weapon_stats,
        )

    def get_battle_stats(self, task_id: int, user_id: int) -> BattleStatsResponse:
        """Get battle statistics from episodes."""
        task = self._get_task(task_id, user_id)

        episodes = (
            self.db.query(TrainingEpisode)
            .filter(TrainingEpisode.task_id == task_id)
            .order_by(TrainingEpisode.episode_num.asc())
            .all()
        )

        total = len(episodes)
        wins = 0
        losses = 0
        draws = 0
        games_with_result = 0
        for ep in episodes:
            extra = ep.extra_data or {}
            if extra.get("draw") is True:
                draws += 1
                continue
            win_flag = extra.get("win")
            if isinstance(win_flag, bool):
                games_with_result += 1
                if win_flag:
                    wins += 1
                else:
                    losses += 1
                continue
            if ep.win is not None:
                games_with_result += 1
                if ep.win:
                    wins += 1
                else:
                    losses += 1

        win_rate = round(wins / games_with_result, 4) if games_with_result else 0


        segment_size = 50
        phase_win_rates = []
        for i in range(0, total, segment_size):
            segment = episodes[i:i + segment_size]
            seg_with_result = [ep for ep in segment if ep.win is not None]
            seg_wins = sum(1 for ep in seg_with_result if ep.win)
            seg_avg_reward = sum(ep.reward or 0 for ep in segment) / len(segment) if segment else 0
            seg_win_rate = round(seg_wins / len(seg_with_result), 4) if seg_with_result else 0
            phase_win_rates.append({
                "start": i + 1,
                "end": min(i + segment_size, total),
                "win_rate": seg_win_rate,
                "avg_reward": round(seg_avg_reward, 2),
            })


        reward_distribution: Dict[str, int] = {}
        for ep in episodes:
            r = ep.reward or 0
            if r < -10:
                bucket = "< -10"
            elif r < -5:
                bucket = "-10 ~ -5"
            elif r < 0:
                bucket = "-5 ~ 0"
            elif r < 5:
                bucket = "0 ~ 5"
            elif r < 10:
                bucket = "5 ~ 10"
            else:
                bucket = "> 10"
            reward_distribution[bucket] = reward_distribution.get(bucket, 0) + 1


        length_distribution: Dict[str, int] = {}
        for ep in episodes:
            ln = ep.length or 0
            if ln < 100:
                bucket = "< 100"
            elif ln < 200:
                bucket = "100 ~ 200"
            elif ln < 500:
                bucket = "200 ~ 500"
            elif ln < 1000:
                bucket = "500 ~ 1000"
            else:
                bucket = "> 1000"
            length_distribution[bucket] = length_distribution.get(bucket, 0) + 1


        elo_history = []
        for ep in episodes:
            extra = ep.extra_data or {}
            elo = extra.get("elo") or extra.get("ego_elo")
            if elo is not None:
                elo_history.append({"episode": ep.episode_num, "elo": elo})


        survival_count = 0
        survival_rate_sum = 0.0
        survival_rate_count = 0
        kills_total = 0
        deaths_total = 0
        first_shot_kills = 0
        first_shots = 0
        first_shot_rate_sum = 0.0
        first_shot_rate_count = 0

        for ep in episodes:
            extra = ep.extra_data or {}
            sr = extra.get("survival_rate")
            if isinstance(sr, (int, float)):
                survival_rate_sum += float(sr)
                survival_rate_count += 1
            elif extra.get("survived") or ep.win:
                survival_count += 1
            kills_total += extra.get("kills", 0)
            deaths_total += extra.get("deaths", 0)
            fsr = extra.get("first_shot_kill_rate")
            if isinstance(fsr, (int, float)):
                first_shot_rate_sum += float(fsr)
                first_shot_rate_count += 1
            else:
                if extra.get("first_shot_kill"):
                    first_shot_kills += 1
                if extra.get("first_shot") is not None:
                    first_shots += 1

        if survival_rate_count > 0:
            survival_rate = round(survival_rate_sum / survival_rate_count, 4)
        else:
            survival_rate = round(survival_count / total, 4) if total > 0 else 0
        exchange_ratio = round(kills_total / deaths_total, 2) if deaths_total > 0 else kills_total
        if first_shot_rate_count > 0:
            first_shot_kill_rate = round(first_shot_rate_sum / first_shot_rate_count, 4)
        else:
            first_shot_kill_rate = round(first_shot_kills / first_shots, 4) if first_shots > 0 else 0

        return BattleStatsResponse(
            task_id=task_id,
            total_episodes=total,
            wins=wins,
            losses=losses,
            draws=draws,
            win_rate=win_rate,
            exchange_ratio=exchange_ratio,
            survival_rate=survival_rate,
            first_shot_kill_rate=first_shot_kill_rate,
            phase_win_rates=phase_win_rates,
            reward_distribution=reward_distribution,
            length_distribution=length_distribution,
            elo_history=elo_history,
        )
