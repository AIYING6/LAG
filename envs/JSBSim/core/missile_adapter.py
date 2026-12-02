from typing import TYPE_CHECKING

from ..core.simulatior import MissileSimulator, AircraftSimulator

if TYPE_CHECKING:
    from ..system_configs.missile_config import MissileConfig


def apply_missile_config(missile: MissileSimulator, config: "MissileConfig") -> None:
    """Apply system_configs missile parameters to a legacy MissileSimulator."""
    # Guaranteed-hit chase owns terminal _Rc/_t_max; do not clobber them each update.
    if bool(getattr(missile, "_guaranteed_hit", False)):
        missile._nyz_max = float(config.max_overload)
        missile.model = config.model
        return
    missile._t_max = float(config.flight_time)
    missile._Rc = float(config.kill_radius)
    missile._nyz_max = float(config.max_overload)
    missile._m0 = float(getattr(config, "mass", missile._m0))
    missile._v_max = float(getattr(config, "max_speed", getattr(missile, "_v_max", 850.0)))
    missile._v_min = float(getattr(config, "min_speed", getattr(missile, "_v_min", 100.0)))
    missile._boost_time_s = float(getattr(config, "boost_time_s", getattr(missile, "_boost_time_s", 4.0)))
    missile._sustain_time_s = float(
        getattr(config, "sustain_time_s", getattr(missile, "_sustain_time_s", 10.0))
    )
    missile._boost_accel_mps2 = float(
        getattr(config, "boost_accel_mps2", getattr(missile, "_boost_accel_mps2", 85.0))
    )
    missile._sustain_accel_mps2 = float(
        getattr(config, "sustain_accel_mps2", getattr(missile, "_sustain_accel_mps2", 12.0))
    )
    # Keep legacy thrust window aligned with boost phase for mass loss.
    missile._t_thrust = float(missile._boost_time_s)
    missile.model = config.model


def create_missile(
    parent: AircraftSimulator,
    target: AircraftSimulator,
    uid: str,
    config: "MissileConfig",
) -> MissileSimulator:
    """Create a missile through the adapter so config is the single source of truth."""
    missile = MissileSimulator.create(
        parent=parent,
        target=target,
        uid=uid,
        missile_model=config.model,
    )
    apply_missile_config(missile, config)
    return missile
