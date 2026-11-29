"""Procedural motifs shared by the cloth color and material masks."""
import math

from PIL import ImageDraw

Ink = tuple[int, int, int, int] | int


def draw_star(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r_out: float,
    r_in: float,
    points: int,
    fill: Ink,
) -> None:
    coords: list[tuple[float, float]] = []
    for i in range(points * 2):
        th = -math.pi / 2 + math.pi * i / points
        r = r_out if i % 2 == 0 else r_in
        coords.append((cx + r * math.cos(th), cy + r * math.sin(th)))
    draw.polygon(coords, fill=fill)


def paint_embroidered_border(
    draw: ImageDraw.ImageDraw,
    band: tuple[int, int, int],
    thread: Ink,
    highlight: Ink,
    *,
    repeat_px: int = 64,
) -> None:
    """Draw linked arches and star finials along a horizontal atlas band."""
    left, top, right = band
    scale = repeat_px / 64
    for x in range(left, right + 1, repeat_px):
        def points(motif):
            return [(x + dx * scale, top + dy * scale) for dx, dy in motif]

        draw.line(points(((-32, 140), (0, 16), (32, 140))), fill=thread, width=max(1, round(5 * scale)))
        draw.line(points(((-19, 126), (0, 57), (19, 126))), fill=highlight, width=max(1, round(3 * scale)))
        draw_star(draw, x, top, 14 * scale, 4 * scale, 4, highlight)
