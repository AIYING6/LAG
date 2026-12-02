import json
import sys
import os

import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from envs.JSBSim.system_configs import (
    CombatConfig,
    MissileConfig,
    SystemConfigBundle,
    load_system_configs,
)
from envs.JSBSim.utils.utils import parse_config


class TestSystemConfigBundle:

    def test_load_from_dodge_missile_scenario(self):
        scenario = parse_config("1v1/DodgeMissile/HierarchySelfplay")
        bundle = load_system_configs(scenario)

        combat = bundle.get_combat()
        assert combat.sim_freq == 60
        assert combat.max_attack_angle == 45
        assert combat.max_attack_distance == 14000
        assert combat.min_attack_interval == 125

        aircraft = bundle.get_aircraft("A0100")
        assert aircraft.jsbsim_model == "f16"
        assert aircraft.missile_count == 1

        missile = bundle.get_missile("PN")
        assert missile.guidance_type == "PN"
        assert missile.max_range == 14000.0
        assert missile.kill_radius == 300.0

    def test_invalid_combat_value_raises(self):
        with pytest.raises(ValueError, match="max_attack_angle"):
            CombatConfig(max_attack_angle=200)

    def test_parallel_bundles_are_isolated(self):
        scenario_a = parse_config("1v1/DodgeMissile/HierarchySelfplay")
        scenario_b = parse_config("1/heading")
        bundle_a = load_system_configs(scenario_a)
        bundle_b = load_system_configs(scenario_b)

        bundle_a.get_combat().max_attack_distance = 9999
        assert bundle_b.get_combat().max_attack_distance != 9999

    def test_export_import_roundtrip(self, tmp_path):
        scenario = parse_config("1v1/DodgeMissile/Selfplay")
        bundle = load_system_configs(scenario)
        bundle.get_combat().max_attack_distance = 15000

        export_path = tmp_path / "system_configs.json"
        bundle.manager.save_to_file(str(export_path))

        reloaded = SystemConfigBundle.from_scenario(scenario)
        errors = reloaded.manager.load_from_file(str(export_path), merge=True)
        assert errors == []
        assert reloaded.get_combat().max_attack_distance == 15000

    def test_env_exposes_system_configs(self):
        from envs.JSBSim.envs.singlecombat_env import SingleCombatEnv

        env = SingleCombatEnv("1v1/DodgeMissile/Selfplay")
        assert env.system_configs.get_combat().max_attack_distance == 14000
        assert "A0100" in env.system_configs.manager.get_all("aircraft")

    def test_override_file_merge(self, tmp_path):
        scenario = parse_config("1v1/DodgeMissile/Selfplay")
        payload = {
            "combat": {
                "scenario": {
                    "max_attack_distance": 16000,
                }
            }
        }
        override_path = tmp_path / "overrides.json"
        override_path.write_text(json.dumps(payload), encoding="utf-8")

        bundle = SystemConfigBundle.from_scenario(scenario, overrides_file=str(override_path))
        assert bundle.get_combat().max_attack_distance == 16000

    def test_aircraft_presets_registered(self):
        scenario = parse_config("1v1/DodgeMissile/HierarchySelfplay")
        bundle = load_system_configs(scenario)
        fixed = bundle.get_aircraft_preset("fixed_wing")
        rotary = bundle.get_aircraft_preset("rotary_wing")
        assert fixed.jsbsim_model == "f16"
        assert fixed.aircraft_type == "fixed_wing"
        assert rotary.jsbsim_model == "ah1s"
        assert rotary.aircraft_type == "rotary_wing"
        assert set(bundle.list_aircraft_presets()) == {"fixed_wing", "rotary_wing"}

    def test_resolve_rotary_wing_from_aircraft_type(self):
        from envs.JSBSim.system_configs.aircraft_config import resolve_aircraft_config

        cfg = resolve_aircraft_config(
            "B0100",
            {
                "color": "Blue",
                "aircraft_type": "rotary_wing",
                "missile": 0,
            },
        )
        assert cfg.aircraft_type == "rotary_wing"
        assert cfg.jsbsim_model == "ah1s"
        assert cfg.hover_capable is True

    def test_resolve_jsbsim_model_override(self):
        from envs.JSBSim.system_configs.aircraft_config import resolve_aircraft_config

        cfg = resolve_aircraft_config(
            "A0100",
            {
                "color": "Red",
                "aircraft_type": "fixed_wing",
                "model": "ah1s",
                "missile": 1,
            },
        )
        assert cfg.aircraft_type == "fixed_wing"
        assert cfg.jsbsim_model == "ah1s"

    def test_resolve_manned_fighter_models(self):
        from envs.JSBSim.system_configs.aircraft_config import resolve_aircraft_config

        f16 = resolve_aircraft_config("A0100", {"model": "f16"})
        f15 = resolve_aircraft_config("A0200", {"model": "f15"})
        assert f16.aircraft_role == "manned_fighter"
        assert f16.jsbsim_model == "f16"
        assert f15.aircraft_role == "manned_fighter"
        assert f15.jsbsim_model == "f15"
        assert f15.max_speed == 580.0

    def test_resolve_uav_fixed_wing_models(self):
        from envs.JSBSim.system_configs.aircraft_config import resolve_aircraft_config

        c172 = resolve_aircraft_config("A0100", {"model": "c172p"})
        cub = resolve_aircraft_config("A0200", {"model": "J3Cub"})
        assert c172.aircraft_role == "uav_fixed_wing"
        assert c172.jsbsim_model == "c172p"
        assert c172.max_speed == 65.0
        assert cub.aircraft_role == "uav_fixed_wing"
        assert cub.jsbsim_model == "J3Cub"
        assert cub.max_speed == 35.0

    def test_resolve_uav_rotary_wing_role(self):
        from envs.JSBSim.system_configs.aircraft_config import resolve_aircraft_config

        cfg = resolve_aircraft_config("A0100", {"aircraft_role": "uav_rotary_wing"})
        assert cfg.aircraft_role == "uav_rotary_wing"
        assert cfg.jsbsim_model == "ah1s"
        assert cfg.aircraft_type == "rotary_wing"

    def test_resolve_role_default_jsbsim(self):
        from envs.JSBSim.system_configs.aircraft_config import resolve_aircraft_config

        cfg = resolve_aircraft_config("A0100", {"aircraft_role": "uav_fixed_wing"})
        assert cfg.jsbsim_model == "c172p"

    def test_list_aircraft_models(self):
        from envs.JSBSim.system_configs.aircraft_config import list_aircraft_models

        models = list_aircraft_models()
        assert set(models) == {"f16", "f15", "c172p", "J3Cub", "ah1s"}
        assert models["f16"]["aircraft_role"] == "manned_fighter"
        assert models["c172p"]["aircraft_role"] == "uav_fixed_wing"
        assert models["ah1s"]["aircraft_role"] == "uav_rotary_wing"
