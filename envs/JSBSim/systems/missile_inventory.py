"""Single source of truth for per-agent missile remaining count."""


def get_remaining_missiles(env, agent_uid: str, agent=None) -> int:
    """Resolve remaining missiles from WeaponSystem when available."""
    if hasattr(env, "_weapon_system"):
        return int(env._weapon_system.get_remaining_count(agent_uid))
    if agent is None and hasattr(env, "agents"):
        agent = env.agents.get(agent_uid)
    if agent is not None:
        return int(getattr(agent, "num_left_missiles", getattr(agent, "num_missiles", 0)))
    return 0
