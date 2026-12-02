"""Search env factory."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

SEARCH_TASK_NAMES = frozenset({"cluster_search", "search"})

if TYPE_CHECKING:
    from .env import SearchEnv


def normalize_task_name(raw: Any) -> str:
    return str(raw or "").strip().lower()


def is_search_task_name(taskname: Any) -> bool:
    return normalize_task_name(taskname) in SEARCH_TASK_NAMES


def is_search_config(config: Any) -> bool:
    if config is None:
        return False
    if is_search_task_name(getattr(config, "task", None)):
        return True
    # search + track_strike share SearchEnv (identify / patrol / EO stack)
    return normalize_task_name(getattr(config, "cluster_preset", "")) in {
        "search",
        "track_strike",
    }


def is_search_env(env: Any) -> bool:
    if getattr(env, "IS_SEARCH_ENV", False):
        return True
    if getattr(getattr(env, "task", None), "IS_SEARCH_TASK", False):
        return True
    return is_search_config(getattr(env, "config", None))


def should_use_search_env(
    scenario_name: str,
    session_overlay: Optional[dict] = None,
    *,
    env_class_name: str = "MultipleCombat",
) -> bool:
    if env_class_name in ("SearchEnv", "Search"):
        return True
    overlay = session_overlay or {}
    if str(overlay.get("env_class", "")).lower() in ("searchenv", "search"):
        return True
    from envs.JSBSim.utils.utils import parse_config

    try:
        from clustercontrol.overlay import apply_session_overlay
    except ImportError:
        apply_session_overlay = None  # type: ignore

    config = parse_config(scenario_name)
    if session_overlay and apply_session_overlay is not None:
        apply_session_overlay(config, session_overlay)
    return is_search_config(config)


def create_search_env(scenario_name: str, session_overlay=None) -> "SearchEnv":
    from .env import SearchEnv

    return SearchEnv(scenario_name, session_overlay=session_overlay)


is_search_mission = is_search_env
