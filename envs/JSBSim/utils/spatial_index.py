from typing import Dict, List, Tuple

import numpy as np


class SpatialIndex:
    """Brute-force spatial query for small aircraft / missile counts."""

    def __init__(self):
        self._aircraft: List = []
        self._missiles: List = []

    def rebuild(self, aircrafts: Dict, missiles: Dict = None) -> None:
        self._aircraft = list(aircrafts.values())
        self._missiles = []
        for sim in (missiles or {}).values():
            if getattr(sim, "parent_aircraft", None) is not None and getattr(sim, "is_alive", False):
                self._missiles.append(sim)

    def query_radius(self, origin: np.ndarray, max_range: float) -> List[Tuple[object, float]]:
        results = []
        origin = np.asarray(origin, dtype=float)
        for entity in self._aircraft:
            if not getattr(entity, "is_alive", True):
                continue
            distance = float(np.linalg.norm(entity.get_position() - origin))
            if distance <= max_range:
                results.append((entity, distance))
        return results

    def query_hostiles(self, owner, max_range: float) -> List[Tuple[object, float]]:
        owner_color = getattr(owner, "color", None)
        results = []
        for entity, distance in self.query_radius(owner.get_position(), max_range):
            if entity is owner:
                continue
            target_color = getattr(entity, "color", None)
            if owner_color is not None and target_color == owner_color:
                continue
            results.append((entity, distance))
        return results

    def query_hostile_missiles(self, owner, max_range: float) -> List[Tuple[object, float]]:
        owner_color = getattr(owner, "color", None)
        results = []
        origin = owner.get_position()
        for missile in self._missiles:
            if not missile.is_alive:
                continue
            parent = getattr(missile, "parent_aircraft", None)
            if parent is not None and getattr(parent, "color", None) == owner_color:
                continue
            distance = float(np.linalg.norm(missile.get_position() - origin))
            if distance <= max_range:
                results.append((missile, distance))
        return results
