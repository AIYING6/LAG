import numpy as np
from gymnasium import spaces
from typing import Literal, Optional
from .task_base import BaseTask
from ..core.simulatior import AircraftSimulator
from ..core.catalog import Catalog as c
from ..termination_conditions import ExtremeState, LowAltitude, Overload, Timeout, SafeReturn, FuelExhausted
from ..reward_functions import AltitudeReward, PostureReward, EventDrivenReward
from ..utils.utils import get_AO_TA_R, get2d_AO_TA_R, in_range_rad, LLA2NEU, get_root_dir


class SingleCombatTask(BaseTask):
    def __init__(self, config):
        self.use_baseline = getattr(config, 'use_baseline', False)
        self.use_artillery = getattr(config, 'use_artillery', False)
        self.use_sensor_obs = getattr(config, 'use_sensor_obs', False)
        self.use_situation_obs = getattr(config, 'use_situation_obs', False)
        self.use_formation_obs = getattr(config, 'use_formation_obs', False)
        self.use_command_obs = getattr(config, 'use_command_obs', False)
        super().__init__(config)
        if self.use_baseline:
            self.baseline_agent = self.load_agent(self.config.baseline_type)

        self.reward_functions = [
            AltitudeReward(self.config),
            PostureReward(self.config),
            EventDrivenReward(self.config)
        ]

        self.termination_conditions = [
            LowAltitude(self.config),
            ExtremeState(self.config),
            Overload(self.config),
            SafeReturn(self.config),
            Timeout(self.config),
        ]
        if getattr(self.config, "enable_fuel_termination", False):
            self.termination_conditions.append(FuelExhausted(self.config))

    @property
    def num_agents(self) -> int:
        return 2 if not self.use_baseline else 1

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
        self.obs_length = 15 + extra_obs_dims(
            self.use_situation_obs, self.use_formation_obs, self.use_command_obs
        )
        self.observation_space = spaces.Box(low=-10, high=10., shape=(self.obs_length,))

    def _append_extra_obs(self, env, agent_id, norm_obs, offset):
        if self.use_situation_obs:
            from .obs_extensions import fill_situation_obs
            offset = fill_situation_obs(env, agent_id, norm_obs, offset)
        if self.use_formation_obs:
            from .obs_extensions import fill_formation_obs
            offset = fill_formation_obs(env, agent_id, norm_obs, offset)
        if self.use_command_obs:
            from .obs_extensions import fill_command_obs
            offset = fill_command_obs(env, agent_id, norm_obs, offset)
        return offset

    def load_action_space(self):
        # aileron, elevator, rudder, throttle
        self.action_space = spaces.MultiDiscrete([41, 41, 41, 30])

    def get_obs(self, env, agent_id):
        """
        Convert simulation states into the format of observation_space

        ------
        Returns: (np.ndarray)
        - ego info
            - [0] ego altitude           (unit: 5km)
            - [1] ego_roll_sin
            - [2] ego_roll_cos
            - [3] ego_pitch_sin
            - [4] ego_pitch_cos
            - [5] ego v_body_x           (unit: mh)
            - [6] ego v_body_y           (unit: mh)
            - [7] ego v_body_z           (unit: mh)
            - [8] ego_vc                 (unit: mh)
        - relative enm info
            - [9] delta_v_body_x         (unit: mh)
            - [10] delta_altitude        (unit: km)
            - [11] ego_AO                (unit: rad) [0, pi]
            - [12] ego_TA                (unit: rad) [0, pi]
            - [13] relative distance     (unit: 10km)
            - [14] side_flag             1 or 0 or -1
        """
        norm_obs = np.zeros(self.obs_length)
        ego_obs_list = np.array(env.agents[agent_id].get_property_values(self.state_var))
        ego_cur_ned = LLA2NEU(*ego_obs_list[:3], env.center_lon, env.center_lat, env.center_alt)
        ego_feature = np.array([*ego_cur_ned, *(ego_obs_list[6:9])])
        # (1) ego info normalization
        norm_obs[0] = ego_obs_list[2] / 5000            # 0. ego altitude   (unit: 5km)
        norm_obs[1] = np.sin(ego_obs_list[3])           # 1. ego_roll_sin
        norm_obs[2] = np.cos(ego_obs_list[3])           # 2. ego_roll_cos
        norm_obs[3] = np.sin(ego_obs_list[4])           # 3. ego_pitch_sin
        norm_obs[4] = np.cos(ego_obs_list[4])           # 4. ego_pitch_cos
        norm_obs[5] = ego_obs_list[9] / 340             # 5. ego v_body_x   (unit: mh)
        norm_obs[6] = ego_obs_list[10] / 340            # 6. ego v_body_y   (unit: mh)
        norm_obs[7] = ego_obs_list[11] / 340            # 7. ego v_body_z   (unit: mh)
        norm_obs[8] = ego_obs_list[12] / 340            # 8. ego vc   (unit: mh)
        agent = env.agents[agent_id]
        use_sensor = bool(
            self.use_sensor_obs
            and hasattr(agent, 'sensor_system')
            and agent.sensor_system is not None
        )
        enemy_detected = True
        if use_sensor and len(agent.enemies) > 0:
            enemy_detected = agent.sensor_system.is_target_detected(agent.enemies[0])

        if enemy_detected and len(agent.enemies) > 0:
            enm_obs_list = np.array(agent.enemies[0].get_property_values(self.state_var))
            enm_cur_ned = LLA2NEU(*enm_obs_list[:3], env.center_lon, env.center_lat, env.center_alt)
            enm_feature = np.array([*enm_cur_ned, *(enm_obs_list[6:9])])
            ego_AO, ego_TA, R, side_flag = get2d_AO_TA_R(ego_feature, enm_feature, return_side=True)
            norm_obs[9] = (enm_obs_list[9] - ego_obs_list[9]) / 340
            norm_obs[10] = (enm_obs_list[2] - ego_obs_list[2]) / 1000
            norm_obs[11] = ego_AO
            norm_obs[12] = ego_TA
            norm_obs[13] = R / 10000
            norm_obs[14] = side_flag if not use_sensor else -1.0
        elif use_sensor:
            norm_obs[14] = 0.0
        else:
            enm_obs_list = np.array(agent.enemies[0].get_property_values(self.state_var))
            enm_cur_ned = LLA2NEU(*enm_obs_list[:3], env.center_lon, env.center_lat, env.center_alt)
            enm_feature = np.array([*enm_cur_ned, *(enm_obs_list[6:9])])
            ego_AO, ego_TA, R, side_flag = get2d_AO_TA_R(ego_feature, enm_feature, return_side=True)
            norm_obs[9] = (enm_obs_list[9] - ego_obs_list[9]) / 340
            norm_obs[10] = (enm_obs_list[2] - ego_obs_list[2]) / 1000
            norm_obs[11] = ego_AO
            norm_obs[12] = ego_TA
            norm_obs[13] = R / 10000
            norm_obs[14] = side_flag
        if self.use_situation_obs or self.use_formation_obs or self.use_command_obs:
            self._append_extra_obs(env, agent_id, norm_obs, 14)
        norm_obs = np.clip(norm_obs, self.observation_space.low, self.observation_space.high)
        return norm_obs

    def normalize_action(self, env, agent_id, action):
        """Convert discrete action index into continuous value.
        """
        if self.use_baseline and agent_id in env.enm_ids:
            action = self.baseline_agent.get_action(env.agents[agent_id])
            return action
        else:
            norm_act = np.zeros(4)
            norm_act[0] = action[0] / 20  - 1.
            norm_act[1] = action[1] / 20 - 1.
            norm_act[2] = action[2] / 20 - 1.
            norm_act[3] = action[3] / 58 + 0.4
            return norm_act

    def reset(self, env):
        """Task-specific reset, include reward function reset.
        """
        self._agent_die_flag = {}
        if self.use_baseline:
            self.baseline_agent.reset()
        return super().reset(env)

    def step(self, env):
        def _orientation_fn(AO):
            if AO >= 0 and AO <= 0.5236:  # [0, pi/6]
                return 1 - AO / 0.5236
            elif AO >= -0.5236 and AO <= 0: # [-pi/6, 0]
                return 1 + AO / 0.5236
            return 0
        def _distance_fn(R):
            if R <=1: # [0, 1km]
                return 1
            elif R > 1 and R <= 3: # [1km, 3km]
                return (3 - R) / 2.
            else:
                return 0
        if self.use_artillery:
            for agent_id in env.agents.keys():
                ego_feature = np.hstack([env.agents[agent_id].get_position(),
                                        env.agents[agent_id].get_velocity()])
                for enm in env.agents[agent_id].enemies:
                    if enm.is_alive:
                        enm_feature = np.hstack([enm.get_position(),
                                                enm.get_velocity()])
                        AO, _, R = get_AO_TA_R(ego_feature, enm_feature)
                        enm.bloods -= _orientation_fn(AO) * _distance_fn(R/1000)
                        # if agent_id == 'A0100' and enm.uid == 'B0100':
                        #     print(f"AO: {AO * 180 / np.pi}, {_orientation_fn(AO)}, dis:{R/1000}, {_distance_fn(R/1000)}")

    def get_reward(self, env, agent_id, info=...):
        if self._agent_die_flag.get(agent_id, False):
            return 0.0, info
        else:
            self._agent_die_flag[agent_id] = not env.agents[agent_id].is_alive
            return super().get_reward(env, agent_id, info=info)

    def load_agent(self, name):
        if name == 'pursue':
            return PursueAgent()
        elif name == 'maneuver':
            return ManeuverAgent(maneuver='n')
        elif name == 'hybrid_maneuver':
            return HybridManeuverAgent()
        elif name == 'dodge':
            return DodgeMissileAgent()
        elif name == 'straight':
            return StraightFlyAgent()
        else:
            raise NotImplementedError

class HierarchicalSingleCombatTask(SingleCombatTask):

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
        """Convert high-level action into low-level action.
        """
        if self.use_baseline and agent_id in env.enm_ids:
            action = self.baseline_agent.get_action(env.agents[agent_id])
            return action
        else:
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


class StraightFlyAgent:

    def normalize_action(self, action):
        norm_act = np.zeros(4)
        norm_act[0] = action[0] / 20 - 1.   # 0~40 => -1~1
        norm_act[1] = action[1] / 20 - 1.   # 0~40 => -1~1
        norm_act[2] = action[2] / 20 - 1.   # 0~40 => -1~1
        norm_act[3] = action[3] / 58 + 0.4  # 0~29 => 0.4~0.9
        return norm_act

    def get_action(self, sim: AircraftSimulator):
        action = np.array([20, 18.6, 20, 0])
        return self.normalize_action(action)

    def reset(self):
        pass


class RuleManeuverAgent:
    """Rule-based blue maneuver for search — no torch baseline."""

    def __init__(self) -> None:
        self.turn_interval = 30
        self.target_heading_list = [np.pi]
        self.target_altitude_list = [6096.0]
        self.target_velocity_list = [243.0]
        self.step = 0
        self.init_heading = None

    def reset(self) -> None:
        self.step = 0
        self.init_heading = None

    def get_action(self, sim: AircraftSimulator):
        delta_heading, delta_altitude, delta_velocity = self._delta(sim)
        norm_act = np.zeros(4)
        norm_act[0] = float(np.clip(delta_heading / np.pi, -1.0, 1.0))
        norm_act[1] = float(np.clip(delta_altitude / 5000.0, -1.0, 1.0))
        norm_act[2] = 0.0
        norm_act[3] = float(np.clip(0.55 + delta_velocity / 340.0 * 0.15, 0.4, 0.9))
        self.step += 1
        return norm_act

    def _delta(self, sim: AircraftSimulator):
        cur_heading = sim.get_property_value(c.attitude_heading_true_rad)
        if self.init_heading is None:
            self.init_heading = cur_heading
        step_list = np.arange(1, len(self.target_heading_list) + 1) * self.turn_interval / 0.2
        idx = 0
        for i, interval in enumerate(step_list):
            if self.step <= interval:
                idx = i
                break
        delta_heading = self.init_heading + self.target_heading_list[idx] - cur_heading
        delta_altitude = self.target_altitude_list[idx] - sim.get_property_value(c.position_h_sl_m)
        delta_velocity = self.target_velocity_list[idx] - sim.get_property_value(c.velocities_u_mps)
        return delta_heading, delta_altitude, delta_velocity


class BaselineAgent:
    def __init__(self) -> None:
        import torch

        from ..model.baseline_actor import BaselineActor

        self.model_path = get_root_dir() + '/model/baseline_model.pt'
        self.actor = BaselineActor()
        self.actor.load_state_dict(torch.load(self.model_path, map_location=torch.device('cpu'), weights_only=True))
        self.actor.eval()
        self.state_var = [
            c.delta_altitude,                   #  0. delta_h   (unit: m)
            c.delta_heading,                    #  1. delta_heading  (unit: °)
            c.delta_velocities_u,               #  2. delta_v   (unit: m/s)
            c.attitude_roll_rad,                #  3. roll      (unit: rad)
            c.attitude_pitch_rad,               #  4. pitch     (unit: rad)
            c.velocities_u_mps,                 #  5. v_body_x   (unit: m/s)
            c.velocities_v_mps,                 #  6. v_body_y   (unit: m/s)
            c.velocities_w_mps,                 #  7. v_body_z   (unit: m/s)
            c.velocities_vc_mps,                #  8. vc        (unit: m/s)
            c.position_h_sl_m                   #  9. altitude  (unit: m)
        ]
        self.reset()

    def normalize_action(self, action):
        norm_act = np.zeros(4)
        norm_act[0] = action[0] / 20 - 1.   # 0~40 => -1~1
        norm_act[1] = action[1] / 20 - 1.   # 0~40 => -1~1
        norm_act[2] = action[2] / 20 - 1.   # 0~40 => -1~1
        norm_act[3] = action[3] / 58 + 0.4  # 0~29 => 0.4~0.9
        return norm_act

    def reset(self):
        self.rnn_states = np.zeros((1, 1, 128))

    def set_delta_value(self, sim: AircraftSimulator):
        raise NotImplementedError

    def get_observation(self, sim: AircraftSimulator, delta_value):
        obs = sim.get_property_values(self.state_var)
        norm_obs = np.zeros(12)
        norm_obs[0] = delta_value[0] / 1000          #  0. ego delta altitude  (unit: 1km)
        norm_obs[1] = in_range_rad(delta_value[1])   #  1. ego delta heading   (unit rad)
        norm_obs[2] = delta_value[2] / 340           #  2. ego delta velocities_u  (unit: mh)
        norm_obs[3] = obs[9] / 5000                  #  3. ego_altitude (unit: km)
        norm_obs[4] = np.sin(obs[3])                 #  4. ego_roll_sin
        norm_obs[5] = np.cos(obs[3])                 #  5. ego_roll_cos
        norm_obs[6] = np.sin(obs[4])                 #  6. ego_pitch_sin
        norm_obs[7] = np.cos(obs[4])                 #  7. ego_pitch_cos
        norm_obs[8] = obs[5] / 340                   #  8. ego_v_x   (unit: mh)
        norm_obs[9] = obs[6] / 340                   #  9. ego_v_y    (unit: mh)
        norm_obs[10] = obs[7] / 340                  #  10. ego_v_z    (unit: mh)
        norm_obs[11] = obs[8] / 340                  #  11. ego_vc        (unit: mh)
        norm_obs = np.expand_dims(norm_obs, axis=0)  # dim: (1,12)
        return norm_obs

    def get_action(self, sim: AircraftSimulator):
        delta_value = self.set_delta_value(sim)
        observation = self.get_observation(sim, delta_value)
        _action, self.rnn_states = self.actor(observation, self.rnn_states)
        action = _action.detach().cpu().numpy().squeeze()
        return self.normalize_action(action)


def _pursue_delta_value(sim: AircraftSimulator, target: AircraftSimulator) -> np.ndarray:
    ego_x, ego_y, ego_z = sim.get_position()
    ego_vx, ego_vy, _ego_vz = sim.get_velocity()
    enm_x, enm_y, enm_z = target.get_position()
    delta_altitude = enm_z - ego_z
    ego_v = np.linalg.norm([ego_vx, ego_vy])
    delta_x, delta_y = enm_x - ego_x, enm_y - ego_y
    R = np.linalg.norm([delta_x, delta_y])
    proj_dist = delta_x * ego_vx + delta_y * ego_vy
    ego_AO = np.arccos(np.clip(proj_dist / (R * ego_v + 1e-8), -1, 1))
    side_flag = np.sign(np.cross([ego_vx, ego_vy], [delta_x, delta_y]))
    delta_heading = ego_AO * side_flag
    delta_velocity = target.get_property_value(c.velocities_u_mps) - sim.get_property_value(c.velocities_u_mps)
    return np.array([delta_altitude, delta_heading, delta_velocity])


def _nearest_alive_enemy(sim: AircraftSimulator):
    alive = [enemy for enemy in sim.enemies if getattr(enemy, "is_alive", True)]
    if not alive:
        return sim.enemies[0] if sim.enemies else None
    ego_pos = sim.get_position()
    return min(alive, key=lambda enemy: float(np.linalg.norm(enemy.get_position() - ego_pos)))


class PursueAgent(BaselineAgent):
    def __init__(self) -> None:
        super().__init__()

    def set_delta_value(self, sim: AircraftSimulator):
        if not sim.enemies:
            return np.zeros(3)
        return _pursue_delta_value(sim, sim.enemies[0])


class NearestPursueAgent(PursueAgent):
    """Pursue the closest alive enemy (multi-agent / N v M)."""

    def set_delta_value(self, sim: AircraftSimulator):
        target = _nearest_alive_enemy(sim)
        if target is None:
            return np.zeros(3)
        return _pursue_delta_value(sim, target)


class SearchPursueAgent:
    """Blue hunter for cluster avoidance: search until a red is close, then sticky-pursue.

    Uses jet patrol FCS commands (same stack as search blues) so F-16 soft-stabilize
    does not cancel turns the way raw delta→aileron mapping does.
    """

    def __init__(self, detect_range_m: float = 15000.0, patrol_waypoints=None, random_seed: int = 0) -> None:
        # Zero is a bounded-patrol-only opponent (used by search/maneuver UI).
        self.detect_range_m = max(float(detect_range_m), 0.0)
        self._locked = False
        self._cruise_alt_m: Optional[float] = None
        self.step = 0
        self.init_heading = None
        self.turn_interval_s = 18.0
        self._search_heading_offsets = (0.0, np.pi / 2.0, np.pi, -np.pi / 2.0)
        self._search_leg_m = 4500.0
        self._lead_time_s = 14.0
        self._lead_time_cap_s = 24.0
        self._chase_switch_m = 2600.0
        self._patrol_waypoints = [np.asarray(point, dtype=float).copy() for point in (patrol_waypoints or [])]
        self._rng = np.random.default_rng(int(random_seed))
        self._patrol_offsets = [
            self._rng.uniform(-550.0, 550.0, size=2) for _ in self._patrol_waypoints
        ]
        self._patrol_index = 0

    def reset(self) -> None:
        self._locked = False
        self._cruise_alt_m = None
        self.step = 0
        self.init_heading = None
        self._patrol_index = 0

    def get_action(self, sim: AircraftSimulator):
        from ..search_mission.jet_patrol_control import compute_jet_patrol_action

        if self._cruise_alt_m is None:
            self._cruise_alt_m = float(sim.get_position()[2])
        # Keep soft jet stabilizer engaged on the same cruise band as red patrol.
        sim._patrol_cruise_alt_m = float(self._cruise_alt_m)
        sim._hold_alt_m = float(self._cruise_alt_m)

        target = _nearest_alive_enemy(sim)
        if target is not None and getattr(target, "is_alive", True):
            dist = float(np.linalg.norm(np.asarray(target.get_position()) - np.asarray(sim.get_position())))
            if self.detect_range_m > 0.0 and dist <= self.detect_range_m:
                self._locked = True

        if self._locked and target is not None and getattr(target, "is_alive", True):
            sim._tactical_mode = "lock_pursue"
            wp = self._intercept_waypoint(sim, target)
            self.step += 1
            return compute_jet_patrol_action(sim, wp)
        sim._tactical_mode = "search_patrol"
        return self._search_action(sim)

    def _search_action(self, sim: AircraftSimulator):
        from ..search_mission.jet_patrol_control import compute_jet_patrol_action

        if self._patrol_waypoints:
            pos = np.asarray(sim.get_position(), dtype=float)
            waypoint = self._patrol_waypoints[self._patrol_index % len(self._patrol_waypoints)].copy()
            waypoint[:2] += self._patrol_offsets[self._patrol_index % len(self._patrol_offsets)]
            waypoint[2] = float(self._cruise_alt_m)
            if float(np.linalg.norm(waypoint[:2] - pos[:2])) < 1200.0:
                self._patrol_index = (self._patrol_index + 1) % len(self._patrol_waypoints)
                waypoint = self._patrol_waypoints[self._patrol_index].copy()
                waypoint[:2] += self._patrol_offsets[self._patrol_index]
                waypoint[2] = float(self._cruise_alt_m)
            self.step += 1
            return compute_jet_patrol_action(sim, waypoint)

        cur_heading = float(sim.get_property_value(c.attitude_heading_true_rad))
        if self.init_heading is None:
            self.init_heading = cur_heading
        period_steps = max(int(self.turn_interval_s / 0.2), 1)
        idx = (self.step // period_steps) % len(self._search_heading_offsets)
        target_heading = float(self.init_heading) + float(self._search_heading_offsets[idx])
        pos = np.asarray(sim.get_position(), dtype=float)
        # Prefer a gentle bias toward the nearest red even before lock so hunters
        # do not fly straight off the operational map edge.
        target = _nearest_alive_enemy(sim)
        if target is not None and getattr(target, "is_alive", True):
            enm = np.asarray(target.get_position(), dtype=float)
            to_red = enm[:2] - pos[:2]
            if float(np.linalg.norm(to_red)) > 200.0:
                target_heading = 0.65 * target_heading + 0.35 * float(np.arctan2(to_red[1], to_red[0]))
        wp = np.array(
            [
                float(pos[0]) + self._search_leg_m * float(np.cos(target_heading)),
                float(pos[1]) + self._search_leg_m * float(np.sin(target_heading)),
                float(self._cruise_alt_m),
            ],
            dtype=float,
        )
        self.step += 1
        return compute_jet_patrol_action(sim, wp)

    def _intercept_waypoint(self, sim: AircraftSimulator, target: AircraftSimulator) -> np.ndarray:
        ego_pos = np.asarray(sim.get_position(), dtype=float)
        ego_vel = np.asarray(sim.get_velocity(), dtype=float)
        tgt_pos = np.asarray(target.get_position(), dtype=float)
        tgt_vel = np.asarray(target.get_velocity(), dtype=float)
        rel = tgt_pos[:2] - ego_pos[:2]
        dist = float(np.linalg.norm(rel))
        if dist <= self._chase_switch_m:
            # Close-in: pure chase avoids over-leading and overshoot loops.
            wp = tgt_pos.copy()
            wp[2] = float(self._cruise_alt_m)
            return self._keep_inside_patrol_box(wp)

        ego_spd = float(np.linalg.norm(ego_vel[:2]))
        tgt_spd = float(np.linalg.norm(tgt_vel[:2]))
        closure = max(35.0, ego_spd - 0.35 * tgt_spd)
        lead_s = float(np.clip(dist / closure, 4.0, self._lead_time_cap_s))
        lead_s = min(lead_s, self._lead_time_s + dist / 1800.0)
        intercept_xy = tgt_pos[:2] + tgt_vel[:2] * lead_s
        wp = np.array([float(intercept_xy[0]), float(intercept_xy[1]), float(self._cruise_alt_m)], dtype=float)
        return self._keep_inside_patrol_box(wp)

    def _keep_inside_patrol_box(self, waypoint: np.ndarray) -> np.ndarray:
        """Clamp pursuit/intercept targets to the configured patrol rectangle."""
        if not self._patrol_waypoints:
            return waypoint
        anchors = np.asarray(self._patrol_waypoints, dtype=float)
        if anchors.ndim != 2 or anchors.shape[0] < 2:
            return waypoint
        lower = np.min(anchors[:, :2], axis=0)
        upper = np.max(anchors[:, :2], axis=0)
        # Patrol anchors are already inset from the operational boundary; keep
        # a further small buffer so a high-speed turn starts before the edge.
        margin_m = min(400.0, max(0.0, float(np.min(upper - lower)) * 0.08))
        bounded = np.asarray(waypoint, dtype=float).copy()
        bounded[:2] = np.clip(bounded[:2], lower + margin_m, upper - margin_m)
        return bounded


class HybridManeuverAgent:
    """Blend search-pursue at range with evasive maneuver when close."""

    def __init__(self, detect_range_m: float = 15000.0, close_switch_m: float = 5000.0, patrol_waypoints=None, random_seed: int = 0) -> None:
        self._search = SearchPursueAgent(
            detect_range_m=detect_range_m, patrol_waypoints=patrol_waypoints, random_seed=random_seed
        )
        self._maneuver = RuleManeuverAgent()
        self._close_switch_m = max(1000.0, float(close_switch_m))

    def reset(self) -> None:
        self._search.reset()
        self._maneuver.reset()

    def get_action(self, sim: AircraftSimulator):
        target = _nearest_alive_enemy(sim)
        if target is None or not getattr(target, "is_alive", True):
            sim._tactical_mode = "search_patrol"
            return self._search.get_action(sim)
        dist = float(np.linalg.norm(np.asarray(target.get_position()) - np.asarray(sim.get_position())))
        if dist <= self._close_switch_m:
            sim._tactical_mode = "close_maneuver"
            return self._maneuver.get_action(sim)
        sim._tactical_mode = "search_pursue"
        return self._search.get_action(sim)


class StrikeGameAgent(SearchPursueAgent):
    """Blue tactical opponent for track-strike: patrol, breakaway, decoy and evade.

    It deliberately changes the red intercept geometry as range and missile
    pressure change, while retaining the operational-box safety guarantees of
    ``SearchPursueAgent``.
    """

    def __init__(self, patrol_waypoints=None, random_seed: int = 0) -> None:
        super().__init__(detect_range_m=0.0, patrol_waypoints=patrol_waypoints, random_seed=random_seed)
        self._evasion_sign = 1.0 if float(self._rng.random()) >= 0.5 else -1.0

    def reset(self) -> None:
        super().reset()
        self._evasion_sign = 1.0 if float(self._rng.random()) >= 0.5 else -1.0

    def get_action(self, sim: AircraftSimulator):
        from ..search_mission.jet_patrol_control import compute_jet_patrol_action

        if self._cruise_alt_m is None:
            self._cruise_alt_m = float(sim.get_position()[2])
        sim._patrol_cruise_alt_m = float(self._cruise_alt_m)
        sim._hold_alt_m = float(self._cruise_alt_m)
        target = _nearest_alive_enemy(sim)
        pos = np.asarray(sim.get_position(), dtype=float)
        missile_pressure = bool(getattr(sim, "under_missiles", []) or [])
        if target is None or not getattr(target, "is_alive", True):
            sim._tactical_mode = "patrol"
            return self._search_action(sim)

        red_pos = np.asarray(target.get_position(), dtype=float)
        delta = pos[:2] - red_pos[:2]
        distance = float(np.linalg.norm(delta))
        direction = delta / max(distance, 1.0)
        lateral = np.array([-direction[1], direction[0]], dtype=float) * self._evasion_sign

        if missile_pressure:
            # Hard lateral break plus a small altitude split defeats a stale lead point.
            waypoint = pos.copy()
            waypoint[:2] += direction * 2600.0 + lateral * 3400.0
            waypoint[2] = float(self._cruise_alt_m) + 450.0 * self._evasion_sign
            sim._tactical_mode = "missile_evade"
        elif distance < 13000.0:
            # Cross the pursuer's nose; alternate sign periodically to avoid a fixed orbit.
            if self.step and self.step % 30 == 0:
                self._evasion_sign *= -1.0
            waypoint = pos.copy()
            waypoint[:2] += direction * 2600.0 + lateral * 5600.0
            waypoint[2] = float(self._cruise_alt_m) - 550.0 * self._evasion_sign
            sim._tactical_mode = "decoy_cross"
        elif distance < 20000.0:
            waypoint = pos.copy()
            waypoint[:2] += direction * 6200.0 + lateral * 2600.0
            waypoint[2] = float(self._cruise_alt_m) + 300.0 * self._evasion_sign
            sim._tactical_mode = "breakaway"
        else:
            sim._tactical_mode = "patrol"
            return self._search_action(sim)

        self.step += 1
        return compute_jet_patrol_action(sim, self._keep_inside_patrol_box(waypoint))


class ManeuverAgent(BaselineAgent):
    def __init__(self, maneuver: Literal['l', 'r', 'n']) -> None:
        super().__init__()
        self.turn_interval = 30
        self.dodge_missile = True # if set true, start turn when missile is detected
        if maneuver == 'l':
            self.target_heading_list = [0]
        elif maneuver == 'r':
            self.target_heading_list = [np.pi/2, np.pi/2, np.pi/2, np.pi/2]
        elif maneuver == 'n':
            self.target_heading_list = [np.pi, np.pi, np.pi, np.pi]
        # self.target_altitude_list = [8000, 7000, 7500, 5500, 6000, 6000]
        # self.target_velocity_list = [340, 340, 340, 340, 243, 243]
        self.target_altitude_list = [6096] * 4
        self.target_velocity_list = [243] * 4

    def reset(self):
        self.step = 0
        self.rnn_states = np.zeros((1, 1, 128))
        self.init_heading = None

    def set_delta_value(self, sim: AircraftSimulator):
        step_list = np.arange(1, len(self.target_heading_list)+1) * self.turn_interval / 0.2
        cur_heading = sim.get_property_value(c.attitude_heading_true_rad)
        if self.init_heading is None:
            self.init_heading = cur_heading
        if not self.dodge_missile or len(sim.under_missiles) != 0:
            for i, interval in enumerate(step_list):
                if self.step <= interval:
                    break
            delta_heading = self.init_heading + self.target_heading_list[i] - cur_heading
            delta_altitude = self.target_altitude_list[i] - sim.get_property_value(c.position_h_sl_m)
            delta_velocity = self.target_velocity_list[i] - sim.get_property_value(c.velocities_u_mps)
            self.step += 1
        else:
            delta_heading = self.init_heading  - cur_heading
            delta_altitude = 6096 - sim.get_property_value(c.position_h_sl_m)
            delta_velocity = 243 - sim.get_property_value(c.velocities_u_mps)

        return np.array([delta_altitude, delta_heading, delta_velocity])


class DodgeMissileAgent:
    def __init__(self) -> None:
        import torch

        from ..model.baseline_actor import BaselineActor

        self.model_path = get_root_dir() + '/model/dodge_missile_model.pt'
        self.actor = BaselineActor(input_dim=21, use_mlp_actlayer=True)
        self.actor.load_state_dict(torch.load(self.model_path, map_location=torch.device('cpu'), weights_only=True))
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
        ]
        self.reset()

    def get_observation(self, sim: AircraftSimulator):
        norm_obs = np.zeros(21)
        ego_obs_list = np.array(sim.get_property_values(self.state_var))
        enm_obs_list = np.array(sim.enemies[0].get_property_values(self.state_var))
        # (0) extract feature: [north(km), east(km), down(km), v_n(mh), v_e(mh), v_d(mh)]
        ego_cur_ned = LLA2NEU(*ego_obs_list[:3], 120.0, 60.0, 0.0)
        enm_cur_ned = LLA2NEU(*enm_obs_list[:3], 120.0, 60.0, 0.0)
        ego_feature = np.array([*ego_cur_ned, *(ego_obs_list[6:9])])
        enm_feature = np.array([*enm_cur_ned, *(enm_obs_list[6:9])])
        # (1) ego info normalization
        norm_obs[0] = ego_obs_list[2] / 5000            # 0. ego altitude   (unit: 5km)
        norm_obs[1] = np.sin(ego_obs_list[3])           # 1. ego_roll_sin
        norm_obs[2] = np.cos(ego_obs_list[3])           # 2. ego_roll_cos
        norm_obs[3] = np.sin(ego_obs_list[4])           # 3. ego_pitch_sin
        norm_obs[4] = np.cos(ego_obs_list[4])           # 4. ego_pitch_cos
        norm_obs[5] = ego_obs_list[9] / 340             # 5. ego v_body_x   (unit: mh)
        norm_obs[6] = ego_obs_list[10] / 340            # 6. ego v_body_y   (unit: mh)
        norm_obs[7] = ego_obs_list[11] / 340            # 7. ego v_body_z   (unit: mh)
        norm_obs[8] = ego_obs_list[12] / 340            # 8. ego vc   (unit: mh)
        # (2) relative info w.r.t enm state
        ego_AO, ego_TA, R, side_flag = get2d_AO_TA_R(ego_feature, enm_feature, return_side=True)
        norm_obs[9] = (enm_obs_list[9] - ego_obs_list[9]) / 340
        norm_obs[10] = (enm_obs_list[2] - ego_obs_list[2]) / 1000
        norm_obs[11] = ego_AO
        norm_obs[12] = ego_TA
        norm_obs[13] = R / 10000
        norm_obs[14] = side_flag
        # (3) relative missile info
        if len(sim.under_missiles) != 0 and sim.under_missiles[0].is_alive:
            missile_sim = sim.under_missiles[0]
        else:
            missile_sim = None
        if missile_sim is not None:
            missile_feature = np.concatenate((missile_sim.get_position(), missile_sim.get_velocity()))
            ego_AO, ego_TA, R, side_flag = get2d_AO_TA_R(ego_feature, missile_feature, return_side=True)
            norm_obs[15] = (np.linalg.norm(missile_sim.get_velocity()) - ego_obs_list[9]) / 340
            norm_obs[16] = (missile_feature[2] - ego_obs_list[2]) / 1000
            norm_obs[17] = ego_AO
            norm_obs[18] = ego_TA
            norm_obs[19] = R / 10000
            norm_obs[20] = side_flag
        norm_obs = np.expand_dims(norm_obs, axis=0)
        return norm_obs

    def get_action(self, sim: AircraftSimulator):
        obs = self.get_observation(sim)
        _action, self.rnn_states = self.actor(obs, self.rnn_states)
        action = _action.squeeze().detach().cpu().numpy().squeeze()
        return action

    def reset(self):
        self.rnn_states = np.zeros((1, 1, 128))
