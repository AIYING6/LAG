"""Gap metrics unit tests."""

from clustercontrol.search_coverage import gap_metrics, init_grid_from_mission_geometry, mark_coverage_sensor_sector


def test_gap_metrics_all_uncovered():
    mg = {
        "search_area": {"type": "rect", "center": [120.0, 60.05], "width_km": 40.0, "height_km": 40.0},
        "coverage": {"grid_cell_km": 10.0},
    }
    grid = init_grid_from_mission_geometry(mg)
    stats = gap_metrics(grid)
    assert stats["uncovered_ratio"] == 1.0
    assert stats["gap_center_lat"] is not None


def test_gap_metrics_partial():
    mg = {
        "search_area": {"type": "rect", "center": [120.0, 60.05], "width_km": 40.0, "height_km": 40.0},
        "coverage": {"grid_cell_km": 10.0},
    }
    grid = init_grid_from_mission_geometry(mg)
    mark_coverage_sensor_sector(grid, 60.05, 120.0, heading_deg=0.0, range_m=50000.0)
    stats = gap_metrics(grid)
    assert 0.0 < stats["uncovered_ratio"] < 1.0
