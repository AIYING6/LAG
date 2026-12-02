import os
import sys

import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from runner.eval_trace import EvalTraceManager, _info_dict
from scripts.benchmark.metrics import EPISODE_CSV_FIELDS
from scripts.benchmark.trace_metrics import (
    EVAL_EPISODE_METRIC_KEYS,
    EVAL_STEP_ONLY_METRIC_KEYS,
    summarize_eval_episode_rows,
    summarize_eval_metrics,
)


class _Args:
    eval_trace = True
    eval_save_messages = False
    eval_step_log_interval = 1
    scenario_name = "3v3/NoWeapon/AssessmentAcceptance"
    seed = 0


class _Runner:
    use_eval = True
    n_eval_rollout_threads = 1
    save_dir = "."
    experiment_name = "test_exp"

    def __init__(self):
        self.all_args = _Args()


class TestEvalTraceHelpers:

    def test_info_dict_passthrough(self):
        assert _info_dict({"current_step": 3})["current_step"] == 3

    def test_summarize_eval_episode_rows(self):
        rows = [
            {"comm_link_up_ratio": 0.9, "plan_progress_mean": 0.5, "track_share_count": 4},
            {"comm_link_up_ratio": 1.0, "plan_progress_mean": 0.7, "track_share_count": 2},
        ]
        metrics = summarize_eval_episode_rows(rows)
        assert metrics["eval/subsystem/comm_link_up_ratio"] == pytest.approx(0.95)
        assert metrics["eval/subsystem/plan_progress_mean"] == pytest.approx(0.6)
        assert metrics["eval/subsystem/track_share_count"] == pytest.approx(3.0)

    def test_summarize_eval_metrics_includes_all_subsystems(self):
        episode_row = {key: 1.0 for key in EVAL_EPISODE_METRIC_KEYS}
        step_row = {key: 2.0 for key in EVAL_STEP_ONLY_METRIC_KEYS}
        metrics = summarize_eval_metrics([episode_row], [step_row])
        for key in EVAL_EPISODE_METRIC_KEYS:
            assert metrics[f"eval/subsystem/{key}"] == pytest.approx(1.0)
        for key in EVAL_STEP_ONLY_METRIC_KEYS:
            assert metrics[f"eval/subsystem/{key}"] == pytest.approx(2.0)
        assert len(EVAL_EPISODE_METRIC_KEYS) + len(EVAL_STEP_ONLY_METRIC_KEYS) == len(metrics)
        assert "comm_rtb_count" in EVAL_EPISODE_METRIC_KEYS
        assert "local_contact_count_mean" in EVAL_STEP_ONLY_METRIC_KEYS
        assert "path_planning_active_count" in EVAL_STEP_ONLY_METRIC_KEYS


class TestEvalTraceManager:

    def test_disabled_without_flag(self):
        runner = _Runner()
        runner.all_args.eval_trace = False
        manager = EvalTraceManager(runner)
        assert manager.enabled is False
        assert manager.begin_eval(100) is None
        assert manager.end_eval() == {}
