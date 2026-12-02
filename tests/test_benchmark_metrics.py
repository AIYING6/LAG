import os
import sys

import numpy as np
import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from scripts.benchmark.metrics import (
    EPISODE_CSV_FIELDS,
    EpisodeAccumulator,
    _command_plan_progress,
)


class _MockAgent:
    def __init__(self, uid, color, alive=True):
        self.uid = uid
        self.color = color
        self.is_alive = alive


class TestBenchmarkMetricsUnit:

    def test_command_plan_progress_mean_max(self):
        command = {
            "A0100": {"execution_metrics": {"plan_progress": 0.2}},
            "A0400": {"execution_metrics": {"plan_progress": 0.8}},
        }
        mean, maximum = _command_plan_progress(command)
        assert mean == pytest.approx(0.5)
        assert maximum == pytest.approx(0.8)

    def test_episode_accumulator_extended_fields(self):
        env = type(
            "Env",
            (),
            {
                "ego_ids": ["A0100"],
                "enm_ids": ["B0100"],
                "agents": {
                    "A0100": _MockAgent("A0100", "Red", True),
                    "B0100": _MockAgent("B0100", "Blue", False),
                },
                "current_step": 120,
            },
        )()
        acc = EpisodeAccumulator(env)
        acc.total_reward_ego = 10.5
        acc.total_reward_enm = -3.2
        acc.reposition_count = 2
        acc.comm_rtb_count = 1
        acc._comm_link_ratios = [0.8, 1.0]
        acc._comm_latencies = [50.0, 40.0]
        acc._formation_deviations = [120.0, 80.0]
        acc._formation_in_formation_ratios = [1.0, 0.5]
        acc._track_counts = [3.0, 5.0]
        acc.decision_steps = 4
        acc.engage_steps = 2
        acc.confidence_sum = 2.0
        acc.launch_attempts = 5
        acc.launch_failures = 2
        acc.launch_out_of_range_count = 1
        acc.launch_cooldown_count = 1
        acc.track_share_count = 7
        acc.termination_reason = "fuel_exhausted"
        acc.last_info = {
            "current_step": 120,
            "effectiveness": {
                "summary": {
                    "missiles_fired": 4,
                    "missiles_hit": 2,
                    "missile_efficiency": 0.5,
                    "first_shot_kill_rate": 0.25,
                    "mission_outcome": "Red_advantage",
                    "engagement_event_count": 6,
                },
                "teams": {
                    "Red": {"surviving_agents": 1, "kills": 1, "losses": 0},
                    "Blue": {"surviving_agents": 0, "kills": 0, "losses": 1},
                },
                "agents": {
                    "A0100": {"team": "Red", "detection_count": 3},
                    "B0100": {"team": "Blue", "detection_count": 1},
                },
            },
            "command_decision": {
                "A0100": {"execution_metrics": {"plan_progress": 0.75}, "confidence": 0.5},
            },
            "battlefield": {
                "Red": {"overall_score": 0.3, "advantage": "ADVANTAGE"},
                "Blue": {"overall_score": -0.2, "advantage": "DISADVANTAGE"},
            },
        }

        row = acc.build_row(
            experiment_id="test",
            method="rule_only",
            scenario="3v3/NoWeapon/AssessmentAcceptance",
            seed=0,
            episode=0,
            action_policy="zero",
            wall_time_s=12.0,
            terminated_early=True,
            model_dir="",
        )

        assert row["red_surviving"] == 1
        assert row["launch_fail_rate"] == pytest.approx(0.4)
        assert row["engage_step_ratio"] == pytest.approx(0.5)
        assert row["comm_link_up_ratio"] == pytest.approx(0.9)
        assert row["formation_spacing_error_mean"] == pytest.approx(100.0)
        assert row["mean_track_count"] == pytest.approx(4.0)
        assert row["termination_reason"] == "fuel_exhausted"
        assert row["steps_per_second"] == pytest.approx(10.0)
        assert set(row.keys()) == set(EPISODE_CSV_FIELDS)


class TestBenchmarkMetricsIntegration:

    def test_assessment_acceptance_episode_row(self):
        from scripts.benchmark.run_episodes import create_env, run_episode

        env = create_env("3v3/NoWeapon/AssessmentAcceptance")
        env.seed(0)
        try:
            rng = np.random.default_rng(0)
            _, accumulator, _ = run_episode(
                env,
                action_policy="zero",
                rng=rng,
                max_steps=8,
            )
            row = accumulator.build_row(
                experiment_id="test",
                method="rule_only",
                scenario="3v3/NoWeapon/AssessmentAcceptance",
                seed=0,
                episode=0,
                action_policy="zero",
                wall_time_s=0.1,
                terminated_early=False,
            )
            assert row["red_battlefield_score"] != ""
            assert row["blue_battlefield_score"] != ""
            assert "effectiveness" in accumulator.last_info
            assert row["comm_link_up_ratio"] != ""
        finally:
            env.close()

    def test_effectiveness_reported_at_max_steps_without_death(self):
        from scripts.benchmark.run_episodes import create_env

        env = create_env("3v3/NoWeapon/AssessmentAcceptance")
        env.seed(1)
        try:
            env.max_steps = 3
            combat = env.system_configs.get_combat()
            combat.effectiveness_report_interval = 999
            env.reset()
            info = {}
            sample = env.action_space.sample()
            actions = np.zeros((env.num_agents, *np.asarray(sample).shape), dtype=np.asarray(sample).dtype)
            for _ in range(3):
                _, _, _, _, info = env.step(actions)
            assert "effectiveness" in info
            assert "summary" in info["effectiveness"]
        finally:
            env.close()

    @pytest.mark.slow
    @pytest.mark.torch
    def test_shoot_missile_assessment_acceptance_loads(self):
        from scripts.benchmark.run_episodes import create_env

        env = create_env("3v3/ShootMissile/AssessmentAcceptance")
        env.seed(0)
        try:
            env.reset()
            combat = env.system_configs.get_combat()
            assert combat.enable_effectiveness_eval is True
            assert combat.enable_threat_assessment is True
        finally:
            env.close()
