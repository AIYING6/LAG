from typing import Any, Dict, Optional

from .base_config import BaseConfig, ConfigField


# JSBSim directory names under envs/JSBSim/data/aircraft/
JSBSIM_MODELS = frozenset({"f16", "f15", "ah1s", "c172p", "J3Cub", "c172", "b747"})

AIRCRAFT_ROLES = frozenset({"manned_fighter", "uav_fixed_wing", "uav_rotary_wing"})

AIRCRAFT_ROLE_DEFAULTS: Dict[str, str] = {
    "manned_fighter": "f16",
    "uav_fixed_wing": "c172p",
    "uav_rotary_wing": "ah1s",
}

# Per-jsbsim-model presets (three operational roles).
AIRCRAFT_MODEL_PRESETS: Dict[str, Dict[str, Any]] = {
    "f16": {
        "name": "有人战斗机 F-16",
        "aircraft_role": "manned_fighter",
        "aircraft_type": "fixed_wing",
        "jsbsim_model": "f16",
        "hover_capable": False,
        "max_speed": 544.0,
        "max_altitude": 15240.0,
        "radar_model": "GENERIC",
    },
    "f15": {
        "name": "有人战斗机 F-15",
        "aircraft_role": "manned_fighter",
        "aircraft_type": "fixed_wing",
        "jsbsim_model": "f15",
        "hover_capable": False,
        "max_speed": 580.0,
        "max_altitude": 18280.0,
        "radar_model": "GENERIC",
    },
    "c172p": {
        "name": "固定翼无人机 C-172",
        "aircraft_role": "uav_fixed_wing",
        "aircraft_type": "fixed_wing",
        "jsbsim_model": "c172p",
        "hover_capable": False,
        "max_speed": 65.0,
        "max_altitude": 4300.0,
        "radar_model": "UAV_SEARCH_FW",
    },
    "J3Cub": {
        "name": "固定翼无人机 J-3 Cub",
        "aircraft_role": "uav_fixed_wing",
        "aircraft_type": "fixed_wing",
        "jsbsim_model": "J3Cub",
        "hover_capable": False,
        "max_speed": 35.0,
        "max_altitude": 3500.0,
        "radar_model": "GENERIC",
    },
    "ah1s": {
        "name": "旋翼无人机 AH-1S",
        "aircraft_role": "uav_rotary_wing",
        "aircraft_type": "rotary_wing",
        "jsbsim_model": "ah1s",
        "hover_capable": True,
        "max_speed": 80.0,
        "max_altitude": 6400.0,
        "radar_model": "UAV_SEARCH_RW",
    },
}

_MODEL_KEY_ALIASES: Dict[str, str] = {
    "f16": "f16",
    "f15": "f15",
    "ah1s": "ah1s",
    "c172p": "c172p",
    "c172": "c172p",
    "c172r": "c172p",
    "j3cub": "J3Cub",
    "j3_cub": "J3Cub",
    "manned_fighter": "f16",
    "uav_fixed_wing": "c172p",
    "uav_rotary_wing": "ah1s",
}

# Legacy category presets (fixed_wing / rotary_wing).
AIRCRAFT_PRESETS: Dict[str, Dict[str, Any]] = {
    "fixed_wing": {
        "name": "固定翼飞机",
        "aircraft_role": "manned_fighter",
        "aircraft_type": "fixed_wing",
        "jsbsim_model": "f16",
        "hover_capable": False,
        "max_speed": 544.0,
        "max_altitude": 15240.0,
        "radar_model": "GENERIC",
    },
    "rotary_wing": {
        "name": "旋翼飞机",
        "aircraft_role": "uav_rotary_wing",
        "aircraft_type": "rotary_wing",
        "jsbsim_model": "ah1s",
        "hover_capable": True,
        "max_speed": 80.0,
        "max_altitude": 6400.0,
        "radar_model": "GENERIC",
    },
}

_PRESET_NAME_ALIASES = {
    "fixedwing": "fixed_wing",
    "fixed_wing": "fixed_wing",
    "fighter": "fixed_wing",
    "reconnaissance": "fixed_wing",
    "rotarywing": "rotary_wing",
    "rotary_wing": "rotary_wing",
    "helicopter": "rotary_wing",
}

_JSBSIM_TO_PRESET = {
    "f16": "fixed_wing",
    "f15": "fixed_wing",
    "c172": "fixed_wing",
    "c172p": "fixed_wing",
    "j3cub": "fixed_wing",
    "b747": "fixed_wing",
    "ah1s": "rotary_wing",
}

_ROLE_ALIASES = {
    "manned_fighter": "manned_fighter",
    "manned": "manned_fighter",
    "uav_fixed_wing": "uav_fixed_wing",
    "fixed_wing_uav": "uav_fixed_wing",
    "uav_fw": "uav_fixed_wing",
    "uav_rotary_wing": "uav_rotary_wing",
    "rotary_wing_uav": "uav_rotary_wing",
    "uav_rw": "uav_rotary_wing",
}


class AircraftConfig(BaseConfig):
    """Per-aircraft loadout and model parameters."""

    _field_metadata = {
        "uid": ConfigField("uid", str, "A0100"),
        "color": ConfigField("color", str, "Red"),
        "name": ConfigField("name", str, "固定翼飞机"),
        "aircraft_role": ConfigField("aircraft_role", str, "manned_fighter"),
        "aircraft_type": ConfigField("aircraft_type", str, "fixed_wing"),
        "jsbsim_model": ConfigField("jsbsim_model", str, "f16"),
        "hover_capable": ConfigField("hover_capable", bool, False),
        "max_speed": ConfigField("max_speed", float, 544.0, min_value=0.0),
        "max_altitude": ConfigField("max_altitude", float, 15240.0, min_value=0.0),
        "missile_count": ConfigField("missile_count", int, 0, min_value=0, max_value=16),
        "missile_model": ConfigField("missile_model", str, "PN"),
        "radar_enabled": ConfigField("radar_enabled", bool, False),
        "radar_model": ConfigField("radar_model", str, "GENERIC"),
        "eo_enabled": ConfigField("eo_enabled", bool, False),
    }


def normalize_aircraft_type(name: Optional[str]) -> str:
    if name is None:
        return "fixed_wing"
    key = str(name).strip().lower().replace("-", "_").replace(" ", "_")
    if key in _PRESET_NAME_ALIASES:
        return _PRESET_NAME_ALIASES[key]
    for alias, preset_key in _PRESET_NAME_ALIASES.items():
        if key == alias.replace("_", ""):
            return preset_key
    if key in AIRCRAFT_PRESETS:
        return key
    return "fixed_wing"


def normalize_aircraft_role(name: Optional[str]) -> Optional[str]:
    if name is None:
        return None
    key = str(name).strip().lower().replace("-", "_").replace(" ", "_")
    if key in _ROLE_ALIASES:
        return _ROLE_ALIASES[key]
    if key in AIRCRAFT_ROLES:
        return key
    return None


def canonical_model_key(name: Optional[str]) -> Optional[str]:
    """Map yaml model / jsbsim strings to AIRCRAFT_MODEL_PRESETS keys."""
    if name is None:
        return None
    raw = str(name).strip()
    lowered = raw.lower().replace("-", "_").replace(" ", "_")
    if lowered in _MODEL_KEY_ALIASES:
        return _MODEL_KEY_ALIASES[lowered]
    if raw in AIRCRAFT_MODEL_PRESETS:
        return raw
    return None


def get_aircraft_model_preset(model_key: str) -> Dict[str, Any]:
    key = canonical_model_key(model_key)
    if key is None or key not in AIRCRAFT_MODEL_PRESETS:
        available = ", ".join(sorted(AIRCRAFT_MODEL_PRESETS))
        raise KeyError(f"Unknown aircraft model preset: {model_key}. Available: {available}")
    return dict(AIRCRAFT_MODEL_PRESETS[key])


def list_aircraft_models() -> Dict[str, Dict[str, Any]]:
    return {key: dict(values) for key, values in AIRCRAFT_MODEL_PRESETS.items()}


def list_aircraft_presets() -> Dict[str, Dict[str, Any]]:
    return {key: dict(values) for key, values in AIRCRAFT_PRESETS.items()}


def resolve_aircraft_config(uid: str, raw: Optional[Dict[str, Any]]) -> AircraftConfig:
    """Merge scenario aircraft yaml with role/model presets."""
    raw = dict(raw or {})
    declared_type = (
        normalize_aircraft_type(raw.get("aircraft_type"))
        if raw.get("aircraft_type") is not None
        else None
    )
    # Web UI may send aircraft_type=rotary_wing while model is still f16/fixed_wing.
    if declared_type == "rotary_wing":
        raw["aircraft_type"] = "rotary_wing"
        raw["model"] = "ah1s"
        raw["jsbsim_model"] = "ah1s"
        raw.setdefault("aircraft_role", "uav_rotary_wing")
    model_field = raw.get("model")
    explicit_jsbsim = raw.get("jsbsim_model")
    role_field = raw.get("aircraft_role")

    model_preset_key = canonical_model_key(model_field)
    if explicit_jsbsim is not None and model_preset_key is None:
        model_preset_key = canonical_model_key(explicit_jsbsim)

    normalized_role = normalize_aircraft_role(role_field)
    if normalized_role is None and model_field is not None:
        role_from_model = normalize_aircraft_role(model_field)
        if role_from_model is not None:
            normalized_role = role_from_model
            if model_preset_key is None:
                model_preset_key = AIRCRAFT_ROLE_DEFAULTS[normalized_role]

    if model_preset_key is not None:
        preset = get_aircraft_model_preset(model_preset_key)
    elif normalized_role is not None:
        default_key = AIRCRAFT_ROLE_DEFAULTS[normalized_role]
        preset = get_aircraft_model_preset(default_key)
    else:
        preset_key = "fixed_wing"
        if raw.get("aircraft_type") is not None:
            preset_key = normalize_aircraft_type(raw.get("aircraft_type"))
        elif model_field is not None:
            model_key = str(model_field).strip()
            model_lower = model_key.lower()
            if model_lower in AIRCRAFT_PRESETS:
                preset_key = model_lower
            elif model_key in AIRCRAFT_PRESETS:
                preset_key = model_key
            elif model_lower in _PRESET_NAME_ALIASES:
                preset_key = _PRESET_NAME_ALIASES[model_lower]
            elif model_lower in _JSBSIM_TO_PRESET:
                preset_key = _JSBSIM_TO_PRESET[model_lower]
        preset = dict(AIRCRAFT_PRESETS[preset_key])

    jsbsim_model = str(explicit_jsbsim or preset["jsbsim_model"])
    if model_field is not None and explicit_jsbsim is None:
        model_lower = str(model_field).strip().lower()
        if model_lower in JSBSIM_MODELS:
            jsbsim_model = model_lower if model_lower != "j3cub" else "J3Cub"
        elif str(model_field).strip() in JSBSIM_MODELS:
            jsbsim_model = str(model_field).strip()

    aircraft_role = str(
        raw.get("aircraft_role")
        or preset.get("aircraft_role")
        or "manned_fighter"
    )
    if normalize_aircraft_role(aircraft_role) is not None:
        aircraft_role = normalize_aircraft_role(aircraft_role)

    return AircraftConfig(
        uid=uid,
        color=str(raw.get("color", "Red")),
        name=str(raw.get("name", preset["name"])),
        aircraft_role=aircraft_role,
        aircraft_type=str(raw.get("aircraft_type", preset["aircraft_type"])),
        jsbsim_model=jsbsim_model,
        hover_capable=bool(raw.get("hover_capable", preset["hover_capable"])),
        max_speed=float(raw.get("max_speed", preset["max_speed"])),
        max_altitude=float(raw.get("max_altitude", preset["max_altitude"])),
        missile_count=int(raw.get("missile", 0)),
        missile_model=str(raw.get("missile_model", "PN")),
        radar_enabled=bool(raw.get("radar_enabled", False)),
        radar_model=str(raw.get("radar_model", preset["radar_model"])),
        eo_enabled=bool(raw.get("eo_enabled", False)),
    )
