"""Track-strike missiles must always hit, kill, and expose explosion geodetic."""

from __future__ import annotations

import numpy as np

from envs.JSBSim.core.simulatior import AircraftSimulator, MissileSimulator


class _StubAircraft:
    def __init__(self, uid: str, pos, *, alive: bool = True, color: str = "Blue"):
        self.uid = uid
        self.color = color
        self.dt = 1.0 / 12.0
        self._pos = np.asarray(pos, dtype=float)
        self._geo = np.array([120.0, 60.0, float(pos[2])], dtype=float)
        self._vel = np.array([80.0, 0.0, 0.0], dtype=float)
        self._alive = alive
        self.launch_missiles = []
        self.under_missiles = []
        self.lon0, self.lat0, self.alt0 = 120.0, 60.0, 0.0

    @property
    def is_alive(self):
        return self._alive

    def get_position(self):
        return self._pos.copy()

    def get_geodetic(self):
        return self._geo.copy()

    def get_velocity(self):
        return self._vel.copy()

    def get_rpy(self):
        return np.zeros(3, dtype=float)

    def shotdown(self):
        self._alive = False


def test_guaranteed_missile_always_hits_and_kills():
    parent = _StubAircraft("A001", [0.0, 0.0, 800.0], color="Red")
    target = _StubAircraft("B001", [8000.0, 500.0, 700.0], color="Blue")
    missile = MissileSimulator(uid="M0001", color="Red", model="PN", dt=parent.dt)
    missile.launch(parent)  # type: ignore[arg-type]
    missile.target(target)  # type: ignore[arg-type]
    missile.enable_guaranteed_hit(close_speed_mps=320.0, kill_radius_m=500.0, min_flight_s=2.0)

    hit = False
    flight_steps = 0
    for _ in range(800):
        if not missile.is_alive:
            hit = missile.is_success
            break
        missile.run()
        flight_steps += 1

    assert hit is True
    assert missile.is_success
    assert not target.is_alive
    assert missile._hit_geodetic is not None
    assert abs(float(missile._hit_geodetic[0]) - 120.0) < 1e-6
    # Visible TOF for map/WS (~2s at 12 Hz agent dt)
    assert flight_steps >= int(1.5 / max(missile.dt, 1e-3))

    # HIT must stay sticky across further physics ticks.
    for _ in range(12):
        missile.run()
    assert missile.is_success


def test_track_strike_overlay_enables_guaranteed_hit():
    from types import SimpleNamespace

    from clustercontrol.overlay import apply_session_overlay, default_search_overlay

    cfg = SimpleNamespace(
        aircraft_configs={
            "A0100": {"color": "Red", "model": "f16", "aircraft_type": "fixed_wing", "init_state": {"ic_h_sl_ft": 2625.0}},
            "B0100": {"color": "Blue", "model": "f16", "aircraft_type": "fixed_wing", "init_state": {"ic_h_sl_ft": 2625.0}},
        },
        task="cluster_search",
        cluster_preset="track_strike",
        enable_mission_guidance=False,
        red_actuator_backend="guidance",
        max_attack_distance=14000.0,
        min_attack_interval=125,
        max_attack_angle=45.0,
    )
    overlay = default_search_overlay(red_count=1, blue_count=1)
    overlay["cluster_preset"] = "track_strike"
    summary = apply_session_overlay(cfg, overlay)
    assert summary.get("missile_guaranteed_hit") is True
    assert bool(getattr(cfg, "missile_guaranteed_hit", False)) is True
    assert float(getattr(cfg, "max_attack_distance", 0.0)) >= 40000.0
