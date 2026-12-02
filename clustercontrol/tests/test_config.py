"""Cluster settings apply independently of scenario fleet size."""

from types import SimpleNamespace

from clustercontrol.config import ClusterControlSettings, apply_cluster_settings, apply_preset_mission_requirements


def test_apply_preset_enables_path_planning_for_avoidance():
    combat = SimpleNamespace(
        enable_cluster_control=False,
        cluster_preset=None,
        cluster_decision_mode="open_loop",
        flight_mode="rule_only",
        enable_cluster_snapshot=True,
        enable_path_planning=False,
        path_planning_mode="",
        command_path_planning_linkage=False,
    )
    apply_preset_mission_requirements(combat, "cluster_avoidance")
    assert combat.enable_path_planning is True
    assert combat.path_planning_mode == "threat_avoidance"
    assert combat.command_path_planning_linkage is True


def test_apply_cluster_settings_does_not_fix_fleet_size():
    combat = SimpleNamespace(
        enable_cluster_control=False,
        cluster_preset=None,
        cluster_decision_mode="open_loop",
        flight_mode="rule_only",
        enable_cluster_snapshot=False,
        enable_path_planning=False,
        path_planning_mode="",
        command_path_planning_linkage=False,
    )
    settings = ClusterControlSettings(
        enable_cluster_control=True,
        cluster_preset="search",
        cluster_decision_mode="software_closed",
    )
    apply_cluster_settings(combat, settings)
    assert combat.enable_cluster_control is True
    assert combat.cluster_preset == "search"
    assert combat.cluster_decision_mode == "software_closed"
