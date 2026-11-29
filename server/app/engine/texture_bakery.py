"""2K (2048x2048) procedural 3-map PBR outfit atlas bakery (BaseColor, MetallicRoughness, Normal)."""
from __future__ import annotations

import io
import math
from collections.abc import Callable, Mapping
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from app.engine.textile_patterns import draw_star, paint_embroidered_border


def _hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _darken(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return (
        max(0, min(255, int(rgb[0] * factor))),
        max(0, min(255, int(rgb[1] * factor))),
        max(0, min(255, int(rgb[2] * factor))),
    )


def _lighten(rgb: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    return (
        max(0, min(255, int(rgb[0] + (255 - rgb[0]) * amount))),
        max(0, min(255, int(rgb[1] + (255 - rgb[1]) * amount))),
        max(0, min(255, int(rgb[2] + (255 - rgb[2]) * amount))),
    )


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def bake_outfit_pbr_maps(
    palette: Mapping[str, Any],
    *,
    paint_skirt: Callable[[ImageDraw.ImageDraw, ImageDraw.ImageDraw, tuple[int, int, int]], None] | None = None,
) -> tuple[Image.Image, bytes, bytes, bytes]:
    """Bake synchronized 2K BaseColor, MetallicRoughness, and Normal PNGs for a character outfit atlas.

    Returns `(base_color_img, base_color_png, metallic_roughness_png, normal_png)`.
    """
    atlas = Image.new("RGBA", (2048, 2048), (245, 240, 245, 255))
    draw = ImageDraw.Draw(atlas)

    gold_mask = Image.new("L", (2048, 2048), 0)
    gdraw = ImageDraw.Draw(gold_mask)

    skin = _hex_rgb(palette["skin_color_hex"])
    hair = _hex_rgb(palette["hair_color_hex"])
    hair_acc = _hex_rgb(palette["hair_accent_hex"])
    primary = _hex_rgb(palette["primary_fabric_hex"])
    primary_dark = _darken(primary, 0.58)
    secondary = _hex_rgb(palette["secondary_fabric_hex"])
    lining = _hex_rgb(palette["lining_hex"])
    gold = _hex_rgb(palette["trim_gold_hex"])
    gold_bright = _lighten(gold, 0.35)
    eye = _hex_rgb(palette["eye_color_hex"])
    embroidered_borders = bool(palette.get("embroidered_borders", False))

    # Q1 (0..1024, 0..1024): Clean base skin tone swatch
    draw.rectangle((0, 0, 1024, 1024), fill=(*skin, 255))

    # Q2 (1024..2048, 0..1024): Primary fabric with subtle pleat shading + gold filigree
    for x in range(1024, 2048):
        pleat = 0.08 * math.sin((x - 1024) * 0.06)
        base_c = tuple(max(0, min(255, int(primary[i] * (0.94 + pleat)))) for i in range(3))
        draw.line([(x, 0), (x, 1024)], fill=(*base_c, 255))
    fold = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fold)
    for y in range(1024):
        alpha = int(75 * (y / 1023.0) ** 1.6)
        fd.line([(0, y), (1024, y)], fill=(*primary_dark, alpha))
    atlas.paste(fold, (1024, 0), fold)
    draw = ImageDraw.Draw(atlas)

    draw.rectangle((1024, 938, 2048, 974), fill=(*gold_bright, 255))
    gdraw.rectangle((1024, 938, 2048, 974), fill=255)
    draw.rectangle((1024, 916, 2048, 926), fill=(*gold, 220))
    gdraw.rectangle((1024, 916, 2048, 926), fill=220)

    for x in range(1060, 2020, 96):
        draw.arc((x - 42, 860, x + 42, 928), 180, 360, fill=(*gold_bright, 255), width=6)
        gdraw.arc((x - 42, 860, x + 42, 928), 180, 360, fill=255, width=6)
        draw_star(draw, x, 855, 16, 5, 4, (*gold_bright, 255))
        draw_star(gdraw, x, 855, 16, 5, 4, 255)

    for x in range(1024, 2048, 64):
        for surface, color in ((draw, (*gold_bright, 255)), (gdraw, 230)):
            for direction in (-1, 1):
                points = [(x + t, 838 + direction * 9 * math.sin(math.pi * t / 64)) for t in range(65)]
                surface.line(points, fill=color, width=3)
            surface.polygon([(x, 830), (x + 4, 838), (x, 846), (x - 4, 838)], fill=color)

    ccx, ccy = 1536, 500
    draw.ellipse((ccx - 190, ccy - 190, ccx + 190, ccy + 190), outline=(*gold_bright, 255), width=10)
    gdraw.ellipse((ccx - 190, ccy - 190, ccx + 190, ccy + 190), outline=255, width=10)
    draw.ellipse((ccx - 150, ccy - 150, ccx + 150, ccy + 150), outline=(*gold, 220), width=4)
    gdraw.ellipse((ccx - 150, ccy - 150, ccx + 150, ccy + 150), outline=220, width=4)
    draw_star(draw, ccx, ccy, 210, 34, 8, (*gold_bright, 255))
    draw_star(gdraw, ccx, ccy, 210, 34, 8, 255)
    draw_star(draw, ccx, ccy, 62, 18, 4, (*lining, 255))

    # Q3 (0..1024, 1024..2048): Secondary fabric + lining
    for y in range(1024, 2048):
        t = (y - 1024) / 1023.0
        wcol = (
            int(secondary[0] * (1.0 - 0.14 * t)),
            int(secondary[1] * (1.0 - 0.16 * t)),
            int(secondary[2] * (1.0 - 0.08 * t)),
        )
        draw.line([(0, y), (512, y)], fill=(*wcol, 255))
        lcol = tuple(int(lining[i] * (0.72 + 0.28 * t)) for i in range(3))
        draw.line([(512, y), (1024, y)], fill=(*lcol, 255))

    if embroidered_borders:
        paint_embroidered_border(draw, (0, 1744, 512), (*gold, 255), (*gold_bright, 255))
        paint_embroidered_border(gdraw, (0, 1744, 512), 210, 240)

    draw.rectangle((0, 1972, 512, 2008), fill=(*gold_bright, 255))
    gdraw.rectangle((0, 1972, 512, 2008), fill=255)
    for x in range(32, 500, 64):
        draw.arc((x - 28, 1900, x + 28, 1970), 180, 360, fill=(*gold_bright, 255), width=5)
        gdraw.arc((x - 28, 1900, x + 28, 1970), 180, 360, fill=255, width=5)
        draw_star(draw, x, 1892, 15, 4, 4, (*gold_bright, 255))
        draw_star(gdraw, x, 1892, 15, 4, 4, 255)

    draw.rectangle((512, 1972, 1024, 2004), fill=(*gold, 255))
    gdraw.rectangle((512, 1972, 1024, 2004), fill=255)
    for x in range(560, 1000, 110):
        draw_star(draw, x, 1840, 24, 7, 4, (*gold_bright, 230))
        draw_star(gdraw, x, 1840, 24, 7, 4, 240)

    if paint_skirt is not None:
        paint_skirt(draw, gdraw, gold_bright)

    # Q4: Stockings (1024..1280), Hair gradient (1280..1664), Swatches (1664..2048)
    st_col = _hex_rgb(palette["stockings_hex"])
    draw.rectangle((1024, 1024, 1280, 2048), fill=(*st_col, 255))
    draw.rectangle((1024, 1034, 1280, 1068), fill=(*gold_bright, 255))
    gdraw.rectangle((1024, 1034, 1280, 1068), fill=255)
    front_x = 1080
    for zy in (1160, 1320, 1480, 1650):
        draw_star(draw, front_x, zy, 30, 10, 4, (*gold_bright, 255))
        draw_star(gdraw, front_x, zy, 30, 10, 4, 255)
        draw.line([(front_x, zy - 65), (front_x, zy + 65)], fill=(*gold, 230), width=4)
        gdraw.line([(front_x, zy - 65), (front_x, zy + 65)], fill=230, width=4)

    hair_root = _hex_rgb(palette["hair_root_hex"])
    hair_mid = hair
    hair_hi = _lighten(hair, 0.42)
    for y in range(1024, 2048):
        t = (y - 1024) / 1023.0
        sheen = math.exp(-((t - 0.32) ** 2) / 0.012) * 0.34
        tip_fade = max(0.0, (t - 0.55) / 0.45) * 0.14
        hc = tuple(
            max(
                0,
                min(
                    255,
                    int((hair_root[i] * (1.0 - 0.62 * t) + hair_mid[i] * (0.62 * t + tip_fade)) * (1.0 - sheen) + hair_hi[i] * sheen),
                ),
            )
            for i in range(3)
        )
        draw.line([(1280, y), (1536, y)], fill=(*hc, 255))

    for y in range(1024, 2048):
        t = (y - 1024) / 1023.0
        ac = tuple(int(hair_acc[i] * (0.76 + 0.24 * math.sin(t * math.pi))) for i in range(3))
        draw.line([(1536, y), (1664, y)], fill=(*ac, 255))

    draw.rectangle((1664, 1024, 1856, 1280), fill=(*gold_bright, 255))
    gdraw.rectangle((1664, 1024, 1856, 1280), fill=255)
    draw.rectangle((1856, 1024, 2048, 1280), fill=(214, 224, 238, 255))
    leather = _hex_rgb(palette["leather_hex"])
    draw.rectangle((1664, 1280, 1856, 1536), fill=(*leather, 255))
    draw.rectangle((1856, 1280, 2048, 1536), fill=(*eye, 255))
    draw.ellipse((1900, 1340, 2004, 1476), fill=(*_lighten(eye, 0.55), 255))
    swatch = _hex_rgb(palette["accent_swatch_hex"])
    draw.rectangle((1664, 1536, 2048, 2048), fill=(*swatch, 255))

    # MAP 2: METALLIC-ROUGHNESS (glTF: G = Roughness, B = Metallic)
    mr = np.zeros((2048, 2048, 3), dtype=np.uint8)
    mr[:1024, :1024, 1] = int(0.78 * 255)
    mr[:1024, 1024:, 1] = int(0.84 * 255)
    mr[1024:, :1280, 1] = int(0.82 * 255)
    mr[1024:, 1280:1664, 1] = int(0.34 * 255)
    mr[1024:, 1280:1664, 2] = int(0.05 * 255)
    mr[1024:1280, 1664:1856, 1] = int(0.20 * 255)
    mr[1024:1280, 1664:1856, 2] = int(0.92 * 255)
    mr[1024:1280, 1856:2048, 1] = int(0.18 * 255)
    mr[1024:1280, 1856:2048, 2] = int(0.95 * 255)
    mr[1280:1536, 1664:1856, 1] = int(0.30 * 255)
    mr[1280:1536, 1664:1856, 2] = int(0.08 * 255)
    mr[1280:1536, 1856:2048, 1] = int(0.08 * 255)
    mr[1280:1536, 1856:2048, 2] = int(0.10 * 255)
    mr[1536:, 1664:, 1] = int(0.80 * 255)

    gm = np.array(gold_mask, dtype=np.float32) / 255.0
    g_idx = gm > 0.25
    mr[g_idx, 1] = int(0.20 * 255)
    mr[g_idx, 2] = int(0.92 * 255)
    mr_img = Image.fromarray(mr, mode="RGB")

    # MAP 3: TANGENT-SPACE NORMAL MAP
    yy, xx = np.mgrid[0:2048, 0:2048]
    height = np.zeros((2048, 2048), dtype=np.float32)
    cloth_weave = 0.05 * np.sin(xx * 0.45) * np.sin(yy * 0.45)
    height[:1024, 1024:] += cloth_weave[:1024, 1024:]
    height[1024:, :1280] += cloth_weave[1024:, :1280]
    height[1024:, 1280:1664] += 0.025 * np.sin(xx[1024:, 1280:1664] * 0.18)
    gold_relief = np.array(gold_mask.filter(ImageFilter.GaussianBlur(radius=2.0)), dtype=np.float32) / 255.0
    height += gold_relief * 1.6

    dy, dx = np.gradient(height)
    strength = 1.8
    nx = -dx * strength
    ny = dy * strength
    nz = np.ones_like(height)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nrm_rgb = np.stack(
        [
            np.clip((nx * inv_len * 0.5 + 0.5) * 255.0, 0, 255),
            np.clip((ny * inv_len * 0.5 + 0.5) * 255.0, 0, 255),
            np.clip((nz * inv_len * 0.5 + 0.5) * 255.0, 0, 255),
        ],
        axis=-1,
    ).astype(np.uint8)
    nrm_img = Image.fromarray(nrm_rgb, mode="RGB")

    return atlas, _png_bytes(atlas), _png_bytes(mr_img), _png_bytes(nrm_img)
