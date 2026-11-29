"""Pydantic parameter contract for the cel-shaded anime face & head system."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AnimeFaceParameters(BaseModel):
    """Parametric controls for anime head proportions, eye/brow/mouth styling, and SDF cel shading."""

    model_config = ConfigDict(extra="forbid")

    # Head & contour proportions (canonical head height ~0.215 m)
    head_width_scale: float = Field(default=1.0, ge=0.82, le=1.18)
    head_height_scale: float = Field(default=1.0, ge=0.85, le=1.15)
    jaw_width_scale: float = Field(default=0.92, ge=0.75, le=1.15, description="Lower jaw width (smaller = sharper V-line).")
    chin_length_scale: float = Field(default=0.96, ge=0.80, le=1.20)
    chin_sharpness: float = Field(default=0.55, ge=0.0, le=1.0, description="V-line chin taper sharpness (0=soft oval, 1=crisp anime V).")
    jaw_recess: float = Field(default=0.85, ge=0.0, le=1.0, description="How sharply the underside of the chin turns back toward the throat.")
    jaw_throat_rise_deg: float = Field(
        default=8.0, ge=0.0, le=20.0, description="Upward pitch of the underside behind the chin, before the throat descends.",
    )
    cheek_fullness: float = Field(default=0.45, ge=0.0, le=1.0, description="Soft anime cheek roundness.")
    nose_projection_mm: float = Field(default=7.5, ge=3.0, le=14.0, description="Profile nose tip projection (keep small for anime style).")
    nose_height_offset_mm: float = Field(default=0.0, ge=-6.0, le=6.0)
    nose_bridge_smoothness: float = Field(default=0.65, ge=0.0, le=1.0, description="Smoothness of the glabella-to-tip nose bridge profile.")

    # Eyes (layered sclera + floating iris + highlight + floating lashes)
    eye_width_scale: float = Field(default=1.06, ge=0.75, le=1.30)
    eye_height_scale: float = Field(default=0.96, ge=0.65, le=1.30)
    eye_spacing_scale: float = Field(default=1.0, ge=0.85, le=1.18)
    eye_height_offset_mm: float = Field(default=0.0, ge=-6.0, le=6.0, description="Vertical eye line shift in mm.")
    eye_outer_lift: float = Field(default=0.14, ge=-0.25, le=0.35, description="Outer eye corner upturn (cat/elegant anime look).")
    iris_scale: float = Field(default=0.96, ge=0.70, le=1.25)
    lash_thickness: float = Field(default=1.05, ge=0.5, le=1.6)

    # Mouth & brows
    mouth_width_scale: float = Field(default=0.92, ge=0.65, le=1.35)
    mouth_smile: float = Field(default=0.18, ge=-0.5, le=0.6, description="Resting mouth corner lift (0=neutral, >0=composed slight smile).")
    brow_height_mm: float = Field(default=0.0, ge=-5.0, le=6.0)
    brow_thickness: float = Field(default=0.95, ge=0.5, le=1.6)

    # Palette (hex)
    skin_base_hex: str = Field(default="#FCE7DF", description="Lit anime skin base color.")
    skin_shadow_hex: str = Field(default="#DDAEA8", description="Warm cel shadow tint for SDF face shadow.")
    cheek_blush_hex: str = Field(default="#F4A8AD")
    iris_top_hex: str = Field(default="#243B6E", description="Deep upper iris gradient color.")
    iris_bottom_hex: str = Field(default="#52D6EE", description="Luminous lower iris gradient color.")
    lash_hex: str = Field(default="#2B1F3A")
    brow_hex: str = Field(default="#8D75B8")
    lip_hex: str = Field(default="#E5989B")

    # Anime shading & normal control
    normal_transfer_strength: float = Field(default=0.92, ge=0.0, le=1.0, description="Ellipsoid normal transfer strength for clean anime gradients.")
    sdf_shadow_strength: float = Field(default=0.82, ge=0.0, le=1.0, description="Artificial SDF cel-shadow intensity.")
    sdf_shadow_softness: float = Field(default=0.045, ge=0.005, le=0.25, description="Shadow edge transition softness.")
    bangs_shadow_strength: float = Field(default=0.28, ge=0.0, le=0.8, description="Soft ambient shadow band cast by bangs on upper forehead.")
    cheek_blush_strength: float = Field(default=0.16, ge=0.0, le=0.6, description="Subtle rosy cheek blush intensity under eyes.")
    face_outline_mm: float = Field(default=0.55, ge=0.0, le=1.5, description="Inverted-hull anime contour outline thickness on head mesh (mm).")
