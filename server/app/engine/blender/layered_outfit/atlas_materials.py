"""UV regions and color conversion for layered outfit materials."""
from __future__ import annotations

# Atlas quadrant rects matching texture_bakery_service.py / character_meshes.py:
# (u0, v0_pil, u1, v1_pil) where v_pil=0 is top edge of 2048x2048 PNG.
UV_SKIN_CLEAN = (0.02, 0.02, 0.06, 0.06)
UV_PRIMARY_FILIGREE = (0.51, 0.02, 0.99, 0.48)
UV_PRIMARY_PLAIN = (0.52, 0.04, 0.62, 0.20)
UV_SECONDARY_HEM = (0.01, 0.51, 0.24, 0.985)
UV_SECONDARY_PLAIN = (0.03, 0.54, 0.14, 0.72)
UV_LINING = (0.26, 0.51, 0.49, 0.985)
UV_STOCKING = (0.502, 0.505, 0.620, 0.96)
UV_GOLD = (0.83, 0.52, 0.89, 0.60)
UV_LEATHER = (0.83, 0.64, 0.89, 0.72)
UV_CRYSTAL = (0.92, 0.64, 0.98, 0.72)
UV_LAVENDER = (0.83, 0.78, 0.97, 0.96)


def hex_lin(hex_str: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    """Convert hex sRGB string to Blender linear RGBA tuple."""
    h = hex_str.lstrip("#")
    r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0

    def to_l(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (to_l(r), to_l(g), to_l(b), alpha)


def pil_uv(u: float, v: float, rect: tuple[float, float, float, float]) -> tuple[float, float]:
    """Map normalized garment coords (u in [0,1], v=0 top -> v=1 hem) into Blender UV space.

    PIL image (0,0) is top-left while Blender UV (0,0) is bottom-left, so v_blender = 1.0 - v_pil.
    """
    u0, v0_pil, u1, v1_pil = rect
    uu = u0 + u * (u1 - u0)
    vv_pil = v0_pil + v * (v1_pil - v0_pil)
    return (uu, 1.0 - vv_pil)
