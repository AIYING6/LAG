from .termination_condition_base import BaseTerminationCondition


class SafeReturn(BaseTerminationCondition):
    """
    SafeReturn.
    End up the simulation if:
        - the current aircraft has been shot down.
        - all the enemy-aircrafts has been destroyed while current aircraft is not under attack.
    """

    def __init__(self, config):
        super().__init__(config)

    def get_termination(self, task, env, agent_id, info={}):
        """
        Return whether the episode should terminate.

        End up the simulation if:
            - the current aircraft has been shot down.
            - all the enemy-aircrafts has been destroyed while current aircraft is not under attack.

        Args:
            task: task instance
            env: environment instance

        Returns:
            (tuple): (done, success, info)
        """
        # the current aircraft has crashed
        if env.agents[agent_id].is_shotdown:
            self.log_once(
                f'{agent_id}:shotdown',
                f'{agent_id} has been shot down! Total Steps={env.current_step}',
            )
            return True, False, info

        elif env.agents[agent_id].is_crash:
            self.log_once(
                f'{agent_id}:crash',
                f'{agent_id} has crashed! Total Steps={env.current_step}',
            )
            return True, False, info

        # All enemies destroyed while not under attack.
        # Empty enemies (red-only / no-opfor missions) must NOT count as mission complete:
        # Python's all([]) is True, which previously terminated avoidance/search instantly.
        else:
            enemies = list(env.agents[agent_id].enemies or [])
            under_missiles = list(env.agents[agent_id].under_missiles or [])
            if (
                enemies
                and all(not enemy.is_alive for enemy in enemies)
                and all(not missile.is_alive for missile in under_missiles)
            ):
                self.log_once(
                    f'{agent_id}:mission_complete',
                    f'{agent_id} mission completed! Total Steps={env.current_step}',
                )
                return True, True, info
            return False, False, info
