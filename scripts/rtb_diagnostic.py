"""One-off RTB diagnostic — distance to departure after objectives met."""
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
    coord = env._cluster_coordinator
    dep = coord._departure_points

    rtb_start = None
    samples = []
    info = {}
    for step in range(1, 3501):
        runner.step(1)
        info = runner._last_info or {}
        phase = getattr(env, "_cluster_phase", "")
        if info.get("cluster_objectives_met_step") and rtb_start is None:
            rtb_start = step
        if phase == "rtb" and (step % 50 == 0 or (rtb_start and step - rtb_start < 5)):
            dists = {}
            for uid in ("A0100", "A0200", "A0300"):
                a = env.agents[uid]
                p = a.get_position()
                d = dep[str(uid)]
                dists[uid] = round(float(np.linalg.norm(p[:2] - d[:2])), 1)
            samples.append((step, info.get("cluster_rtb_progress", 0), dists))
        if runner.is_mission_finished():
            print("MISSION_COMPLETE at", step, "rtb_progress", info.get("cluster_rtb_progress"))
            break

    print("objectives_met_step", info.get("cluster_objectives_met_step"))
    print("rtb_start approx", rtb_start)
    for s in samples[:8]:
        print("early", s)
    for s in samples[-6:]:
        print("late", s)
    if not runner.is_mission_finished():
        print("NOT FINISHED after 3500 steps, rtb_progress", info.get("cluster_rtb_progress"))
        for uid in ("A0100", "A0200", "A0300"):
            a = env.agents[uid]
            p = a.get_position()
            d = dep[str(uid)]
            print(
                uid,
                "alive",
                a.is_alive,
                "dist",
                round(float(np.linalg.norm(p[:2] - d[:2])), 1),
                "alt",
                round(p[2], 1),
                "task",
                getattr(a, "assigned_task", None),
            )


if __name__ == "__main__":
    main()
