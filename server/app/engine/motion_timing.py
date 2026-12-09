"""Frame timing and envelopes shared by motion builders."""

import math

ASSEMBLY_FPS = 24


def smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def smootherstep(t: float) -> float:
    """C2-continuous quintic ease with zero velocity and acceleration at both endpoints."""
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def ramped_travel(offset: float, frames: int, speed: float, ramp: int = 10) -> float:
    """Integrate symmetric acceleration and braking at a zero-based frame offset."""
    if not 0 <= offset < frames or ramp < 0:
        raise ValueError("Travel requires an in-range frame offset and a nonnegative ramp.")
    end = frames - 1
    ramp = min(ramp, end // 2)
    if ramp == 0:
        return speed * offset
    if offset < ramp:
        return speed * offset**2 / (2 * ramp)
    if offset > end - ramp:
        return speed * (end - ramp) - speed * (end - offset)**2 / (2 * ramp)
    return speed * (offset - ramp / 2)


def hop_phases(frame: int, *, takeoff: int, landing: int, end: int) -> tuple[float, float]:
    """Return crouch and flight weights at a one-based frame."""
    if not (1 < takeoff < landing < end and 1 <= frame <= end):
        raise ValueError("Hop requires 1 < takeoff < landing < end and a frame within the clip.")
    if frame <= takeoff:
        crouch = math.sin(math.pi * (frame - 1) / (takeoff - 1)) ** 1.3
    elif frame >= landing:
        crouch = math.sin(math.pi * (frame - landing) / (end - landing)) ** 1.2
    else:
        crouch = 0.0
    t = (frame - takeoff) / (landing - takeoff)
    rise = 4 * t * (1 - t) if takeoff < frame < landing else 0.0
    return crouch, rise


def swing_phases(
    frame: int, *, windup: int, strike: int, follow: int, end: int,
) -> tuple[float, float, float]:
    """Return (windup, lunge, recover) weights at a one-based frame for a weapon or staff swing."""
    if not (1 < windup < strike < follow < end and 1 <= frame <= end):
        raise ValueError("Swing requires 1 < windup < strike < follow < end and a frame within the clip.")
    load = smoothstep((frame - 1) / (windup - 1)) * (1.0 - smoothstep((frame - windup) / (strike - windup)))
    transfer = smoothstep((frame - windup) / (strike - windup))
    recover = smoothstep((frame - follow) / (end - follow))
    lunge = transfer * (1.0 - recover)
    return load, lunge, recover


def spin_phases(
    frame: int, *, pushoff: int, stop: int, end: int,
) -> tuple[float, float, float]:
    """Return (prep, spin_progress, active) weights for an in-place pirouette with settle tail.

    - ``prep`` peaks before ``pushoff`` (crouch/push-off anticipation).
    - ``spin_progress`` rises from 0 at ``pushoff`` to 1 at ``stop`` with fast push-off and gentle deceleration,
      then holds at 1 through ``end`` so cloth and secondary attachments settle naturally.
    - ``active`` is 1 during the spin and eases back to 0 as the foot lands.
    """
    if not (1 < pushoff < stop < end and 1 <= frame <= end):
        raise ValueError("Spin requires 1 < pushoff < stop < end and a frame within the clip.")
    prep = smootherstep((frame - 1) / (pushoff - 1)) * (1.0 - smootherstep((frame - pushoff) / 7))
    if frame <= pushoff:
        progress = 0.0
    elif frame >= stop:
        progress = 1.0
    else:
        raw = (frame - pushoff) / (stop - pushoff)
        # Fast push-off acceleration, smooth frictional deceleration into full stop.
        progress = smootherstep(raw ** 0.72)
    spin_in = smootherstep((frame - (pushoff - 2)) / 8)
    spin_out = 1.0 - smootherstep((frame - (stop - 20)) / 20)
    active = spin_in * spin_out
    return prep, progress, active
