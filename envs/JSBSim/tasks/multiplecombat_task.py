import numpy as np
import zlib
from gymnasium import spaces
from typing import Tuple

from ..tasks import SingleCombatTask
from ..core.catalog import Catalog as c
from ..reward_functions import AltitudeReward, PostureReward, EventDrivenReward, MissilePostureReward, FormationKeepingReward
from ..termination_conditions import ExtremeState, LowAltitude, Overload, Timeout, SafeReturn
from ..utils.utils import get_AO_TA_R, LLA2NEU, get_root_dir
from ..systems.command.tracking_modes import agent_is_rotary_wing


class MultipleCombatTask(SingleCombatTask):
    def __init__(self, config):
        super().__init__(config)
        self._enemy_agents = {}

        self.reward_functions = [
            AltitudeReward(self.config),
            PostureReward(self.config),
            EventDrivenReward(self.config)
        ]
        if getattr(self.config, "enable_formation_keeping_reward", False):
            self.reward_functions.append(FormationKeepingReward(self.config))

        self.termination_conditions = [
            SafeReturn(self.config),
            ExtremeState(self.config),
            Overload(self.config),
            LowAltitude(self.config),
            Timeout(self.config),
        ]
        if getattr(self.config, "enable_fuel_termination", False):
            from ..termination_conditions import FuelExhausted
            self.termination_conditions.append(FuelExhausted(self.config))

    @property
    def num_agents(self) -> int:
        aircraft_configs = getattr(self.config, "aircraft_configs", None)
        if aircraft_configs:
            return len(aircraft_configs)
        return 4

    def load_variables(self):
        self.state_var = [
            c.position_long_gc_deg,             # 0. lontitude  (unit: °)
            c.position_lat_geod_deg,            # 1. latitude   (unit: °)
            c.position_h_sl_m,                  # 2. altitude   (unit: m)
            c.attitude_roll_rad,                # 3. roll       (unit: rad)
            c.attitude_pitch_rad,               # 4. pitch      (unit: rad)
            c.attitude_heading_true_rad,        # 5. yaw        (unit: rad)
            c.velocities_v_north_mps,           # 6. v_north    (unit: m/s)
            c.velocities_v_east_mps,            # 7. v_east     (unit: m/s)
            c.velocities_v_down_mps,            # 8. v_down     (unit: m/s)
            c.velocities_u_mps,                 # 9. v_body_x   (unit: m/s)
            c.velocities_v_mps,                 # 10. v_body_y  (unit: m/s)
            c.velocities_w_mps,                 # 11. v_body_z  (unit: m/s)
            c.velocities_vc_mps,                # 12. vc        (unit: m/s)
            c.accelerations_n_pilot_x_norm,     # 13. a_north   (unit: G)
            c.accelerations_n_pilot_y_norm,     # 14. a_east    (unit: G)
            c.accelerations_n_pilot_z_norm,     # 15. a_down    (unit: G)
        ]
        self.action_var = [
            c.fcs_aileron_cmd_norm,             # [-1., 1.]
            c.fcs_elevator_cmd_norm,            # [-1., 1.]
            c.fcs_rudder_cmd_norm,              # [-1., 1.]
            c.fcs_throttle_cmd_norm,            # [0.4, 0.9]
        ]
        self.render_var = [
            c.position_long_gc_deg,
            c.position_lat_geod_deg,
            c.position_h_sl_m,
            c.attitude_roll_rad,
            c.attitude_pitch_rad,
            c.attitude_heading_true_rad,
        ]

    def load_observation_space(self):
        from .obs_extensions import extra_obs_dims
        self.obs_length = 9 + (self.num_agents - 1) * 6 + extra_obs_dims(
            self.use_situation_obs, self.use_formation_obs, self.use_command_obs
        )
        self.observation_space = spaces.Box(low=-10, high=10., shape=(self.obs_length,))
        self.share_observation_space = spaces.Box(low=-10, high=10., shape=(self.num_agents * self.obs_length,))

    def load_action_space(self):
        # aileron, elevator, rudder, throttle
        self.action_space = spaces.MultiDiscrete([41, 41, 41, 30])

    def get_obs(self, env, agent_id):
        norm_obs = np.zeros(self.obs_length)
        # (1) ego info normalization
        ego_state = np.array(env.agents[agent_id].get_property_values(self.state_var))
        ego_cur_ned = LLA2NEU(*ego_state[:3], env.center_lon, env.center_lat, env.center_alt)
        ego_feature = np.array([*ego_cur_ned, *(ego_state[6:9])])
        norm_obs[0] = ego_state[2] / 5000            # 0. ego altitude   (unit: 5km)
        norm_obs[1] = np.sin(ego_state[3])           # 1. ego_roll_sin
        norm_obs[2] = np.cos(ego_state[3])           # 2. ego_roll_cos
        norm_obs[3] = np.sin(ego_state[4])           # 3. ego_pitch_sin
        norm_obs[4] = np.cos(ego_state[4])           # 4. ego_pitch_cos
        norm_obs[5] = ego_state[9] / 340             # 5. ego v_body_x   (unit: mh)
        norm_obs[6] = ego_state[10] / 340            # 6. ego v_body_y   (unit: mh)
        norm_obs[7] = ego_state[11] / 340            # 7. ego v_body_z   (unit: mh)
        norm_obs[8] = ego_state[12] / 340            # 8. ego vc   (unit: mh)(unit: 5G)
        offset = self._fill_team_relative_obs(env, agent_id, ego_state, ego_feature, norm_obs)
        if self.use_situation_obs or self.use_formation_obs or self.use_command_obs:
            self._append_extra_obs(env, agent_id, norm_obs, offset)
        norm_obs = np.clip(norm_obs, self.observation_space.low, self.observation_space.high)
        return norm_obs

    def _fill_team_relative_obs(self, env, agent_id, ego_state, ego_feature, norm_obs, offset=8):
        agent = env.agents[agent_id]
        use_sensor = bool(
            self.use_sensor_obs
            and hasattr(agent, 'sensor_system')
            and agent.sensor_system is not None
        )
        for sim in agent.partners:
            state = np.array(sim.get_property_values(self.state_var))
            cur_ned = LLA2NEU(*state[:3], env.center_lon, env.center_lat, env.center_alt)
            feature = np.array([*cur_ned, *(state[6:9])])
            AO, TA, R, side_flag = get_AO_TA_R(ego_feature, feature, return_side=True)
            norm_obs[offset+1] = (state[9] - ego_state[9]) / 340
            norm_obs[offset+2] = (state[2] - ego_state[2]) / 1000
            norm_obs[offset+3] = AO
            norm_obs[offset+4] = TA
            norm_obs[offset+5] = R / 10000
            norm_obs[offset+6] = side_flag
            offset += 6
        for sim in agent.enemies:
            if use_sensor and not agent.sensor_system.is_target_detected(sim):
                offset += 6
                continue
            state = np.array(sim.get_property_values(self.state_var))
            cur_ned = LLA2NEU(*state[:3], env.center_lon, env.center_lat, env.center_alt)
            feature = np.array([*cur_ned, *(state[6:9])])
            AO, TA, R, side_flag = get_AO_TA_R(ego_feature, feature, return_side=True)
            norm_obs[offset+1] = (state[9] - ego_state[9]) / 340
            norm_obs[offset+2] = (state[2] - ego_state[2]) / 1000
            norm_obs[offset+3] = AO
            norm_obs[offset+4] = TA
            norm_obs[offset+5] = R / 10000
            norm_obs[offset+6] = side_flag
            offset += 6
        return offset

    def enemy_behavior_enabled(self) -> bool:
        behavior = getattr(self.config, "enemy_behavior", None)
        if behavior is not None:
            normalized = str(behavior).strip().lower()
            if normalized in ("none", "off", "false", ""):
                return False
            return True
        return bool(self.use_baseline)

    def _enemy_baseline_type(self) -> str:
        behavior = getattr(self.config, "enemy_behavior", None)
        if behavior is not None:
            return str(behavior).strip().lower()
        return str(getattr(self.config, "baseline_type", "pursue")).strip().lower()

    def _enemy_control_for_agent(self, env, agent_id: str) -> str:
        configs = getattr(self.config, "aircraft_configs", {}) or {}
        entry = configs.get(agent_id, {})
        if isinstance(entry, dict):
            for key in ("enemy_control", "baseline_type", "enemy_behavior"):
                val = entry.get(key)
                if val is None:
                    continue
                normalized = str(val).strip().lower()
                if normalized in ("none", "off", "false", ""):
                    continue
                return normalized
        return self._enemy_baseline_type()

    def _agent_enemy_behavior_enabled(self, env, agent_id: str) -> bool:
        configs = getattr(self.config, "aircraft_configs", {}) or {}
        entry = configs.get(agent_id, {})
        if isinstance(entry, dict):
            for key in ("enemy_control", "baseline_type", "enemy_behavior"):
                val = entry.get(key)
                if val is not None:
                    normalized = str(val).strip().lower()
                    if normalized in ("none", "off", "false", ""):
                        return False
                    return True
        return self.enemy_behavior_enabled()

    def _create_enemy_agent(self, baseline_type: str, env=None, agent_id=None):
        patrol_waypoints = None
        if env is not None:
            try:
                from envs.JSBSim.search_mission.blue_patrol import blue_patrol_waypoints_neu
                patrol_waypoints = blue_patrol_waypoints_neu(env, agent=env.agents.get(agent_id))
            except Exception:
                patrol_waypoints = None
        base_seed = int(getattr(self.config, "enemy_random_seed", 0) or 0)
        agent_seed = base_seed + (zlib.crc32(str(agent_id or "").encode("utf-8")) & 0x7fffffff)
        if baseline_type in ("strike_game", "tactical_game", "game"):
            from .singlecombat_task import StrikeGameAgent
            return StrikeGameAgent(patrol_waypoints=patrol_waypoints, random_seed=agent_seed)
        if baseline_type in ("search_pursue", "hunt", "search_track"):
            from .singlecombat_task import SearchPursueAgent

            detect_m = 15000.0
            if env is not None:
                try:
                    combat = env.system_configs.get_combat()
                    detect_m = float(
                        getattr(combat, "avoidance_blue_detect_range_m", None)
                        or getattr(combat, "detection_min_range_m", detect_m)
                        or detect_m
                    )
                except Exception:
                    pass
            return SearchPursueAgent(detect_range_m=detect_m, patrol_waypoints=patrol_waypoints, random_seed=agent_seed)
        if baseline_type in ("hybrid_maneuver", "hybrid"):
            from .singlecombat_task import HybridManeuverAgent

            detect_m = 15000.0
            if env is not None:
                try:
                    combat = env.system_configs.get_combat()
                    detect_m = float(
                        getattr(combat, "avoidance_blue_detect_range_m", None)
                        or getattr(combat, "detection_min_range_m", detect_m)
                        or detect_m
                    )
                except Exception:
                    pass
            return HybridManeuverAgent(
                detect_range_m=detect_m,
                close_switch_m=5000.0,
                patrol_waypoints=patrol_waypoints,
                random_seed=agent_seed,
            )
        if baseline_type == "pursue":
            from .singlecombat_task import NearestPursueAgent

            return NearestPursueAgent()
        if baseline_type == "straight":
            from .singlecombat_task import StraightFlyAgent

            return StraightFlyAgent()
        if baseline_type == "maneuver":
            from .singlecombat_task import RuleManeuverAgent
            # Web tasks provide an operational box.  Use its bounded patrol
            # rather than the legacy unconstrained fixed-heading maneuver.
            if patrol_waypoints:
                from .singlecombat_task import SearchPursueAgent
                return SearchPursueAgent(detect_range_m=0.0, patrol_waypoints=patrol_waypoints, random_seed=agent_seed)
            return RuleManeuverAgent()
        return self.load_agent(baseline_type)

    def _enemy_baseline_action(self, env, agent_id):
        agent = self._enemy_agents.get(agent_id)
        if agent is None:
            return None
        sim = env.agents[agent_id]
        # Snapshot/UI observability: record the selected baseline even for
        # simple controllers which do not expose a tactical sub-mode.
        behavior = self._enemy_control_for_agent(env, agent_id)
        sim._opponent_behavior = behavior
        sim._tactical_mode = behavior
        return agent.get_action(sim)

    def reset(self, env):
        self._enemy_agents = {}
        result = super().reset(env)
        for enm_id in env.enm_ids:
            if self._agent_enemy_behavior_enabled(env, enm_id):
                ctrl = self._enemy_control_for_agent(env, enm_id)
                self._enemy_agents[enm_id] = self._create_enemy_agent(
                    ctrl, env=env, agent_id=enm_id
                )
        for agent in env.agents.values():
            if getattr(agent, "is_alive", True):
                alt = float(agent.get_position()[2])
                if agent_is_rotary_wing(agent):
                    # Hold spawn altitude (search patrol ~800 m); do not cap to 320 m.
                    agent._patrol_cruise_alt_m = max(alt, 50.0)
                    from ..systems.command.tracking_modes import enable_rotary_steady_flight
                    enable_rotary_steady_flight(agent)
                else:
                    agent._patrol_cruise_alt_m = alt
        return result

    def normalize_action(self, env, agent_id, action):
        """Convert discrete action index into continuous value."""
        if agent_id in env.enm_ids and agent_id in self._enemy_agents:
            baseline_action = self._enemy_baseline_action(env, agent_id)
            if baseline_action is not None:
                return baseline_action

        norm_act = np.zeros(4)
        norm_act[0] = action[0] * 2. / (self.action_space.nvec[0] - 1.) - 1.
        norm_act[1] = action[1] * 2. / (self.action_space.nvec[1] - 1.) - 1.
        norm_act[2] = action[2] * 2. / (self.action_space.nvec[2] - 1.) - 1.
        norm_act[3] = action[3] * 0.5 / (self.action_space.nvec[3] - 1.) + 0.4
        return norm_act

    def get_reward(self, env, agent_id, info: dict = ...) -> Tuple[float, dict]:
        if env.agents[agent_id].is_alive:
            return super().get_reward(env, agent_id, info=info)
        else:
            return 0.0, info


class HierarchicalMultipleCombatTask(MultipleCombatTask):
    
    def __init__(self, config: str):
        from ..model.baseline_loader import load_baseline_actor

        super().__init__(config)
        self.lowlevel_policy = load_baseline_actor()
        self.norm_delta_altitude = np.array([0.1, 0, -0.1])
        self.norm_delta_heading = np.array([-np.pi / 6, -np.pi / 12, 0, np.pi / 12, np.pi / 6])
        self.norm_delta_velocity = np.array([0.05, 0, -0.05])

    def load_action_space(self):
        self.action_space = spaces.MultiDiscrete([3, 5, 3])

    def normalize_action(self, env, agent_id, action):
        """Convert high-level action into low-level action."""
        if agent_id in env.enm_ids and agent_id in self._enemy_agents:
            baseline_action = self._enemy_baseline_action(env, agent_id)
            if baseline_action is not None:
                return baseline_action

        action = np.asarray(action, dtype=np.int64)
        # generate low-level input_obs
        raw_obs = self.get_obs(env, agent_id)
        input_obs = np.zeros(12)
        # (1) delta altitude/heading/velocity
        input_obs[0] = self.norm_delta_altitude[action[0]]
        input_obs[1] = self.norm_delta_heading[action[1]]
        input_obs[2] = self.norm_delta_velocity[action[2]]
        # (2) ego info
        input_obs[3:12] = raw_obs[:9]
        input_obs = np.expand_dims(input_obs, axis=0)
        # output low-level action
        _action, _rnn_states = self.lowlevel_policy(input_obs, self._inner_rnn_states[agent_id])
        action = _action.detach().cpu().numpy().squeeze(0)
        self._inner_rnn_states[agent_id] = _rnn_states.detach().cpu().numpy()
        # normalize low-level action
        norm_act = np.zeros(4)
        norm_act[0] = action[0] / 20 - 1.
        norm_act[1] = action[1] / 20 - 1.
        norm_act[2] = action[2] / 20 - 1.
        norm_act[3] = action[3] / 58 + 0.4
        return norm_act

    def reset(self, env):
        """Task-specific reset, include reward function reset.
        """
        self._inner_rnn_states = {agent_id: np.zeros((1, 1, 128)) for agent_id in env.agents.keys()}
        return super().reset(env)



class HierarchicalMultipleCombatShootTask(HierarchicalMultipleCombatTask):
    def __init__(self, config: str):
        super().__init__(config)
        self.max_attack_angle = getattr(self.config, 'max_attack_angle', 180)
        self.max_attack_distance = getattr(self.config, 'max_attack_distance', np.inf)
        self.min_attack_interval = getattr(self.config, 'min_attack_interval', 125)
        self.reward_functions = [
            PostureReward(self.config),
            MissilePostureReward(self.config),
            AltitudeReward(self.config),
            EventDrivenReward(self.config)
        ]
    
    def load_observation_space(self):
        from .obs_extensions import extra_obs_dims
        self.obs_length = 9 + self.num_agents * 6 + extra_obs_dims(
            self.use_situation_obs, self.use_formation_obs, self.use_command_obs
        )
        self.observation_space = spaces.Box(low=-10, high=10., shape=(self.obs_length,))
        self.share_observation_space = spaces.Box(low=-10, high=10., shape=(self.num_agents * self.obs_length,))
    
    def load_action_space(self):
        self.action_space = spaces.MultiDiscrete([3, 5, 3, 2])


    def get_obs(self, env, agent_id):
        norm_obs = np.zeros(self.obs_length)
        # (1) ego info normalization
        ego_state = np.array(env.agents[agent_id].get_property_values(self.state_var))
        ego_cur_ned = LLA2NEU(*ego_state[:3], env.center_lon, env.center_lat, env.center_alt)
        ego_feature = np.array([*ego_cur_ned, *(ego_state[6:9])])
        norm_obs[0] = ego_state[2] / 5000            # 0. ego altitude   (unit: 5km)
        norm_obs[1] = np.sin(ego_state[3])           # 1. ego_roll_sin
        norm_obs[2] = np.cos(ego_state[3])           # 2. ego_roll_cos
        norm_obs[3] = np.sin(ego_state[4])           # 3. ego_pitch_sin
        norm_obs[4] = np.cos(ego_state[4])           # 4. ego_pitch_cos
        norm_obs[5] = ego_state[9] / 340             # 5. ego v_body_x   (unit: mh)
        norm_obs[6] = ego_state[10] / 340            # 6. ego v_body_y   (unit: mh)
        norm_obs[7] = ego_state[11] / 340            # 7. ego v_body_z   (unit: mh)
        norm_obs[8] = ego_state[12] / 340            # 8. ego vc   (unit: mh)(unit: 5G)
        offset = self._fill_team_relative_obs(env, agent_id, ego_state, ego_feature, norm_obs)
        agent = env.agents[agent_id]
        use_sensor = bool(
            self.use_sensor_obs
            and hasattr(agent, 'sensor_system')
            and agent.sensor_system is not None
        )
        missile_sim = agent.check_missile_warning()
        missile_offset = offset
        if missile_sim is not None and not (
            use_sensor and not agent.sensor_system.is_target_detected(missile_sim)
        ):
            missile_feature = np.concatenate((missile_sim.get_position(), missile_sim.get_velocity()))
            ego_AO, ego_TA, R, side_flag = get_AO_TA_R(ego_feature, missile_feature, return_side=True)
            norm_obs[missile_offset + 1] = (np.linalg.norm(missile_sim.get_velocity()) - ego_state[9]) / 340
            norm_obs[missile_offset + 2] = (missile_feature[2] - ego_state[2]) / 1000
            norm_obs[missile_offset + 3] = ego_AO
            norm_obs[missile_offset + 4] = ego_TA
            norm_obs[missile_offset + 5] = R / 10000
            norm_obs[missile_offset + 6] = side_flag
        offset = missile_offset + 6
        if self.use_situation_obs or self.use_formation_obs or self.use_command_obs:
            self._append_extra_obs(env, agent_id, norm_obs, offset)
        norm_obs = np.clip(norm_obs, self.observation_space.low, self.observation_space.high)
        return norm_obs

    def reset(self, env):
        """Reset fighter blood & missile status
        """
        self._shoot_action = {agent_id: False for agent_id in env.agents.keys()}
        self._env_weapon_remaining = env._weapon_system.get_remaining_missiles()
        return super().reset(env)

    @property
    def remaining_missiles(self):
        return self._env_weapon_remaining

    def normalize_action(self, env, agent_id, action):
        action = np.asarray(action)
        self._shoot_action[agent_id] = action[3] > 0
        return super().normalize_action(env, agent_id, action[:3].astype(np.int64))

    def step(self, env):
        from ..systems.command import should_allow_rl_shoot

        self._env_weapon_remaining = env._weapon_system.get_remaining_missiles()
        SingleCombatTask.step(self, env)
        for agent_id, agent in env.agents.items():
            if not (agent.is_alive and self._shoot_action[agent_id]):
                continue
            if not should_allow_rl_shoot(env, agent):
                continue
            target_list = list(map(lambda x: x.get_position() - agent.get_position(), agent.enemies))
            target_distance = list(map(np.linalg.norm, target_list))
            target_index = int(np.argmin(target_distance))
            remaining = env._weapon_system.get_remaining_count(agent_id)
            new_missile_uid = agent_id + str(remaining)
            env.try_launch_missile(agent, agent.enemies[target_index], new_missile_uid)
        self._env_weapon_remaining = env._weapon_system.get_remaining_missiles()


class MultipleCombatShootTask(MultipleCombatTask):
    """Multi-agent shoot without hierarchical baseline (no torch dependency)."""

    def __init__(self, config):
        super().__init__(config)
        self.max_attack_angle = getattr(self.config, "max_attack_angle", 180)
        self.max_attack_distance = getattr(self.config, "max_attack_distance", np.inf)
        self.min_attack_interval = getattr(self.config, "min_attack_interval", 125)
        self.reward_functions = [
            PostureReward(self.config),
            MissilePostureReward(self.config),
            AltitudeReward(self.config),
            EventDrivenReward(self.config),
        ]

    def load_action_space(self):
        self.action_space = spaces.MultiDiscrete([41, 41, 41, 30, 2])

    def reset(self, env):
        self._shoot_action = {agent_id: False for agent_id in env.agents.keys()}
        self._env_weapon_remaining = env._weapon_system.get_remaining_missiles()
        return super().reset(env)

    @property
    def remaining_missiles(self):
        return self._env_weapon_remaining

    def normalize_action(self, env, agent_id, action):
        self._shoot_action[agent_id] = action[4] > 0
        return super().normalize_action(env, agent_id, action[:4])

    def step(self, env):
        from ..systems.command import should_allow_rl_shoot

        self._env_weapon_remaining = env._weapon_system.get_remaining_missiles()
        SingleCombatTask.step(self, env)
        for agent_id, agent in env.agents.items():
            if not (agent.is_alive and self._shoot_action[agent_id]):
                continue
            if not should_allow_rl_shoot(env, agent):
                continue
            target_list = [enemy.get_position() - agent.get_position() for enemy in agent.enemies]
            target_distance = [np.linalg.norm(delta) for delta in target_list]
            target_index = int(np.argmin(target_distance))
            remaining = env._weapon_system.get_remaining_count(agent_id)
            new_missile_uid = agent_id + str(remaining)
            env.try_launch_missile(agent, agent.enemies[target_index], new_missile_uid)
        self._env_weapon_remaining = env._weapon_system.get_remaining_missiles()
