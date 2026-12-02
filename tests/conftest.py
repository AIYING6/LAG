"""Shared pytest hooks for LAG maintenance regression."""

from __future__ import annotations

import pytest

_TORCH_SCENARIO_FRAGMENTS = (
    "HierarchySelfplay",
    "ShootMissile/SensorSelfplay",
    "ShootMissile/AssessmentAcceptance",
)


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "torch: requires PyTorch (hierarchical tasks, neural benchmark, training tests)",
    )


def _needs_torch(item) -> bool:
    if "torch" in item.keywords:
        return True
    nodeid = item.nodeid
    return any(fragment in nodeid for fragment in _TORCH_SCENARIO_FRAGMENTS)


def pytest_collection_modifyitems(config, items):
    torch_ok = True
    try:
        import torch  # noqa: F401
    except (ImportError, OSError):
        # OSError: Windows DLL init failure when user-site torch conflicts with venv
        torch_ok = False
    if not torch_ok:
        skip = pytest.mark.skip(
            reason="torch unavailable; run .\\scripts\\setup_venv.ps1 -Train and use .venv python"
        )
        for item in items:
            if _needs_torch(item):
                item.add_marker(skip)
