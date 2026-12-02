import logging
from abc import ABC, abstractmethod


class BaseTerminationCondition(ABC):
    """
    Base TerminationCondition class
    Condition-specific get_termination method is implemented in subclasses
    """

    def __init__(self, config):
        self.config = config
        self._logged_keys = set()

    def reset(self):
        """Clear once-per-episode log markers (called from task.reset)."""
        self._logged_keys.clear()

    @abstractmethod
    def get_termination(self, task, env, agent_id, info={}):
        """
        Return whether the episode should terminate.
        Overwritten by subclasses.

        Args:
            task: task instance
            env: environment instance

        Returns:
            (tuple): (done, success, info)
        """
        raise NotImplementedError

    def log(self, msg, level=logging.DEBUG):
        logging.log(level, msg)

    def log_once(self, key, msg, level=logging.DEBUG):
        """Emit a termination log at most once per key until reset()."""
        if key in self._logged_keys:
            return
        self._logged_keys.add(key)
        self.log(msg, level=level)
