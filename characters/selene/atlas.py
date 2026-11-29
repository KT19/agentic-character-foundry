"""Bake Selene's 2K outfit PBR atlas using the shared texture bakery."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from app.engine.texture_bakery import bake_outfit_pbr_maps

from .textile import paint_astral_ivory_panel


def bake_atlas(atlas_dir: Path, skin_hex: str, settings: dict[str, Any]) -> None:
    palette = {**settings["blueprint"], "skin_color_hex": skin_hex}
    _, base, metallic, normal = bake_outfit_pbr_maps(palette, paint_skirt=paint_astral_ivory_panel)
    prefix = settings["prefix"]
    for suffix, content in (("base", base), ("mr", metallic), ("normal", normal)):
        (atlas_dir / f"{prefix}_{suffix}.png").write_bytes(content)
