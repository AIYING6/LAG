"""Geometry and safety checks shared by all avoidance planners."""

from __future__ import annotations

from typing import Iterable, List, Optional, Sequence, Tuple

import numpy as np

from .models import AvoidancePlanRequest, CylindricalThreatZone


def endpoint_blocking_zones(
    zones: Sequence[CylindricalThreatZone],
) -> List[CylindricalThreatZone]:
    """Static/runtime keep-outs that may invalidate start/goal.

    Dynamic enemy/missile bubbles move; they must not hard-fail the goal at plan time.
    """
    return [zone for zone in zones if not bool(getattr(zone, "is_dynamic", False))]


def workspace_bounds(request: AvoidancePlanRequest) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """Return (min_ne, max_ne) when the request carries an operational workspace."""
    if request.workspace_min_ne is None or request.workspace_max_ne is None:
        return None
    minimum = np.asarray(request.workspace_min_ne, dtype=float)[:2].copy()
    maximum = np.asarray(request.workspace_max_ne, dtype=float)[:2].copy()
    if not np.all(np.isfinite(minimum)) or not np.all(np.isfinite(maximum)):
        return None
    if np.any(minimum > maximum):
        return None
    return minimum, maximum


def point_in_ne_bounds(
    point_ne: np.ndarray,
    minimum_ne: np.ndarray,
    maximum_ne: np.ndarray,
    *,
    eps_m: float = 1.0,
) -> bool:
    point = np.asarray(point_ne, dtype=float)[:2]
    return bool(
        np.all(point >= np.asarray(minimum_ne, dtype=float)[:2] - eps_m)
        and np.all(point <= np.asarray(maximum_ne, dtype=float)[:2] + eps_m)
    )


def path_in_ne_bounds(
    points: Sequence[np.ndarray],
    minimum_ne: np.ndarray,
    maximum_ne: np.ndarray,
    *,
    eps_m: float = 1.0,
) -> bool:
    return all(point_in_ne_bounds(point, minimum_ne, maximum_ne, eps_m=eps_m) for point in points)


def intersect_bounds_with_workspace(
    minimum_ne: np.ndarray,
    maximum_ne: np.ndarray,
    request: AvoidancePlanRequest,
) -> Tuple[np.ndarray, np.ndarray]:
    """Clip padded planning bounds to the operational workspace when present."""
    out_min = np.asarray(minimum_ne, dtype=float).copy()
    out_max = np.asarray(maximum_ne, dtype=float).copy()
    workspace = workspace_bounds(request)
    if workspace is None:
        return out_min, out_max
    ws_min, ws_max = workspace
    out_min[:2] = np.maximum(out_min[:2], ws_min)
    out_max[:2] = np.minimum(out_max[:2], ws_max)
    return out_min, out_max


def bounds_are_valid(minimum_ne: np.ndarray, maximum_ne: np.ndarray) -> bool:
    minimum = np.asarray(minimum_ne, dtype=float)
    maximum = np.asarray(maximum_ne, dtype=float)
    return bool(np.all(np.isfinite(minimum)) and np.all(np.isfinite(maximum)) and np.all(minimum <= maximum))


def point_in_workspace(
    point_neu: np.ndarray,
    request: AvoidancePlanRequest,
    *,
    eps_m: float = 1.0,
    eps_deg: float = 1.0e-5,
) -> bool:
    """Hard workspace test. Prefer lat/lon bbox (matches Web purple rectangle)."""
    bbox = request.workspace_bbox_lla
    origin = request.geo_origin_lla
    if bbox is not None and origin is not None:
        from envs.JSBSim.utils.utils import NEU2LLA

        point = np.asarray(point_neu, dtype=float)
        alt = float(point[2]) if point.size >= 3 else 0.0
        lon, lat, _ = NEU2LLA(
            float(point[0]),
            float(point[1]),
            alt,
            float(origin[0]),
            float(origin[1]),
            float(origin[2]),
        )
        return bool(
            float(bbox["min_lat"]) - eps_deg <= lat <= float(bbox["max_lat"]) + eps_deg
            and float(bbox["min_lon"]) - eps_deg <= lon <= float(bbox["max_lon"]) + eps_deg
        )
    workspace = workspace_bounds(request)
    if workspace is None:
        return True
    return point_in_ne_bounds(point_neu, workspace[0], workspace[1], eps_m=eps_m)


def path_in_workspace(
    points: Sequence[np.ndarray],
    request: AvoidancePlanRequest,
    *,
    sample_spacing_m: float = 200.0,
) -> bool:
    if not points:
        return False
    if not all(point_in_workspace(point, request) for point in points):
        return False
    # NEU chords can exit a lat/lon rectangle even when endpoints stay inside.
    for index in range(1, len(points)):
        for sample in segment_samples(points[index - 1], points[index], sample_spacing_m):
            if not point_in_workspace(sample, request):
                return False
    return True


def validate_workspace_endpoints(request: AvoidancePlanRequest) -> Optional[str]:
    """Return a failure reason if start/goal lie outside the workspace."""
    if request.workspace_bbox_lla is None and workspace_bounds(request) is None:
        return None
    if not point_in_workspace(request.start_neu, request):
        return "start_outside_workspace"
    if not point_in_workspace(request.goal_neu, request):
        return "goal_outside_workspace"
    return None


def inscribed_neu_bounds_from_lla_bbox(
    bbox: dict,
    *,
    lon0: float,
    lat0: float,
    alt0: float = 0.0,
    inset_m: float = 80.0,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """Largest NEU AABB that stays inside the lat/lon operational rectangle."""
    try:
        min_lat = float(bbox["min_lat"])
        max_lat = float(bbox["max_lat"])
        min_lon = float(bbox["min_lon"])
        max_lon = float(bbox["max_lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if min_lat >= max_lat or min_lon >= max_lon:
        return None

    from envs.JSBSim.utils.utils import LLA2NEU, NEU2LLA

    corners = [
        LLA2NEU(min_lon, min_lat, 0.0, lon0, lat0, alt0),
        LLA2NEU(max_lon, min_lat, 0.0, lon0, lat0, alt0),
        LLA2NEU(min_lon, max_lat, 0.0, lon0, lat0, alt0),
        LLA2NEU(max_lon, max_lat, 0.0, lon0, lat0, alt0),
    ]
    stacked = np.asarray(corners, dtype=float)[:, :2]
    circ_min = np.min(stacked, axis=0)
    circ_max = np.max(stacked, axis=0)
    center = 0.5 * (circ_min + circ_max)
    half = 0.5 * (circ_max - circ_min)
    if np.any(half <= 1.0):
        return None

    def _box_inside(scale: float) -> bool:
        mn = center - half * scale
        mx = center + half * scale
        probes = [
            (mn[0], mn[1]),
            (mn[0], mx[1]),
            (mx[0], mn[1]),
            (mx[0], mx[1]),
            (center[0], mn[1]),
            (center[0], mx[1]),
            (mn[0], center[1]),
            (mx[0], center[1]),
        ]
        for north, east in probes:
            lon, lat, _ = NEU2LLA(float(north), float(east), 0.0, lon0, lat0, alt0)
            if not (min_lat <= lat <= max_lat and min_lon <= lon <= max_lon):
                return False
        return True

    lo, hi = 0.05, 1.0
    best = 0.05
    for _ in range(28):
        mid = 0.5 * (lo + hi)
        if _box_inside(mid):
            best = mid
            lo = mid
        else:
            hi = mid
    mn = center - half * best
    mx = center + half * best
    inset = max(float(inset_m), 0.0)
    mn = mn + inset
    mx = mx - inset
    if np.any(mn >= mx):
        return circ_min + inset, circ_max - inset
    return mn, mx


def signed_lateral_offset_m(
    point_ne: np.ndarray,
    start_ne: np.ndarray,
    goal_ne: np.ndarray,
) -> float:
    """Signed offset relative to start→goal: positive = left of travel direction."""
    start = np.asarray(start_ne, dtype=float)[:2]
    goal = np.asarray(goal_ne, dtype=float)[:2]
    point = np.asarray(point_ne, dtype=float)[:2]
    direction = goal - start
    length = float(np.linalg.norm(direction))
    if length < 1.0:
        return float(point[1] - start[1])
    unit = direction / length
    left = np.array([-unit[1], unit[0]], dtype=float)
    return float(np.dot(point - start, left))


def mean_signed_lateral_offset_m(
    points: Sequence[np.ndarray],
    start_ne: np.ndarray,
    goal_ne: np.ndarray,
) -> float:
    if points is None:
        return 0.0
    try:
        count = len(points)
    except TypeError:
        return 0.0
    if count <= 0:
        return 0.0
    return float(
        np.mean(
            [signed_lateral_offset_m(point, start_ne, goal_ne) for point in points]
        )
    )


def lateral_preference_cost(
    point_ne: np.ndarray,
    request: AvoidancePlanRequest,
    *,
    preference: float,
    weight_m: float,
) -> float:
    """Soft cost that pushes the path to the preferred side of the corridor.

    preference > 0 → prefer left of start→goal; < 0 → prefer right.
    """
    pref = float(preference)
    if abs(pref) < 1.0e-9 or weight_m <= 0.0:
        return 0.0
    lateral = signed_lateral_offset_m(point_ne, request.start_neu, request.goal_neu)
    # Penalize being on the non-preferred side (and lightly reward preferred side).
    wrong_side = max(0.0, -pref * lateral)
    return float(wrong_side * float(weight_m) / 1000.0)


def wrap_pi(angle: float) -> float:
    return float((float(angle) + np.pi) % (2.0 * np.pi) - np.pi)


def polyline_length(points: Sequence[np.ndarray]) -> float:
    if len(points) < 2:
        return 0.0
    return float(sum(np.linalg.norm(np.asarray(points[i]) - np.asarray(points[i - 1])) for i in range(1, len(points))))


def segment_samples(p1: np.ndarray, p2: np.ndarray, spacing_m: float = 200.0) -> List[np.ndarray]:
    a = np.asarray(p1, dtype=float)
    b = np.asarray(p2, dtype=float)
    distance = float(np.linalg.norm(b - a))
    count = max(int(np.ceil(distance / max(float(spacing_m), 1.0))), 1)
    return [(1.0 - t) * a + t * b for t in np.linspace(0.0, 1.0, count + 1)]


def segment_is_safe(
    p1: np.ndarray,
    p2: np.ndarray,
    zones: Sequence[CylindricalThreatZone],
    margin_m: float,
    *,
    sample_spacing_m: float = 150.0,
) -> bool:
    for point in segment_samples(p1, p2, sample_spacing_m):
        if any(zone.contains(point, margin_m) for zone in zones):
            return False
    return True


def path_is_safe(
    points: Sequence[np.ndarray],
    zones: Sequence[CylindricalThreatZone],
    margin_m: float,
    *,
    sample_spacing_m: float = 150.0,
) -> bool:
    if len(points) < 2:
        return False
    return all(
        segment_is_safe(points[i - 1], points[i], zones, margin_m, sample_spacing_m=sample_spacing_m)
        for i in range(1, len(points))
    )


def escape_point_outside_threats(
    start_neu: np.ndarray,
    zones: Sequence[CylindricalThreatZone],
    margin_m: float,
    *,
    pad_m: float = 80.0,
    goal_neu: Optional[np.ndarray] = None,
) -> Optional[np.ndarray]:
    """Project a start pose out of blocking cylinders so replanning can continue.

    Used when Web adds a threat on top of the current formation: planners reject
    start_inside_threat, so we exit radially then plan from the escape pose.
    """
    start = np.asarray(start_neu, dtype=float).reshape(-1)
    if start.size < 3:
        return None
    point = start[:3].copy()
    blockers = [zone for zone in zones if zone.contains(point, margin_m)]
    if not blockers:
        return None

    goal_xy = None
    if goal_neu is not None:
        goal = np.asarray(goal_neu, dtype=float).reshape(-1)
        if goal.size >= 2:
            goal_xy = goal[:2]

    for _ in range(8):
        blockers = [zone for zone in zones if zone.contains(point, margin_m)]
        if not blockers:
            return point
        # Escape the deepest penetration first.
        zone = max(
            blockers,
            key=lambda item: float(item.radius_m) + float(margin_m) - float(np.linalg.norm(point[:2] - item.center_ne)),
        )
        center = np.asarray(zone.center_ne, dtype=float)
        delta = point[:2] - center
        dist = float(np.linalg.norm(delta))
        need = float(zone.radius_m) + float(margin_m) + float(pad_m)
        if dist < 1.0e-3:
            if goal_xy is not None and float(np.linalg.norm(goal_xy - center)) > 1.0e-3:
                direction = (goal_xy - center) / float(np.linalg.norm(goal_xy - center))
            else:
                direction = np.array([1.0, 0.0], dtype=float)
        else:
            direction = delta / dist
        point = point.copy()
        point[:2] = center + direction * need

    if any(zone.contains(point, margin_m) for zone in zones):
        return None
    return point


def min_path_clearance_m(
    points: Sequence[np.ndarray],
    zones: Sequence[CylindricalThreatZone],
    margin_m: float,
) -> float:
    if not zones:
        return float("inf")
    clearance = float("inf")
    for i in range(1, len(points)):
        for point in segment_samples(points[i - 1], points[i], 150.0):
            for zone in zones:
                clearance = min(clearance, zone.clearance_m(point, margin_m))
    return clearance


def path_threat_exposure(
    points: Sequence[np.ndarray],
    zones: Sequence[CylindricalThreatZone],
    margin_m: float,
) -> float:
    if len(points) < 2 or not zones:
        return 0.0
    exposed_length = 0.0
    total_length = 0.0
    for i in range(1, len(points)):
        samples = segment_samples(points[i - 1], points[i], 200.0)
        segment_length = float(np.linalg.norm(np.asarray(points[i]) - np.asarray(points[i - 1])))
        total_length += segment_length
        if not samples:
            continue
        local = 0.0
        for point in samples:
            risk = 0.0
            for zone in zones:
                clearance = zone.clearance_m(point, margin_m)
                if clearance <= 0.0:
                    risk = max(risk, zone.threat_level)
                elif clearance < max(zone.radius_m, 1.0):
                    risk = max(risk, zone.threat_level * (1.0 - clearance / max(zone.radius_m, 1.0)))
            local += risk
        exposed_length += segment_length * local / len(samples)
    return float(np.clip(exposed_length / max(total_length, 1.0), 0.0, 1.0))


def shortcut_smooth(
    points: Sequence[np.ndarray],
    zones: Sequence[CylindricalThreatZone],
    margin_m: float,
    *,
    request: Optional[AvoidancePlanRequest] = None,
) -> List[np.ndarray]:
    """Remove unnecessary vertices without introducing a threat/workspace cut."""
    if len(points) <= 2:
        return [np.asarray(point, dtype=float).copy() for point in points]
    result = [np.asarray(points[0], dtype=float).copy()]
    index = 0
    while index < len(points) - 1:
        chosen = index + 1
        for candidate in range(len(points) - 1, index + 1, -1):
            if not segment_is_safe(points[index], points[candidate], zones, margin_m):
                continue
            if request is not None and not path_in_workspace(
                [points[index], points[candidate]],
                request,
                sample_spacing_m=150.0,
            ):
                continue
            chosen = candidate
            break
        result.append(np.asarray(points[chosen], dtype=float).copy())
        index = chosen
    return result


def interpolate_altitude(points_2d: Sequence[np.ndarray], start_alt_m: float, goal_alt_m: float) -> List[np.ndarray]:
    if not points_2d:
        return []
    planar = [np.asarray(point, dtype=float)[:2] for point in points_2d]
    segment_lengths = [float(np.linalg.norm(planar[i] - planar[i - 1])) for i in range(1, len(planar))]
    total = max(sum(segment_lengths), 1.0)
    out: List[np.ndarray] = []
    travelled = 0.0
    for i, point in enumerate(planar):
        if i > 0:
            travelled += segment_lengths[i - 1]
        ratio = travelled / total
        altitude = (1.0 - ratio) * float(start_alt_m) + ratio * float(goal_alt_m)
        out.append(np.array([float(point[0]), float(point[1]), altitude], dtype=float))
    return out


def validate_vertical_rates(
    points: Sequence[np.ndarray],
    cruise_speed_mps: float,
    max_climb_rate_mps: float,
    max_descent_rate_mps: float,
) -> bool:
    for i in range(1, len(points)):
        p1 = np.asarray(points[i - 1], dtype=float)
        p2 = np.asarray(points[i], dtype=float)
        horizontal = float(np.linalg.norm(p2[:2] - p1[:2]))
        dt = horizontal / max(float(cruise_speed_mps), 1.0)
        if dt <= 1.0e-6:
            continue
        rate = float((p2[2] - p1[2]) / dt)
        if rate > float(max_climb_rate_mps) + 1.0e-6:
            return False
        if rate < -float(max_descent_rate_mps) - 1.0e-6:
            return False
    return True


def enforce_vertical_rate_limits(
    points: Sequence[np.ndarray],
    cruise_speed_mps: float,
    max_climb_rate_mps: float,
    max_descent_rate_mps: float,
) -> List[np.ndarray]:
    """Clamp altitude steps so climb/descent rates stay within aircraft limits.

    Horizontal geometry is preserved. The final waypoint altitude may stop short of
    the original goal altitude when the route is too short for the climb.
    """
    if len(points) < 2:
        return [np.asarray(point, dtype=float)[:3].copy() for point in points]
    out = [np.asarray(point, dtype=float)[:3].copy() for point in points]
    speed = max(float(cruise_speed_mps), 1.0)
    max_climb = max(float(max_climb_rate_mps), 0.0)
    max_descent = max(float(max_descent_rate_mps), 0.0)
    for index in range(1, len(out)):
        horizontal = float(np.linalg.norm(out[index][:2] - out[index - 1][:2]))
        dt = horizontal / speed
        if dt <= 1.0e-6:
            out[index][2] = out[index - 1][2]
            continue
        delta = float(out[index][2] - out[index - 1][2])
        max_up = max_climb * dt
        max_down = max_descent * dt
        if delta > max_up:
            out[index][2] = out[index - 1][2] + max_up
        elif delta < -max_down:
            out[index][2] = out[index - 1][2] - max_down
    return out


def project_onto_polyline(position: np.ndarray, points: Sequence[np.ndarray]) -> Tuple[float, int, np.ndarray]:
    """Return arc length, segment index and projected point nearest to position."""
    pos = np.asarray(position, dtype=float)
    if len(points) < 2:
        return 0.0, 0, np.asarray(points[0], dtype=float).copy()
    best_distance = float("inf")
    best_s = 0.0
    best_index = 0
    best_point = np.asarray(points[0], dtype=float).copy()
    cumulative = 0.0
    for index in range(len(points) - 1):
        a = np.asarray(points[index], dtype=float)
        b = np.asarray(points[index + 1], dtype=float)
        ab = b - a
        length_sq = float(np.dot(ab, ab))
        if length_sq <= 1.0e-9:
            continue
        t = float(np.clip(np.dot(pos - a, ab) / length_sq, 0.0, 1.0))
        projection = a + t * ab
        distance = float(np.linalg.norm(pos - projection))
        segment_length = float(np.sqrt(length_sq))
        if distance < best_distance:
            best_distance = distance
            best_s = cumulative + t * segment_length
            best_index = index
            best_point = projection
        cumulative += segment_length
    return best_s, best_index, best_point


def point_at_arc_length(points: Sequence[np.ndarray], arc_length_m: float) -> Tuple[np.ndarray, np.ndarray]:
    """Return point and unit horizontal tangent at an arc length."""
    if len(points) < 2:
        point = np.asarray(points[0], dtype=float).copy()
        return point, np.array([1.0, 0.0, 0.0], dtype=float)
    remaining = max(float(arc_length_m), 0.0)
    for index in range(len(points) - 1):
        a = np.asarray(points[index], dtype=float)
        b = np.asarray(points[index + 1], dtype=float)
        delta = b - a
        length = float(np.linalg.norm(delta))
        if length < 1.0e-9:
            continue
        if remaining <= length:
            point = a + delta * (remaining / length)
            tangent = delta / length
            horizontal = float(np.linalg.norm(tangent[:2]))
            if horizontal > 1.0e-9:
                tangent[:2] /= horizontal
            return point, tangent
        remaining -= length
    a = np.asarray(points[-2], dtype=float)
    b = np.asarray(points[-1], dtype=float)
    delta = b - a
    length = max(float(np.linalg.norm(delta)), 1.0)
    return b.copy(), delta / length


def formation_slot_offset(index: int, formation_type: str, spacing_m: float) -> np.ndarray:
    """Return body-frame [forward, right, up] offset for a deterministic fleet slot."""
    if index <= 0:
        return np.zeros(3, dtype=float)
    wing = index - 1
    side = -1.0 if wing % 2 == 0 else 1.0
    rank = wing // 2 + 1
    spacing = max(float(spacing_m), 1.0)
    key = str(formation_type or "line").lower().replace("-", "_")
    if key in {"line", "line_abreast", "abreast", "spread"}:
        return np.array([0.0, side * rank * spacing, 0.0])
    if key in {"column", "line_astern", "astern", "trail"}:
        return np.array([-index * spacing, 0.0, 0.0])
    if key in {"echelon", "echelon_right"}:
        return np.array([-index * spacing, index * spacing, 0.0])
    if key == "echelon_left":
        return np.array([-index * spacing, -index * spacing, 0.0])
    if key == "diamond":
        # Four-vertex diamond: leader (front) + left + right + trail.
        slots = [
            np.array([-spacing, -spacing, 0.0]),
            np.array([-spacing, spacing, 0.0]),
            np.array([-2.0 * spacing, 0.0, 0.0]),
        ]
        if wing < len(slots):
            return slots[wing]
        extra = wing - 2
        extra_side = -1.0 if extra % 2 == 0 else 1.0
        extra_rank = extra // 2 + 2
        return np.array([-extra_rank * spacing, extra_side * spacing, 0.0])
    if key in {"square", "box"}:
        # 2-column box/square grid; index 0 is leader at origin.
        row = index // 2
        col = index % 2
        return np.array([-row * spacing, col * spacing, 0.0])
    return np.array([-rank * spacing, side * rank * spacing, 0.0])


def apply_body_offset(center: np.ndarray, tangent: np.ndarray, offset: np.ndarray) -> np.ndarray:
    center = np.asarray(center, dtype=float).copy()
    tangent = np.asarray(tangent, dtype=float)
    offset = np.asarray(offset, dtype=float)
    horizontal = tangent[:2]
    norm = float(np.linalg.norm(horizontal))
    if norm < 1.0e-9:
        horizontal = np.array([1.0, 0.0], dtype=float)
    else:
        horizontal = horizontal / norm
    right = np.array([-horizontal[1], horizontal[0]], dtype=float)
    center[:2] += horizontal * float(offset[0]) + right * float(offset[1])
    center[2] += float(offset[2])
    return center
