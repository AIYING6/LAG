import pytest

from clustercontrol.types import ClusterDecisionMode, ClusterPreset, FlightMode
from clustercontrol.config import validate_preset_mode
from clustercontrol.mission_profile import PROFILES


def test_preset_from_string():
    assert ClusterPreset.from_string("search") == ClusterPreset.SEARCH


def test_decision_mode_from_string():
    assert ClusterDecisionMode.from_string("open_loop") == ClusterDecisionMode.OPEN_LOOP


def test_validate_preset_mode():
    p, m = validate_preset_mode("track_strike", "human_in_loop")
    assert p == "track_strike"
    assert m == "human_in_loop"


def test_three_presets_defined():
    assert len(PROFILES) == 3


def test_flight_mode_default():
    assert FlightMode.from_string("") == FlightMode.RULE_ONLY
