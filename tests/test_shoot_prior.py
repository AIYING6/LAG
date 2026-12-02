import numpy as np

from algorithms.utils.shoot_prior import infer_team_size


def test_infer_team_size_5v5():
    assert infer_team_size(69) == 5


def test_compute_shoot_prior_nearest_enemy():
    import torch

    from algorithms.utils.shoot_prior import compute_shoot_prior

    obs = np.zeros((2, 69), dtype=np.float32)
    obs[0, 35] = 0.5
    obs[0, 37] = 0.8
    obs[1, 35] = 0.2
    obs[1, 37] = 0.4

    alpha0, beta0 = compute_shoot_prior(torch.from_numpy(obs), team_size=5)
    assert alpha0.shape == (2, 1)
    assert beta0.shape == (2, 1)
    assert float(alpha0[0]) == 6.0
    assert float(alpha0[1]) == 10.0
