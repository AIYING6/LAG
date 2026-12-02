import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs import CombatConfig
from envs.JSBSim.systems.command.task_assignment import AssignedTask
from envs.JSBSim.systems.communication.message_events import (
    CommMessageCollectorState,
    collect_subsystem_messages,
)
from envs.JSBSim.systems.communication.message_schema import CommMessageType


class _Agent:
    def __init__(self, uid, partners=None):
        self.uid = uid
        self.partners = partners or []
        self.is_alive = True
        self.assigned_task = AssignedTask.PATROL
        self.assigned_target_id = None
        self.mission_waypoint = None
        self.num_missiles = 2
        self.bloods = 1.0

    def get_position(self):
        return np.zeros(3)


class _Ctx:
    def __init__(self, step_index=1, info=None):
        self.step_index = step_index
        self.info = info or {}


class _Env:
    time_interval = 0.2
    current_step = 1
    agents = {}

    def __init__(self, agents):
        self.agents = {agent.uid: agent for agent in agents}


def test_task_change_emits_assign_and_position_report():
    agent = _Agent("A0100")
    env = _Env([agent])
    combat = CombatConfig(enable_communication=True)
    network = {
        "A0100": {
            "link_state": "up",
            "mesh_reachable": [],
            "partners_reachable": [],
        }
    }
    state = CommMessageCollectorState(prev_tasks={"A0100": "free"})
    agent.assigned_task = AssignedTask.ATTACK
    agent.assigned_target_id = "B0100"

    collected = collect_subsystem_messages(
        env,
        _Ctx(info={"task_assignment": {"A0100": {"assigned_task": "attack"}}}),
        combat=combat,
        network=network,
        state=state,
    )
    types = {msg.msg_type for _, msg in collected}
    assert CommMessageType.ATTACK_ASSIGN in types
    assert CommMessageType.POSITION_REPORT in types
    assert CommMessageType.TARGET_HANDOFF in types


def test_link_down_rtb_emits_rtb_command():
    agent = _Agent("A0100")
    env = _Env([agent])
    combat = CombatConfig(enable_communication=True)
    network = {"A0100": {"link_state": "down", "partners_reachable": ["A0200"], "mesh_reachable": ["A0200"]}}
    state = CommMessageCollectorState(prev_tasks={"A0100": "patrol"})
    agent.assigned_task = AssignedTask.PATROL

    collected = collect_subsystem_messages(
        env,
        _Ctx(
            info={
                "comm_events": [{
                    "type": "link_down_rtb",
                    "step_index": 1,
                    "agent_uids": ["A0100"],
                }],
                "task_assignment": {"A0100": {"assigned_task": "patrol"}},
            }
        ),
        combat=combat,
        network=network,
        state=state,
    )
    types = {msg.msg_type for _, msg in collected}
    assert CommMessageType.RTB_COMMAND in types


def test_missile_events_emit_weapon_messages():
    agent = _Agent("A0100")
    env = _Env([agent])
    combat = CombatConfig(enable_communication=True)
    network = {"A0100": {"link_state": "up", "partners_reachable": [], "mesh_reachable": []}}
    state = CommMessageCollectorState(prev_tasks={"A0100": "attack"})

    collected = collect_subsystem_messages(
        env,
        _Ctx(info={"task_assignment": {"A0100": {"assigned_task": "attack"}}}),
        combat=combat,
        network=network,
        state=state,
        step_events=[
            {"type": "missile_launched", "step": 1, "parent_uid": "A0100", "missile_uid": "M0001", "model": "PN"},
            {"type": "missile_hit", "step": 1, "parent_uid": "A0100", "missile_uid": "M0001", "target_uid": "B0100"},
        ],
    )
    types = {msg.msg_type for _, msg in collected}
    assert CommMessageType.LAUNCH_NOTIFY in types
    assert CommMessageType.MISSILE_GUIDANCE in types
    assert CommMessageType.HIT_REPORT in types
    assert CommMessageType.KILL_CONFIRM in types
