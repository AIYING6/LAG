from .termination_condition_base import BaseTerminationCondition


class FuelExhausted(BaseTerminationCondition):
    """Terminate when normalized fuel drops below threshold."""

    def __init__(self, config):
        super().__init__(config)
        self.fuel_threshold = float(getattr(config, "fuel_threshold", 0.05))

    def get_termination(self, task, env, agent_id, info={}):
        agent = env.agents[agent_id]
        fuel_norm = float(agent.get_fuel_norm()) if hasattr(agent, "get_fuel_norm") else 1.0
        done = fuel_norm <= self.fuel_threshold
        if done:
            self.log_once(
                f"{agent_id}:fuel_exhausted",
                f"{agent_id} fuel exhausted (fuel={fuel_norm:.2%}, "
                f"threshold={self.fuel_threshold:.2%}). Total Steps={env.current_step}",
            )
            info = dict(info) if info else {}
            info["termination_reason"] = "fuel_exhausted"
            info["fuel_level"] = fuel_norm
        return done, False, info
