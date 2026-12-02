"""FormationService unit tests."""

from clustercontrol.formation_service import FormationService
from clustercontrol.types import ClusterDecisionMode


class _Combat:
    formation_locked = False
    formation_target_spacing_m = 900.0


class _Formation:
    def __init__(self, leader_uid, member_uids):
        self.leader_uid = leader_uid
        self.member_uids = list(member_uids)


class _Manager:
    enabled = True

    def __init__(self):
        self.formations = {"red_a": _Formation("A0100", ["A0100", "A0200", "A0300"])}

    def split_formation(self, formation_id, groups):
        return [g["formation_id"] for g in groups]

    def merge_formations(self, formation_ids, new_id, **kwargs):
        return new_id


class _Env:
    def __init__(self, mode):
        self.config = type("Cfg", (), {"formations": {"red_a": {"leader": "A0100", "formation_type": "line_astern", "spacing": 900}}, "mission_geometry": {}})()
        self._formation_manager = _Manager()
        self.system_configs = type("SC", (), {"get_combat": lambda _self: _Combat()})()

        class _ModeHolder:
            cluster_decision_mode = mode.value
            formation_locked = mode == ClusterDecisionMode.OPEN_LOOP

        self._combat = _ModeHolder()


def test_formation_service_locked_in_open_loop():
    env = _Env(ClusterDecisionMode.OPEN_LOOP)
    svc = FormationService(env, ClusterDecisionMode.OPEN_LOOP)
    assert svc.is_locked()
    result = svc.split("red_a", [], reason="search_gap_small", step=1)
    assert not result.ok
    assert result.error == "formation_locked"


def test_formation_service_split_records_event():
    env = _Env(ClusterDecisionMode.SOFTWARE_CLOSED)
    svc = FormationService(env, ClusterDecisionMode.SOFTWARE_CLOSED)
    groups = [
        {"formation_id": "red_a_main", "leader_id": "A0100", "member_ids": ["A0100", "A0200"]},
        {"formation_id": "red_a_gap", "leader_id": "A0300", "member_ids": ["A0300"]},
    ]
    result = svc.split("red_a", groups, reason="search_gap_small", step=10)
    assert result.ok
    assert svc.split_count == 1
    assert svc.events[-1]["reason"] == "search_gap_small"
