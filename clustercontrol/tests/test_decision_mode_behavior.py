"""Decision mode behavior helpers."""

from clustercontrol.decision_mode import (
    activates_avoidance_replan_automatically,
    allows_auto_engage,
    allows_auto_gap_response,
    allows_auto_restrike,
    allows_avoidance_runtime_replan,
    allows_runtime_sensor_boundary,
    allows_strike_reassignment,
    requires_avoidance_replan_approval,
    requires_gap_approval,
    requires_restrike_approval,
    uses_avoidance_situation_threats,
    uses_fixed_target_strike,
)
from clustercontrol.types import ClusterDecisionMode


def test_open_loop_disables_runtime_adaptation():
    assert not allows_auto_gap_response(ClusterDecisionMode.OPEN_LOOP)
    assert not allows_runtime_sensor_boundary(ClusterDecisionMode.OPEN_LOOP)
    assert not requires_gap_approval(ClusterDecisionMode.OPEN_LOOP)
    assert uses_fixed_target_strike(ClusterDecisionMode.OPEN_LOOP)
    assert not allows_strike_reassignment(ClusterDecisionMode.OPEN_LOOP)
    assert allows_auto_engage(ClusterDecisionMode.OPEN_LOOP)
    assert not allows_auto_restrike(ClusterDecisionMode.OPEN_LOOP)
    assert not requires_restrike_approval(ClusterDecisionMode.OPEN_LOOP)
    assert not allows_avoidance_runtime_replan(ClusterDecisionMode.OPEN_LOOP)
    assert not activates_avoidance_replan_automatically(ClusterDecisionMode.OPEN_LOOP)
    assert not requires_avoidance_replan_approval(ClusterDecisionMode.OPEN_LOOP)
    assert not uses_avoidance_situation_threats(ClusterDecisionMode.OPEN_LOOP)


def test_closed_loop_enables_auto_gap_response():
    assert allows_auto_gap_response(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert allows_runtime_sensor_boundary(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert not requires_gap_approval(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert not uses_fixed_target_strike(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert allows_strike_reassignment(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert allows_auto_engage(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert allows_auto_restrike(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert not requires_restrike_approval(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert allows_avoidance_runtime_replan(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert activates_avoidance_replan_automatically(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert not requires_avoidance_replan_approval(ClusterDecisionMode.SOFTWARE_CLOSED)
    assert uses_avoidance_situation_threats(ClusterDecisionMode.SOFTWARE_CLOSED)


def test_human_in_loop_requires_gap_approval():
    assert not allows_auto_gap_response(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert allows_runtime_sensor_boundary(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert requires_gap_approval(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert not uses_fixed_target_strike(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert allows_strike_reassignment(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert not allows_auto_engage(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert not allows_auto_restrike(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert requires_restrike_approval(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert allows_avoidance_runtime_replan(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert not activates_avoidance_replan_automatically(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert requires_avoidance_replan_approval(ClusterDecisionMode.HUMAN_IN_LOOP)
    assert uses_avoidance_situation_threats(ClusterDecisionMode.HUMAN_IN_LOOP)
