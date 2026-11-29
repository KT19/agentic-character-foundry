"""Numerical contracts of the common motion engine, without Blender."""

import math

import pytest

from app.engine.motion_timing import hop_phases, ramped_travel, smoothstep, spin_phases, swing_phases
from app.engine.secondary_motion import spring_displacements, tether_bow_height


def test_smoothstep_clamps_and_eases() -> None:
    assert [smoothstep(t) for t in (-1, 0, .5, 1, 2)] == [0, 0, .5, 1, 1]
    assert 0 < smoothstep(.01) < .01
    assert .99 < smoothstep(.99) < 1


@pytest.mark.parametrize("frames,ramp", [(60, 10), (5, 10), (2, 10), (8, 0)])
def test_travel_accelerates_and_brakes_symmetrically(frames: int, ramp: int) -> None:
    path = [ramped_travel(frame, frames, speed=.1, ramp=ramp) for frame in range(frames)]
    effective_ramp = min(ramp, (frames - 1) // 2)
    assert path[0] == 0
    assert path[-1] == pytest.approx(.1 * (frames - 1 - effective_ramp))
    speeds = [b - a for a, b in zip(path, path[1:])]
    assert all(0 < speed <= .1 + 1e-10 for speed in speeds)
    assert speeds == pytest.approx(speeds[::-1])
    if effective_ramp:
        assert speeds[0] < max(speeds)


def test_hop_separates_crouch_and_flight() -> None:
    def pose(frame: int) -> tuple[float, float]:
        return hop_phases(frame, takeoff=5, landing=13, end=17)

    assert pose(1) == (0.0, 0.0)
    assert pose(3) == (1.0, 0.0)
    assert pose(5) == pytest.approx((0.0, 0.0))
    assert pose(9) == (0.0, 1.0)
    assert pose(13) == (0.0, 0.0)
    assert pose(15) == (1.0, 0.0)
    assert pose(17) == pytest.approx((0.0, 0.0))


def test_timing_rejects_invalid_frames() -> None:
    with pytest.raises(ValueError, match="in-range"):
        ramped_travel(60, 60, speed=.1)
    with pytest.raises(ValueError, match="takeoff"):
        hop_phases(1, takeoff=1, landing=13, end=17)
    with pytest.raises(ValueError, match="windup"):
        swing_phases(1, windup=1, strike=20, follow=30, end=48)


def test_swing_phases_separate_windup_lunge_and_recovery() -> None:
    def pose(frame: int) -> tuple[float, float, float]:
        return swing_phases(frame, windup=13, strike=24, follow=33, end=48)

    assert pose(1) == (0.0, 0.0, 0.0)
    assert pose(13) == pytest.approx((1.0, 0.0, 0.0))
    assert pose(24) == pytest.approx((0.0, 1.0, 0.0))
    assert pose(33) == pytest.approx((0.0, 1.0, 0.0))
    assert pose(48) == pytest.approx((0.0, 0.0, 1.0))


def test_spin_phases_accelerate_stop_and_hold_settle_tail() -> None:
    def pose(frame: int) -> tuple[float, float, float]:
        return spin_phases(frame, pushoff=12, stop=66, end=96)

    assert pose(1)[1] == 0.0
    assert pose(12)[1] == 0.0
    mid_progress = pose(39)[1]
    assert 0.5 < mid_progress < 1.0  # Fast push-off reaches >50% by midpoint
    assert pose(66)[1] == 1.0
    assert pose(80)[1] == 1.0  # Holds at final angle during cloth settle tail
    assert pose(96) == pytest.approx((0.0, 1.0, 0.0))


def test_spring_responds_to_an_impulse_and_settles() -> None:
    def trace(values: list[float]) -> list[float]:
        return spring_displacements(values, 1 / 24, mass=.06, stiffness=8, damping_ratio=.55)

    assert trace([0.0] * 30) == [0.0] * 30
    pulse = [0.0, 8.0, 8.0] + [0.0] * 70
    response = trace(pulse)
    assert len(response) == len(pulse)
    assert response[0] == 0
    assert max(response) > .015
    assert abs(response[-1]) < 1e-7
    assert trace([-value for value in pulse]) == pytest.approx([-value for value in response])


def test_spring_constant_input_reaches_analytical_equilibrium() -> None:
    trace = spring_displacements([4.0] * 240, 1 / 48, mass=.10, stiffness=12, damping_ratio=1)
    assert trace[-1] == pytest.approx(.10 * 4 / 12)
    with pytest.raises(ValueError, match="positive"):
        spring_displacements([0.0], 0, mass=.10, stiffness=12, damping_ratio=1)


def test_tether_increasing_slack_preserves_centerline_length() -> None:
    stations = [math.sin(math.pi * i / 12) for i in range(13)]
    length = .061
    heights = [tether_bow_height(chord, length, stations) for chord in (.061, .058, .046)]
    assert 0 == heights[0] < heights[1] < heights[2]
    for chord, height in zip((.061, .058, .046), heights, strict=True):
        measured = sum(math.hypot(chord / 12, height * (b - a)) for a, b in zip(stations, stations[1:]))
        assert measured == pytest.approx(length, abs=1e-7)
