import argparse
from pathlib import Path

import numpy as np

from utils.swanlab_utils import (
    METRIC_PROFILE_CORE,
    categorize_metrics,
    prepare_metrics_for_logging,
    setup_run_dir,
)


def test_categorize_metrics_adds_prefix():
    raw = {
        "value_loss": 0.1,
        "episode_reward": 2.0,
        "average_episode_rewards": 2.5,
        "eval_average_episode_rewards": 5.0,
        "latest_elo": 1024.0,
    }
    out = categorize_metrics(raw)
    assert out["train/value_loss"] == 0.1
    assert out["episode/episode_reward"] == 2.0
    assert out["episode/average_episode_rewards"] == 2.5
    assert out["eval/eval_average_episode_rewards"] == 5.0
    assert out["eval/latest_elo"] == 1024.0


def test_core_profile_keeps_train_episode_rewards():
    raw = {
        "value_loss": 0.1,
        "episode_reward": 4.0,
        "average_episode_rewards": 5.0,
        "eval_average_episode_rewards": 3.0,
    }
    categorized = categorize_metrics(raw)
    filtered = prepare_metrics_for_logging(categorized, METRIC_PROFILE_CORE)
    assert filtered["episode/episode_reward"] == 4.0
    assert filtered["episode/average_episode_rewards"] == 5.0
    assert filtered["eval/eval_average_episode_rewards"] == 3.0


def test_sanitize_metrics_coerces_numpy():
    from utils.swanlab_utils import _sanitize_metrics

    metrics = {
        "train/value_loss": np.float32(0.5),
        "episode/episode_reward": np.array(-37.7),
    }
    sanitized = _sanitize_metrics(metrics)
    assert sanitized["train/value_loss"] == 0.5
    assert sanitized["episode/episode_reward"] == -37.7


def test_core_profile_keeps_eval_subsystem_metrics():
    metrics = {
        "eval/subsystem/comm_link_up_ratio": 0.95,
        "eval/subsystem/plan_progress_mean": 0.4,
        "train/clip_fraction": 0.05,
    }
    filtered = prepare_metrics_for_logging(metrics, METRIC_PROFILE_CORE)
    assert filtered["eval/subsystem/comm_link_up_ratio"] == 0.95
    assert "train/clip_fraction" not in filtered


def test_core_profile_filters_diagnostics():
    metrics = {
        "train/value_loss": 0.2,
        "train/clip_fraction": 0.05,
        "eval/eval_average_episode_rewards": 1.0,
    }
    filtered = prepare_metrics_for_logging(metrics, METRIC_PROFILE_CORE)
    assert "train/value_loss" in filtered
    assert "eval/eval_average_episode_rewards" in filtered
    assert "train/clip_fraction" not in filtered


def test_setup_run_dir_without_swanlab(tmp_path):
    parser = argparse.ArgumentParser()
    parser.add_argument("--use-swanlab", action="store_true", default=False)
    parser.add_argument("--env-name", default="JSBSim")
    parser.add_argument("--algorithm-name", default="ppo")
    parser.add_argument("--experiment-name", default="test")
    parser.add_argument("--seed", type=int, default=1)
    all_args = parser.parse_args([])

    run_dir, run = setup_run_dir(all_args, Path(tmp_path))
    assert run is None
    assert run_dir.name == "run1"
    assert run_dir.exists()


def test_swanlab_config_choices():
    from config import get_config

    parser = get_config()
    args = parser.parse_args([
        "--use-swanlab",
        "--swanlab-mode", "local",
        "--swanlab-metrics-profile", "diagnose",
    ])
    assert args.use_swanlab is True
    assert args.swanlab_mode == "local"
    assert args.swanlab_metrics_profile == "diagnose"


def test_tracker_selfplay_and_best_model():
    from types import SimpleNamespace

    args = SimpleNamespace(use_swanlab=False, swanlab_metrics_profile="core")
    tracker = __import__("utils.swanlab_utils", fromlist=["SwanLabTracker"]).SwanLabTracker(
        args, Path("dummy")
    )
    tracker.start_training()
    tracker.log_selfplay_results(2, 1, 0, step=100)
    assert tracker.win_count == 2
    assert tracker.lose_count == 1
    assert tracker.check_best_model(1.5, 100, source="train") is True
    assert tracker.check_best_model(1.0, 200, source="train") is False
    assert tracker.check_best_model(3.0, 300, source="eval") is True
