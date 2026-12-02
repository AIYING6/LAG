"""Min distance to departure during RTB phase."""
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
    mins = {uid: 1e9 for uid in ("A0100", "A0200", "A0300")}
    rtb_step = None
    for step in range(1, 4001):
        runner.step(1)
        if getattr(env, "_cluster_phase", "") == "rtb" and rtb_step is None:
            rtb_step = step
        if getattr(env, "_cluster_phase", "") != "rtb":
            continue
        for uid in mins:
            p = env.agents[uid].get_position()
            d = dep[str(uid)]
            dist = float(np.linalg.norm(p[:2] - d[:2]))
            mins[uid] = min(mins[uid], dist)
        if runner.is_mission_finished():
            print("MISSION_COMPLETE", step, runner._last_info.get("cluster_rtb_progress"))
            break
    print("rtb_step", rtb_step, "mins", {k: round(v, 1) for k, v in mins.items()})
    print("final progress", runner._last_info.get("cluster_rtb_progress"))


if __name__ == "__main__":
    main()
