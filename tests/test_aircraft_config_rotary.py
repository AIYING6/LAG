"""aircraft_type=rotary_wing must load ah1s even when model field is stale."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs.aircraft_config import resolve_aircraft_config


def test_resolve_aircraft_config_rotary_type_overrides_f16_model():
    cfg = resolve_aircraft_config(
        "A0100",
        {
            "color": "Red",
            "model": "f16",
            "aircraft_type": "rotary_wing",
            "init_state": {"ic_h_sl_ft": 2625, "ic_u_fps": 800},
        },
    )
    assert cfg.jsbsim_model == "ah1s"
    assert cfg.aircraft_type == "rotary_wing"


def test_resolve_aircraft_config_fixed_wing_stays_f16():
    cfg = resolve_aircraft_config(
        "B0100",
        {
            "color": "Blue",
            "model": "f16",
            "aircraft_type": "fixed_wing",
        },
    )
    assert cfg.jsbsim_model == "f16"
    assert cfg.aircraft_type == "fixed_wing"
