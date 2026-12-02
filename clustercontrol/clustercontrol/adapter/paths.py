"""LAG repository path helpers."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

_LAG_ROOT: Optional[Path] = None


def get_lag_root() -> Path:
    global _LAG_ROOT
    if _LAG_ROOT is None:
        _LAG_ROOT = Path(__file__).resolve().parents[3]
    return _LAG_ROOT


def ensure_lag_import_path() -> Path:
    root = get_lag_root()
    root_str = str(root)
    # Editable layout: repo/clustercontrol/clustercontrol/* → import clustercontrol.overlay
    pkg_parent = str(root / "clustercontrol")
    if pkg_parent not in sys.path:
        sys.path.insert(0, pkg_parent)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)
    return root
