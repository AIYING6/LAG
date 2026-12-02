"""Search identify metrics — first radar FOV hit sticks as identified forever."""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Set


def _blue_uids(env) -> Set[str]:
    blue_uids: Set[str] = set(getattr(env, "enm_ids", []) or [])
    if not blue_uids:
        blue_uids = {
            uid
            for uid in env.agents.keys()
            if str(getattr(env.agents[uid], "color", "")).lower() == "blue"
        }
    return blue_uids


def _track_confirm_steps(env) -> int:
    """Steps of continuous radar contact required before identify (default 1 = immediate)."""
    mg = getattr(getattr(env, "config", None), "mission_geometry", None)
    if isinstance(mg, dict):
        identify = mg.get("identify") or {}
        return max(1, int(identify.get("track_confirm_steps", 1)))
    return 1


def _live_radar_contact_uids(env, blue: Set[str]) -> Optional[Set[str]]:
    """Current-frame radar contacts from ego sensor systems (preferred live source)."""
    ego_ids = list(getattr(env, "ego_ids", []) or [])
    if not ego_ids:
        return None
    saw_radar = False
    contacts: Set[str] = set()
    for ego_uid in ego_ids:
        agent = env.agents.get(ego_uid) if hasattr(env, "agents") else None
        if agent is None:
            continue
        ss = getattr(agent, "sensor_system", None)
        radar = getattr(ss, "radar", None) if ss is not None else None
        if radar is None:
            continue
        saw_radar = True
        getter = getattr(radar, "get_contacts", None)
        if not callable(getter):
            continue
        for contact in getter() or []:
            uid = getattr(contact, "target_uid", None)
            if uid is None and isinstance(contact, Mapping):
                uid = contact.get("target_uid")
            if uid and str(uid) in blue:
                contacts.add(str(uid))
    if not saw_radar:
        return None
    return contacts


def _track_has_radar_source(track: Mapping[str, Any]) -> bool:
    sources = track.get("sources")
    if not sources:
        # Offline stubs / older snapshots may omit sources — treat as radar-capable.
        return True
    return any(str(src).upper() == "RADAR" for src in sources)


def _is_identified_track(track: Mapping[str, Any], *, streak: int, confirm_steps: int) -> bool:
    """Radar-sourced contact for confirm_steps (default 1) counts as identified."""
    if not _track_has_radar_source(track):
        return False
    if streak >= confirm_steps:
        return True
    quality = str(track.get("quality", "TENTATIVE")).strip().upper()
    if quality in ("CONFIRMED", "RELIABLE"):
        return True
    cls = str(track.get("classification", "UNKNOWN")).strip().upper()
    if cls not in ("UNKNOWN", "", "UNK"):
        return True
    return False


class SearchIdentifyTracker:
    """Sticky identify: first radar FOV hit keeps the target identified permanently."""

    def __init__(self) -> None:
        self._streak: Dict[str, int] = {}
        self._confirm_steps = 1
        self._last_tracked = 0
        self._identified_uids: Set[str] = set()
        self._live_uids: Set[str] = set()

    def reset(self, env) -> None:
        self._streak.clear()
        self._confirm_steps = _track_confirm_steps(env)
        self._last_tracked = 0
        self._identified_uids.clear()
        self._live_uids.clear()

    @property
    def identified_uids(self) -> Set[str]:
        """Blues that have been radar-identified at least once (sticky)."""
        return set(self._identified_uids)

    @property
    def ever_identified_uids(self) -> Set[str]:
        """Alias of identified_uids (sticky)."""
        return set(self._identified_uids)

    @property
    def live_uids(self) -> Set[str]:
        """Blues currently inside a friendly radar FOV this step."""
        return set(self._live_uids)

    @property
    def targets_tracked(self) -> int:
        """Blue targets with active track streak but not yet identified."""
        return self._last_tracked

    @property
    def tracked_uids(self) -> Set[str]:
        """Blue targets with any active radar streak."""
        return {uid for uid, streak in self._streak.items() if streak > 0}

    def update(self, info: Mapping[str, Any], env) -> int:
        blue = _blue_uids(env)
        if not blue:
            return 0

        live_contacts = _live_radar_contact_uids(env, blue)
        if live_contacts is not None:
            for uid in blue:
                if uid in live_contacts:
                    self._streak[uid] = self._streak.get(uid, 0) + 1
                else:
                    self._streak[uid] = 0
            newly: Set[str] = {
                uid
                for uid in live_contacts
                if self._streak.get(uid, 0) >= self._confirm_steps
            }
            self._live_uids = newly
            self._identified_uids |= newly
            self._last_tracked = sum(
                1
                for uid in blue
                if self._streak.get(uid, 0) > 0 and uid not in self._identified_uids
            )
            return len(self._identified_uids)

        # Fallback: unified_picture tracks (unit tests / offline stubs without SensorBundle).
        unified = info.get("unified_picture") or {}
        ego_ids = list(getattr(env, "ego_ids", []) or [])
        seen: Set[str] = set()
        best_track: Dict[str, dict] = {}
        for ego_uid in ego_ids:
            picture = unified.get(ego_uid) if isinstance(unified, dict) else None
            if not isinstance(picture, dict):
                continue
            for track in picture.get("tracks") or []:
                if not isinstance(track, dict):
                    continue
                uid = track.get("target_uid")
                if not uid or uid not in blue:
                    continue
                if not _track_has_radar_source(track):
                    continue
                uid_str = str(uid)
                seen.add(uid_str)
                if uid_str not in best_track:
                    best_track[uid_str] = track

        for uid in blue:
            if uid in seen:
                self._streak[uid] = self._streak.get(uid, 0) + 1
            else:
                self._streak[uid] = 0

        newly = set()
        for uid_str, track in best_track.items():
            streak = self._streak.get(uid_str, 0)
            if _is_identified_track(track, streak=streak, confirm_steps=self._confirm_steps):
                newly.add(uid_str)
        self._live_uids = newly
        self._identified_uids |= newly
        self._last_tracked = sum(
            1
            for uid in blue
            if self._streak.get(uid, 0) > 0 and uid not in self._identified_uids
        )
        return len(self._identified_uids)


def count_identified_blue_aircraft(info: Mapping[str, Any], env) -> int:
    """Count blue targets sticky-identified via radar (or current contact without tracker)."""
    tracker = getattr(env, "_search_identify_tracker", None)
    if isinstance(tracker, SearchIdentifyTracker):
        return tracker.update(info, env)

    blue_uids = _blue_uids(env)
    confirm_steps = _track_confirm_steps(env)
    identified: Set[str] = set()
    unified = info.get("unified_picture") or {}
    if not isinstance(unified, dict):
        return 0
    for picture in unified.values():
        if not isinstance(picture, dict):
            continue
        for track in picture.get("tracks") or []:
            if not isinstance(track, dict):
                continue
            uid = track.get("target_uid")
            if not uid or uid not in blue_uids:
                continue
            if _is_identified_track(track, streak=confirm_steps, confirm_steps=confirm_steps):
                identified.add(str(uid))
    return len(identified)


def blue_target_count(env) -> int:
    """Mission blue roster size (all configured enemy aircraft)."""
    blue = _blue_uids(env)
    return len(blue)


def targets_required(env) -> int:
    """Blue targets that must be identified for search objectives_met."""
    mg = getattr(getattr(env, "config", None), "mission_geometry", None)
    identify = (mg.get("identify") or {}) if isinstance(mg, dict) else {}
    if identify.get("require_all", True):
        return max(1, blue_target_count(env))
    return max(1, int(identify.get("min_targets", 1)))


def objectives_met(
    coverage: float,
    targets_identified: int,
    *,
    coverage_threshold: float = 0.85,
    targets_required: int = 1,
) -> bool:
    required = max(1, int(targets_required))
    return coverage >= coverage_threshold and targets_identified >= required
