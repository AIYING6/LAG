"""Beta shooting prior for multi-agent hierarchical shoot tasks."""

from typing import Optional, Tuple


def infer_team_size(obs_dim: int, extra_obs_dim: int = 0) -> int:
    """Infer team size from obs width (ego + relative slots * 6 + optional extras)."""
    relative_slots = (obs_dim - 9 - extra_obs_dim) // 6
    if relative_slots < 3:
        return 1
    # relative slots = (team - 1) partners + team enemies + 1 missile block
    return max(1, (relative_slots - 1 + 1) // 2)


def compute_shoot_prior(
    obs,
    team_size: Optional[int] = None,
    extra_obs_dim: int = 0,
) -> Tuple["torch.Tensor", "torch.Tensor"]:
    """Return Beta prior (alpha0, beta0) from nearest-enemy AO / range in team obs."""
    import torch

    from .utils import check

    obs = check(obs).to(dtype=torch.float32)
    batch_size = obs.shape[0]
    obs_dim = obs.shape[1]
    if team_size is None or team_size <= 0:
        team_size = infer_team_size(obs_dim, extra_obs_dim=extra_obs_dim)

    num_partners = max(0, team_size - 1)
    device = obs.device
    dtype = obs.dtype

    alpha0 = torch.full((batch_size, 1), 3.0, device=device, dtype=dtype)
    beta0 = torch.full((batch_size, 1), 10.0, device=device, dtype=dtype)

    min_r = torch.full((batch_size,), float("inf"), device=device, dtype=dtype)
    best_ao = torch.zeros(batch_size, device=device, dtype=dtype)

    for enemy_idx in range(team_size):
        block_offset = 8 + (num_partners + enemy_idx) * 6
        ao = obs[:, block_offset + 3]
        distance_norm = obs[:, block_offset + 5]
        valid = distance_norm > 1e-4
        closer = valid & (distance_norm < min_r)
        min_r = torch.where(closer, distance_norm, min_r)
        best_ao = torch.where(closer, ao, best_ao)

    distance_m = min_r * 10000.0
    attack_angle = torch.rad2deg(torch.abs(best_ao))

    alpha0 = alpha0.clone()
    beta0 = beta0.clone()
    alpha0[distance_m <= 12000] = 6.0
    alpha0[distance_m <= 8000] = 10.0
    beta0[attack_angle <= 45] = 6.0
    beta0[attack_angle <= 22.5] = 3.0
    return alpha0, beta0
