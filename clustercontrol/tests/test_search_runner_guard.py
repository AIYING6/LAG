"""Search/avoidance presets must use SessionRunner, not embedded JSBSim runner."""

from __future__ import annotations

import pytest

from clustercontrol.config import (
    AVOIDANCE_SESSION_RUNNER_MSG,
    SEARCH_SESSION_RUNNER_MSG,
    assert_cluster_preset_uses_session_runner,
    assert_search_uses_session_runner,
)


def test_assert_cluster_preset_rejects_search():
    with pytest.raises(RuntimeError, match="SessionRunner"):
        assert_cluster_preset_uses_session_runner("search")


def test_assert_cluster_preset_rejects_avoidance():
    with pytest.raises(RuntimeError, match="cluster_avoidance"):
        assert_cluster_preset_uses_session_runner("cluster_avoidance")
    assert "SessionRunner" in AVOIDANCE_SESSION_RUNNER_MSG


def test_assert_cluster_preset_allows_track_strike():
    assert_cluster_preset_uses_session_runner("track_strike")


def test_assert_search_uses_session_runner_alias():
    with pytest.raises(RuntimeError, match="SessionRunner"):
        assert_search_uses_session_runner("search")
    with pytest.raises(RuntimeError, match="cluster_avoidance"):
        assert_search_uses_session_runner("cluster_avoidance")


def test_search_session_runner_message():
    assert "SessionRunner" in SEARCH_SESSION_RUNNER_MSG
