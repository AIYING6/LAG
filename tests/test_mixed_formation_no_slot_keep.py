"""Mixed airframe formations skip slot-keeping; homogeneous keep slots."""

from __future__ import annotations

from types import SimpleNamespace

from clustercontrol.search_patrol import formation_is_mixed_airframe, formation_keeps_slots


def _fw(**kwargs):
    return SimpleNamespace(model="f16", aircraft_type="fixed_wing", is_alive=True, **kwargs)


def _rw(**kwargs):
    return SimpleNamespace(model="ah1s", aircraft_type="rotary_wing", is_alive=True, **kwargs)


def test_homogeneous_fixed_wing_keeps_slots():
    leader = _fw()
    wing = _fw()
    formation = SimpleNamespace(leader=leader, wingmen=[wing])
    assert formation_keeps_slots(formation)
    assert not formation_is_mixed_airframe(formation)


def test_mixed_formation_skips_slot_keeping():
    leader = _fw()
    wing = _rw()
    formation = SimpleNamespace(leader=leader, wingmen=[wing])
    assert formation_is_mixed_airframe(formation)
    assert not formation_keeps_slots(formation)


def test_homogeneous_rotary_keeps_slots():
    leader = _rw()
    wing = _rw()
    formation = SimpleNamespace(leader=leader, wingmen=[wing])
    assert formation_keeps_slots(formation)
    assert not formation_is_mixed_airframe(formation)
