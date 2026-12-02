"""F-03 search simulation shell (BaseEnv, not combat)."""

from .factory import (
    SEARCH_TASK_NAMES,
    create_search_env,
    is_search_config,
    is_search_env,
    is_search_mission,
    should_use_search_env,
)
from .task import SearchMissionTask

__all__ = [
    "SEARCH_TASK_NAMES",
    "SearchEnv",
    "SearchMissionTask",
    "create_search_env",
    "is_search_config",
    "is_search_env",
    "is_search_mission",
    "should_use_search_env",
]


def __getattr__(name: str):
    if name == "SearchEnv":
        from .env import SearchEnv

        return SearchEnv
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
