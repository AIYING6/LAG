"""Offline unit test for single-aircraft inject_comm_loss."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from clustercontrol.search_override import inject_comm_loss
from envs.JSBSim.systems.command.task_assignment import AssignedTask
from envs.JSBSim.systems.formation import Formation, FormationRole, FormationType


class _FakeAgent:
    def __init__(self, uid: str, color: str = "Red"):
        self.uid = uid
        self.color = color
        self.is_alive = True
        self.formation = None
        self.formation_id = None
        self.formation_role = FormationRole.FREE
        self.formation_leader = None
        self.formation_wingmen = []
        self.assigned_task = AssignedTask.PATROL
        self.assigned_target = None
        self.assigned_target_id = None
        self.mission_waypoint = None
        self.command_tracking_mode = "preset_route"
        self.departure_point = np.array([10.0, 20.0, 1000.0], dtype=float)
        self._pos = np.array([100.0, 200.0, 1000.0], dtype=float)

    def get_position(self):
        return self._pos.copy()


class _FakeManager:
    enabled = True

    def __init__(self, formation: Formation):
        self._formations = {formation.formation_id: formation}
        self._aircraft_to_formation = {
            formation.leader.uid: formation.formation_id,
            **{w.uid: formation.formation_id for w in formation.wingmen},
        }

    @property
    def formations(self):
        return self._formations

    def get_formation(self, formation_id: str):
        return self._formations.get(str(formation_id))

    def detach_aircraft(self, uid: str, agent=None):
        from envs.JSBSim.systems.formation.formation_manager import FormationManager

        # Reuse real detach logic shape via a thin shim:
        formation_id = self._aircraft_to_formation.get(str(uid))
        formation = self._formations.get(formation_id)
        if formation is None:
            return []
        events = formation.detach_member(str(uid))
        self._aircraft_to_formation.pop(str(uid), None)
        if agent is not None:
            agent.formation = None
            agent.formation_role = FormationRole.FREE
            agent.formation_id = None
            agent.formation_leader = None
            agent.formation_wingmen = []
        if formation.leader is not None:
            for wingman in formation.wingmen:
                wingman.formation = formation
                wingman.formation_id = formation.formation_id
                wingman.formation_role = FormationRole.WINGMAN
                wingman.formation_leader = formation.leader
            formation.leader.formation = formation
            formation.leader.formation_id = formation.formation_id
            formation.leader.formation_role = FormationRole.LEADER
        return events


def test_inject_comm_loss_leader_rtb_and_rejoin():
    leader = _FakeAgent("A0100")
    # Far from birth pose so inject starts RTB (not immediate sticky park).
    leader._pos = np.array([5000.0, 6000.0, 1000.0], dtype=float)
    w1 = _FakeAgent("A0200")
    w2 = _FakeAgent("A0300")
    formation = Formation(
        formation_id="red_alpha",
        leader=leader,
        wingmen=[w1, w2],
        formation_type=FormationType.WEDGE,
        spacing=900.0,
    )
    leader.formation = formation
    leader.formation_id = "red_alpha"
    leader.formation_role = FormationRole.LEADER
    for wing in (w1, w2):
        wing.formation = formation
        wing.formation_id = "red_alpha"
        wing.formation_role = FormationRole.WINGMAN
        wing.formation_leader = leader

    env = SimpleNamespace(
        agents={"A0100": leader, "A0200": w1, "A0300": w2},
        ego_ids=["A0100", "A0200", "A0300"],
        config=SimpleNamespace(cluster_preset="search"),
        system_configs=SimpleNamespace(get_combat=lambda: SimpleNamespace(auto_reposition_enabled=False)),
        _formation_manager=_FakeManager(formation),
        _cluster_coordinator=SimpleNamespace(_departure_points={
            "A0100": leader.departure_point,
            "A0200": w1.departure_point,
            "A0300": w2.departure_point,
        }),
    )

    result = inject_comm_loss(env, {})
    assert result["ok"] is True
    assert result["agent_uid"] == "A0100"
    assert result["was_leader"] is True
    assert leader.assigned_task == AssignedTask.RTB
    assert bool(leader._comm_forced_down) is True
    assert bool(leader._comm_loss_rtb) is True
    assert bool(leader._force_polyline_track) is True
    assert leader._polyline_route is not None and len(leader._polyline_route) >= 2
    assert np.allclose(leader._polyline_route[-1][:2], leader.departure_point[:2])
    assert getattr(leader, "_comm_loss_failed_stage", None) in {
        "area_search", "patrol", "takeoff_with_route", "detect", "engage", "rtb",
    }
    assert result["new_leader"] in {"A0200", "A0300"}
    assert len(result["rejoined"]) == 1
    assert result["rejoined"][0] in {"A0200", "A0300"}
    assert result["rejoined"][0] != result["new_leader"]
    remaining = {uid: env.agents[uid] for uid in ("A0200", "A0300")}
    assert remaining[result["new_leader"]].formation_role == FormationRole.LEADER
    assert remaining[result["rejoined"][0]].assigned_task == AssignedTask.FORMATION
