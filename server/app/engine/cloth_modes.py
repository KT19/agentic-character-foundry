"""Compact sampled panel deformation into spatial modes with a measured surface error."""
import numpy as np


def fit_cloth_modes(samples, tolerance_m: float):
    coords = np.asarray(samples, dtype=np.float32)
    if coords.ndim != 3 or coords.shape[2] != 3 or not len(coords) or tolerance_m <= 0:
        raise ValueError("Expected frame-by-vertex XYZ samples and a positive tolerance.")
    mean = coords.mean(axis=0, dtype=np.float64).astype(np.float32)
    residual = (coords - mean).reshape(len(coords), -1)
    # The temporal Gram matrix is small even for dense panel surfaces.
    basis = np.linalg.eigh(residual @ residual.T)[1][:, ::-1]
    modes, curves = [], []
    error = float(np.linalg.norm(residual.reshape(coords.shape), axis=2).max())
    for column in basis.T:
        if error <= tolerance_m:
            break
        mode = column @ residual
        amplitude = np.abs(column).max()
        modes.append((mode * amplitude).reshape(mean.shape))
        curves.append(column / amplitude)
        residual -= column[:, None] * mode
        error = float(np.linalg.norm(residual.reshape(coords.shape), axis=2).max())
    return mean, modes, curves, error
