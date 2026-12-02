from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class StepContext:
    """Per-step simulation context passed through the scheduler pipeline."""

    env: Any
    step_index: int
    info: Dict[str, Any] = field(default_factory=dict)
    actions: Optional[Dict[str, Any]] = None
    dt: float = 0.0

    @classmethod
    def from_env(cls, env, actions: Dict[str, Any], info: Dict[str, Any]) -> "StepContext":
        return cls(
            env=env,
            step_index=env.current_step,
            info=info,
            actions=actions,
            dt=env.time_interval,
        )
