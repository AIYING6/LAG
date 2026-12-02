"""ClusterCoordinator — orchestrates preset × decision_mode."""

from __future__ import annotations

from typing import Any, Dict, Optional, Set

from .command_gate import CommandGate
from .config import ClusterControlSettings
from .decision_mode import allows_situational_adaptation
from .formation_service import FormationService
from .metrics import build_cluster_metrics
from .mission_lifecycle import capture_departure_points
from .mission_profile import get_profile
from .phase_machine import initial_phase
from .avoidance_mission import AvoidanceMissionOrchestrator
from .search_mission.orchestrator import SearchMissionOrchestrator
from .track_strike_mission.orchestrator import TrackStrikeMissionOrchestrator
from .types import ClusterDecisionMode, ClusterPhase, ClusterPreset, FlightMode


class ClusterCoordinator:
    """Runs inside LAG scheduler when enable_cluster_control=true."""

    def __init__(self, settings: Optional[ClusterControlSettings] = None):
        self.settings = settings or ClusterControlSettings()
        self._gate = CommandGate()
        self._phase = ClusterPhase.IDLE
        self._step_count = 0
        self._coverage = 0.0
        self._targets_identified = 0
        self._replan_count = 0
        self._adaptation_events = 0
        self._phases_seen: Set[str] = set()
        self._objectives_met = False
        self._mission_complete = False
        self._formation: Optional[FormationService] = None
        self._departure_points: Dict[str, Any] = {}
        self._search = SearchMissionOrchestrator()
        self._track_strike = TrackStrikeMissionOrchestrator()
        self._avoidance = AvoidanceMissionOrchestrator()

    @property
    def enabled(self) -> bool:
        return bool(self.settings.enable_cluster_control)

    def reset(self, env) -> None:
        self._gate.reset()
        self._step_count = 0
        self._coverage = 0.0
        self._targets_identified = 0
        self._replan_count = 0
        self._adaptation_events = 0
        self._objectives_met = False
        self._mission_complete = False
        self._formation = None
        self._departure_points = {}
        self._departure_headings: Dict[str, float] = {}
        self._phases_seen.clear()

        preset = self._resolve_preset(env)
        mode = self._resolve_mode(env)
        self._phase = initial_phase(preset) if self.enabled else ClusterPhase.IDLE
        self._phases_seen.add(self._phase.value)
        self._formation = FormationService(env, mode)
        self._formation.reset()
        self._departure_points = capture_departure_points(env)
        self._departure_headings = dict(getattr(env, "_departure_headings", {}) or {})

        if preset == ClusterPreset.SEARCH:
            self._search.reset(env, self)
        elif preset == ClusterPreset.TRACK_STRIKE:
            self._track_strike.reset(env, self)
        elif preset == ClusterPreset.CLUSTER_AVOIDANCE:
            self._avoidance.reset(env, self)

    def pre_command(self, env, ctx) -> None:
        if not self.enabled:
            return
        preset = self._resolve_preset(env)
        mode = self._resolve_mode(env)
        from envs.JSBSim.systems.cluster_control.mission_profiles import friendly_coalition_for_preset
        from .formation_plan_ops import ensure_formations_before_step

        coalition = friendly_coalition_for_preset(
            str(getattr(getattr(env, "config", None), "cluster_preset", preset.value))
        )
        ensure_formations_before_step(env, coalition)
        ctx.info["cluster"] = self._cluster_state(preset, mode)
        ctx.info["cluster_pending_commands"] = []
        if mode == ClusterDecisionMode.SOFTWARE_CLOSED:
            ctx.info["cluster_hints"] = {"allow_replan": True, "allow_reassign": True}
        elif mode == ClusterDecisionMode.HUMAN_IN_LOOP:
            ctx.info["cluster_hints"] = {"allow_replan": False, "allow_reassign": False, "requires_approval": True}
        else:
            ctx.info["cluster_hints"] = {"allow_replan": False, "allow_reassign": False}

        if preset == ClusterPreset.SEARCH:
            self._search.pre_command(env, ctx, mode, self)
        elif preset == ClusterPreset.TRACK_STRIKE:
            self._track_strike.pre_command(env, ctx, self, mode)
        elif preset == ClusterPreset.CLUSTER_AVOIDANCE:
            self._avoidance.pre_command(env, ctx, mode, self)

        # 所有任务统一从运行时 CommandGate 输出 Pending。
        ctx.info["cluster_pending_commands"] = self._gate.list_pending()

    def post_command(self, env, ctx) -> None:
        if not self.enabled:
            return
        self._step_count += 1
        preset = self._resolve_preset(env)
        mode = self._resolve_mode(env)
        sim_time = float(ctx.step_index) * float(getattr(env, "time_interval", 0.0))

        if preset == ClusterPreset.SEARCH:
            self._search.post_command(env, ctx, mode, self)
        elif preset == ClusterPreset.TRACK_STRIKE:
            self._track_strike.post_command(env, ctx, mode, self)
        elif preset == ClusterPreset.CLUSTER_AVOIDANCE:
            self._avoidance.post_command(env, ctx, mode, self)
        else:
            self._update_adaptation_stub(preset, mode, ctx)

        formation = self._formation
        if formation is not None:
            ctx.info["formation_events"] = formation.events
            ctx.info["cluster_formation_splits"] = formation.split_count
            ctx.info["cluster_formation_merges"] = formation.merge_count

        ctx.info["cluster_coverage"] = self._coverage
        ctx.info["cluster_targets_identified"] = self._targets_identified
        ctx.info["cluster_objectives_met"] = self._objectives_met
        ctx.info["cluster_mission_complete"] = self._mission_complete
        ctx.info["cluster_replan_count"] = self._replan_count
        ctx.info["cluster_adaptation_events"] = self._adaptation_events
        ctx.info["cluster_metrics"] = build_cluster_metrics(ctx.info, ctx.step_index, sim_time)

        if "cluster" in ctx.info:
            ctx.info["cluster"]["phase"] = self._phase.value
            ctx.info["cluster"]["objectives_met"] = self._objectives_met
            ctx.info["cluster"]["mission_complete"] = self._mission_complete

        setattr(env, "_cluster_phase", self._phase.value)

    def _update_adaptation_stub(self, preset: ClusterPreset, mode: ClusterDecisionMode, ctx) -> None:
        if not allows_situational_adaptation(mode):
            return
        if preset == ClusterPreset.TRACK_STRIKE and ctx.step_index % 30 == 0:
            self._adaptation_events += 1

    def _resolve_preset(self, env) -> ClusterPreset:
        combat = env.system_configs.get_combat()
        raw = getattr(combat, "cluster_preset", None) or self.settings.cluster_preset
        if not raw:
            return ClusterPreset.SEARCH
        return ClusterPreset.from_string(str(raw))

    def _resolve_mode(self, env) -> ClusterDecisionMode:
        combat = env.system_configs.get_combat()
        raw = getattr(combat, "cluster_decision_mode", None) or self.settings.cluster_decision_mode
        return ClusterDecisionMode.from_string(str(raw))

    def _cluster_state(self, preset: ClusterPreset, mode: ClusterDecisionMode) -> Dict[str, Any]:
        profile = get_profile(preset)
        return {
            "preset": preset.value,
            "preset_display": profile.display_name,
            "decision_mode": mode.value,
            "human_in_loop": mode == ClusterDecisionMode.HUMAN_IN_LOOP,
            "phase": self._phase.value,
            "flight_mode": self.settings.flight_mode or FlightMode.RULE_ONLY.value,
            "objectives_met": self._objectives_met,
            "mission_complete": self._mission_complete,
        }

    @property
    def command_gate(self) -> CommandGate:
        return self._gate

    def sync_engage_strike(self, env) -> None:
        """Apply ATTACK + WEAPONS_FREE immediately after human engage approval."""
        if self._phase != ClusterPhase.ENGAGE:
            return
        preset = self._resolve_preset(env)
        if preset != ClusterPreset.TRACK_STRIKE:
            return
        mode = self._resolve_mode(env)
        self._track_strike.apply_pre_strike(env, self, mode, step=self._step_count)

    def approve_engage(self) -> None:
        self._track_strike.approve_engage()
        if self._phase in (ClusterPhase.PATROL, ClusterPhase.DETECT, ClusterPhase.ENGAGE):
            self._phase = ClusterPhase.ENGAGE
            self._phases_seen.add(ClusterPhase.ENGAGE.value)
        if self._track_strike._detect_entered_step is None:
            self._track_strike._detect_entered_step = self._step_count

    @property
    def phases_seen(self) -> Set[str]:
        return set(self._phases_seen)

    def sync_avoidance_guidance(self, env, ctx) -> Dict[str, Any]:
        return self._avoidance.sync_guidance(env, ctx)

    def approve_avoidance_replan(self, command_id: str, step: int) -> bool:
        return self._avoidance.approve_replan(command_id, step)

    def reject_avoidance_replan(self, command_id: str) -> bool:
        return self._avoidance.reject_replan(command_id)

    def replace_avoidance_threats(self, items) -> None:
        self._avoidance.replace_runtime_threats(items)

    def set_avoidance_goal(self, goal_neu) -> None:
        self._avoidance.set_goal_neu(goal_neu)

    def force_avoidance_replan(self, env, step: int) -> bool:
        mode = self._resolve_mode(env)
        return self._avoidance.force_replan(env, step, mode, self)
