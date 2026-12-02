"""Static, injected and perception-derived threat management."""

from __future__ import annotations

from hashlib import sha1
from typing import Any, Dict, Iterable, List, Sequence, Set

import numpy as np

from envs.JSBSim.systems.path_planning.avoidance.models import CylindricalThreatZone


class ThreatManager:
    def __init__(self) -> None:
        self._static: List[CylindricalThreatZone] = []
        self._runtime: List[CylindricalThreatZone] = []
        self._perceived: List[CylindricalThreatZone] = []
        self._version = 0
        self._fingerprint = ""
        # Cache for predicted_zones(horizon_s, samples) to avoid
        # repeating horizon*sweeps computations multiple times per step.
        self._predicted_cache_key: tuple[int, float, int] | None = None
        self._predicted_cache: List[CylindricalThreatZone] | None = None

    @property
    def version(self) -> int:
        return self._version

    @property
    def zones(self) -> List[CylindricalThreatZone]:
        return list(self._static + self._runtime + self._perceived)

    def reset(self, env) -> None:
        raw = getattr(getattr(env, "config", None), "threat_zones", None) or []
        self._static = [CylindricalThreatZone.from_mapping(item) for item in raw if isinstance(item, dict)]
        self._runtime = []
        self._perceived = []
        self._commit_if_changed(force=True)

    def replace_runtime(self, items: Iterable[Dict[str, Any] | CylindricalThreatZone]) -> None:
        self._runtime = [
            item if isinstance(item, CylindricalThreatZone) else CylindricalThreatZone.from_mapping(item)
            for item in items
        ]
        self._commit_if_changed()

    def update(self, env, ctx) -> bool:
        perceived: List[CylindricalThreatZone] = []
        combat = env.system_configs.get_combat()
        preset = str(getattr(combat, "cluster_preset", "") or "").strip().lower()
        # Open-loop: static/runtime only (pre-mission plan, then freeze).
        # Closed/human: optional situation bubbles when config enables them.
        use_situation = bool(getattr(combat, "path_use_situation_threats", True))
        if preset == "cluster_avoidance":
            from ..decision_mode import uses_avoidance_situation_threats
            from ..types import ClusterDecisionMode

            mode = ClusterDecisionMode.from_string(
                getattr(combat, "cluster_decision_mode", "open_loop")
            )
            cfg_on = bool(getattr(combat, "avoidance_use_situation_threats", True))
            use_situation = bool(cfg_on and uses_avoidance_situation_threats(mode))
        if use_situation:
            situation = ctx.info.get("situation") or {}
            seen_ids: set[str] = set()
            for uid in getattr(env, "ego_ids", []) or []:
                block = situation.get(uid) or {}
                for missile_id in block.get("known_hostile_missiles", []) or []:
                    missile_id = str(missile_id)
                    if missile_id in seen_ids:
                        continue
                    missile = getattr(env, "_tempsims", {}).get(missile_id)
                    if missile is None or not getattr(missile, "is_alive", True):
                        continue
                    pos = np.asarray(missile.get_position(), dtype=float)
                    vel = np.asarray(missile.get_velocity(), dtype=float)
                    perceived.append(
                        CylindricalThreatZone(
                            source_id=f"missile:{missile_id}",
                            center_ne=pos[:2],
                            radius_m=float(getattr(combat, "avoidance_missile_threat_radius_m", 3500.0)),
                            min_alt_m=float(pos[2]) - 2500.0,
                            max_alt_m=float(pos[2]) + 2500.0,
                            threat_level=1.0,
                            is_dynamic=True,
                            velocity_neu_mps=vel,
                        )
                    )
                    seen_ids.add(missile_id)

            enemy_uids = self._collect_enemy_uids(env, situation, combat)
            air_radius = float(getattr(combat, "avoidance_air_threat_radius_m", 6000.0))
            for enemy_uid in enemy_uids:
                if enemy_uid in seen_ids or enemy_uid not in env.agents:
                    continue
                enemy = env.agents[enemy_uid]
                if not getattr(enemy, "is_alive", True):
                    continue
                pos = np.asarray(enemy.get_position(), dtype=float)
                vel = np.asarray(enemy.get_velocity(), dtype=float)
                perceived.append(
                    CylindricalThreatZone(
                        source_id=f"enemy:{enemy_uid}",
                        center_ne=pos[:2],
                        radius_m=air_radius,
                        min_alt_m=float(pos[2]) - 4000.0,
                        max_alt_m=float(pos[2]) + 4000.0,
                        threat_level=0.65,
                        is_dynamic=True,
                        velocity_neu_mps=vel,
                    )
                )
                seen_ids.add(enemy_uid)
        self._perceived = perceived
        return self._commit_if_changed()

    def predicted_zones(self, horizon_s: float, *, samples: int | None = None) -> List[CylindricalThreatZone]:
        """Expand dynamic threats into a swept keep-out along constant-velocity motion."""
        horizon = max(float(horizon_s), 0.0)
        if samples is None:
            samples = 1
        sample_count = max(int(samples), 1)
        # Cache by current threat_version and discretized horizon.
        cache_key = (int(self._version), round(float(horizon), 2), int(sample_count))
        if self._predicted_cache_key == cache_key and self._predicted_cache is not None:
            return self._predicted_cache
        if horizon < 1.0e-9 or sample_count <= 1:
            out = [zone.predicted(horizon) for zone in self.zones]
            self._predicted_cache_key = cache_key
            self._predicted_cache = out
            return out

        out: List[CylindricalThreatZone] = []
        for zone in self.zones:
            if not zone.is_dynamic:
                out.append(zone)
                continue
            for index in range(sample_count):
                frac = index / float(sample_count - 1)
                out.append(zone.predicted(horizon * frac))
        self._predicted_cache_key = cache_key
        self._predicted_cache = out
        return out

    def to_dict(self) -> List[Dict[str, Any]]:
        return [zone.to_dict() for zone in self.zones]

    def _commit_if_changed(self, *, force: bool = False) -> bool:
        fingerprint = self._make_fingerprint(self.zones)
        if force or fingerprint != self._fingerprint:
            self._fingerprint = fingerprint
            self._version += 1
            # Invalidate predicted cache whenever zones change.
            self._predicted_cache_key = None
            self._predicted_cache = None
            return True
        return False

    @staticmethod
    def _collect_enemy_uids(env, situation: Dict[str, Any], combat) -> List[str]:
        """Union of situation tracks; optional truth-level all blue for demo reliability."""
        uids: Set[str] = set()
        for uid in getattr(env, "ego_ids", []) or []:
            block = situation.get(uid) or {}
            nearest = block.get("nearest_enemy_uid")
            if nearest:
                uids.add(str(nearest))
            for enemy_uid in block.get("known_enemy_aircraft", []) or []:
                if enemy_uid:
                    uids.add(str(enemy_uid))
        # Web avoidance often runs with radar_enabled=False; truth keeps Phase-A dodge working.
        use_truth = bool(getattr(combat, "avoidance_blue_track_use_truth", True))
        if use_truth:
            for enemy_uid in getattr(env, "enm_ids", []) or []:
                uids.add(str(enemy_uid))
            # Fallback if enm_ids empty: any non-ego alive agent.
            if not getattr(env, "enm_ids", None):
                ego = {str(uid) for uid in (getattr(env, "ego_ids", []) or [])}
                for agent_uid, agent in (getattr(env, "agents", {}) or {}).items():
                    if str(agent_uid) in ego:
                        continue
                    if getattr(agent, "is_alive", True):
                        uids.add(str(agent_uid))
        return sorted(uids)

    @staticmethod
    def _make_fingerprint(zones: Sequence[CylindricalThreatZone]) -> str:
        parts = []
        for zone in sorted(zones, key=lambda item: item.source_id):
            vel = np.asarray(zone.velocity_neu_mps, dtype=float)
            parts.append(
                (
                    zone.source_id,
                    round(float(zone.center_ne[0]) / 100.0),
                    round(float(zone.center_ne[1]) / 100.0),
                    round(float(zone.radius_m) / 100.0),
                    round(float(zone.min_alt_m) / 100.0),
                    round(float(zone.max_alt_m) / 100.0),
                    round(float(zone.threat_level), 2),
                    # Coarse velocity so heading/speed changes bump threat_version.
                    round(float(vel[0]) / 20.0) if vel.size > 0 else 0,
                    round(float(vel[1]) / 20.0) if vel.size > 1 else 0,
                )
            )
        return sha1(repr(parts).encode("utf-8")).hexdigest()
