"""Print departure vs position at RTB transition."""
import math
import numpy as np
from clustercontrol.clustercontrol.session import SessionRunner
from clustercontrol.clustercontrol.overlay import DEFAULT_SEARCH_OPERATIONAL_BBOX, default_search_overlay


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

    for step in range(1, 1200):
        runner.step(1)
        if getattr(env, "_cluster_phase", "") != "rtb":
            continue
        for uid in ("A0100", "A0200", "A0300"):
            a = env.agents[uid]
            p = np.asarray(a.get_position(), dtype=float)
            d = np.asarray(dep[str(uid)], dtype=float)
            wp = np.asarray(a.mission_waypoint, dtype=float)
            delta = d - p
            _r, _p, yaw = a.get_rpy()
            brg = math.degrees(math.atan2(delta[1], delta[0]))
            print(
                uid,
                "step",
                step,
                "pos",
                np.round(p, 1),
                "dep",
                np.round(d, 1),
                "wp",
                np.round(wp, 1),
                "dist",
                round(float(np.linalg.norm(delta[:2])), 1),
                "yaw_deg",
                round(math.degrees(yaw), 1),
                "brg_deg",
                round(brg, 1),
            )
        break


if __name__ == "__main__":
    main()
