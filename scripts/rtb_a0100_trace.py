"""Trace A0100 during RTB."""
import math
import numpy as np
from clustercontrol.clustercontrol.session import SessionRunner
from clustercontrol.clustercontrol.overlay import DEFAULT_SEARCH_OPERATIONAL_BBOX, default_search_overlay
from envs.JSBSim.search_mission.baseline_red_backend import BaselineRedBackend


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
    env = runner._env
    dep = env._cluster_coordinator._departure_points
    backend = BaselineRedBackend(env)
    uid = "A0100"
    for step in range(1, 3200):
        runner.step(1)
        if getattr(env, "_cluster_phase", "") != "rtb" or step % 200 != 0:
            continue
        a = env.agents[uid]
        p = a.get_position()
        d = dep[uid]
        dist = float(np.linalg.norm(p[:2] - d[:2]))
        act = backend.compute(env, a)
        from envs.JSBSim.core.catalog import Catalog as c

        hdg = math.degrees(float(a.get_property_value(c.attitude_heading_true_rad)))
        print(f"step {step} dist={dist:.0f} hdg={hdg:.0f} act={act} pos={np.round(p[:2],0)}")


if __name__ == "__main__":
    main()
