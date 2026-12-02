"""One-off diagnostic: why rotary aircraft crash during cluster search."""
from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from clustercontrol.clustercontrol.overlay import DEFAULT_SEARCH_OPERATIONAL_BBOX, default_search_overlay
from clustercontrol.clustercontrol.session import SessionRunner
from envs.JSBSim.core.catalog import Catalog as c


def main() -> None:
    overlay = default_search_overlay(red_count=3, blue_count=2)
    overlay["operational_bbox"] = dict(DEFAULT_SEARCH_OPERATIONAL_BBOX)
    runner = SessionRunner(
        "3v3/NoWeapon/ClusterSearchUAV",
        preset="search",
        decision_mode="software_closed",
        session_overlay=overlay,
        seed=0,
    )
    runner.start()
    combat = runner._env.system_configs.get_combat()
    alt_limit = float(getattr(combat, "altitude_limit", 150))
    ax_lim = float(getattr(combat, "acceleration_limit_x", 6))
    print(f"altitude_limit={alt_limit} acc_limit={ax_lim}")

    for step in range(1, 121):
        runner.step(1)
        env = runner._env
        for uid in ("A0200", "A0300", "B0200"):
            ag = env.agents[uid]
            alt = float(ag.get_property_value(c.position_h_sl_m))
            if not ag.is_alive and not getattr(ag, "_diag_logged", False):
                ag._diag_logged = True
                extreme = bool(ag.get_property_value(c.detect_extreme_state))
                ax = float(ag.get_property_value(c.accelerations_n_pilot_x_norm))
                ay = float(ag.get_property_value(c.accelerations_n_pilot_y_norm))
                az = float(ag.get_property_value(c.accelerations_n_pilot_z_norm))
                overload = (
                    math.fabs(ax) > ax_lim
                    or math.fabs(ay) > ax_lim
                    or math.fabs(az + 1) > ax_lim
                )
                wp = getattr(ag, "mission_waypoint", None)
                task = getattr(ag, "assigned_task", None)
                print(
                    f"DEATH {uid} step={step} alt={alt:.1f}m "
                    f"extreme={extreme} overload={overload} "
                    f"acc=({ax:.2f},{ay:.2f},{az:.2f}) task={task} wp={wp is not None}"
                )


if __name__ == "__main__":
    main()
