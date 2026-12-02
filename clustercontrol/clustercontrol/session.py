"""Simulation session — single entry for web backend (no embedded JSBSim runner)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np

from .adapter.lag_env import open_scenario
from .config import ClusterControlSettings
from .rule_only import rule_only_actions
from .search_mission import SearchMissionController, open_trace_for_session


@dataclass
class SessionState:
    session_id: str
    scenario_name: str
    preset: str
    decision_mode: str
    status: str = "created"
    step_count: int = 0


class SessionRunner:
    """Owns one LAG env instance; stepped only through this class."""

    def __init__(
        self,
        scenario_name: str,
        preset: str,
        decision_mode: str,
        *,
        session_id: Optional[str] = None,
        seed: int = 0,
        session_overlay: Optional[Dict[str, Any]] = None,
    ):
        self.state = SessionState(
            session_id=session_id or str(uuid.uuid4()),
            scenario_name=scenario_name,
            preset=preset,
            decision_mode=decision_mode,
        )
        self._seed = seed
        self._session_overlay = session_overlay
        self._env = None
        self._last_info: Dict[str, Any] = {}
        self._mission_controller: Optional[SearchMissionController] = None
        self._trace_task_id = (session_overlay or {}).get("_trace_task_id")
        self._trace_path: Optional[str] = None

    @property
    def session_id(self) -> str:
        return self.state.session_id

    def start(self) -> Dict[str, Any]:
        self._env, settings = open_scenario(
            self.state.scenario_name,
            self.state.preset,
            self.state.decision_mode,
            seed=self._seed,
            session_overlay=self._session_overlay,
        )
        obs = self._env.reset()
        self.state.status = "running"
        self.state.step_count = 0
        self._init_search_trace()
        return {"session_id": self.session_id, "obs_shape": getattr(obs, "shape", None)}

    def step(self, steps: int = 1) -> List[Dict[str, Any]]:
        if self._env is None:
            raise RuntimeError("Session not started; call start() first")
        snapshots = []
        for _ in range(max(1, steps)):
            combat = self._env.system_configs.get_combat()
            flight_mode = str(getattr(combat, "flight_mode", "rule_only")).lower()
            if flight_mode == "rule_only":
                actions = rule_only_actions(self._env)
            else:
                actions = np.array([self._env.action_space.sample() for _ in range(self._env.num_agents)])
            _, _, _, _, info = self._env.step(actions)
            self._last_info = dict(info)
            self.state.step_count += 1
            snap = self.get_snapshot()
            if self._mission_controller is not None:
                self._mission_controller.on_step(snap, self._env)
            snapshots.append(snap)
        return snapshots

    @property
    def env(self):
        return self._env

    def get_snapshot(self) -> Dict[str, Any]:
        if self._env is None:
            return {"session_id": self.session_id, "status": self.state.status}
        info = self._last_info or {}
        snap = self._env.get_cluster_snapshot(info)
        from .formation_plan_ops import export_live_formation_store

        live_store = export_live_formation_store(self._env)
        if live_store:
            snap["formation_store"] = live_store
        snap["session_id"] = self.session_id
        snap["session_status"] = self.state.status
        return snap

    def is_mission_finished(self) -> bool:
        """True when cluster mission_complete or all ego aircraft are lost."""
        if self._env is None:
            return False
        if self._last_info.get("cluster_mission_complete"):
            return True
        ego_ids = getattr(self._env, "ego_ids", []) or []
        if not ego_ids:
            return False
        alive = sum(
            1 for uid in ego_ids if uid in self._env.agents and self._env.agents[uid].is_alive
        )
        return alive == 0

    def pause(self) -> None:
        self.state.status = "paused"

    def resume(self) -> None:
        if self._env is not None:
            self.state.status = "running"

    def close(self) -> None:
        if self._mission_controller is not None:
            self._mission_controller.on_session_end(
                {
                    "session_id": self.session_id,
                    "step_count": self.state.step_count,
                    "status": self.state.status,
                }
            )
            self._mission_controller = None
        if self._env is not None:
            self._env.close()
            self._env = None
        self.state.status = "closed"

    @property
    def trace_path(self) -> Optional[str]:
        if self._trace_path is not None:
            return self._trace_path
        if self._mission_controller is None:
            return None
        return self._mission_controller.trace_path

    def _init_search_trace(self) -> None:
        if self._env is None or not getattr(self._env, "IS_SEARCH_ENV", False):
            return
        trace = open_trace_for_session(
            self.session_id,
            task_id=self._trace_task_id,
        )
        self._mission_controller = SearchMissionController(trace)
        self._trace_path = self._mission_controller.trace_path
        self._mission_controller.on_session_start(
            {
                "session_id": self.session_id,
                "scenario": self.state.scenario_name,
                "preset": self.state.preset,
                "decision_mode": self.state.decision_mode,
            }
        )

    def approve_command(self, command_id: str) -> Optional[str]:
        coord = getattr(self._env, "_cluster_coordinator", None)
        if coord is None:
            return None
        cmd = coord.command_gate.approve(command_id)
        if cmd is None:
            return None
        if cmd.action in ("engage", "restrike"):
            coord.approve_engage()
            if self._env is not None:
                coord.sync_engage_strike(self._env)
        elif cmd.action == "focus_recon":
            class _StepCtx:
                step_index = int(self.state.step_count)

            coord._search.execute_approved_focus_recon(
                self._env,
                _StepCtx(),
                coord,
                cmd.detail,
            )
        elif cmd.action == "route_replan":
            if not coord.approve_avoidance_replan(
                cmd.command_id,
                int(self.state.step_count),
            ):
                return None
        return str(cmd.action)

    def approve_engage(self) -> None:
        """Human-in-the-loop strike approval → coordinator ENGAGE phase."""
        coord = getattr(self._env, "_cluster_coordinator", None)
        if coord is None:
            return
        coord.approve_engage()
        if self._env is not None:
            setattr(self._env, "_cluster_phase", "engage")
            coord.sync_engage_strike(self._env)

    def set_cluster_phase(self, phase: str, *, engage_approved: bool = False) -> None:
        """Sync GUI/API phase commands into the live SessionRunner coordinator."""
        if self._env is None:
            return
        from .search_override import set_phase

        phase_key = str(phase or "patrol").strip().lower()
        set_phase(self._env, phase_key)
        setattr(self._env, "_cluster_phase", phase_key)
        coord = getattr(self._env, "_cluster_coordinator", None)
        if coord is None:
            return
        ts = coord._track_strike
        if phase_key == "detect" and ts._detect_entered_step is None:
            ts._detect_entered_step = int(self.state.step_count)
        if phase_key == "engage":
            if engage_approved:
                coord.approve_engage()
            coord.sync_engage_strike(self._env)

    def reject_command(self, command_id: str) -> bool:
        coord = getattr(self._env, "_cluster_coordinator", None)
        if coord is None:
            return False
        cmd = coord.command_gate.reject(command_id)
        if cmd is None:
            return False
        if cmd.action == "route_replan":
            coord.reject_avoidance_replan(cmd.command_id)
        return True

    def list_pending_commands(self) -> List[Dict[str, Any]]:
        coord = getattr(self._env, "_cluster_coordinator", None)
        if coord is None:
            return []
        return coord.command_gate.list_pending()

    def apply_override(self, command: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self._env is None:
            raise RuntimeError("Session not started")
        from .search_override import apply_override

        step = int(self.state.step_count)
        return apply_override(self._env, command, payload, step=step)

    def update_avoidance_threats(self, threats: List[Dict[str, Any]]) -> None:
        if self._env is None:
            raise RuntimeError("Session not started")
        coord = getattr(self._env, "_cluster_coordinator", None)
        if coord is None:
            raise RuntimeError("ClusterCoordinator is not available")
        coord.replace_avoidance_threats(threats)

    def update_avoidance_goal(self, goal_neu: List[float]) -> None:
        if self._env is None:
            raise RuntimeError("Session not started")
        coord = getattr(self._env, "_cluster_coordinator", None)
        if coord is None:
            raise RuntimeError("ClusterCoordinator is not available")
        coord.set_avoidance_goal(goal_neu)
        if hasattr(self._env, "config"):
            setattr(self._env.config, "avoidance_goal_neu", list(goal_neu))

    def force_avoidance_replan(self) -> bool:
        if self._env is None:
            return False
        coord = getattr(self._env, "_cluster_coordinator", None)
        if coord is None:
            return False
        return coord.force_avoidance_replan(
            self._env,
            int(self.state.step_count),
        )
