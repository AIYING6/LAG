"""GUI 集群默认参数（不依赖 CAC cluster_control_config 大表）。"""

from typing import Any, Dict


class GuiClusterControlConfig:
    min_patrol_waypoints = 2
    max_patrol_waypoints = 32

    def validate_operational_bbox(self, bbox: Dict[str, Any]) -> bool:
        try:
            min_lat = float(bbox["min_lat"])
            min_lon = float(bbox["min_lon"])
            max_lat = float(bbox["max_lat"])
            max_lon = float(bbox["max_lon"])
        except (KeyError, TypeError, ValueError):
            return False
        if min_lat >= max_lat or min_lon >= max_lon:
            return False
        return (
            -90 <= min_lat <= 90
            and -90 <= max_lat <= 90
            and -180 <= min_lon <= 180
            and -180 <= max_lon <= 180
        )


def get_cluster_control_config() -> GuiClusterControlConfig:
    return GuiClusterControlConfig()
