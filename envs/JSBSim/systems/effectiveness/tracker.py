"""Environment-level combat effectiveness tracking (read-only statistics)."""

from typing import Any, Dict, List, Optional, Set

from ...core.event_bus import SimEventType
from ...system_configs.combat_config import CombatConfig
from ...system_configs.scenario_loader import SystemConfigBundle
from .records import AgentCombatRecord, TeamCombatStats


class CombatEffectivenessTracker:
    """Track kills, losses, missile stats, and SA scores from events and step snapshots."""

    def __init__(self, combat: CombatConfig):
        self.combat = combat
        self._track_sa = bool(getattr(combat, "effectiveness_track_sa", True))
        self.reset()

    @classmethod
    def from_system_configs(cls, system_configs: SystemConfigBundle) -> "CombatEffectivenessTracker":
        return cls(system_configs.get_combat())

    def reset(self, env=None) -> None:
        self._current_step = 0
        self._dead_agents: Set[str] = set()
        self._processed_launches: Set[str] = set()
        self._processed_hits: Set[str] = set()
        self._processed_misses: Set[str] = set()
        self._first_shot_pending: Set[str] = set()
        self._agent_records: Dict[str, AgentCombatRecord] = {}
        self._team_stats: Dict[str, TeamCombatStats] = {}
        self._engagement_events: List[Dict[str, Any]] = []
        if env is not None:
            self._init_teams(env)

    def process_events(self, events: List[Dict[str, Any]]) -> None:
        for event in events:
            event_type = event.get("type")
            if event_type == SimEventType.MISSILE_LAUNCHED.value:
                self._on_missile_launched(event)
            elif event_type == SimEventType.MISSILE_HIT.value:
                self._on_missile_hit(event)
            elif event_type == SimEventType.MISSILE_MISS.value:
                self._on_missile_miss(event)
            elif event_type == SimEventType.TARGET_DETECTED.value:
                self._on_target_detected(event)

    def update_step(self, env, ctx) -> None:
        self._init_teams(env)
        self._current_step += 1

        for uid, agent in env.agents.items():
            record = self._agent_records.get(uid)
            if record is None:
                continue
            if getattr(agent, "is_alive", True):
                record.survival_steps = self._current_step
                continue
            if uid in self._dead_agents:
                continue

            self._dead_agents.add(uid)
            team = getattr(agent, "color", "Unknown")
            stats = self._team_stats.get(team)
            if stats is not None:
                stats.losses += 1
                stats.surviving_agents = max(0, stats.total_agents - stats.losses)
            if getattr(agent, "is_shotdown", False):
                record.times_hit += 1

        if self._track_sa:
            self._update_sa_scores(env, ctx)

        for stats in self._team_stats.values():
            team_records = [record for record in self._agent_records.values() if record.team == stats.team]
            if team_records:
                stats.avg_sa_score = sum(record.sa_score for record in team_records) / len(team_records)

    def get_summary(self, env=None, episode_done: bool = False) -> Dict[str, Any]:
        teams = {
            team: stats.to_dict()
            for team, stats in self._team_stats.items()
        }
        agents = {
            uid: record.to_dict()
            for uid, record in self._agent_records.items()
        }
        total_fired = sum(record.missiles_fired for record in self._agent_records.values())
        total_hits = sum(record.missiles_hit for record in self._agent_records.values())
        fired_agents = [record for record in self._agent_records.values() if record.missiles_fired > 0]
        first_shot_kill_rate = 0.0
        if fired_agents:
            first_shot_kill_rate = sum(1 for record in fired_agents if record.first_shot_hit) / len(fired_agents)

        mission_outcome = None
        if episode_done and self._team_stats:
            ranked = sorted(
                self._team_stats.values(),
                key=lambda stats: (stats.kills, stats.surviving_agents, -stats.losses),
                reverse=True,
            )
            if ranked:
                mission_outcome = f"{ranked[0].team}_advantage"

        return {
            "schema_version": 1,
            "step": self._current_step,
            "episode_done": episode_done,
            "teams": teams,
            "agents": agents,
            "summary": {
                "missiles_fired": total_fired,
                "missiles_hit": total_hits,
                "missile_efficiency": (total_hits / total_fired) if total_fired else 0.0,
                "first_shot_kill_rate": first_shot_kill_rate,
                "mission_outcome": mission_outcome,
                "engagement_event_count": len(self._engagement_events),
            },
        }

    def _init_teams(self, env) -> None:
        for uid, agent in env.agents.items():
            team = str(getattr(agent, "color", "Unknown"))
            if uid not in self._agent_records:
                self._agent_records[uid] = AgentCombatRecord(uid=uid, team=team)
            if team not in self._team_stats:
                self._team_stats[team] = TeamCombatStats(team=team, total_agents=0)
        for uid, agent in env.agents.items():
            team = str(getattr(agent, "color", "Unknown"))
            self._team_stats[team].total_agents = sum(
                1 for record in self._agent_records.values() if record.team == team
            )
            stats = self._team_stats[team]
            stats.surviving_agents = max(0, stats.total_agents - stats.losses)

    def _record_for(self, uid: Optional[str]) -> Optional[AgentCombatRecord]:
        if uid is None:
            return None
        return self._agent_records.get(uid)

    def _team_for_agent(self, uid: Optional[str]) -> Optional[str]:
        record = self._record_for(uid)
        return record.team if record is not None else None

    def _on_missile_launched(self, event: Dict[str, Any]) -> None:
        missile_uid = event.get("missile_uid")
        parent_uid = event.get("parent_uid")
        if missile_uid in self._processed_launches:
            return
        self._processed_launches.add(missile_uid)

        record = self._record_for(parent_uid)
        if record is not None:
            record.missiles_fired += 1
            if parent_uid not in self._first_shot_pending and record.missiles_fired == 1:
                self._first_shot_pending.add(parent_uid)
            stats = self._team_stats.get(record.team)
            if stats is not None:
                stats.missiles_fired += 1

        self._engagement_events.append(
            {"type": "missile_launch", "step": event.get("step"), "shooter": parent_uid}
        )

    def _on_missile_hit(self, event: Dict[str, Any]) -> None:
        missile_uid = event.get("missile_uid")
        parent_uid = event.get("parent_uid")
        target_uid = event.get("target_uid")
        if missile_uid in self._processed_hits:
            return
        self._processed_hits.add(missile_uid)

        shooter = self._record_for(parent_uid)
        if shooter is not None:
            shooter.missiles_hit += 1
            shooter.kills += 1
            if parent_uid in self._first_shot_pending:
                shooter.first_shot_hit = True
                self._first_shot_pending.discard(parent_uid)
                team_stats = self._team_stats.get(shooter.team)
                if team_stats is not None:
                    team_stats.first_shot_kills += 1
            team_stats = self._team_stats.get(shooter.team)
            if team_stats is not None:
                team_stats.missiles_hit += 1
                team_stats.kills += 1

        self._engagement_events.append(
            {
                "type": "kill",
                "step": event.get("step"),
                "shooter": parent_uid,
                "victim": target_uid,
            }
        )

    def _on_missile_miss(self, event: Dict[str, Any]) -> None:
        missile_uid = event.get("missile_uid")
        parent_uid = event.get("parent_uid")
        if missile_uid in self._processed_misses:
            return
        self._processed_misses.add(missile_uid)
        if parent_uid in self._first_shot_pending:
            self._first_shot_pending.discard(parent_uid)
        self._engagement_events.append(
            {"type": "missile_miss", "step": event.get("step"), "shooter": parent_uid}
        )

    def _on_target_detected(self, event: Dict[str, Any]) -> None:
        observer_uid = event.get("observer_uid")
        record = self._record_for(observer_uid)
        if record is not None:
            record.detection_count += 1

    def _update_sa_scores(self, env, ctx) -> None:
        situation = ctx.info.get("situation", {})
        for uid, agent in env.agents.items():
            if not getattr(agent, "is_alive", True):
                continue
            record = self._agent_records.get(uid)
            if record is None:
                continue

            enemies = [enemy for enemy in agent.enemies if getattr(enemy, "is_alive", True)]
            if not enemies:
                record.sa_score = 100.0
                continue

            agent_situation = situation.get(uid, {})
            known = set(agent_situation.get("known_enemy_aircraft", []) or [])
            detection_rate = len(known.intersection({enemy.uid for enemy in enemies})) / len(enemies)
            threat_score = float(agent_situation.get("threat_score", 0.0) or 0.0)
            record.sa_score = min(100.0, detection_rate * 70.0 + threat_score * 30.0)
