"""Direct approach polylines for track-strike DETECT (search → approach → engage)."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np


def build_direct_approach_path(
    start_neu: np.ndarray,
    goal_neu: np.ndarray,
    *,
    num_waypoints: int = 5,
) -> List[np.ndarray]:
    """Evenly spaced NEU waypoints from start to goal (inclusive)."""
    start = np.asarray(start_neu, dtype=float).reshape(-1)
    goal = np.asarray(goal_neu, dtype=float).reshape(-1)
    n = max(2, int(num_waypoints))
    path: List[np.ndarray] = []
    for i in range(n):
        t = float(i) / float(n - 1)
        pt = start[:3] * (1.0 - t) + goal[:3] * t
        path.append(pt.copy())
    return path


def carrot_along_path(
    path: List[np.ndarray],
    position_neu: np.ndarray,
    *,
    index: int = 0,
    arrival_radius_m: float = 800.0,
) -> Tuple[Optional[np.ndarray], int]:
    """Advance index when near segment tip; return next carrot waypoint."""
    if not path:
        return None, 0
    pos = np.asarray(position_neu, dtype=float).reshape(-1)
    idx = max(0, min(int(index), len(path) - 1))
    while idx < len(path) - 1:
        tip = np.asarray(path[idx], dtype=float).reshape(-1)
        if float(np.linalg.norm(pos[:2] - tip[:2])) <= arrival_radius_m:
            idx += 1
            continue
        break
    return np.asarray(path[idx], dtype=float).copy(), idx


def path_goal_neu(path: List[np.ndarray]) -> Optional[np.ndarray]:
    if not path:
        return None
    return np.asarray(path[-1], dtype=float).copy()


def should_replan_approach(
    path: List[np.ndarray],
    new_goal_neu: np.ndarray,
    *,
    move_threshold_m: float = 1500.0,
) -> bool:
    old = path_goal_neu(path)
    if old is None:
        return True
    goal = np.asarray(new_goal_neu, dtype=float).reshape(-1)
    return float(np.linalg.norm(old[:2] - goal[:2])) >= move_threshold_m


def neu_path_to_latlon(env, path: List[np.ndarray]) -> List[Dict[str, float]]:
    from envs.JSBSim.utils.utils import NEU2LLA

    bfc = getattr(getattr(env, "config", None), "battle_field_center", None) or [120.0, 60.0, 0.0]
    lon0, lat0, alt0 = float(bfc[0]), float(bfc[1]), float(bfc[2])
    out: List[Dict[str, float]] = []
    for pt in path:
        arr = np.asarray(pt, dtype=float).reshape(-1)
        lon, lat, _alt = NEU2LLA(
            float(arr[0]),
            float(arr[1]),
            float(arr[2] if arr.size > 2 else 0.0),
            lon0,
            lat0,
            alt0,
        )
        out.append({"lat": float(lat), "lon": float(lon)})
    return out
