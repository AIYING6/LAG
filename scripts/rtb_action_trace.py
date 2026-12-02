"""RTB action trace via GuidanceRedBackend."""
import math
import numpy as np
from clustercontrol.clustercontrol.session import SessionRunner
from clustercontrol.clustercontrol.overlay import DEFAULT_SEARCH_OPERATIONAL_BBOX, default_search_overlay
from envs.JSBSim.search_mission.red_actuator import GuidanceRedBackend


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
    backend = GuidanceRedBackend()

    for step in range(1, 1661):
        runner.step(1)
        phase = getattr(env, "_cluster_phase", "")
        if phase != "rtb" or step < 1575 or step > 1660 or step % 10 != 0:
            continue
        uid = "A0100"
        a = env.agents[uid]
        p = a.get_position()
        d = dep[str(uid)]
        dist = float(np.linalg.norm(p[:2] - d[:2]))
        act = backend.compute(env, a)
        _r, _p, yaw = a.get_rpy()
        vel = a.get_velocity()
        print(
            f"step {step} dist={dist:.0f} task={a.assigned_task} phase={phase} "
            f"yaw={math.degrees(yaw):.0f} spd={np.linalg.norm(vel[:2]):.0f} "
            f"act={act} alt={p[2]:.0f}"
        )


if __name__ == "__main__":
    main()
