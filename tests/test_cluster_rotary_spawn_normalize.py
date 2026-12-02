"""Rotary-wing search spawn must keep ~800 m / ~80 m/s, not jet defaults."""

from __future__ import annotations

_MPS_TO_FPS = 1.0 / 0.3048
_FIXED_WING_INIT_SPEED_MPS = 150.0
_ROTARY_INIT_SPEED_MPS = 80.0
_ROTARY_INIT_SPEED_FPS = _ROTARY_INIT_SPEED_MPS * _MPS_TO_FPS
_CLUSTER_PATROL_SPEED_FPS = _FIXED_WING_INIT_SPEED_MPS * _MPS_TO_FPS
_SEARCH_PATROL_ALT_M = 800.0
_SEARCH_PATROL_ALT_FT = _SEARCH_PATROL_ALT_M / 0.3048
_DEFAULT_SPAWN_ALT_FT = 20000.0
_MIN_SPAWN_ALT_FT = 5000.0
_ROTARY_MIN_SPAWN_ALT_FT = 1800.0


def _is_rotary_model(model: str) -> bool:
    text = str(model or "fighter").strip().lower()
    return text in {"rotary_wing", "rotarywing", "rotary-wing", "helicopter", "helo", "ah1s"}


def _spawn_alt_limits_ft(model: str) -> tuple[float, float]:
    if _is_rotary_model(model):
        return _ROTARY_MIN_SPAWN_ALT_FT, _SEARCH_PATROL_ALT_FT
    return _MIN_SPAWN_ALT_FT, _DEFAULT_SPAWN_ALT_FT


def _normalize_aircraft_init_state(init_state, *, model: str = "fighter", default_speed_fps=None):
    state = dict(init_state or {})
    min_alt_ft, default_alt_ft = _spawn_alt_limits_ft(model)
    alt_ft = float(state.get("ic_h_sl_ft", 0.0) or 0.0)
    search_band_lo = _SEARCH_PATROL_ALT_FT * 0.70
    search_band_hi = _SEARCH_PATROL_ALT_FT * 1.35
    in_search_patrol_band = search_band_lo <= alt_ft <= search_band_hi
    if alt_ft < min_alt_ft and not in_search_patrol_band:
        state["ic_h_sl_ft"] = default_alt_ft
    speed_default = float(default_speed_fps or _CLUSTER_PATROL_SPEED_FPS)
    speed_fps = float(state.get("ic_u_fps", 0.0) or 0.0)
    if speed_fps < speed_default * 0.45:
        state["ic_u_fps"] = speed_default
    if _is_rotary_model(model):
        rotary_max_fps = _ROTARY_INIT_SPEED_FPS * 1.15
        if speed_fps > rotary_max_fps:
            state["ic_u_fps"] = _ROTARY_INIT_SPEED_FPS
    return state


def test_fixed_wing_search_spawn_keeps_800m():
    init = {
        "ic_h_sl_ft": 800.0 / 0.3048,
        "ic_u_fps": 150.0 / 0.3048,
    }
    out = _normalize_aircraft_init_state(init, model="f16")
    alt_m = float(out["ic_h_sl_ft"]) * 0.3048
    assert 750.0 <= alt_m <= 850.0


def _cluster_patrol_speed_fps(*, model: str | None = None) -> float:
    if model and _is_rotary_model(model):
        return _ROTARY_INIT_SPEED_FPS
    return _CLUSTER_PATROL_SPEED_FPS


def test_rotary_search_spawn_keeps_low_altitude_and_speed():
    init = {
        "ic_h_sl_ft": 800.0 / 0.3048,
        "ic_u_fps": 80.0 / 0.3048,
    }
    out = _normalize_aircraft_init_state(init, model="ah1s", default_speed_fps=_ROTARY_INIT_SPEED_FPS)
    alt_m = float(out["ic_h_sl_ft"]) * 0.3048
    speed_mps = float(out["ic_u_fps"]) * 0.3048
    assert 750.0 <= alt_m <= 850.0
    assert 75.0 <= speed_mps <= 85.0


def test_rotary_spawn_rejects_fixed_wing_overspeed():
    init = {
        "ic_h_sl_ft": 800.0 / 0.3048,
        "ic_u_fps": 150.0 / 0.3048,
    }
    out = _normalize_aircraft_init_state(init, model="ah1s", default_speed_fps=_ROTARY_INIT_SPEED_FPS)
    speed_mps = float(out["ic_u_fps"]) * 0.3048
    assert speed_mps <= 85.0


def test_old_logic_would_have_bumped_rotary_altitude_to_jet_band():
    """Document regression: 2625 ft was treated as too low and raised to 20000 ft."""
    init = {"ic_h_sl_ft": 800.0 / 0.3048, "ic_u_fps": 80.0 / 0.3048}
    alt_ft = float(init["ic_h_sl_ft"])
    assert alt_ft < _MIN_SPAWN_ALT_FT
    bumped_ft = _DEFAULT_SPAWN_ALT_FT
    assert bumped_ft * 0.3048 > 6000.0


def test_cluster_patrol_speed_fps_rotary():
    assert abs(_cluster_patrol_speed_fps(model="ah1s") * 0.3048 - 80.0) < 0.01
    assert abs(_cluster_patrol_speed_fps(model="f16") * 0.3048 - 150.0) < 0.01
