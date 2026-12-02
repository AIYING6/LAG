"""SearchMissionTask — obs/action shell; no combat victory."""

from __future__ import annotations

from collections import deque
from typing import Optional

import numpy as np

from ..reward_functions import AltitudeReward
from ..tasks.multiplecombat_task import MultipleCombatTask
from ..systems.command.tracking_modes import agent_is_rotary_wing
from ..systems.command.decision_types import EngagementRule
from ..systems.command.engagement import set_agent_engagement_rule
from ..termination_conditions import ExtremeState, LowAltitude, Overload, Timeout
from .blue_actuator import SearchManeuverAgent
from .baseline_red_backend import BaselineRedBackend
from .blue_patrol import (
    assign_blue_patrol_waypoints,
    advance_blue_patrol_waypoint,
    blue_fixed_wing_action,
    ensure_blue_rtb_altitude,
)
from .red_actuator import GuidanceRedBackend
from .termination import SearchAgentLoss, SearchMissionComplete

SEARCH_TASK_NAMES = frozenset({"cluster_search", "search"})


class SearchMissionTask(MultipleCombatTask):
    IS_SEARCH_TASK = True

    def __init__(self, config):
        super(MultipleCombatTask, self).__init__(config)
        self.reward_functions = [AltitudeReward(self.config)]
        self.termination_conditions = self._build_search_termination_conditions()
        self._blue_guidance = GuidanceRedBackend()
        self._blue_baseline: Optional[BaselineRedBackend] = None
        # Adversarial extension: blue counterfire after sustained lock.
        # Enabled only when scenario allows weapon launch (engagement_rule == WEAPONS_FREE).
        self._blue_counterfire_enabled = (
            str(getattr(self.config, "engagement_rule", "WEAPONS_FREE")).upper() != "WEAPONS_HOLD"
            and str(getattr(self.config, "cluster_preset", "")).strip().lower() == "track_strike"
        )
        # Continuous "lock" model (N consecutive steps within angle gate).
        self._blue_lock_steps = int(getattr(self.config, "blue_lock_steps", 5) or 5)
        self._blue_lock_angle_deg = float(getattr(self.config, "blue_lock_angle_deg", 20.0) or 20.0)
        self._blue_missile_index = 0
        self._blue_lock_duration: dict[str, deque[bool]] = {}

    def normalize_action(self, env, agent_id, action):
        if agent_id in getattr(env, "enm_ids", []):
            agent = env.agents[agent_id]
            phase = str(getattr(env, "_cluster_phase", "")).lower()
            # Blue (enemy) keeps maneuvering during red RTB; freeze only after mission complete.
            if phase == "complete":
                from .red_actuator import _level_hold_action

                hold = _level_hold_action(agent)
                if hold is not None:
                    return hold
            # If an enemy baseline controller exists, let it steer first.
            # Otherwise blue_fixed_wing_action will often return a waypoint-tracking
            # guidance that overwrites enemy_control, making the blue behavior look
            # "random / unrelated to red pursuit".
            if phase not in ("rtb", "complete"):
                agent_impl = self._enemy_agents.get(agent_id)
                if agent_impl is not None and not agent_is_rotary_wing(agent):
                    agent_impl._env = env
                    return agent_impl.get_action(agent)
            if not agent_is_rotary_wing(agent):
                if phase == "rtb":
                    ensure_blue_rtb_altitude(env, agent)
                    if getattr(agent, "mission_waypoint", None) is None:
                        advance_blue_patrol_waypoint(env, agent)
                guided = blue_fixed_wing_action(
                    env,
                    agent,
                    allow_maneuver=(phase != "rtb"),
                )
                if guided is not None:
                    return guided
            if not agent_is_rotary_wing(agent):
                advance_blue_patrol_waypoint(env, agent)
                agent_impl = self._enemy_agents.get(agent_id)
                if agent_impl is not None:
                    agent_impl._env = env
                    return agent_impl.get_action(agent)
                guided = self._blue_guidance.compute(env, agent)
                if guided is not None:
                    return guided
        return super().normalize_action(env, agent_id, action)

    def _build_search_termination_conditions(self):
        """CAC-style toggles — search patrol disables low-alt / overload crash by default."""
        conditions = [
            SearchMissionComplete(self.config),
            SearchAgentLoss(self.config),
        ]
        if bool(getattr(self.config, "use_extreme_state_termination", False)):
            conditions.append(ExtremeState(self.config))
        if bool(getattr(self.config, "use_overload_termination", False)):
            conditions.append(Overload(self.config))
        if bool(getattr(self.config, "use_low_altitude_termination", False)):
            conditions.append(LowAltitude(self.config))
        conditions.append(Timeout(self.config))
        return conditions

    def get_reward(self, env, agent_id, info=None):
        if not env.agents[agent_id].is_alive:
            return 0.0, info or {}
        return 0.0, info or {}

    def reset(self, env):
        result = super().reset(env)
        assign_blue_patrol_waypoints(env)
        self._blue_baseline = BaselineRedBackend(env)
        self._blue_missile_index = 0
        self._blue_lock_duration = {
            str(enm_id): deque(maxlen=self._blue_lock_steps)
            for enm_id in getattr(env, "enm_ids", []) or []
        }
        if self._blue_counterfire_enabled:
            for enm_id in getattr(env, "enm_ids", []) or []:
                agent = env.agents.get(str(enm_id))
                if agent is None:
                    continue
                if getattr(agent, "is_alive", True):
                    set_agent_engagement_rule(agent, EngagementRule.WEAPONS_FREE)
        for enm_id in getattr(env, "enm_ids", []) or []:
            agent_impl = self._enemy_agents.get(str(enm_id))
            if agent_impl is not None:
                agent_impl.reset()
                agent_impl._env = env
        return result

    def _create_enemy_agent(self, baseline_type: str, env=None, agent_id=None):
        if baseline_type == "maneuver":
            rotary = False
            if env is not None and agent_id and agent_id in env.agents:
                rotary = agent_is_rotary_wing(env.agents[agent_id])
            return SearchManeuverAgent(rotary=rotary)
        return super()._create_enemy_agent(baseline_type, env=env, agent_id=agent_id)

    def step(self, env):
        """Blue counterfire logic injected into the simulation pipeline."""
        super().step(env)

        if not self._blue_counterfire_enabled:
            return

        for enm_id in getattr(env, "enm_ids", []) or []:
            enm_id = str(enm_id)
            agent = env.agents.get(enm_id)
            if agent is None or not getattr(agent, "is_alive", True):
                continue
            lock_q = self._blue_lock_duration.get(enm_id)
            if lock_q is None:
                continue

            # Pick nearest alive red target among current enemies.
            target = None
            best_dist = float("inf")
            for cand in getattr(agent, "enemies", []) or []:
                if cand is None or not getattr(cand, "is_alive", True):
                    continue
                delta = np.asarray(cand.get_position(), dtype=float) - np.asarray(agent.get_position(), dtype=float)
                dist = float(np.linalg.norm(delta[:3]))
                if dist < best_dist:
                    best_dist = dist
                    target = cand

            if target is None:
                lock_q.clear()
                continue

            ego_pos = np.asarray(agent.get_position(), dtype=float)
            ego_vel = np.asarray(agent.get_velocity(), dtype=float)
            tgt_pos = np.asarray(target.get_position(), dtype=float)

            vec_xy = (tgt_pos - ego_pos)[:2]
            v_xy = ego_vel[:2]
            v_norm = float(np.linalg.norm(v_xy))
            vec_norm = float(np.linalg.norm(vec_xy))
            if v_norm < 1e-6 or vec_norm < 1e-6:
                lock_q.append(False)
                continue

            cosang = float(np.clip(np.dot(v_xy, vec_xy) / (v_norm * vec_norm), -1.0, 1.0))
            ang_deg = float(np.degrees(np.arccos(cosang)))
            locked = ang_deg <= self._blue_lock_angle_deg
            lock_q.append(bool(locked))

            # Fire only after sustained "lock".
            if lock_q.maxlen and sum(1 for x in lock_q if x) >= lock_q.maxlen:
                uid = f"BM{env.current_step:05d}{self._blue_missile_index:04d}"
                self._blue_missile_index += 1
                env.try_launch_missile(agent, target, uid, check_distance=True, check_angle=True, check_cooldown=True)
                lock_q.clear()
