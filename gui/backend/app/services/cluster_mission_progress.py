"""
集群任务进度辅助：搜索覆盖率栅格、毁伤评估统计。
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Set, Tuple


def init_coverage_grid(
    bbox: Dict[str, float],
    *,
    rows: int = 6,
    cols: int = 6,
) -> Dict[str, Any]:
    min_lat = float(bbox.get("min_lat", 0.0))
    max_lat = float(bbox.get("max_lat", 1.0))
    min_lon = float(bbox.get("min_lon", 0.0))
    max_lon = float(bbox.get("max_lon", 1.0))
    return {
        "rows": max(2, int(rows)),
        "cols": max(2, int(cols)),
        "min_lat": min_lat,
        "max_lat": max_lat,
        "min_lon": min_lon,
        "max_lon": max_lon,
        "covered": set(),  # type: Set[Tuple[int, int]]
    }


_EARTH_RADIUS_M = 6371000.0


def _cell_for_point(grid: Dict[str, Any], lat: float, lon: float) -> Optional[Tuple[int, int]]:
    min_lat = float(grid["min_lat"])
    max_lat = float(grid["max_lat"])
    min_lon = float(grid["min_lon"])
    max_lon = float(grid["max_lon"])
    rows = int(grid["rows"])
    cols = int(grid["cols"])
    if max_lat <= min_lat or max_lon <= min_lon:
        return None
    eps = 1e-9
    if lat < min_lat - eps or lat > max_lat + eps or lon < min_lon - eps or lon > max_lon + eps:
        return None
    clamped_lat = min(max(lat, min_lat), max_lat)
    clamped_lon = min(max(lon, min_lon), max_lon)
    row = min(rows - 1, max(0, int((clamped_lat - min_lat) / (max_lat - min_lat) * rows)))
    col = min(cols - 1, max(0, int((clamped_lon - min_lon) / (max_lon - min_lon) * cols)))
    return row, col


def _cell_center(grid: Dict[str, Any], row: int, col: int) -> Tuple[float, float]:
    rows = int(grid["rows"])
    cols = int(grid["cols"])
    min_lat = float(grid["min_lat"])
    max_lat = float(grid["max_lat"])
    min_lon = float(grid["min_lon"])
    max_lon = float(grid["max_lon"])
    lat_step = (max_lat - min_lat) / rows
    lon_step = (max_lon - min_lon) / cols
    return min_lat + (row + 0.5) * lat_step, min_lon + (col + 0.5) * lon_step


def _meters_between_points(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    return 2.0 * _EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(max(1e-12, 1.0 - a)))


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_lon = math.radians(lon2 - lon1)
    y = math.sin(d_lon) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lon)
    bearing = math.degrees(math.atan2(y, x))
    return (bearing + 360.0) % 360.0


def _angular_delta_deg(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def _cells_along_segment(
    grid: Dict[str, Any],
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    *,
    sample_spacing_m: float = 80.0,
) -> Set[Tuple[int, int]]:
    """Return grid cells intersected by a movement segment."""
    cells: Set[Tuple[int, int]] = set()
    for lat, lon in ((lat1, lon1), (lat2, lon2)):
        cell = _cell_for_point(grid, lat, lon)
        if cell is not None:
            cells.add(cell)
    dist_m = _meters_between_points(lat1, lon1, lat2, lon2)
    if dist_m <= sample_spacing_m:
        return cells
    steps = max(2, int(math.ceil(dist_m / sample_spacing_m)))
    for idx in range(1, steps):
        t = idx / steps
        lat = lat1 + (lat2 - lat1) * t
        lon = lon1 + (lon2 - lon1) * t
        cell = _cell_for_point(grid, lat, lon)
        if cell is not None:
            cells.add(cell)
    return cells


def mark_coverage_path_cells(
    grid: Dict[str, Any],
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> None:
    """Mark every grid cell the aircraft passes through."""
    covered: Set[Tuple[int, int]] = grid["covered"]
    covered.update(_cells_along_segment(grid, lat1, lon1, lat2, lon2))


def effective_search_scan_range_m(grid: Dict[str, Any], range_m: float) -> float:
    """Scale radar sweep to at least cover a meaningful fraction of each grid cell."""
    rows = int(grid["rows"])
    cols = int(grid["cols"])
    min_lat = float(grid["min_lat"])
    max_lat = float(grid["max_lat"])
    min_lon = float(grid["min_lon"])
    max_lon = float(grid["max_lon"])
    lat_step = (max_lat - min_lat) / max(rows, 1)
    lon_step = (max_lon - min_lon) / max(cols, 1)
    center_lat = (min_lat + max_lat) / 2.0
    lat_m = lat_step * 111320.0
    lon_m = lon_step * 111320.0 * max(math.cos(math.radians(center_lat)), 0.01)
    cell_span_m = max(lat_m, lon_m, 1.0)
    return max(float(range_m), cell_span_m * 0.55)


def mark_coverage_sensor_sector(
    grid: Dict[str, Any],
    lat: float,
    lon: float,
    *,
    heading_deg: float,
    range_m: float,
    azimuth_fov_deg: float = 120.0,
) -> None:
    """Mark grid cells swept by the aircraft radar sector."""
    if range_m <= 0.0 or azimuth_fov_deg <= 0.0:
        mark_coverage_at_point(grid, lat, lon, radius_cells=0)
        return
    covered: Set[Tuple[int, int]] = grid["covered"]
    rows = int(grid["rows"])
    cols = int(grid["cols"])
    half_fov = max(5.0, float(azimuth_fov_deg)) / 2.0
    for row in range(rows):
        for col in range(cols):
            if (row, col) in covered:
                continue
            clat, clon = _cell_center(grid, row, col)
            dist_m = _meters_between_points(lat, lon, clat, clon)
            if dist_m > range_m:
                continue
            bearing = _bearing_deg(lat, lon, clat, clon)
            if _angular_delta_deg(bearing, heading_deg) <= half_fov:
                covered.add((row, col))
    mark_coverage_at_point(grid, lat, lon, radius_cells=0)


def mark_coverage_along_segment(
    grid: Dict[str, Any],
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    *,
    heading_deg: float,
    range_m: float,
    azimuth_fov_deg: float = 120.0,
    sample_spacing_m: float = 400.0,
) -> None:
    """Mark coverage while an aircraft moves between two positions."""
    dist_m = _meters_between_points(lat1, lon1, lat2, lon2)
    mark_coverage_path_cells(grid, lat1, lon1, lat2, lon2)
    if dist_m <= sample_spacing_m:
        mark_coverage_sensor_sector(
            grid, lat2, lon2,
            heading_deg=heading_deg,
            range_m=range_m,
            azimuth_fov_deg=azimuth_fov_deg,
        )
        return
    steps = max(2, int(math.ceil(dist_m / sample_spacing_m)))
    for idx in range(steps + 1):
        t = idx / steps
        lat = lat1 + (lat2 - lat1) * t
        lon = lon1 + (lon2 - lon1) * t
        mark_coverage_sensor_sector(
            grid, lat, lon,
            heading_deg=heading_deg,
            range_m=range_m,
            azimuth_fov_deg=azimuth_fov_deg,
        )


def mark_coverage_at_point(grid: Dict[str, Any], lat: float, lon: float, *, radius_cells: int = 0) -> None:
    cell = _cell_for_point(grid, lat, lon)
    if cell is None:
        return
    covered: Set[Tuple[int, int]] = grid["covered"]
    row, col = cell
    for dr in range(-radius_cells, radius_cells + 1):
        for dc in range(-radius_cells, radius_cells + 1):
            nr, nc = row + dr, col + dc
            if 0 <= nr < int(grid["rows"]) and 0 <= nc < int(grid["cols"]):
                covered.add((nr, nc))


def coverage_ratio(grid: Dict[str, Any]) -> float:
    total = int(grid["rows"]) * int(grid["cols"])
    if total <= 0:
        return 0.0
    return float(len(grid["covered"])) / float(total)


def uncovered_cell_center(grid: Dict[str, Any]) -> Optional[Dict[str, float]]:
    rows = int(grid["rows"])
    cols = int(grid["cols"])
    covered: Set[Tuple[int, int]] = grid["covered"]
    min_lat = float(grid["min_lat"])
    max_lat = float(grid["max_lat"])
    min_lon = float(grid["min_lon"])
    max_lon = float(grid["max_lon"])
    lat_step = (max_lat - min_lat) / rows
    lon_step = (max_lon - min_lon) / cols
    for row in range(rows):
        for col in range(cols):
            if (row, col) in covered:
                continue
            return {
                "lat": min_lat + (row + 0.5) * lat_step,
                "lon": min_lon + (col + 0.5) * lon_step,
                "alt": 6500.0,
            }
    return None


def coverage_summary(grid: Optional[Dict[str, Any]], *, target_ratio: float = 0.85) -> Dict[str, Any]:
    if not grid:
        return {"enabled": False}
    ratio = coverage_ratio(grid)
    rows = int(grid["rows"])
    cols = int(grid["cols"])
    total = rows * cols
    covered_count = len(grid["covered"])
    return {
        "enabled": True,
        "coverage_ratio": round(ratio, 4),
        "coverage_percent": round(ratio * 100.0, 1),
        "covered_cells": covered_count,
        "total_cells": total,
        "target_ratio": target_ratio,
        "target_met": ratio >= target_ratio,
        "grid_rows": rows,
        "grid_cols": cols,
    }


def coverage_grid_cells(grid: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """导出栅格单元（用于前端可视化）。"""
    if not grid:
        return []
    rows = int(grid["rows"])
    cols = int(grid["cols"])
    min_lat = float(grid["min_lat"])
    max_lat = float(grid["max_lat"])
    min_lon = float(grid["min_lon"])
    max_lon = float(grid["max_lon"])
    lat_step = (max_lat - min_lat) / rows
    lon_step = (max_lon - min_lon) / cols
    covered: Set[Tuple[int, int]] = grid.get("covered") or set()
    cells: List[Dict[str, Any]] = []
    for row in range(rows):
        for col in range(cols):
            cells.append({
                "row": row,
                "col": col,
                "covered": (row, col) in covered,
                "bounds": {
                    "min_lat": min_lat + row * lat_step,
                    "max_lat": min_lat + (row + 1) * lat_step,
                    "min_lon": min_lon + col * lon_step,
                    "max_lon": min_lon + (col + 1) * lon_step,
                },
            })
    return cells


def strike_bda_summary(
    *,
    red_uids: List[str],
    alive_by_uid: Dict[str, bool],
    destroyed_ids: List[str],
    restrike_pending: bool = False,
) -> Dict[str, Any]:
    alive = [uid for uid in red_uids if alive_by_uid.get(uid, False)]
    return {
        "targets_total": len(red_uids),
        "targets_alive": len(alive),
        "targets_destroyed": len(destroyed_ids),
        "destroyed_ids": list(destroyed_ids),
        "alive_ids": alive,
        "restrike_pending": restrike_pending,
        "mission_complete": len(red_uids) > 0 and len(alive) == 0,
    }


__all__ = [
    "init_coverage_grid",
    "mark_coverage_at_point",
    "mark_coverage_path_cells",
    "mark_coverage_sensor_sector",
    "mark_coverage_along_segment",
    "effective_search_scan_range_m",
    "coverage_ratio",
    "uncovered_cell_center",
    "coverage_summary",
    "coverage_grid_cells",
    "strike_bda_summary",
]
