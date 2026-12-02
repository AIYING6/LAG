import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from scripts.benchmark.metrics import EPISODE_CSV_FIELDS
from scripts.benchmark.trace_metrics import (
    EVENT_CSV_FIELDS,
    MESSAGE_CSV_FIELDS,
    STEP_CSV_FIELDS,
    EpisodeTraceRecorder,
)
from scripts.benchmark.run_episodes import create_env, run_episode


class TestBenchmarkTraceUnit:

    def test_step_and_event_field_sets(self):
        assert "comm_link_up_ratio" in STEP_CSV_FIELDS
        assert "mean_threat_score" in STEP_CSV_FIELDS
        assert "subsystem" in EVENT_CSV_FIELDS
        assert "msg_type" in MESSAGE_CSV_FIELDS
        for field in (
            "mean_threat_score",
            "comm_degraded_ratio",
            "mesh_reachable_mean",
            "shared_aircraft_count_mean",
            "path_planning_active_ratio",
        ):
            assert field in EPISODE_CSV_FIELDS

    def test_episode_trace_aggregates_from_steps(self):
        env = type("Env", (), {"num_agents": 6, "time_interval": 0.2, "current_step": 0})()
        recorder = EpisodeTraceRecorder(env, record_steps=True, record_events=False)
        recorder.set_episode_meta(
            experiment_id="t",
            method="m",
            scenario="s",
            seed=0,
            episode=0,
        )
        recorder._step_rows = [
            {"mean_threat_score": 0.2, "imminent_threat_count": 0, "comm_degraded_ratio": 0.1,
             "comm_mesh_size_mean": 2.0, "shared_aircraft_count_mean": 1.0, "path_planning_active_count": 3},
            {"mean_threat_score": 0.4, "imminent_threat_count": 1, "comm_degraded_ratio": 0.0,
             "comm_mesh_size_mean": 3.0, "shared_aircraft_count_mean": 2.0, "path_planning_active_count": 0},
        ]
        agg = recorder.episode_trace_aggregates()
        assert agg["mean_threat_score"] == pytest.approx(0.3)
        assert agg["imminent_threat_step_ratio"] == pytest.approx(0.5)
        assert agg["mesh_reachable_mean"] == pytest.approx(2.5)


class TestBenchmarkTraceIntegration:

    def test_assessment_acceptance_writes_trace_csv(self, tmp_path):
        env = create_env("3v3/NoWeapon/AssessmentAcceptance")
        env.seed(0)
        try:
            trace = EpisodeTraceRecorder(
                env,
                record_steps=True,
                record_events=True,
                record_messages=True,
            )
            trace.set_episode_meta(
                experiment_id="trace_test",
                method="rule_only",
                scenario="3v3/NoWeapon/AssessmentAcceptance",
                seed=0,
                episode=0,
            )
            rng = np.random.default_rng(0)
            _, recorder, _ = run_episode(
                env,
                action_policy="zero",
                rng=rng,
                max_steps=12,
                trace=trace,
            )
            row = recorder.build_row(
                experiment_id="trace_test",
                method="rule_only",
                scenario="3v3/NoWeapon/AssessmentAcceptance",
                seed=0,
                episode=0,
                action_policy="zero",
                wall_time_s=0.5,
                terminated_early=False,
            )
            assert set(row.keys()) == set(EPISODE_CSV_FIELDS)
            assert row["comm_link_up_ratio"] != ""
            assert len(recorder.step_rows) >= 1
            assert all(set(step.keys()) == set(STEP_CSV_FIELDS) for step in recorder.step_rows)
            assert len(recorder.event_rows) >= 1
            subsystems = {event["subsystem"] for event in recorder.event_rows}
            assert "communication" in subsystems or "command" in subsystems

            from scripts.benchmark.trace_metrics import append_csv_rows

            out = tmp_path / "steps.csv"
            append_csv_rows(out, STEP_CSV_FIELDS, recorder.step_rows, write_header=True)
            assert out.exists()
            assert out.read_text(encoding="utf-8").count("\n") >= 2
        finally:
            env.close()
