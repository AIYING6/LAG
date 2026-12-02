from .base_config import BaseConfig, ConfigField


class RadarConfig(BaseConfig):
    """Per-radar-model detection parameters (simplified scan radar)."""

    _field_metadata = {
        "model": ConfigField("model", str, "GENERIC"),
        "max_range": ConfigField("max_range", float, 80000.0, min_value=0.0),
        "min_range": ConfigField("min_range", float, 500.0, min_value=0.0),
        "azimuth_fov": ConfigField("azimuth_fov", float, 120.0, min_value=1.0, max_value=360.0),
        "elevation_fov": ConfigField("elevation_fov", float, 60.0, min_value=1.0, max_value=180.0),
        "scan_rate": ConfigField("scan_rate", float, 60.0, min_value=1.0),
        "beam_width": ConfigField("beam_width", float, 10.0, min_value=1.0, max_value=90.0),
        # When True, detect anything inside the FOV fan (matches map radar sector).
        "sector_detect": ConfigField("sector_detect", bool, False),
        "track_timeout_steps": ConfigField("track_timeout_steps", int, 15, min_value=1),
        "max_tracks": ConfigField("max_tracks", int, 10, min_value=1, max_value=100),
    }


RADAR_PRESETS = {
    "GENERIC": {
        "model": "GENERIC",
        "max_range": 80000.0,
        "min_range": 500.0,
        "azimuth_fov": 120.0,
        "elevation_fov": 60.0,
        "scan_rate": 60.0,
        "beam_width": 10.0,
        "sector_detect": False,
        "track_timeout_steps": 15,
        "max_tracks": 10,
    },
    # F-03 search UAV — light fixed-wing payload (~3 km class).
    "UAV_SEARCH_FW": {
        "model": "UAV_SEARCH_FW",
        "max_range": 3000.0,
        "min_range": 50.0,
        "azimuth_fov": 75.0,
        "elevation_fov": 35.0,
        "scan_rate": 40.0,
        "beam_width": 15.0,
        "sector_detect": True,
        "track_timeout_steps": 10,
        "max_tracks": 6,
    },
    # F-03 search UAV — rotary EO/radar pod (~2.2 km class).
    "UAV_SEARCH_RW": {
        "model": "UAV_SEARCH_RW",
        "max_range": 2200.0,
        "min_range": 50.0,
        "azimuth_fov": 100.0,
        "elevation_fov": 45.0,
        "scan_rate": 25.0,
        "beam_width": 15.0,
        "sector_detect": True,
        "track_timeout_steps": 8,
        "max_tracks": 4,
    },
    # Track-strike search phase for fixed-wing formations.  This is
    # deliberately a limited scan mode rather than the 80 km generic radar:
    # red must fly its selected patrol route until blue enters the scan fan.
    "FIGHTER_SEARCH": {
        "model": "FIGHTER_SEARCH",
        "max_range": 3000.0,
        "min_range": 500.0,
        "azimuth_fov": 75.0,
        "elevation_fov": 45.0,
        "scan_rate": 45.0,
        "beam_width": 12.0,
        "sector_detect": True,
        "track_timeout_steps": 10,
        "max_tracks": 8,
    },
}
