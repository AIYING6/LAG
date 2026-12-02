"""Aspect-aware launch envelope and missile config application."""

from __future__ import annotations

import numpy as np

from envs.JSBSim.core.missile_adapter import apply_missile_config
from envs.JSBSim.core.simulatior import MissileSimulator
from envs.JSBSim.system_configs.missile_config import MissileConfig
from envs.JSBSim.systems.weapon.launch_envelope import evaluate_launch_solution


class _Body:
    def __init__(self, pos, vel):
        self._pos = np.asarray(pos, dtype=float)
        self._vel = np.asarray(vel, dtype=float)

    def get_position(self):
        return self._pos.copy()

    def get_velocity(self):
        return self._vel.copy()


class _StubAircraft:
    def __init__(self, uid: str, pos, vel, *, color: str = "Red"):
        self.uid = uid
        self.color = color
        self.dt = 0.2
        self._pos = np.asarray(pos, dtype=float)
        self._vel = np.asarray(vel, dtype=float)
        self._geo = np.array([120.0, 60.0, float(pos[2])], dtype=float)
        self.lon0, self.lat0, self.alt0 = 120.0, 60.0, 0.0
        self.launch_missiles = []
        self.under_missiles = []
        self._alive = True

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


def test_head_on_allows_longer_range_than_tail_chase():
    cfg = MissileConfig(max_range=14000.0, max_speed=850.0, flight_time=60.0)
    shooter = _Body([0.0, 0.0, 1000.0], [250.0, 0.0, 0.0])

    head_on_target = _Body([9000.0, 0.0, 1000.0], [-250.0, 0.0, 0.0])
    head = evaluate_launch_solution(shooter, head_on_target, cfg)
    assert head.allowed is True
    assert head.aspect == "head_on"

    tail_target = _Body([9000.0, 0.0, 1000.0], [350.0, 0.0, 0.0])
    tail = evaluate_launch_solution(shooter, tail_target, cfg)
    assert tail.allowed is False
    assert tail.aspect == "tail_chase"
    assert tail.reason == "outside_aspect_adjusted_range"


def test_tail_chase_allowed_inside_aspect_range():
    cfg = MissileConfig(max_range=14000.0, max_speed=850.0, flight_time=60.0)
    shooter = _Body([0.0, 0.0, 1000.0], [250.0, 0.0, 0.0])
    # 25% of 14 km = 3500 m; target fleeing faster → radial_closing < -30
    target = _Body([3000.0, 0.0, 1000.0], [320.0, 0.0, 0.0])
    solution = evaluate_launch_solution(shooter, target, cfg)
    assert solution.aspect == "tail_chase"
    assert solution.allowed is True
    assert solution.estimated_intercept_s is not None


def test_apply_missile_config_writes_speed_and_boost():
    missile = MissileSimulator(uid="M0001", color="Red", model="PN", dt=1.0 / 12.0)
    cfg = MissileConfig(
        max_speed=900.0,
        min_speed=120.0,
        boost_time_s=3.5,
        sustain_time_s=9.0,
        boost_accel_mps2=95.0,
        sustain_accel_mps2=15.0,
        flight_time=55.0,
        kill_radius=250.0,
        max_overload=28.0,
        mass=90.0,
    )
    apply_missile_config(missile, cfg)
    assert missile._v_max == 900.0
    assert missile._v_min == 120.0
    assert missile._boost_time_s == 3.5
    assert missile._sustain_time_s == 9.0
    assert missile._boost_accel_mps2 == 95.0
    assert missile._sustain_accel_mps2 == 15.0
    assert missile._t_thrust == 3.5
    assert missile._t_max == 55.0


def test_missile_survives_brief_off_boresight_range_growth():
    """Former 5s continuous-increase miss must not kill a turning missile early."""
    parent = _StubAircraft("A001", [0.0, 0.0, 800.0], [200.0, 0.0, 0.0], color="Red")
    target = _StubAircraft("B001", [4000.0, 2500.0, 700.0], [180.0, 0.0, 0.0], color="Blue")
    missile = MissileSimulator(uid="M0001", color="Red", model="PN", dt=0.2)
    missile.launch(parent)  # type: ignore[arg-type]
    missile.target(target)  # type: ignore[arg-type]
    apply_missile_config(
        missile,
        MissileConfig(max_speed=850.0, boost_time_s=4.0, sustain_time_s=10.0, flight_time=60.0),
    )

    for _ in range(20):  # 4.0 s
        missile.run()
        if missile.is_done:
            break

    assert missile.is_alive or missile.is_success
    assert not (missile.is_done and not missile.is_success)
