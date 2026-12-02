"""FormationService — locked checks, events, LAG FormationManager wrapper."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .decision_mode import allows_situational_adaptation
from .types import ClusterDecisionMode


class FormationLockedError(Exception):
    """Raised when split/merge/reform is attempted while formations are locked."""


@dataclass
class FormationResult:
    ok: bool
    reason: str = ""
    created: List[str] = field(default_factory=list)
    merged: Optional[str] = None
    error: Optional[str] = None


@dataclass
class _TransientSplit:
    source_id: str
    created_ids: List[str]
    leader_id: str
    reason: str


class FormationService:
    """Preset-agnostic formation API (cluster_formation_policy_spec §6)."""

    def __init__(self, env, decision_mode: ClusterDecisionMode):
        self._env = env
        self._mode = decision_mode
        self._events: List[Dict[str, Any]] = []
        self._split_count = 0
        self._merge_count = 0
        self._transient: List[_TransientSplit] = []

    @property
    def events(self) -> List[Dict[str, Any]]:
        return list(self._events)

    @property
    def split_count(self) -> int:
        return self._split_count

    @property
    def merge_count(self) -> int:
        return self._merge_count

    def reset(self) -> None:
        self._events.clear()
        self._split_count = 0
        self._merge_count = 0
        self._transient.clear()

    def clear_transient(self) -> None:
        self._transient.clear()

    def note_manual_plan_applied(self, *, step: int, hold_steps: int = 120) -> None:
        """Operator split/merge — pause auto gap splits and drop stale transient state."""
        self.clear_transient()
        self._events.append(
            {
                "type": "manual_plan",
                "step": int(step),
                "hold_steps": int(hold_steps),
                "reason": "manual",
            }
        )

    def is_locked(self) -> bool:
        combat = self._env.system_configs.get_combat()
        if bool(getattr(combat, "formation_locked", False)):
            return True
        return not allows_situational_adaptation(self._mode)

    def _manager(self):
        return getattr(self._env, "_formation_manager", None)

    def split(self, formation_id: str, groups: List[Dict[str, Any]], *, reason: str, step: int) -> FormationResult:
        if self.is_locked():
            return FormationResult(ok=False, error="formation_locked", reason=reason)
        manager = self._manager()
        if manager is None or not manager.enabled:
            return FormationResult(ok=False, error="formation_disabled", reason=reason)
        created = manager.split_formation(str(formation_id), groups)
        if not created:
            return FormationResult(ok=False, error="invalid_grouping", reason=reason)
        self._split_count += 1
        leader_id = str(groups[0].get("leader_id") or "")
        self._events.append(
            {
                "type": "split",
                "source": str(formation_id),
                "created": list(created),
                "reason": reason,
                "step": int(step),
            }
        )
        if reason in ("search_gap_small", "search_gap_large"):
            self._transient.append(
                _TransientSplit(
                    source_id=str(formation_id),
                    created_ids=list(created),
                    leader_id=leader_id,
                    reason=reason,
                )
            )
        return FormationResult(ok=True, reason=reason, created=list(created))

    def merge(
        self,
        formation_ids: List[str],
        new_formation_id: str,
        *,
        leader_id: Optional[str],
        formation_type: Optional[str],
        spacing_m: Optional[float],
        reason: str,
        step: int,
    ) -> FormationResult:
        if self.is_locked():
            return FormationResult(ok=False, error="formation_locked", reason=reason)
        manager = self._manager()
        if manager is None or not manager.enabled:
            return FormationResult(ok=False, error="formation_disabled", reason=reason)
        merged = manager.merge_formations(
            [str(fid) for fid in formation_ids],
            str(new_formation_id),
            leader_id=leader_id,
            formation_type=formation_type,
            spacing=spacing_m,
        )
        if not merged:
            return FormationResult(ok=False, error="merge_failed", reason=reason)
        self._merge_count += 1
        self._events.append(
            {
                "type": "merge",
                "source": list(formation_ids),
                "merged": merged,
                "reason": reason,
                "step": int(step),
            }
        )
        self._transient = [t for t in self._transient if set(t.created_ids) != set(formation_ids)]
        return FormationResult(ok=True, reason=reason, merged=merged)

    def merge_all_transient_on_rtb(self, *, step: int) -> None:
        """Reform split sub-formations when cluster enters RTB (all ego must homing).

        Drain the whole transient stack. Stale gap-split ids (after many chained
        splits) are skipped instead of aborting the whole reform.
        """
        while self._transient:
            record = self._transient.pop()
            if len(record.created_ids) < 2:
                continue
            formations_cfg = getattr(self._env.config, "formations", {}) or {}
            src_cfg = formations_cfg.get(record.source_id, {}) if isinstance(formations_cfg, dict) else {}
            result = self.merge(
                record.created_ids,
                record.source_id,
                leader_id=record.leader_id or src_cfg.get("leader"),
                formation_type=str(src_cfg.get("formation_type") or "line_astern"),
                spacing_m=float(src_cfg.get("spacing") or 900.0),
                reason="rtb_reform",
                step=step,
            )
            if not result.ok:
                continue
        # Fallback: if any live ego red fragments remain as separate formation_ids
        # that share an origin in config.formations, leave them — per-agent RTB
        # still homes independently with slot-keeping disabled.

    def maybe_merge_transient(self, *, step: int, gap_cleared: bool) -> Optional[FormationResult]:
        if not gap_cleared or not self._transient:
            return None
        combat = self._env.system_configs.get_combat()
        mg = getattr(getattr(self._env, "config", None), "mission_geometry", None) or {}
        gap_cfg = mg.get("gap_replan") or {}
        merge_enabled = bool(
            gap_cfg.get(
                "merge_after_gap",
                getattr(combat, "formation_merge_after_transient_split", True),
            )
        )
        if not merge_enabled:
            return None
        record = self._transient[-1]
        if len(record.created_ids) < 2:
            return None
        formations_cfg = getattr(self._env.config, "formations", {}) or {}
        src_cfg = formations_cfg.get(record.source_id, {}) if isinstance(formations_cfg, dict) else {}
        return self.merge(
            record.created_ids,
            record.source_id,
            leader_id=record.leader_id or src_cfg.get("leader"),
            formation_type=str(src_cfg.get("formation_type") or "line_astern"),
            spacing_m=float(src_cfg.get("spacing") or getattr(combat, "formation_target_spacing_m", 900.0)),
            reason="gap_cleared",
            step=step,
        )
