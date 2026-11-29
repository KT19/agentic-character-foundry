"""Numerical integration for a damped spring driven by sampled acceleration."""

import math
from collections.abc import Sequence


def spring_displacements(
    accelerations: Sequence[float], dt: float, *, mass: float, stiffness: float, damping_ratio: float,
) -> list[float]:
    """Return displacement at each sample, starting at rest and using SI units."""
    if not all(math.isfinite(value) and value > 0 for value in (dt, mass, stiffness)):
        raise ValueError("Spring time step, mass and stiffness must be finite and positive.")
    if not math.isfinite(damping_ratio) or damping_ratio < 0:
        raise ValueError("Spring damping ratio must be finite and nonnegative.")
    if not accelerations:
        return []
    rate = math.sqrt(stiffness / mass)
    drag = 2 * damping_ratio * rate
    steps = max(4, math.ceil(dt * (rate + drag) / .18))
    step_dt = dt / steps
    position = velocity = 0.0
    trace = [position]
    for start, end in zip(accelerations, accelerations[1:]):
        for i in range(steps):
            acceleration = start + (end - start) * ((i + .5) / steps)
            velocity += (acceleration - drag * velocity - rate**2 * position) * step_dt
            position += velocity * step_dt
        trace.append(position)
    return trace


def tether_bow_height(chord_m: float, length_m: float, stations: Sequence[float]) -> float:
    """Fit a sampled bow perpendicular to its chord, preserving centerline length."""
    if chord_m >= length_m:
        return 0.0
    spacing = chord_m / (len(stations) - 1)
    deltas = [b - a for a, b in zip(stations, stations[1:])]
    low, high = 0.0, length_m
    for _ in range(22):
        middle = (low + high) / 2
        arc = sum(math.hypot(spacing, middle * delta) for delta in deltas)
        if arc < length_m:
            low = middle
        else:
            high = middle
    return (low + high) / 2
