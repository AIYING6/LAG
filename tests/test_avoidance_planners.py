import numpy as np
import pytest

from envs.JSBSim.systems.path_planning.avoidance.geometry import path_is_safe
from envs.JSBSim.systems.path_planning.avoidance.models import (
    AvoidancePlanRequest,
    CylindricalThreatZone,
)
from envs.JSBSim.systems.path_planning.avoidance.registry import create_avoidance_planner


def build_request() -> AvoidancePlanRequest:
    return AvoidancePlanRequest(
        start_neu=np.array([0.0, 0.0, 1000.0]),
        goal_neu=np.array([12000.0, 0.0, 1000.0]),
        start_velocity_neu_mps=np.array([150.0, 0.0, 0.0]),
        start_heading_rad=0.0,
        threat_zones=[
            CylindricalThreatZone(
                source_id="sam-1",
                center_ne=np.array([6000.0, 0.0]),
                radius_m=1800.0,
                min_alt_m=0.0,
                max_alt_m=3000.0,
            )
        ],
        formation_radius_m=200.0,
        safety_margin_m=400.0,
        tracking_error_margin_m=100.0,
        grid_resolution_m=800.0,
        max_iterations=20000,
        min_turn_radius_m=1000.0,
        random_seed=1,
    )


@pytest.mark.parametrize(
    "algorithm",
    ["weighted_astar", "dstar_lite", "tangent_graph", "kinodynamic_rrt_star"],
)
def test_each_algorithm_returns_safe_goal_reaching_path(algorithm: str):
    request = build_request()
    result = create_avoidance_planner(algorithm).plan(request)

    assert result.valid, result.reason
    assert np.allclose(result.waypoints_neu[0], request.start_neu)
    assert np.allclose(result.waypoints_neu[-1], request.goal_neu)
    assert path_is_safe(
        result.waypoints_neu,
        request.threat_zones,
        request.effective_margin_m,
    )


def test_dstar_lite_replans_after_threat_change():
    request = build_request()
    planner = create_avoidance_planner("dstar_lite")
    first = planner.plan(request)
    assert first.valid

    request.threat_zones = tuple(request.threat_zones) + (
        CylindricalThreatZone(
            source_id="sam-2",
            center_ne=np.array([7000.0, -3000.0]),
            radius_m=1300.0,
            min_alt_m=0.0,
            max_alt_m=3000.0,
        ),
    )
    request.threat_version += 1
    second = planner.plan(request)

    assert second.valid
    assert second.threat_version == 1
    assert path_is_safe(second.waypoints_neu, request.threat_zones, request.effective_margin_m)


def test_algorithms_produce_visibly_different_detours():
    """Same geometry: A* short polyline, tangent hugging arcs, RRT* denser curve."""
    request = AvoidancePlanRequest(
        start_neu=np.array([0.0, 0.0, 1000.0]),
        goal_neu=np.array([12000.0, 0.0, 1000.0]),
        start_velocity_neu_mps=np.array([150.0, 0.0, 0.0]),
        start_heading_rad=0.0,
        threat_zones=[
            CylindricalThreatZone(
                source_id="sam-mid",
                center_ne=np.array([6000.0, 0.0]),
                radius_m=1800.0,
                min_alt_m=0.0,
                max_alt_m=3000.0,
            )
        ],
        formation_radius_m=100.0,
        safety_margin_m=300.0,
        tracking_error_margin_m=100.0,
        grid_resolution_m=800.0,
        max_iterations=25000,
        min_turn_radius_m=1200.0,
        planning_padding_m=12000.0,
        random_seed=7,
        workspace_min_ne=np.array([-2000.0, -7000.0]),
        workspace_max_ne=np.array([14000.0, 7000.0]),
    )
    from envs.JSBSim.systems.path_planning.avoidance.geometry import mean_signed_lateral_offset_m

    results = {
        name: create_avoidance_planner(name).plan(request)
        for name in ("weighted_astar", "tangent_graph", "kinodynamic_rrt_star")
    }
    for name, result in results.items():
        assert result.valid, f"{name}: {result.reason}"

    counts = {name: len(result.waypoints_neu) for name, result in results.items()}
    # A*: unsmoothed grid polyline; tangent: denser circular bow; RRT*: serpentine.
    assert results["weighted_astar"].metadata.get("style") == "grid_polyline"
    assert results["weighted_astar"].metadata.get("shortcut") is False
    assert results["tangent_graph"].metadata.get("style") == "tangent_graph"
    assert counts["tangent_graph"] >= 8, counts
    assert counts["kinodynamic_rrt_star"] >= 12, counts
    # Tangent should keep more arc samples than a coarse A* corner chain typically does,
    # or at least not collapse to a 2–3 point triangle.
    assert counts["tangent_graph"] >= min(counts["weighted_astar"], 10), counts

    lateral = {
        name: mean_signed_lateral_offset_m(
            result.waypoints_neu, request.start_neu, request.goal_neu
        )
        for name, result in results.items()
    }
    # Opposite flanks when workspace allows both: A* right (−E), tangent left (+E).
    assert lateral["weighted_astar"] < -400.0, lateral
    assert lateral["tangent_graph"] > 400.0, lateral
    # RRT serpentine should swing hard across East.
    rrt_e = np.asarray(results["kinodynamic_rrt_star"].waypoints_neu)[:, 1]
    assert float(np.max(rrt_e) - np.min(rrt_e)) > 2500.0, float(np.max(rrt_e) - np.min(rrt_e))


def test_weighted_astar_stays_inside_workspace():
    """Planning must not exit the operational NEU workspace when it is provided."""
    request = AvoidancePlanRequest(
        start_neu=np.array([0.0, 0.0, 1000.0]),
        goal_neu=np.array([10000.0, 0.0, 1000.0]),
        start_velocity_neu_mps=np.array([150.0, 0.0, 0.0]),
        start_heading_rad=0.0,
        threat_zones=[
            CylindricalThreatZone(
                source_id="sam-mid",
                center_ne=np.array([5000.0, 0.0]),
                radius_m=1800.0,
                min_alt_m=0.0,
                max_alt_m=3000.0,
            )
        ],
        formation_radius_m=50.0,
        safety_margin_m=200.0,
        tracking_error_margin_m=50.0,
        grid_resolution_m=800.0,
        max_iterations=25000,
        min_turn_radius_m=1000.0,
        planning_padding_m=20000.0,
        random_seed=3,
        # Wide enough to clear the threat, still narrower than default padding.
        workspace_min_ne=np.array([-2000.0, -4500.0]),
        workspace_max_ne=np.array([12000.0, 4500.0]),
    )
    result = create_avoidance_planner("weighted_astar").plan(request)
    assert result.valid, result.reason
    for point in result.waypoints_neu:
        assert request.workspace_min_ne[0] - 1.0 <= point[0] <= request.workspace_max_ne[0] + 1.0
        assert request.workspace_min_ne[1] - 1.0 <= point[1] <= request.workspace_max_ne[1] + 1.0


def test_weighted_astar_fails_when_workspace_blocks_detour():
    """A workspace too narrow to clear threats should fail with an explicit reason."""
    request = AvoidancePlanRequest(
        start_neu=np.array([0.0, 0.0, 1000.0]),
        goal_neu=np.array([10000.0, 0.0, 1000.0]),
        start_velocity_neu_mps=np.array([150.0, 0.0, 0.0]),
        start_heading_rad=0.0,
        threat_zones=[
            CylindricalThreatZone(
                source_id="sam-wall",
                center_ne=np.array([5000.0, 0.0]),
                radius_m=2800.0,
                min_alt_m=0.0,
                max_alt_m=3000.0,
            )
        ],
        formation_radius_m=200.0,
        safety_margin_m=400.0,
        tracking_error_margin_m=100.0,
        grid_resolution_m=800.0,
        max_iterations=8000,
        min_turn_radius_m=1000.0,
        planning_padding_m=20000.0,
        random_seed=2,
        # Corridor too narrow to pass around the inflated threat cylinder.
        workspace_min_ne=np.array([-500.0, -500.0]),
        workspace_max_ne=np.array([10500.0, 500.0]),
    )
    result = create_avoidance_planner("weighted_astar").plan(request)
    assert not result.valid
    assert result.reason in {"no_safe_path_in_workspace", "path_outside_workspace"}


def test_weighted_astar_rate_limits_steep_altitude_change():
    """Takeoff ~800 m vs YAML goal ~6000 m must not hard-fail vertical_rate_limit."""
    request = AvoidancePlanRequest(
        start_neu=np.array([0.0, 0.0, 800.0]),
        goal_neu=np.array([12000.0, 0.0, 6000.0]),
        start_velocity_neu_mps=np.array([150.0, 0.0, 0.0]),
        start_heading_rad=0.0,
        threat_zones=[
            CylindricalThreatZone(
                source_id="sam-1",
                center_ne=np.array([6000.0, 500.0]),
                radius_m=2500.0,
                min_alt_m=-1000.0,
                max_alt_m=20000.0,
            )
        ],
        formation_radius_m=500.0,
        safety_margin_m=600.0,
        tracking_error_margin_m=300.0,
        grid_resolution_m=1000.0,
        max_iterations=20000,
        cruise_speed_mps=160.0,
        max_climb_rate_mps=20.0,
        max_descent_rate_mps=25.0,
        random_seed=1,
    )
    result = create_avoidance_planner("weighted_astar").plan(request)
    assert result.valid, result.reason
    assert result.metadata.get("altitude_rate_limited") is True
    assert result.waypoints_neu[-1][2] < 6000.0


def test_weighted_astar_uses_visible_gap_between_large_threats():
    """A 2 km map gap between 3 km threats must remain plannable after margin clamp."""
    from clustercontrol.avoidance_mission.path_manager import AvoidancePathManager

    radius = 3000.0
    edge_gap = 2000.0
    half = radius + edge_gap / 2.0
    threats = [
        CylindricalThreatZone(
            source_id="t1",
            center_ne=np.array([5000.0, -half]),
            radius_m=radius,
            min_alt_m=-1000.0,
            max_alt_m=20000.0,
        ),
        CylindricalThreatZone(
            source_id="t2",
            center_ne=np.array([5000.0, half]),
            radius_m=radius,
            min_alt_m=-1000.0,
            max_alt_m=20000.0,
        ),
    ]
    formation, safety, tracking = AvoidancePathManager._clamp_margins_for_corridors(
        formation_radius_m=250.0,
        safety_margin_m=800.0,
        tracking_error_margin_m=400.0,
        threat_zones=threats,
        grid_resolution_m=400.0,
    )
    request = AvoidancePlanRequest(
        start_neu=np.array([-2000.0, 0.0, 800.0]),
        goal_neu=np.array([10000.0, 0.0, 800.0]),
        start_velocity_neu_mps=np.array([160.0, 0.0, 0.0]),
        start_heading_rad=0.0,
        threat_zones=threats,
        formation_radius_m=formation,
        safety_margin_m=safety,
        tracking_error_margin_m=tracking,
        grid_resolution_m=400.0,
        workspace_min_ne=np.array([-11000.0, -5500.0]),
        workspace_max_ne=np.array([11000.0, 5500.0]),
        max_iterations=20000,
    )
    result = create_avoidance_planner("weighted_astar").plan(request)
    assert result.valid, result.reason
