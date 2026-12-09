"""Bake Thorgrim's 2K outfit PBR atlas plus custom high-detail Dwarven Runic Tabard PBR maps."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from app.engine.texture_bakery import bake_outfit_pbr_maps


def _bake_runic_tabard_maps(atlas_dir: Path, prefix: str) -> None:
    """Paint a 1024x1024 crimson woven tabard with ornate dwarven gold runic border, center emblem, and fringe."""
    w, h = 1024, 1024
    base = Image.new("RGBA", (w, h), (110, 26, 28, 255))
    mr = Image.new("RGB", (w, h), (0, 210, 12))  # R=unused, G=roughness(0.82), B=metallic(0.05)

    draw = ImageDraw.Draw(base)
    mdraw = ImageDraw.Draw(mr)

    # 1. Subtle woven crimson fabric grain & vertical edge darkening for heavy weight
    for y in range(0, h, 4):
        shade = 0.92 + 0.08 * math.sin(y * 0.18)
        r = int(112 * shade)
        g = int(26 * shade)
        b = int(28 * shade)
        draw.line([(0, y), (w, y)], fill=(r, g, b, 255), width=4)
    for x in range(0, w, 16):
        edge_dist = min(x, w - x) / (w * 0.5)
        vignette = 0.72 + 0.28 * min(1.0, edge_dist / 0.35)
        r = int(105 * vignette)
        g = int(24 * vignette)
        b = int(26 * vignette)
        draw.line([(x, 0), (x, h)], fill=(r, g, b, 110), width=16)

    gold_hi = (218, 168, 82, 255)
    gold_mid = (182, 130, 54, 255)
    gold_dark = (88, 56, 24, 255)
    gold_mr = (0, 72, 225)  # Low roughness (~0.28), high metallic (~0.88)

    def draw_gold_poly(pts: list[tuple[int, int]], width: int = 16) -> None:
        draw.line(pts, fill=gold_dark, width=width + 10, joint="curve")
        draw.line(pts, fill=gold_hi, width=width, joint="curve")
        mdraw.line(pts, fill=gold_mr, width=width + 4, joint="curve")

    # 2. Ornate double dwarven geometric side & bottom V-chevron borders
    pad_outer = 58
    pad_inner = 112
    v_top = h - 250
    v_tip = h - 75

    # Outer border frame
    outer_pts = [
        (pad_outer, 24), (pad_outer, v_top), (w // 2, v_tip), (w - pad_outer, v_top), (w - pad_outer, 24),
    ]
    inner_pts = [
        (pad_inner, 24), (pad_inner, v_top - 22), (w // 2, v_tip - 58), (w - pad_inner, v_top - 22), (w - pad_inner, 24),
    ]
    draw_gold_poly(outer_pts, width=18)
    draw_gold_poly(inner_pts, width=12)

    # Geometric dwarven fretwork notches between outer & inner side borders
    for side_x in (pad_outer + 26, w - pad_inner + 26):
        for y in range(60, v_top - 30, 64):
            draw.rectangle((side_x - 10, y, side_x + 10, y + 36), outline=gold_mid, width=6)
            mdraw.rectangle((side_x - 10, y, side_x + 10, y + 36), outline=gold_mr, width=6)

    # 3. Bold central Dwarven Runic Knotwork Emblem (inspired by Thorgrim's hammer & tabard rune!)
    cx = w // 2
    cy = int(h * 0.48)
    # Upper diamond rune
    up_d = [(cx, cy - 230), (cx + 125, cy - 95), (cx, cy + 40), (cx - 125, cy - 95), (cx, cy - 230)]
    draw_gold_poly(up_d, width=22)
    # Interlocking lower chevron & diamond
    lo_d = [(cx, cy - 55), (cx + 165, cy + 115), (cx, cy + 275), (cx - 165, cy + 115), (cx, cy - 55)]
    draw_gold_poly(lo_d, width=24)
    # Inner spear/anvil vertical shaft & side hooks
    draw_gold_poly([(cx, cy - 270), (cx, cy + 315)], width=20)
    draw_gold_poly([(cx - 175, cy - 20), (cx - 85, cy - 110), (cx + 85, cy - 110), (cx + 175, cy - 20)], width=16)
    draw_gold_poly([(cx - 135, cy + 155), (cx - 55, cy + 75), (cx + 55, cy + 75), (cx + 135, cy + 155)], width=16)

    # 4. Golden braided fringe band along the very bottom V-edge
    for x in range(pad_outer - 20, w - pad_outer + 21, 14):
        frac = abs(x - cx) / max(1, (w // 2 - pad_outer))
        y_edge = int(v_tip * (1.0 - frac) + v_top * frac)
        draw.line([(x, y_edge + 6), (x, min(h - 4, y_edge + 64))], fill=gold_mid, width=6)
        mdraw.line([(x, y_edge + 6), (x, min(h - 4, y_edge + 64))], fill=gold_mr, width=6)

    base.save(atlas_dir / f"{prefix}_tabard_base.png")
    mr.save(atlas_dir / f"{prefix}_tabard_mr.png")


def bake_atlas(atlas_dir: Path, skin_hex: str, settings: dict[str, Any]) -> None:
    palette = {**settings["blueprint"], "skin_color_hex": skin_hex}
    _, base, metallic, normal = bake_outfit_pbr_maps(palette)
    prefix = settings["prefix"]
    for suffix, content in (("base", base), ("mr", metallic), ("normal", normal)):
        (atlas_dir / f"{prefix}_{suffix}.png").write_bytes(content)
    _bake_runic_tabard_maps(atlas_dir, prefix)
