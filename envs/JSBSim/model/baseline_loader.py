"""Load BaselineActor weights for hierarchical tasks."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from ..utils.utils import get_root_dir


def default_baseline_model_path() -> Path:
    override = os.environ.get("LAG_BASELINE_MODEL_PATH", "").strip()
    if override:
        return Path(override)
    return Path(get_root_dir()) / "model" / "baseline_model.pt"


def load_baseline_state_dict(model_path: Optional[os.PathLike] = None):
    """Load baseline low-level policy weights; raises with actionable errors."""
    path = Path(model_path) if model_path is not None else default_baseline_model_path()
    if not path.is_file():
        raise FileNotFoundError(
            f"Missing baseline low-level model: {path}\n"
            "Set LAG_BASELINE_MODEL_PATH to a compatible BaselineActor checkpoint, "
            "or place baseline_model.pt under envs/JSBSim/model/."
        )
    try:
        import torch
    except OSError as exc:
        raise OSError(
            "Failed to import torch for hierarchical task. "
            "On Windows, broken user-site torch often causes DLL errors. Try:\n"
            "  $env:PYTHONNOUSERSITE=1\n"
            "  python -m pip install torch --index-url https://download.pytorch.org/whl/cpu\n"
            "Then run scripts/run_torch.ps1 ..."
        ) from exc
    return torch.load(str(path), map_location=torch.device("cpu"), weights_only=True)


def load_baseline_actor(model_path: Optional[os.PathLike] = None):
    from .baseline_actor import BaselineActor

    actor = BaselineActor()
    actor.load_state_dict(load_baseline_state_dict(model_path))
    actor.eval()
    return actor
