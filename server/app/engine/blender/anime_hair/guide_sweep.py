"""Swept guide curves for layered hairstyles."""
import math
from collections.abc import Iterator
from dataclasses import dataclass

from .ribbon import HairStrandSpec


@dataclass(frozen=True)
class SweptHairLayer:
    name: str
    positions: tuple[float, ...]
    length_m: float
    depth_m: float
    width_scale: float
    thickness_m: float
    wave_m: float
    flare: float
    span_deg: float
    phase: float
    profile: str
    subdivisions: int = 1
    shoulder_setback_m: float = 0.045


def sweep_hair_layer(
    layer: SweptHairLayer, center_z: float, radii: tuple[float, float, float], *, wave_scale: float,
) -> Iterator[HairStrandSpec]:
    """Generate a symmetric set of tapered guides from authored angular stations."""
    rx, ry, rz = radii
    cz, ws = center_z, wave_scale
    for i, u in enumerate(layer.positions):
        sign = math.copysign(1.0, u)
        magnitude = abs(u)
        angle = u * math.radians(layer.span_deg)
        mirrored = min(i, len(layer.positions) - 1 - i)
        length = layer.length_m - 0.14 * u * u + 0.031 * math.sin(mirrored * 2.1 + layer.phase)
        phase = magnitude * 2.1
        points, widths, thicknesses, twists = [], [], [], []
        for station in range(11):
            # Use shorter edges near the crown, where a straight chord can
            # cut through the scalp even when both guide samples clear it.
            t = (station / 10) ** 1.35
            z = cz + rz * .92 - t * length
            fall = (cz + rz * .92 - z) / .60
            crown = math.sin(min(1.0, fall * 3.6) * math.pi * 0.5)
            shoulder = max(0.0, min(1.0, (cz - z - .020) / .170))
            shoulder = shoulder * shoulder * (3 - 2 * shoulder)
            wave = layer.wave_m * ws
            flare = .28 + .86 * crown + layer.flare * (.76 + .16 * ws) * t**1.45
            x = rx * flare * math.sin(angle) + sign * magnitude * wave * .55 * fall * math.sin(fall * 6 + phase)
            y = (layer.depth_m + ry * (.26 + .95 * crown) * math.cos(angle) + .024 * fall
                 + wave * fall * math.sin(fall * 6.9 + phase)
                 + shoulder * (.024 + layer.shoulder_setback_m * u * u))
            root = .25 + .75 * min(1.0, t / .16)
            points.append((x, y, z))
            widths.append(max(.0014, (.025 + .017 * math.sin(t * 2.9)) * layer.width_scale
                              * root * (1 - .95 * t**2.6)))
            thicknesses.append(max(.00055, layer.thickness_m * root * (1 - .92 * t**2.4)))
            twists.append(sign * 12 * ws * t * math.sin(t * 4.4 + phase))
        yield HairStrandSpec(
            f"{layer.name}_{i:02d}", points, widths, thicknesses, twists,
            cup_depth=.50, drape=True, profile=layer.profile,
            subdiv_levels=layer.subdivisions, curve_samples=20,
        )
