"""Search coverage grid unit tests."""

from clustercontrol.search_coverage import (
    _angular_delta_deg,
    _bearing_deg,
    _cell_center,
    _meters_between_points,
    coverage_grid_cells,
    coverage_ratio,
    gap_metrics,
    init_coverage_grid,
    init_grid_from_mission_geometry,
    mark_coverage_sensor_sector,
    search_area_to_bbox,
)


def test_search_area_bbox_40km():
    bbox = search_area_to_bbox({"center": [120.0, 60.05], "width_km": 40.0, "height_km": 40.0})
    assert bbox["min_lat"] < 60.05 < bbox["max_lat"]
    assert bbox["min_lon"] < 120.0 < bbox["max_lon"]


def test_coverage_sector_marks_cells():
    mg = {
        "search_area": {"type": "rect", "center": [120.0, 60.05], "width_km": 40.0, "height_km": 40.0},
        "coverage": {"threshold": 0.85, "grid_cell_km": 10.0},
    }
    grid = init_grid_from_mission_geometry(mg)
    assert grid is not None
    mark_coverage_sensor_sector(grid, 60.05, 120.0, heading_deg=0.0, range_m=30000.0)
    assert coverage_ratio(grid) > 0.0
    cells = coverage_grid_cells(grid)
    assert len(cells) == int(grid["rows"]) * int(grid["cols"])
    assert any(c["covered"] for c in cells)


def test_coverage_marks_cell_when_sector_only_clips_corner():
    """Sector grazing a cell corner must paint it — center-only would miss."""
    grid = init_coverage_grid(
        {
            "min_lat": 60.0,
            "max_lat": 60.036,
            "min_lon": 120.0,
            "max_lon": 120.072,
        },
        rows=2,
        cols=2,
    )
    # NE cell (1,1): center outside a narrow eastbound fan; SW corner inside.
    aircraft_lat, aircraft_lon = 60.0185, 120.020
    heading_deg = 90.0
    range_m = 2500.0
    fov_deg = 30.0
    half_fov = fov_deg / 2.0
    clat, clon = _cell_center(grid, 1, 1)
    sw_lat = 60.018
    sw_lon = 120.036
    center_dist = _meters_between_points(aircraft_lat, aircraft_lon, clat, clon)
    center_bearing = _bearing_deg(aircraft_lat, aircraft_lon, clat, clon)
    sw_dist = _meters_between_points(aircraft_lat, aircraft_lon, sw_lat, sw_lon)
    sw_bearing = _bearing_deg(aircraft_lat, aircraft_lon, sw_lat, sw_lon)
    assert not (
        center_dist <= range_m and _angular_delta_deg(center_bearing, heading_deg) <= half_fov
    )
    assert sw_dist <= range_m and _angular_delta_deg(sw_bearing, heading_deg) <= half_fov

    mark_coverage_sensor_sector(
        grid,
        aircraft_lat,
        aircraft_lon,
        heading_deg=heading_deg,
        range_m=range_m,
        azimuth_fov_deg=fov_deg,
    )
    assert (1, 1) in grid["covered"]
