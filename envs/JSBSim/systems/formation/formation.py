"""Formation roles, types, and single-formation slot logic."""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING, Union

import numpy as np

if TYPE_CHECKING:
    from ...core.simulatior import AircraftSimulator


class FormationRole(IntEnum):
    FREE = 0
    LEADER = 1
    WINGMAN = 2
    ELEMENT_LEAD = 3
    SECTION_LEAD = 4

    @classmethod
    def from_string(cls, name: str) -> "FormationRole":
        if name is None:
            return cls.FREE
        name_upper = str(name).upper().replace("-", "_").replace(" ", "_")
        for member in cls:
            if member.name == name_upper:
                return member
        aliases = {
            "LEAD": cls.LEADER,
            "FLIGHT_LEAD": cls.LEADER,
            "WING": cls.WINGMAN,
            "FOLLOWER": cls.WINGMAN,
            "ELEMENT": cls.ELEMENT_LEAD,
            "SECTION": cls.SECTION_LEAD,
            "NONE": cls.FREE,
        }
        return aliases.get(name_upper, cls.FREE)

    @property
    def is_leader(self) -> bool:
        return self in (FormationRole.LEADER, FormationRole.ELEMENT_LEAD, FormationRole.SECTION_LEAD)


class FormationType(IntEnum):
    LINE_ABREAST = 1
    LINE_ASTERN = 2
    ECHELON = 3
    WEDGE = 4
    DIAMOND = 5
    SQUARE = 6

    @classmethod
    def from_string(cls, name: str) -> "FormationType":
        if name is None:
            return cls.LINE_ASTERN
        name_upper = str(name).upper().replace("-", "_").replace(" ", "_")
        for member in cls:
            if member.name == name_upper:
                return member
        aliases = {
            "ABREAST": cls.LINE_ABREAST,
            "ASTERN": cls.LINE_ASTERN,
            # Web / cluster UI aliases (线形 / 纵队 / 菱形 / 方形).
            "LINE": cls.LINE_ABREAST,
            "COLUMN": cls.LINE_ASTERN,
            "ECHELON": cls.ECHELON,
            "ECHELON_LEFT": cls.ECHELON,
            "ECHELON_RIGHT": cls.ECHELON,
            "WEDGE": cls.WEDGE,
            "DIAMOND": cls.DIAMOND,
            "SQUARE": cls.SQUARE,
            "BOX": cls.SQUARE,
            # Legacy yaml names map to the nearest supported type.
            "FINGER_FOUR": cls.LINE_ASTERN,
            "FINGER": cls.LINE_ASTERN,
            "FOUR": cls.LINE_ASTERN,
            "TRAIL": cls.LINE_ASTERN,
            "SPREAD": cls.LINE_ABREAST,
            "COMBAT_SPREAD": cls.WEDGE,
        }
        return aliases.get(name_upper, cls.LINE_ASTERN)

    @classmethod
    def normalized_name(cls, name: Union[str, "FormationType"]) -> str:
        """Return canonical lowercase formation id for APIs and task state."""
        if isinstance(name, cls):
            return name.name.lower()
        return cls.from_string(str(name)).name.lower()


@dataclass
class Formation:
    formation_id: str
    leader: Optional["AircraftSimulator"] = None
    wingmen: List["AircraftSimulator"] = field(default_factory=list)
    formation_type: FormationType = FormationType.LINE_ASTERN
    spacing: float = 500.0
    is_active: bool = True

    def __post_init__(self):
        if isinstance(self.formation_type, str):
            self.formation_type = FormationType.from_string(self.formation_type)
        self._formation_switch_cooldown = 5.0
        self._last_formation_switch = -999.0
        self._current_time = 0.0
        self._auto_adjust_formation = True
        self._dynamic_formation_enabled = False
        self._tactical_state = "cruise"
        self._last_dt = 0.0
        self._prev_leader_vel = None
        self._last_leader_vel = None
        self._pending_events: List[dict] = []

    def consume_events(self) -> List[dict]:
        events = list(self._pending_events)
        self._pending_events.clear()
        return events

    def configure_runtime(
        self,
        *,
        auto_adjust: bool = True,
        dynamic_formation: bool = False,
        switch_cooldown_s: float = 5.0,
    ) -> None:
        self._auto_adjust_formation = bool(auto_adjust)
        self._dynamic_formation_enabled = bool(dynamic_formation)
        self._formation_switch_cooldown = max(0.0, float(switch_cooldown_s))

    @property
    def members(self) -> List["AircraftSimulator"]:
        if self.leader is None:
            return list(self.wingmen)
        return [self.leader] + list(self.wingmen)

    @property
    def alive_members(self) -> List["AircraftSimulator"]:
        return [member for member in self.members if member.is_alive]

    @property
    def alive_count(self) -> int:
        return len(self.alive_members)

    def set_formation_type(
        self,
        new_type: Union[FormationType, str],
        spacing: Optional[float] = None,
    ) -> None:
        if isinstance(new_type, str):
            new_type = FormationType.from_string(new_type)
        self.formation_type = new_type
        if spacing is not None and spacing > 0:
            self.spacing = float(spacing)
        self._last_formation_switch = self._current_time

    def _can_switch_formation(self) -> bool:
        return self._current_time - self._last_formation_switch >= self._formation_switch_cooldown

    def get_desired_position(self, wingman_index: int) -> np.ndarray:
        """Relative body-frame offset [forward, right, up] in meters (CAC convention)."""
        spacing = self.spacing
        if self.formation_type == FormationType.LINE_ABREAST:
            side_index = wingman_index // 2 + 1
            offset = side_index * spacing
            if wingman_index % 2 == 0:
                return np.array([0.0, -offset, 0.0])
            return np.array([0.0, offset, 0.0])
        if self.formation_type == FormationType.LINE_ASTERN:
            return np.array([-(wingman_index + 1) * spacing, 0.0, 0.0])
        if self.formation_type == FormationType.ECHELON:
            step = wingman_index + 1
            return np.array([-step * spacing * 0.7, step * spacing * 0.7, 0.0])
        if self.formation_type == FormationType.WEDGE:
            offset = (wingman_index + 1) * spacing
            angle = np.radians(min(30 + 15 * wingman_index, 75))
            if wingman_index % 2 == 0:
                return np.array([-offset * np.cos(angle), -offset * np.sin(angle), 0.0])
            return np.array([-offset * np.cos(angle), offset * np.sin(angle), 0.0])
        if self.formation_type == FormationType.DIAMOND:
            # Four-vertex diamond: leader (front) + left + right + trail.
            diamond_slots = [
                np.array([-spacing, -spacing, 0.0]),
                np.array([-spacing, spacing, 0.0]),
                np.array([-2.0 * spacing, 0.0, 0.0]),
            ]
            if wingman_index < len(diamond_slots):
                return diamond_slots[wingman_index]
            extra = wingman_index - 2
            extra_side = -1.0 if extra % 2 == 0 else 1.0
            extra_rank = extra // 2 + 2
            return np.array([-extra_rank * spacing, extra_side * spacing, 0.0])
        if self.formation_type == FormationType.SQUARE:
            fleet_index = wingman_index + 1
            row = fleet_index // 2
            col = fleet_index % 2
            return np.array([-row * spacing, col * spacing, 0.0])
        step = wingman_index + 1
        return np.array([-step * spacing, 0.0, 0.0])

    def _leader_heading_vector(self, velocity: Optional[np.ndarray] = None) -> np.ndarray:
        if self.leader is None:
            return np.array([1.0, 0.0, 0.0])
        try:
            _, _, yaw = self.leader.get_rpy()
            return np.array([np.cos(yaw), np.sin(yaw), 0.0], dtype=float)
        except Exception:
            if velocity is None:
                velocity = self.leader.get_velocity()
            speed = float(np.linalg.norm(velocity))
            if speed >= 1.0:
                return np.asarray(velocity, dtype=float) / speed
            return np.array([1.0, 0.0, 0.0])

    def _world_offset_from_relative(self, relative_pos: np.ndarray, heading: np.ndarray) -> np.ndarray:
        up = np.array([0.0, 0.0, 1.0])
        right = np.cross(heading, up)
        right_norm = float(np.linalg.norm(right))
        if right_norm < 0.01:
            right = np.array([0.0, 1.0, 0.0])
        else:
            right = right / right_norm
        return (
            heading * relative_pos[0]
            + right * relative_pos[1]
            + up * relative_pos[2]
        )

    def get_wingman_desired_world_position(
        self,
        wingman: "AircraftSimulator",
        prediction_time: float = 0.0,
    ) -> np.ndarray:
        if self.leader is None or wingman not in self.wingmen:
            return wingman.get_position()
        relative = self.get_desired_position(self.wingmen.index(wingman))
        leader_pos = self.leader.get_position()
        leader_vel = self.leader.get_velocity()
        if prediction_time > 0.0:
            leader_acc = np.zeros(3)
            if self._prev_leader_vel is not None and self._last_dt > 0.0:
                leader_acc = (leader_vel - self._prev_leader_vel) / max(self._last_dt, 0.01)
            leader_pos = (
                leader_pos
                + leader_vel * prediction_time
                + 0.5 * leader_acc * prediction_time ** 2
            )
            leader_vel = leader_vel + leader_acc * prediction_time
        heading = self._leader_heading_vector(leader_vel)
        world_offset = self._world_offset_from_relative(relative, heading)
        return leader_pos + world_offset

    def check_wingman_heading(
        self,
        wingman: "AircraftSimulator",
        heading_tolerance_deg: float = 45.0,
    ) -> Tuple[bool, float]:
        if self.leader is None or wingman not in self.wingmen:
            return False, float("inf")
        leader_vel = self.leader.get_velocity()
        agent_vel = wingman.get_velocity()
        leader_speed = float(np.linalg.norm(leader_vel))
        agent_speed = float(np.linalg.norm(agent_vel))
        if leader_speed < 10.0 or agent_speed < 10.0:
            return True, 0.0
        cos_angle = float(np.clip(
            np.dot(leader_vel / leader_speed, agent_vel / agent_speed),
            -1.0,
            1.0,
        ))
        heading_error_deg = float(np.degrees(np.arccos(cos_angle)))
        return heading_error_deg <= heading_tolerance_deg, heading_error_deg

    def check_wingman_position(
        self,
        wingman: "AircraftSimulator",
        tolerance: float = 100.0,
        heading_tolerance_deg: Optional[float] = None,
    ) -> Tuple[bool, float]:
        if self.leader is None or wingman not in self.wingmen:
            return False, float("inf")
        desired = self.get_wingman_desired_world_position(wingman)
        deviation = float(np.linalg.norm(wingman.get_position() - desired))
        in_formation = deviation <= tolerance
        if heading_tolerance_deg is not None:
            heading_ok, _ = self.check_wingman_heading(wingman, heading_tolerance_deg)
            in_formation = in_formation and heading_ok
        return in_formation, deviation

    def detach_member(self, uid: str) -> List[dict]:
        """Remove a still-alive member (e.g. comm-loss RTB) and emit loss/promote events."""
        target = str(uid)
        events: List[dict] = []
        if self.leader is not None and str(self.leader.uid) == target:
            self._promote_new_leader()
            events.extend(self.consume_events())
            return events

        before = len(self.wingmen)
        self.wingmen = [wingman for wingman in self.wingmen if str(wingman.uid) != target]
        if len(self.wingmen) < before:
            event = {
                "type": "wingman_lost",
                "formation_id": self.formation_id,
                "uid": target,
            }
            self._pending_events.append(event)
            events.append(event)
            for index, wingman in enumerate(self.wingmen):
                if hasattr(wingman, "formation_leader"):
                    wingman.formation_leader = self.leader
                if hasattr(wingman, "formation"):
                    wingman.formation = self
                wingman._formation_index = index
            if self._auto_adjust_formation:
                self._auto_adjust_formation_type()
        return events

    def reorganize(self) -> None:
        prev_wingmen = list(self.wingmen)
        self.wingmen = [wingman for wingman in self.wingmen if wingman.is_alive]
        for wingman in prev_wingmen:
            if not wingman.is_alive:
                self._pending_events.append(
                    {
                        "type": "wingman_lost",
                        "formation_id": self.formation_id,
                        "uid": wingman.uid,
                    }
                )
        lost_count = len(prev_wingmen) - len(self.wingmen)
        for index, wingman in enumerate(self.wingmen):
            if hasattr(wingman, "formation_leader"):
                wingman.formation_leader = self.leader
            if hasattr(wingman, "formation"):
                wingman.formation = self
            wingman._formation_index = index
        if lost_count > 0 and self._auto_adjust_formation:
            self._auto_adjust_formation_type()

    def _auto_adjust_formation_type(self) -> None:
        num_wingmen = len(self.wingmen)
        if num_wingmen == 0:
            return
        if self.formation_type == FormationType.WEDGE and num_wingmen < 2:
            self.set_formation_type(FormationType.LINE_ASTERN)
        elif self.formation_type == FormationType.ECHELON and num_wingmen < 1:
            self.set_formation_type(FormationType.LINE_ASTERN)

    def update_tactical_state(
        self,
        *,
        threat_level: int = 0,
        enemies_in_range: int = 0,
        distance_to_nearest_enemy: float = float("inf"),
        is_engaging: bool = False,
    ) -> None:
        if is_engaging or enemies_in_range > 0:
            self._tactical_state = "engage"
        elif threat_level >= 3:
            self._tactical_state = "defensive"
        elif threat_level >= 2 or distance_to_nearest_enemy < 30000.0:
            self._tactical_state = "approach"
        elif threat_level <= 1 and distance_to_nearest_enemy > 50000.0:
            self._tactical_state = "cruise"
        if self._dynamic_formation_enabled:
            self._update_formation_for_tactical_state()

    def _update_formation_for_tactical_state(self) -> None:
        if not self._can_switch_formation():
            return
        desired_formation = None
        desired_spacing = self.spacing
        if self._tactical_state == "cruise":
            desired_formation = FormationType.LINE_ASTERN
            desired_spacing = max(self.spacing, 500.0)
        elif self._tactical_state == "approach":
            desired_formation = FormationType.LINE_ABREAST
            desired_spacing = max(self.spacing, 800.0)
        elif self._tactical_state == "engage":
            desired_formation = FormationType.WEDGE
            desired_spacing = max(self.spacing, 1200.0)
        elif self._tactical_state == "defensive":
            desired_formation = FormationType.WEDGE
            desired_spacing = max(self.spacing, 400.0)
        if desired_formation is not None and desired_formation != self.formation_type:
            self.set_formation_type(desired_formation, spacing=desired_spacing)

    def update(self, dt: float = 0.0) -> None:
        if not self.is_active:
            return
        self._current_time += dt
        self._last_dt = dt
        if self.leader is not None and self.leader.is_alive:
            try:
                current_vel = self.leader.get_velocity()
                if current_vel is not None:
                    if self._last_leader_vel is not None:
                        self._prev_leader_vel = self._last_leader_vel.copy()
                    self._last_leader_vel = np.asarray(current_vel, dtype=float).copy()
            except Exception:
                pass
        if self.leader is not None and not self.leader.is_alive:
            self._promote_new_leader()
        self.reorganize()
        if self.leader is not None and hasattr(self.leader, "formation_wingmen"):
            self.leader.formation_wingmen = self.wingmen.copy()
        if self.leader is None or self.alive_count == 0:
            self.is_active = False

    def _promote_new_leader(self) -> None:
        old_leader_uid = self.leader.uid if self.leader is not None else None
        candidates = [wingman for wingman in self.wingmen if wingman.is_alive]
        if not candidates:
            if old_leader_uid is not None:
                self._pending_events.append(
                    {
                        "type": "leader_lost",
                        "formation_id": self.formation_id,
                        "uid": old_leader_uid,
                    }
                )
            self.leader = None
            self.is_active = False
            return
        new_leader = min(candidates, key=lambda aircraft: aircraft.uid)
        self.wingmen = [wingman for wingman in self.wingmen if wingman.uid != new_leader.uid]
        self.leader = new_leader
        if old_leader_uid is not None:
            self._pending_events.append(
                {
                    "type": "leader_lost",
                    "formation_id": self.formation_id,
                    "uid": old_leader_uid,
                }
            )
        self._pending_events.append(
            {
                "type": "leader_promoted",
                "formation_id": self.formation_id,
                "uid": new_leader.uid,
                "previous_leader": old_leader_uid,
            }
        )

    def get_formation_status(
        self,
        tolerance: float = 100.0,
        heading_tolerance_deg: Optional[float] = None,
    ) -> Dict[str, Any]:
        status = {
            "formation_id": self.formation_id,
            "formation_type": self.formation_type.name,
            "is_active": self.is_active,
            "alive_count": self.alive_count,
            "spacing": self.spacing,
            "tactical_state": self._tactical_state,
            "leader": {
                "uid": self.leader.uid if self.leader else None,
                "alive": bool(self.leader.is_alive) if self.leader else False,
            },
            "wingmen": [],
        }
        for index, wingman in enumerate(self.wingmen):
            in_formation, deviation = self.check_wingman_position(
                wingman,
                tolerance=tolerance,
                heading_tolerance_deg=heading_tolerance_deg,
            )
            heading_ok, heading_error_deg = self.check_wingman_heading(
                wingman,
                heading_tolerance_deg if heading_tolerance_deg is not None else 180.0,
            )
            status["wingmen"].append({
                "uid": wingman.uid,
                "alive": bool(wingman.is_alive),
                "index": index,
                "in_formation": in_formation,
                "deviation_m": deviation,
                "heading_ok": heading_ok,
                "heading_error_deg": heading_error_deg,
            })
        return status
