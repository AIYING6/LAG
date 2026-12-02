"""Tests for CAC-aligned formation plan ops."""

from __future__ import annotations

from types import SimpleNamespace

from clustercontrol.formation_plan_ops import (
    apply_manual_formations_plan,
    export_friendly_sub_formations,
    export_live_formation_store,
    formations_match_plan,
    next_formation_id,
    next_formation_ids,
    stabilize_formations,
    store_formations_plan,
)


class _Agent:
    def __init__(self, uid: str, *, color: str = "red"):
        self.uid = uid
        self.color = color
        self.is_alive = True


class _Formation:
    def __init__(self, formation_id: str, leader: _Agent, wingmen: list[_Agent]):
        self.formation_id = formation_id
        self.leader = leader
        self.wingmen = wingmen
        self._dynamic_formation_enabled = True
        self.auto_adjust_formation = True


class _Manager:
    def __init__(self, formations: dict):
        self.enabled = True
        self.formations = formations
        self._aircraft_to_formation = {}

    def get_formation(self, formation_id: str):
        return self.formations.get(formation_id)

    def apply_formations_plan(self, agents, plan, *, coalition: str = "red"):
        created = []
        for group in plan:
            fid = str(group.get("formation_id") or group.get("sub_id"))
            members = [agents[uid] for uid in group.get("member_ids", []) if uid in agents]
            leader_id = str(group.get("leader_id") or members[0].uid)
            leader = agents[leader_id]
            wingmen = [m for m in members if m.uid != leader_id]
            self.formations[fid] = _Formation(fid, leader, wingmen)
            created.append(fid)
        return created

    def _set_aircraft_formation_attrs(self, aircraft, formation, role):
        return None


def test_stabilize_formations_disables_dynamic_reshape():
    leader = _Agent("A0100")
    formation = _Formation("red_a", leader, [_Agent("A0200")])
    env = SimpleNamespace(_formation_manager=_Manager({"red_a": formation}))
    stabilize_formations(env, "red")
    assert formation._dynamic_formation_enabled is False
    assert formation.auto_adjust_formation is False


def test_formations_match_plan():
    a1, a2, a3 = _Agent("A0100"), _Agent("A0200"), _Agent("A0300")
    fm = _Manager(
        {
            "red_a": _Formation("red_a", a1, [a2]),
            "red_b": _Formation("red_b", a3, []),
        }
    )
    env = SimpleNamespace(agents={"A0100": a1, "A0200": a2, "A0300": a3}, _formation_manager=fm)
    plan = [
        {"formation_id": "red_a", "member_ids": ["A0100", "A0200"], "leader_id": "A0100"},
        {"formation_id": "red_b", "member_ids": ["A0300"], "leader_id": "A0300"},
    ]
    assert formations_match_plan(env, plan, "red")


def test_next_formation_ids_use_red_b_red_c():
    fm = SimpleNamespace(formations={"red_a": object(), "red_a_a_a": object()})
    env = SimpleNamespace(_formation_manager=fm, _cluster_formations_plan=[])
    assert next_formation_id(env, "red") == "red_b"
    assert next_formation_ids(env, "red", 2) == ["red_b", "red_c"]


def test_apply_manual_formations_plan_stores_plan_and_hold():
    agents = {uid: _Agent(uid) for uid in ("A0100", "A0200", "A0300")}
    env = SimpleNamespace(agents=agents, _formation_manager=_Manager({}))
    plan = [
        {"formation_id": "red_a", "member_ids": ["A0100", "A0200"], "leader_id": "A0100"},
        {"formation_id": "red_b", "member_ids": ["A0300"], "leader_id": "A0300"},
    ]
    result = apply_manual_formations_plan(env, plan, coalition="red", step=10, hold_steps=120)
    assert result["ok"] is True
    assert getattr(env, "_manual_formation_hold_until_step") == 130
    store_formations_plan(env, plan)
    assert len(getattr(env, "_cluster_formations_plan")) == 2


def test_export_live_formation_store_and_sub_formations():
    a1, a2, a3 = _Agent("A0100"), _Agent("A0200"), _Agent("A0300")
    fm = _Manager(
        {
            "red_a": _Formation("red_a", a1, [a2]),
            "red_b": _Formation("red_b", a3, []),
        }
    )
    env = SimpleNamespace(agents={"A0100": a1, "A0200": a2, "A0300": a3}, _formation_manager=fm)
    store = export_live_formation_store(env)
    assert set(store.keys()) == {"red_a", "red_b"}
    assert store["red_a"]["leader_uid"] == "A0100"
    assert store["red_a"]["wingmen_uids"] == ["A0200"]

    subs = export_friendly_sub_formations(env, "red")
    assert len(subs) == 2
    assert {item["sub_id"] for item in subs} == {"red_a", "red_b"}
    assert subs[0]["member_ids"] == ["A0100", "A0200"]
    assert subs[1]["member_ids"] == ["A0300"]
