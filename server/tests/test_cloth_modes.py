import numpy as np

from app.engine.cloth_modes import fit_cloth_modes


def test_signed_modes_reconstruct_each_vertex_within_tolerance():
    rng = np.random.default_rng(42)
    displacements = rng.normal(size=(3, 21, 3)) * .008
    curves = rng.normal(size=(57, 3))
    samples = rng.normal(size=(21, 3)) + np.einsum("fm,mvc->fvc", curves, displacements)
    mean, modes, weights, error = fit_cloth_modes(samples, .0005)
    reconstructed = mean + np.einsum("mf,mvc->fvc", weights, modes)
    assert len(modes) == 3
    assert np.max(np.abs(weights)) <= 1
    assert np.linalg.norm(samples - reconstructed, axis=2).max() < .0005
    assert error < .0005


def test_constant_panel_requires_only_basis():
    _, modes, curves, error = fit_cloth_modes(np.ones((2, 4, 3)), .0005)
    assert not modes and not curves and error == 0
