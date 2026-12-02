"""Task-region partition for search preset — strip bands + agent assignment."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .search_coverage import search_area_to_bbox

StripAxis = str  # "lat" | "lon"
AgentPartition = Dict[str, Any]


def bbox_height_km(bbox: Mapping[str, float]) -> float:
    lat_span = float(bbox["max_lat"]) - float(bbox["min_lat"])
    return max(0.001, lat_span * 111.0)


def bbox_width_km(bbox: Mapping[str, float]) -> float:
    lon_span = float(bbox["max_lon"]) - float(bbox["min_lon"])
    lat_mid = (float(bbox["min_lat"]) + float(bbox["max_lat"])) / 2.0
    return max(0.001, lon_span * 111.0 * max(math.cos(math.radians(lat_mid)), 0.2))


def bbox_to_search_area(bbox: Mapping[str, float]) -> Dict[str, Any]:
    min_lat = float(bbox["min_lat"])
    max_lat = float(bbox["max_lat"])
    min_lon = float(bbox["min_lon"])
    max_lon = float(bbox["max_lon"])
    return {
        "type": "rect",
        "center": [(min_lon + max_lon) / 2.0, (min_lat + max_lat) / 2.0],
        "width_km": bbox_width_km(bbox),
        "height_km": bbox_height_km(bbox),
    }


def partition_search_strips(
    search_area: Mapping[str, Any],
    n_strips: int,
    *,
    axis: StripAxis = "lat",
) -> List[Dict[str, Any]]:
    """Divide a rectangular search area into ``n_strips`` equal bands."""
    n = max(1, int(n_strips))
    bbox = search_area_to_bbox(dict(search_area))
    if n == 1:
        return [bbox_to_search_area(bbox)]

    strips: List[Dict[str, Any]] = []
    if axis == "lon":
        min_v = float(bbox["min_lon"])
        max_v = float(bbox["max_lon"])
        span = max_v - min_v
        for idx in range(n):
            lo = min_v + span * idx / n
            hi = min_v + span * (idx + 1) / n
            sub = {
                "min_lat": float(bbox["min_lat"]),
                "max_lat": float(bbox["max_lat"]),
                "min_lon": lo,
                "max_lon": hi,
            }
            strips.append(bbox_to_search_area(sub))
    else:
        min_v = float(bbox["min_lat"])
        max_v = float(bbox["max_lat"])
        span = max_v - min_v
        for idx in range(n):
            lo = min_v + span * idx / n
            hi = min_v + span * (idx + 1) / n
            sub = {
                "min_lat": lo,
                "max_lat": hi,
                "min_lon": float(bbox["min_lon"]),
                "max_lon": float(bbox["max_lon"]),
            }
            strips.append(bbox_to_search_area(sub))
    return strips


def _agent_position_latlon(agent) -> Tuple[float, float]:
    if agent is None:
        return 0.0, 0.0
    get_geo = getattr(agent, "get_geodetic", None)
    if callable(get_geo):
        lon, lat, _ = get_geo()
        return float(lat), float(lon)
    get_pos = getattr(agent, "get_position", None)
    if callable(get_pos):
        pos = get_pos()
        return float(pos[1]), float(pos[0])
    return 0.0, 0.0


def _strip_center(strip: Mapping[str, Any], axis: StripAxis) -> float:
    center = strip.get("center") or [0.0, 0.0]
    if axis == "lon":
        return float(center[0])
    return float(center[1])


def assign_agents_to_strips(
    env,
    agent_ids: List[str],
    strips: List[Mapping[str, Any]],
    *,
    axis: StripAxis = "lat",
) -> Dict[str, Mapping[str, Any]]:
    """Assign agents to strips — stable index order (not spawn position)."""
    if not agent_ids or not strips:
        return {}
    ordered_agents = sorted(str(uid) for uid in agent_ids)
    if len(strips) == 1:
        return {ordered_agents[0]: strips[0]}

    count = min(len(ordered_agents), len(strips))
    return {ordered_agents[i]: strips[i] for i in range(count)}


def partition_agents_over_search_area(
    env,
    search_area: Mapping[str, Any],
    agent_ids: List[str],
    *,
    axis: StripAxis = "lat",
) -> Dict[str, AgentPartition]:
    """Return ``agent_id -> sub search_area`` for strip partitioning."""
    strips = partition_search_strips(search_area, len(agent_ids), axis=axis)
    return assign_agents_to_strips(env, agent_ids, strips, axis=axis)
