import os
import logging
import numpy as np
from abc import ABC, abstractmethod
from typing import Literal, Union, List

import jsbsim
from .catalog import Property, Catalog
from ..utils.utils import get_root_dir, LLA2NEU, NEU2LLA, in_range_rad

TeamColors = Literal["Red", "Blue", "Green", "Violet", "Orange"]


class BaseSimulator(ABC):

    def __init__(self, uid: str, color: TeamColors, dt: float):
        """Constructor. Creates an instance of simulator, initialize all the available properties.

        Args:
            uid (str): 5-digits hexadecimal numbers for unique identification.
            color (TeamColors): use different color strings to represent diferent teams
            dt (float): simulation timestep. Default = `1 / 60`.
        """
        self.__uid = uid
        self.__color = color
        self.__dt = dt
        self.model = ""
        self._geodetic = np.zeros(3)
        self._position = np.zeros(3)
        self._posture = np.zeros(3)
        self._velocity = np.zeros(3)
        logging.debug(f"{self.__class__.__name__}:{self.__uid} is created!")

    @property
    def uid(self) -> str:
        return self.__uid

    @property
    def color(self) -> str:
        return self.__color

    @property
    def dt(self) -> float:
        return self.__dt

    def get_geodetic(self):
        """(lontitude, latitude, altitude), unit: °, m"""
        return self._geodetic

    def get_position(self):
        """(north, east, up), unit: m"""
        return self._position

    def get_rpy(self):
        """(roll, pitch, yaw), unit: rad"""
        return self._posture

    def get_velocity(self):
        """(v_north, v_east, v_up), unit: m/s"""
        return self._velocity

    def reload(self):
        self._geodetic = np.zeros(3)
        self._position = np.zeros(3)
        self._posture = np.zeros(3)
        self._velocity = np.zeros(3)

    @abstractmethod
    def run(self, **kwargs):
        pass

    def log(self):
        lon, lat, alt = self.get_geodetic()
        roll, pitch, yaw = self.get_rpy() * 180 / np.pi
        log_msg = f"{self.uid},T={lon}|{lat}|{alt}|{roll}|{pitch}|{yaw},"
        log_msg += f"Name={self.model.upper()},"
        log_msg += f"Color={self.color}"
        return log_msg

    @abstractmethod
    def close(self):
        pass

    def __del__(self):
        logging.debug(f"{self.__class__.__name__}:{self.uid} is deleted!")


class AircraftSimulator(BaseSimulator):
    """A class which wraps an instance of JSBSim and manages communication with it.
    """

    ALIVE = 0
    CRASH = 1       # low altitude / extreme state / overload
    SHOTDOWN = 2    # missile attack

    def __init__(self,
                 uid: str = "A0100",
                 color: TeamColors = "Red",
                 model: str = 'f16',
                 init_state: dict = {},
                 origin: tuple = (120.0, 60.0, 0.0),
                 sim_freq: int = 60, **kwargs):
        """Constructor. Creates an instance of JSBSim, loads an aircraft and sets initial conditions.

        Args:
            uid (str): 5-digits hexadecimal numbers for unique identification. Default = `"A0100"`.
            color (TeamColors): use different color strings to represent diferent teams
            model (str): name of aircraft to be loaded. Default = `"f16"`.
                model path: './data/aircraft_name/aircraft_name.xml'
            init_state (dict): dict mapping properties to their initial values. Input empty dict to use a default set of initial props.
            origin (tuple): origin point (longitude, latitude, altitude) of the Global Combat Field. Default = `(120.0, 60.0, 0.0)`
            sim_freq (int): JSBSim integration frequency. Default = `60`.
        """
        super().__init__(uid, color, 1 / sim_freq)
        self.model = model
        self.init_state = init_state
        self.lon0, self.lat0, self.alt0 = origin
        self.bloods = 100
        self.__status = AircraftSimulator.ALIVE
        for key, value in kwargs.items():
            if key == 'num_missiles':
                self.num_missiles = value  # type: int
                self.num_left_missiles = self.num_missiles  # type: int
        # fixed simulator links
        self.partners = []  # type: List[AircraftSimulator]
        self.enemies = []   # type: List[AircraftSimulator]
        # temp simulator links
        self.launch_missiles = []   # type: List[MissileSimulator]
        self.under_missiles = []    # type: List[MissileSimulator]
        self._fuel_enabled = False
        self._fuel_lbs = 0.0
        self._fuel_max_lbs = 6000.0
        self._fuel_burn_lbs_per_sec = 2.0
        # initialize simulator
        self.reload()

    @property
    def is_alive(self):
        return self.__status == AircraftSimulator.ALIVE

    @property
    def is_crash(self):
        return self.__status == AircraftSimulator.CRASH

    @property
    def is_shotdown(self):
        return self.__status == AircraftSimulator.SHOTDOWN

    def crash(self):
        self.__status = AircraftSimulator.CRASH

    def shotdown(self):
        self.__status = AircraftSimulator.SHOTDOWN

    def reload(self, new_state: Union[dict, None] = None, new_origin: Union[tuple, None] = None):
        """Reload aircraft simulator
        """
        super().reload()

        # reset temp simulator links
        self.bloods = 100
        self.__status = AircraftSimulator.ALIVE
        self.launch_missiles.clear()
        self.under_missiles.clear()
        self.num_left_missiles = self.num_missiles
        self._fuel_enabled = False
        self._fuel_lbs = 0.0

        # load JSBSim FDM
        self.jsbsim_exec = jsbsim.FGFDMExec(os.path.join(get_root_dir(), 'data'))
        self.jsbsim_exec.set_debug_level(0)
        self.jsbsim_exec.load_model(self.model)
        Catalog.add_jsbsim_props(self.jsbsim_exec.query_property_catalog(""))
        self.jsbsim_exec.set_dt(self.dt)
        self.clear_defalut_condition()

        # assign new properties
        if new_state is not None:
            self.init_state = new_state
        if new_origin is not None:
            self.lon0, self.lat0, self.alt0 = new_origin
        for key, value in self.init_state.items():
            self.set_property_value(Catalog[key], value)
        success = self.jsbsim_exec.run_ic()
        if not success:
            raise RuntimeError("JSBSim failed to init simulation conditions.")

        # propulsion init running
        propulsion = self.jsbsim_exec.get_propulsion()
        n = propulsion.get_num_engines()
        for j in range(n):
            propulsion.get_engine(j).init_running()
        propulsion.get_steady_state()
        # update inner property
        self._update_properties()

    def clear_defalut_condition(self):
        default_condition = {
            Catalog.ic_long_gc_deg: 120.0,  # geodesic longitude [deg]
            Catalog.ic_lat_geod_deg: 60.0,  # geodesic latitude  [deg]
            Catalog.ic_h_sl_ft: 20000,      # altitude above mean sea level [ft]
            Catalog.ic_psi_true_deg: 0.0,   # initial (true) heading [deg] (0, 360)
            Catalog.ic_u_fps: 800.0,        # body frame x-axis velocity [ft/s]  (-2200, 2200)
            Catalog.ic_v_fps: 0.0,          # body frame y-axis velocity [ft/s]  (-2200, 2200)
            Catalog.ic_w_fps: 0.0,          # body frame z-axis velocity [ft/s]  (-2200, 2200)
            Catalog.ic_p_rad_sec: 0.0,      # roll rate  [rad/s]  (-2 * pi, 2 * pi)
            Catalog.ic_q_rad_sec: 0.0,      # pitch rate [rad/s]  (-2 * pi, 2 * pi)
            Catalog.ic_r_rad_sec: 0.0,      # yaw rate   [rad/s]  (-2 * pi, 2 * pi)
            Catalog.ic_roc_fpm: 0.0,        # initial rate of climb [ft/min]
            Catalog.ic_terrain_elevation_ft: 0,
        }
        for prop, value in default_condition.items():
            self.set_property_value(prop, value)

    def park_at_pose(self, position_neu, heading_rad: float) -> None:
        """Freeze at an exact NEU position + true heading — used after RTB home arrival."""
        self._rtb_parked = True
        self._parked_position = np.asarray(position_neu, dtype=float).copy()
        if self._parked_position.size < 3:
            raise ValueError("park_at_pose requires a 3D NEU position")
        self._parked_heading = float(heading_rad)
        self._parked_geodetic = np.asarray(
            NEU2LLA(
                float(self._parked_position[0]),
                float(self._parked_position[1]),
                float(self._parked_position[2]),
                self.lon0,
                self.lat0,
                self.alt0,
            ),
            dtype=float,
        )
        self.mission_waypoint = None
        self._apply_parked_state()

    def _apply_parked_state(self) -> None:
        """Pin cached kinematics to the parked birth pose (no further flight)."""
        if not getattr(self, "_rtb_parked", False):
            return
        pos = getattr(self, "_parked_position", None)
        geo = getattr(self, "_parked_geodetic", None)
        hdg = float(getattr(self, "_parked_heading", 0.0) or 0.0)
        if pos is not None:
            self._position[:] = np.asarray(pos, dtype=float)[:3]
        if geo is not None:
            self._geodetic[:] = np.asarray(geo, dtype=float)[:3]
        self._posture[:] = np.array([0.0, 0.0, hdg], dtype=float)
        self._velocity[:] = 0.0

    def run(self):
        """Runs JSBSim simulation until the agent interacts and update custom properties.

        JSBSim monitors the simulation and detects whether it thinks it should
        end, e.g. because a simulation time was specified. False is returned
        if JSBSim termination criteria are met.

        Returns:
            (bool): False if sim has met JSBSim termination criteria else True.
        """
        if getattr(self, "_rtb_parked", False):
            self._apply_parked_state()
            return True
        if self.is_alive:
            if self.bloods <= 0:
                self.shotdown()
            if self._internal_guidance_allowed():
                self._apply_mission_guidance()
            result = self.jsbsim_exec.run()
            if not result:
                raise RuntimeError("JSBSim failed.")
            self._update_properties()
            self._consume_fuel()
            return result
        else:
            return True

    def _internal_guidance_allowed(self) -> bool:
        if not getattr(self, "_enable_mission_guidance", False):
            return False
        if getattr(self, "_skip_internal_guidance_when_blending", False):
            return False
        if getattr(self, "_baseline_lowlevel_active", False):
            return False
        from ..systems.command.tracking_modes import agent_is_rotary_wing

        if agent_is_rotary_wing(self):
            return False
        return True

    def _apply_mission_guidance(self) -> None:
        """CAC-style FCS override toward mission_waypoint (fixed-wing only)."""
        if self.mission_waypoint is None:
            return
        pos = np.asarray(self.get_position(), dtype=float)
        if pos is None or not np.all(np.isfinite(pos)):
            return
        _roll, _pitch, yaw = self.get_rpy()
        delta = np.asarray(self.mission_waypoint, dtype=float) - pos
        horizontal = float(np.linalg.norm(delta[:2]))
        if horizontal < 1e-3 and abs(float(delta[2])) < 5.0:
            return

        desired_heading = np.arctan2(delta[1], delta[0])
        heading_error = in_range_rad(desired_heading - yaw)
        h_gain = float(getattr(self, "_mission_guidance_heading_gain", 1.2))
        a_gain = float(getattr(self, "_mission_guidance_altitude_gain", 0.8))
        a_scale = max(float(getattr(self, "_mission_guidance_altitude_scale", 1000.0)), 1.0)
        heading_cmd = float(np.clip(h_gain * heading_error / np.pi, -1.0, 1.0))
        # Abstract climb (+) toward waypoint altitude; map to F-16 elevator FCS.
        from ..systems.command.tracking_modes import jet_elevator_cmd

        climb_cmd = float(np.clip(a_gain * (float(delta[2]) / a_scale), -1.0, 1.0))
        alt_cmd = jet_elevator_cmd(climb_cmd)

        cap = 0.75
        heading_cmd = float(np.clip(heading_cmd, -cap, cap))
        alt_cmd = float(np.clip(alt_cmd, -0.70, 0.70))
        if abs(heading_error) < 0.12:
            new_ail = float(np.clip(heading_cmd * 0.30, -0.22, 0.22))
            new_rud = float(np.clip(heading_cmd * 0.90, -cap, cap))
        else:
            bank_cap = 0.85
            bank_cmd = float(np.clip(heading_cmd * 0.85, -bank_cap, bank_cap))
            new_ail = bank_cmd
            new_rud = float(np.clip(heading_cmd * 0.40, -0.55, 0.55))
        new_ele = alt_cmd

        mode = str(getattr(self, "_mission_guidance_mode", "override")).lower()
        if mode == "override":
            self.set_property_value(Catalog.fcs_aileron_cmd_norm, new_ail)
            self.set_property_value(Catalog.fcs_rudder_cmd_norm, new_rud)
            self.set_property_value(Catalog.fcs_elevator_cmd_norm, new_ele)
        else:
            w = float(np.clip(getattr(self, "_mission_guidance_weight", 1.0), 0.0, 1.0))
            cur_ail = float(self.get_property_value(Catalog.fcs_aileron_cmd_norm))
            cur_ele = float(self.get_property_value(Catalog.fcs_elevator_cmd_norm))
            cur_rud = float(self.get_property_value(Catalog.fcs_rudder_cmd_norm))
            self.set_property_value(
                Catalog.fcs_aileron_cmd_norm, float(np.clip((1 - w) * cur_ail + w * new_ail, -1.0, 1.0))
            )
            self.set_property_value(
                Catalog.fcs_rudder_cmd_norm, float(np.clip((1 - w) * cur_rud + w * new_rud, -1.0, 1.0))
            )
            self.set_property_value(
                Catalog.fcs_elevator_cmd_norm, float(np.clip((1 - w) * cur_ele + w * new_ele, -1.0, 1.0))
            )

    def close(self):
        """ Closes the simulation and any plots. """
        if self.jsbsim_exec:
            self.jsbsim_exec = None
        self.partners = []
        self.enemies = []

    def _update_properties(self):
        # update position
        self._geodetic[:] = self.get_property_values([
            Catalog.position_long_gc_deg,
            Catalog.position_lat_geod_deg,
            Catalog.position_h_sl_m
        ])
        self._position[:] = LLA2NEU(*self._geodetic, self.lon0, self.lat0, self.alt0)
        # update posture
        self._posture[:] = self.get_property_values([
            Catalog.attitude_roll_rad,
            Catalog.attitude_pitch_rad,
            Catalog.attitude_heading_true_rad,
        ])
        # update velocity
        self._velocity[:] = self.get_property_values([
            Catalog.velocities_v_north_mps,
            Catalog.velocities_v_east_mps,
            Catalog.velocities_v_down_mps,
        ])
        # v_down -> v_up
        self._velocity[2] = -self._velocity[2]

    def reset_fuel_tracking(self, max_fuel_lbs: float, burn_lbs_per_sec: float) -> None:
        self._fuel_enabled = True
        self._fuel_max_lbs = max(float(max_fuel_lbs), 1.0)
        self._fuel_burn_lbs_per_sec = max(float(burn_lbs_per_sec), 0.0)
        self._fuel_lbs = self._fuel_max_lbs

    def get_fuel_norm(self) -> float:
        if not self._fuel_enabled or self._fuel_max_lbs <= 0:
            return 1.0
        return max(0.0, min(1.0, self._fuel_lbs / self._fuel_max_lbs))

    def _consume_fuel(self) -> None:
        if not self._fuel_enabled or not self.is_alive:
            return
        throttle = float(self.get_property_value(Catalog.fcs_throttle_cmd_norm))
        burn = self._fuel_burn_lbs_per_sec * max(throttle, 0.0) * self.dt
        self._fuel_lbs = max(0.0, self._fuel_lbs - burn)
        if self._fuel_lbs <= 0.0:
            self.set_property_value(Catalog.fcs_throttle_cmd_norm, 0.0)

    def get_sim_time(self):
        """ Gets the simulation time from JSBSim, a float. """
        return self.jsbsim_exec.get_sim_time()

    def get_property_values(self, props):
        """Get the values of the specified properties

        :param props: list of Properties

        : return: NamedTupl e with properties name and their values
        """
        return [self.get_property_value(prop) for prop in props]

    def set_property_values(self, props, values):
        """Set the values of the specified properties

        :param props: list of Properties

        :param values: list of float
        """
        if not len(props) == len(values):
            raise ValueError("mismatch between properties and values size")
        for prop, value in zip(props, values):
            self.set_property_value(prop, value)

    def get_property_value(self, prop):
        """Get the value of the specified property from the JSBSim simulation

        :param prop: Property

        :return : float
        """
        if isinstance(prop, Property):
            if prop.access == "R":
                if prop.update:
                    prop.update(self)
            return self.jsbsim_exec.get_property_value(prop.name_jsbsim)
        else:
            raise ValueError(f"prop type unhandled: {type(prop)} ({prop})")

    def set_property_value(self, prop, value):
        """Set the values of the specified property

        :param prop: Property

        :param value: float
        """
        # set value in property bounds
        if isinstance(prop, Property):
            if value < prop.min:
                value = prop.min
            elif value > prop.max:
                value = prop.max

            self.jsbsim_exec.set_property_value(prop.name_jsbsim, value)

            if "W" in prop.access:
                if prop.update:
                    prop.update(self)
        else:
            raise ValueError(f"prop type unhandled: {type(prop)} ({prop})")

    def check_missile_warning(self):
        for missile in self.under_missiles:
            if missile.is_alive:
                return missile
        return None


class MissileSimulator(BaseSimulator):

    INACTIVE = -1
    LAUNCHED = 0
    HIT = 1
    MISS = 2

    @classmethod
    def create(cls, parent: AircraftSimulator, target: AircraftSimulator, uid: str, missile_model: str = "AIM-9L"):
        assert parent.dt == target.dt, "integration timestep must be same!"
        missile = MissileSimulator(uid, parent.color, missile_model, parent.dt)
        missile.launch(parent)
        missile.target(target)
        return missile

    def __init__(self,
                 uid="A0101",
                 color="Red",
                 model="AIM-9L",
                 dt=1 / 12):
        super().__init__(uid, color, dt)
        self.__status = MissileSimulator.INACTIVE
        self.model = model
        self.parent_aircraft = None  # type: AircraftSimulator
        self.target_aircraft = None  # type: AircraftSimulator
        self.render_explosion = False

        # missile parameters (for AIM-9L)
        self._g = 9.81      # gravitational acceleration
        self._t_max = 60    # time limitation of missile life
        self._t_thrust = 3  # time limitation of engine
        self._Isp = 120     # average specific impulse
        self._Length = 2.87
        self._Diameter = 0.127
        self._cD = 0.4      # aerodynamic drag factor
        self._m0 = 84       # mass, unit: kg
        self._dm = 6        # mass loss rate, unit: kg/s
        self._K = 3         # proportionality constant of proportional navigation
        self._nyz_max = 30  # max overload
        self._Rc = 300      # radius of explosion, unit: m
        self._v_min = 150   # minimun velocity, unit: m/s
        self._v_max = 850.0
        self._boost_time_s = 4.0
        self._sustain_time_s = 10.0
        self._boost_accel_mps2 = 85.0
        self._sustain_accel_mps2 = 12.0
        self._best_distance = np.inf
        self._last_progress_t = 0.0
        # Track-strike / demo: close and detonate on target — never miss while target alive.
        self._guaranteed_hit = False
        self._guaranteed_close_speed_mps = 320.0
        self._guaranteed_min_flight_s = 2.0
        self._hit_geodetic = None

    @property
    def is_alive(self):
        """Missile is still flying"""
        return self.__status == MissileSimulator.LAUNCHED

    @property
    def is_success(self):
        """Missile has hit the target"""
        return self.__status == MissileSimulator.HIT

    @property
    def is_done(self):
        """Missile is already exploded"""
        return self.__status == MissileSimulator.HIT \
            or self.__status == MissileSimulator.MISS

    @property
    def Isp(self):
        return self._Isp if self._t < self._t_thrust else 0

    @property
    def K(self):
        """Proportional Guidance Coefficient"""
        # return self._K
        return max(self._K * (self._t_max - self._t) / self._t_max, 0)

    @property
    def S(self):
        """Cross-Sectional area, unit m^2"""
        S0 = np.pi * (self._Diameter / 2)**2
        S0 += np.linalg.norm([np.sin(self._dtheta), np.sin(self._dphi)]) * self._Diameter * self._Length
        return S0

    @property
    def rho(self):
        """Air Density, unit: kg/m^3"""
        # approximate expression
        return 1.225 * np.exp(-self._geodetic[-1] / 9300)
        # exact expression (Reference: https://www.cnblogs.com/pathjh/p/9127352.html)
        rho0, T0, h = 1.225, 288.15, self._geodetic[-1]
        if h <= 11000:  # Troposphere
            T = T0 - 0.0065 * h
            return rho0 * (T / T0)**4.25588
        elif h <= 20000:  # Lower Stratosphere
            T = 216.65
            return 0.36392 * np.exp((11000 - h) / 6341.62)
        else:  # Upper Stratosphere
            T = 216.65 + 0.001 * (h - 20000)
            return 0.088035 * (T / 216.65)**(-35.1632)

    @property
    def target_distance(self) -> float:
        return np.linalg.norm(self.target_aircraft.get_position() - self.get_position())

    def launch(self, parent: AircraftSimulator):
        # inherit kinetic parameters from parent aricraft
        self.parent_aircraft = parent
        self.parent_aircraft.launch_missiles.append(self)
        self._geodetic[:] = parent.get_geodetic()
        self._position[:] = parent.get_position()
        self._velocity[:] = parent.get_velocity()
        self._posture[:] = parent.get_rpy()
        self._posture[0] = 0  # missile's roll remains zero
        self.lon0, self.lat0, self.alt0 = parent.lon0, parent.lat0, parent.alt0
        # init status
        self._t = 0
        self._m = self._m0
        self._dtheta, self._dphi = 0, 0
        self.__status = MissileSimulator.LAUNCHED
        self._distance_pre = np.inf
        self._best_distance = np.inf
        self._last_progress_t = 0.0
        # Brief linger so the same step can still publish HIT geo; then drop from WS.
        self._left_t = 2

    def target(self, target: AircraftSimulator):
        self.target_aircraft = target  # TODO: change target?
        self.target_aircraft.under_missiles.append(self)

    def enable_guaranteed_hit(
        self,
        *,
        close_speed_mps: float = 320.0,
        kill_radius_m: float = 500.0,
        min_flight_s: float = 2.0,
    ) -> None:
        """Force intercept + kill for track-strike (missile owns terminal chase)."""
        self._guaranteed_hit = True
        self._guaranteed_close_speed_mps = max(180.0, float(close_speed_mps))
        self._guaranteed_min_flight_s = max(0.5, float(min_flight_s))
        self._Rc = max(float(self._Rc), float(kill_radius_m), 300.0)
        self._t_max = max(float(self._t_max), 90.0)
        self._v_min = 50.0

    def _sync_pose_from_velocity(self) -> None:
        vel = self.get_velocity()
        speed = float(np.linalg.norm(vel))
        if speed < 1e-6:
            return
        theta = float(np.arcsin(np.clip(vel[2] / speed, -1.0, 1.0)))
        phi = float(np.arctan2(vel[1], vel[0]))
        self._posture[:] = np.array([0.0, theta, phi], dtype=float)

    def _detonate_on_target(self) -> None:
        target = self.target_aircraft
        if target is None:
            self.__status = MissileSimulator.MISS
            return
        try:
            self._position[:] = np.asarray(target.get_position(), dtype=float)
            self._geodetic[:] = np.asarray(target.get_geodetic(), dtype=float)
        except Exception:
            self._geodetic[:] = NEU2LLA(*self.get_position(), self.lon0, self.lat0, self.alt0)
        self._hit_geodetic = [float(v) for v in self._geodetic]
        self.__status = MissileSimulator.HIT
        if getattr(target, "is_alive", False):
            target.shotdown()

    def _run_guaranteed_intercept(self) -> None:
        target = self.target_aircraft
        if target is None or not getattr(target, "is_alive", False):
            self.__status = MissileSimulator.MISS
            return
        target_pos = np.asarray(target.get_position(), dtype=float)
        missile_pos = np.asarray(self.get_position(), dtype=float)
        delta = target_pos - missile_pos
        distance = float(np.linalg.norm(delta))
        # Pace close speed so short-range shots stay visible for a few seconds on the map.
        min_flight = float(getattr(self, "_guaranteed_min_flight_s", 2.0))
        close_speed = float(self._guaranteed_close_speed_mps)
        if distance > 1.0 and self._t < min_flight:
            paced = distance / max(min_flight - self._t, 0.35)
            close_speed = float(np.clip(paced, 160.0, close_speed))
        step_close = close_speed * float(self.dt)
        hit_radius = max(float(self._Rc), 80.0)
        # Hold detonation until min flight time except for point-blank / timeout.
        point_blank = distance <= 40.0
        timed_out = self._t >= min(self._t_max, 30.0)
        flight_ready = self._t >= min_flight or point_blank or timed_out
        if flight_ready and (distance <= hit_radius or distance <= step_close * 1.05 or timed_out):
            self._detonate_on_target()
            return
        direction = delta / max(distance, 1e-6)
        self._velocity[:] = direction * close_speed
        self._position[:] = missile_pos + direction * min(step_close, max(distance - 15.0, 0.0))
        self._geodetic[:] = NEU2LLA(*self.get_position(), self.lon0, self.lat0, self.alt0)
        self._sync_pose_from_velocity()
        if self._t < self._t_thrust:
            self._m = max(1.0, self._m - self.dt * self._dm)

    def run(self):
        # Terminal state is sticky — do not overwrite HIT→MISS after detonation.
        if self.is_done:
            return
        self._t += self.dt
        if self.target_aircraft is None:
            self.__status = MissileSimulator.MISS
            return
        if self._guaranteed_hit:
            self._run_guaranteed_intercept()
            return
        action, distance = self._guidance()
        if distance + 25.0 < float(self._best_distance):
            self._best_distance = float(distance)
            self._last_progress_t = float(self._t)
        self._distance_pre = distance
        if distance < self._Rc and self.target_aircraft.is_alive:
            self.__status = MissileSimulator.HIT
            self.target_aircraft.shotdown()
            try:
                self._hit_geodetic = [float(v) for v in self.target_aircraft.get_geodetic()]
            except Exception:
                self._hit_geodetic = [float(v) for v in self.get_geodetic()]
        elif not self.target_aircraft.is_alive:
            self.__status = MissileSimulator.MISS
        elif self._t > self._t_max:
            self.__status = MissileSimulator.MISS
        else:
            speed = float(np.linalg.norm(self.get_velocity()))
            if speed < self._v_min:
                self.__status = MissileSimulator.MISS
            else:
                no_progress_s = float(self._t) - float(self._last_progress_t)
                motor_burned_out = self._t > float(self._sustain_time_s)
                try:
                    target_speed = float(np.linalg.norm(self.target_aircraft.get_velocity()))
                except Exception:
                    target_speed = 0.0
                cannot_recover = (
                    motor_burned_out
                    and no_progress_s >= 12.0
                    and speed <= target_speed + 20.0
                )
                if cannot_recover:
                    self.__status = MissileSimulator.MISS
                else:
                    self._state_trans(action)

    def log(self):
        if self.is_alive:
            log_msg = super().log()
        elif self.is_done and (not self.render_explosion):
            self.render_explosion = True
            # remove missile model
            log_msg = f"-{self.uid}\n"
            # add explosion
            lon, lat, alt = self.get_geodetic()
            roll, pitch, yaw = self.get_rpy() * 180 / np.pi
            log_msg += f"{self.uid}F,T={lon}|{lat}|{alt}|{roll}|{pitch}|{yaw},"
            log_msg += f"Type=Misc+Explosion,Color={self.color},Radius={self._Rc}"
        else:
            log_msg = None
        return log_msg

    def close(self):
        self.target_aircraft = None

    def _guidance(self):
        """
        Guidance law, proportional navigation
        """
        x_m, y_m, z_m = self.get_position()
        dx_m, dy_m, dz_m = self.get_velocity()
        v_m = np.linalg.norm([dx_m, dy_m, dz_m])
        theta_m = np.arcsin(np.clip(dz_m / v_m, -1.0, 1.0)) if v_m > 1e-6 else 0.0
        x_t, y_t, z_t = self.target_aircraft.get_position()
        dx_t, dy_t, dz_t = self.target_aircraft.get_velocity()
        Rxy = np.linalg.norm([x_m - x_t, y_m - y_t])  # distance from missile to target project to X-Y plane
        Rxyz = np.linalg.norm([x_m - x_t, y_m - y_t, z_t - z_m])  # distance from missile to target
        # PN line-of-sight rates diverge at zero range; terminal hit is decided by _Rc in run().
        _range_eps = 1.0
        if Rxy < _range_eps or Rxyz < _range_eps:
            dbeta = 0.0
            deps = 0.0
        else:
            dbeta = ((dy_t - dy_m) * (x_t - x_m) - (dx_t - dx_m) * (y_t - y_m)) / Rxy**2
            deps = ((dz_t - dz_m) * Rxy**2 - (z_t - z_m) * (
                (x_t - x_m) * (dx_t - dx_m) + (y_t - y_m) * (dy_t - dy_m))) / (Rxyz**2 * Rxy)
        ny = self.K * v_m / self._g * np.cos(theta_m) * dbeta
        nz = self.K * v_m / self._g * deps + np.cos(theta_m)
        return np.clip([ny, nz], -self._nyz_max, self._nyz_max), Rxyz

    def _state_trans(self, action):
        """
        State transition function
        """
        # update position & geodetic
        self._position[:] += self.dt * self.get_velocity()
        self._geodetic[:] = NEU2LLA(*self.get_position(), self.lon0, self.lat0, self.alt0)
        # update velocity & posture
        v = float(np.linalg.norm(self.get_velocity()))
        theta, phi = self.get_rpy()[1:]
        D = 0.5 * self._cD * self.S * self.rho * v**2
        drag_accel = D / max(float(self._m), 1.0)

        boost_s = float(getattr(self, "_boost_time_s", self._t_thrust))
        sustain_s = float(getattr(self, "_sustain_time_s", max(boost_s, 10.0)))
        if self._t <= boost_s:
            propulsive_accel = float(getattr(self, "_boost_accel_mps2", 85.0))
        elif self._t <= sustain_s:
            propulsive_accel = float(getattr(self, "_sustain_accel_mps2", 12.0))
        else:
            propulsive_accel = 0.0

        ny, nz = action
        dv = propulsive_accel - drag_accel - self._g * np.sin(theta)
        self._dphi = self._g / max(v, 1.0) * (ny / max(np.cos(theta), 1e-3))
        self._dtheta = self._g / max(v, 1.0) * (nz - np.cos(theta))

        v_max = float(getattr(self, "_v_max", 850.0))
        v = float(np.clip(v + self.dt * dv, 0.0, v_max))
        phi += self.dt * self._dphi
        theta += self.dt * self._dtheta
        self._velocity[:] = np.array([
            v * np.cos(theta) * np.cos(phi),
            v * np.cos(theta) * np.sin(phi),
            v * np.sin(theta)
        ])
        self._posture[:] = np.array([0, theta, phi])
        # update mass during boost
        if self._t < boost_s:
            self._m = self._m - self.dt * self._dm
