from typing import Dict, List, Optional

from ...system_configs.scenario_loader import SystemConfigBundle
from .battlefield import BattlefieldAssessment
from .threat import ThreatAssessment


class AssessmentCoordinator:
    """Environment-level threat and battlefield assessment."""

    def __init__(self, system_configs: SystemConfigBundle):
        self.system_configs = system_configs
        combat = system_configs.get_combat()
        self._threat: Optional[ThreatAssessment] = None
        self._battlefield: Optional[BattlefieldAssessment] = None
        self._update_interval_s = float(getattr(combat, "battlefield_update_interval_s", 1.0))
        self._last_update_time = -1.0

        if bool(getattr(combat, "enable_threat_assessment", False)):
            self._threat = ThreatAssessment(combat)
        if bool(getattr(combat, "enable_battlefield_assessment", False)):
            self._battlefield = BattlefieldAssessment(combat, threat_assessor=self._threat)

    @classmethod
    def from_system_configs(cls, system_configs: SystemConfigBundle) -> "AssessmentCoordinator":
        return cls(system_configs)

    @property
    def enabled(self) -> bool:
        return self._threat is not None or self._battlefield is not None

    def reset(self, env) -> None:
        self._last_update_time = -1.0
        if self._battlefield is not None:
            self._battlefield.reset()

    def update(self, env, ctx, event_bus=None) -> None:
        if self._threat is not None:
            self._update_threats(env, ctx)
        if self._battlefield is not None and self._should_update_battlefield(env, ctx):
            self._update_battlefield(env, ctx)

    def _should_update_battlefield(self, env, ctx) -> bool:
        if self._update_interval_s <= 0.0:
            return True
        current_time = float(ctx.step_index) * float(env.time_interval)
        if self._last_update_time < 0.0:
            self._last_update_time = current_time
            return True
        if current_time - self._last_update_time >= self._update_interval_s:
            self._last_update_time = current_time
            return True
        return False

    def _update_threats(self, env, ctx) -> None:
        situation_root: Dict[str, dict] = ctx.info.setdefault("situation", {})
        for uid, agent in env.agents.items():
            if not getattr(agent, "is_alive", True):
                continue

            entry = dict(situation_root.get(uid, {}))
            known_aircraft = set(entry.get("known_enemy_aircraft") or [])
            known_missiles = set(entry.get("known_hostile_missiles") or [])

            enemies = [
                enemy
                for enemy in agent.enemies
                if getattr(enemy, "is_alive", True) and enemy.uid in known_aircraft
            ]
            incoming = [
                missile
                for missile in self._incoming_missiles(env, agent)
                if getattr(missile, "uid", "") in known_missiles
            ]

            summary = self._threat.summarize_agent_threats(agent, enemies, incoming)

            entry["step"] = ctx.step_index
            entry.update(summary)
            entry["assessed_by_threat_system"] = True
            entry["known_enemy_aircraft"] = sorted(known_aircraft)
            entry["known_hostile_missiles"] = sorted(known_missiles)
            situation_root[uid] = entry
            self._sync_unified_picture(ctx, uid, entry, summary)

    @staticmethod
    def _sync_unified_picture(ctx, uid: str, entry: dict, summary: dict) -> None:
        unified_root = ctx.info.get("unified_picture")
        if not isinstance(unified_root, dict) or uid not in unified_root:
            return

        unified = dict(unified_root[uid])
        situation = dict(unified.get("situation") or {})
        situation.update(entry)
        unified["situation"] = situation

        threat_summary = dict(unified.get("threat_summary") or {})
        threat_summary.update(
            {
                "threat_level": summary.get("threat_level", threat_summary.get("threat_level", "none")),
                "threat_score": summary.get("threat_score", threat_summary.get("threat_score", 0.0)),
                "imminent_threat": summary.get("imminent_threat", threat_summary.get("imminent_threat", False)),
                "attack_window_open": summary.get(
                    "attack_window_open",
                    threat_summary.get("attack_window_open", False),
                ),
            }
        )
        unified["threat_summary"] = threat_summary

        if summary.get("nearest_enemy_uid") is not None:
            unified["nearest_threat"] = {
                "target_uid": summary.get("nearest_enemy_uid"),
                "range_m": summary.get("nearest_enemy_range_m"),
            }

        unified_root[uid] = unified

    def _update_battlefield(self, env, ctx) -> None:
        teams = self._group_agents_by_team(env)
        if not teams:
            return

        battlefield_root: Dict[str, dict] = ctx.info.setdefault("battlefield", {})
        missiles = [
            sim
            for sim in getattr(env, "_tempsims", {}).values()
            if getattr(sim, "is_alive", True)
        ]

        for team_color, ego_team in teams.items():
            enemy_team = []
            for other_color, members in teams.items():
                if other_color == team_color:
                    continue
                enemy_team.extend(members)

            result = self._battlefield.assess(ego_team, enemy_team, missiles)
            payload = result.to_dict()
            payload["step"] = ctx.step_index
            payload["team"] = team_color
            battlefield_root[team_color] = payload

            for agent in ego_team:
                if getattr(agent, "formation_role", None) and getattr(
                    agent.formation_role, "is_leader", False
                ):
                    battlefield_root[agent.uid] = payload

    @staticmethod
    def _group_agents_by_team(env) -> Dict[str, List]:
        teams: Dict[str, List] = {}
        for agent in env.agents.values():
            if not getattr(agent, "is_alive", True):
                continue
            team_color = str(getattr(agent, "color", "Unknown"))
            teams.setdefault(team_color, []).append(agent)
        return teams

    @staticmethod
    def _incoming_missiles(env, agent) -> List:
        incoming = []
        for sim in getattr(env, "_tempsims", {}).values():
            target = getattr(sim, "target_aircraft", None)
            if target is agent and getattr(sim, "is_alive", True):
                incoming.append(sim)
        return incoming
