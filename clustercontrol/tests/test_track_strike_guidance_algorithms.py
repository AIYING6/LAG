"""Track-strike selectable guidance algorithms (Web trio)."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from clustercontrol.track_strike_mission.guidance import (
    StrikeTrackingAlgorithm,
    command_tracking_mode_for_algorithm,
    compute_strike_intercept_waypoint,
    normalize_strike_tracking_algorithm,
)
from clustercontrol.track_strike_mission.orchestrator import TrackStrikeMissionOrchestrator
from clustercontrol.types import ClusterDecisionMode


class _Agent:
    def __init__(self, uid: str, pos: np.ndarray, vel: np.ndarray | None = None):
        self.uid = uid
        self._pos = np.asarray(pos, dtype=float)
        self._vel = np.asarray(vel if vel is not None else [80.0, 0.0, 0.0], dtype=float)
        self.is_alive = True
        self.assigned_task = None
        self.assigned_target_id = None
        self.assigned_target = None
        self.mission_waypoint = None
        self.command_tracking_mode = None
        self._patrol_cruise_alt_m = float(pos[2])

    def get_position(self):
        return self._pos.copy()

    def get_velocity(self):
        return self._vel.copy()

    def get_geodetic(self):
        return (120.0 + self._pos[0] * 1e-5, 60.0 + self._pos[1] * 1e-5, float(self._pos[2]))


class _Env:
    def __init__(self, algorithm: str = "lead_pursuit"):
        self.agents = {
            "A001": _Agent("A001", np.array([0.0, 0.0, 800.0])),
            "B001": _Agent("B001", np.array([8000.0, 0.0, 800.0]), vel=np.array([100.0, 40.0, 0.0])),
        }
        self.ego_ids = ["A001"]
        self.enm_ids = ["B001"]
        self.config = SimpleNamespace(
            battle_field_center=[120.0, 60.0, 0.0],
            strike_tracking_algorithm=algorithm,
            mission_geometry={"strike": {}, "identify": {"min_detect_steps": 1}},
        )
        self.system_configs = SimpleNamespace(
            get_combat=lambda: SimpleNamespace(strike_tracking_algorithm=algorithm)
        )
        self.current_step = 0


def test_normalize_strike_tracking_algorithm_aliases():
    assert normalize_strike_tracking_algorithm("pn") == "proportional_nav"
    assert normalize_strike_tracking_algorithm("pure") == "pure_pursuit"
    assert normalize_strike_tracking_algorithm("unknown") == "lead_pursuit"


def test_command_tracking_mode_mapping():
    assert (
        command_tracking_mode_for_algorithm(StrikeTrackingAlgorithm.LEAD_PURSUIT, fixed_target=False)
        == "preset_route"
    )
    assert (
        command_tracking_mode_for_algorithm(StrikeTrackingAlgorithm.PURE_PURSUIT, fixed_target=False)
        == "preset_route"
    )
    assert (
        command_tracking_mode_for_algorithm(StrikeTrackingAlgorithm.PROPORTIONAL_NAV, fixed_target=False)
        == "proportional_nav"
    )
    assert (
        command_tracking_mode_for_algorithm(StrikeTrackingAlgorithm.PROPORTIONAL_NAV, fixed_target=True)
        == "fixed_waypoint"
    )


def test_lead_pursuit_waypoint_ahead_of_pure_pursuit():
    agent = _Agent("A001", np.array([0.0, 0.0, 800.0]))
    target = _Agent("B001", np.array([8000.0, 0.0, 800.0]), vel=np.array([100.0, 0.0, 0.0]))
    lead = compute_strike_intercept_waypoint(agent, target, StrikeTrackingAlgorithm.LEAD_PURSUIT)
    pn = compute_strike_intercept_waypoint(agent, target, StrikeTrackingAlgorithm.PROPORTIONAL_NAV)
    pure = compute_strike_intercept_waypoint(agent, target, StrikeTrackingAlgorithm.PURE_PURSUIT)
    assert float(lead[0]) > float(pn[0]) > float(pure[0])
    # Minimum along-track lead keeps the trio map-visible even for slow closers.
    assert float(lead[0] - pure[0]) >= 2200.0 - 1.0
    assert float(pn[0] - pure[0]) >= 450.0 - 1.0


def test_orchestrator_track_uses_algorithm_waypoint_not_path_carrot():
    env = _Env(algorithm="lead_pursuit")
    orch = TrackStrikeMissionOrchestrator()
    orch._tracking_algorithm = StrikeTrackingAlgorithm.LEAD_PURSUIT
    orch._identify_tracker._identified_uids = {"B001"}
    orch._apply_track_guidance(env, ClusterDecisionMode.SOFTWARE_CLOSED)
    wp = env.agents["A001"].mission_waypoint
    assert wp is not None
    expected = compute_strike_intercept_waypoint(
        env.agents["A001"], env.agents["B001"], StrikeTrackingAlgorithm.LEAD_PURSUIT
    )
    assert float(np.linalg.norm(np.asarray(wp)[:2] - expected[:2])) < 1.0
    assert env.agents["A001"].command_tracking_mode == "preset_route"


def test_orchestrator_resolves_algorithm_from_combat():
    env = _Env(algorithm="proportional_nav")
    orch = TrackStrikeMissionOrchestrator()
    assert orch._resolve_tracking_algorithm(env) == StrikeTrackingAlgorithm.PROPORTIONAL_NAV
