"""Pydantic schemas and presets for the procedural parametric base body."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BodyPresetName = Literal[
    "anime_standard",
    "petite_slender",
    "curvy_tall",
    "athletic_masc",
]

BodyViewName = Literal[
    "front",
    "three_quarter",
    "side",
    "back",
    "upper_detail",
]

BodyMotionClipName = Literal[
    "upper_body",
    "hand_closeup",
    "walk",
]


class BodyParameters(BaseModel):
    """Continuous anatomical parameters driving the watertight parametric base body.

    Most shape controls are normalized around 0.0 (canonical 1.65 m anime female body).
    """

    model_config = ConfigDict(extra="forbid")

    # Global scale & proportions
    height_m: float = Field(default=1.65, ge=1.10, le=2.20, description="Target standing height in meters.")
    head_scale: float = Field(default=0.0, ge=-1.0, le=1.2, description="Head size delta (-1 smaller/8-head, +1 larger/6-head).")
    neck_length: float = Field(default=0.0, ge=-1.0, le=1.0, description="Neck length adjustment.")
    neck_thickness: float = Field(default=0.0, ge=-1.0, le=1.0, description="Neck thickness adjustment.")
    leg_length_ratio: float = Field(default=0.0, ge=-1.0, le=1.0, description="Leg-to-torso length balance.")
    arm_length_ratio: float = Field(default=0.0, ge=-1.0, le=1.0, description="Arm length adjustment along arm axis.")

    # Torso & bust
    shoulder_width: float = Field(default=0.0, ge=-1.0, le=1.2, description="Shoulder breadth; carries arms outward rigidly.")
    chest_width: float = Field(default=0.0, ge=-1.0, le=1.2, description="Ribcage horizontal breadth.")
    chest_depth: float = Field(default=0.0, ge=-1.0, le=1.2, description="Ribcage front-to-back depth.")
    bust_size: float = Field(default=0.38, ge=0.0, le=1.2, description="Bust volume (0.0 flat/masculine .. 1.0 full anime bust).")
    waist_width: float = Field(default=0.0, ge=-1.0, le=1.2, description="Waist width (-1 narrow cinched .. +1 straight/wide).")
    waist_depth: float = Field(default=0.0, ge=-1.0, le=1.2, description="Waist front-to-back thickness.")
    hip_width: float = Field(default=0.0, ge=-1.0, le=1.2, description="Pelvis and hip width.")
    hip_depth: float = Field(default=0.0, ge=-1.0, le=1.2, description="Glute and hip depth.")

    # Limbs & extremities
    arm_thickness: float = Field(default=0.0, ge=-1.0, le=1.2, description="Upper/forearm radial thickness.")
    thigh_thickness: float = Field(default=0.0, ge=-1.0, le=1.2, description="Thigh radial thickness.")
    calf_thickness: float = Field(default=0.0, ge=-1.0, le=1.2, description="Calf radial thickness.")
    hand_scale: float = Field(default=0.0, ge=-1.0, le=1.0, description="Overall hand scale pivoted at wrist.")
    foot_scale: float = Field(default=0.0, ge=-1.0, le=1.0, description="Overall foot scale pivoted at sole.")
    muscle_tone: float = Field(default=0.0, ge=0.0, le=1.2, description="Deltoid and limb muscular definition.")


class ArmPoseSpec(BaseModel):
    """Anatomical arm joint angles (degrees); positive values mean the same motion on L and R."""

    model_config = ConfigDict(extra="forbid")

    shoulder_raise_deg: float = Field(default=0.0, ge=-20.0, le=35.0, description="Clavicle lift; comfort -8..+20.")
    shoulder_forward_deg: float = Field(default=0.0, ge=-25.0, le=35.0)
    arm_raise_deg: float = Field(default=-24.0, ge=-40.0, le=120.0, description="Abduction from A-pose; -24 lowers arm to side.")
    arm_forward_deg: float = Field(default=4.0, ge=-60.0, le=130.0)
    arm_roll_deg: float = Field(default=0.0, ge=-90.0, le=90.0, description="Upper-arm twist; use -15..-25 when raising arm high.")
    elbow_bend_deg: float = Field(default=8.0, ge=0.0, le=140.0, description="Forward elbow flexion.")
    wrist_twist_deg: float = Field(default=0.0, ge=-95.0, le=95.0, description="Forearm/wrist twist; comfort -65..+65, stylized up to +-90.")
    wrist_flex_deg: float = Field(default=0.0, ge=-70.0, le=70.0, description="Palmar (+) / dorsal (-) flexion.")
    wrist_side_deg: float = Field(default=0.0, ge=-45.0, le=45.0)


class HandGestureSpec(BaseModel):
    """5-finger pose controls."""

    model_config = ConfigDict(extra="forbid")

    curl: float = Field(default=0.15, ge=-0.30, le=1.10, description="0.0 neutral, 0.9..1.0 weapon grip/fist, -0.15 open.")
    splay: float = Field(default=0.0, ge=-0.30, le=1.20, description="Finger spread (0.0 neutral .. 1.0 wide open).")
    thumb_oppose: float = Field(default=0.15, ge=-0.30, le=1.10, description="Thumb opposition across palm.")


class LegPoseSpec(BaseModel):
    """Anatomical leg joint angles (degrees)."""

    model_config = ConfigDict(extra="forbid")

    hip_forward_deg: float = Field(default=0.0, ge=-60.0, le=110.0)
    hip_out_deg: float = Field(default=0.0, ge=-20.0, le=60.0)
    knee_bend_deg: float = Field(default=0.0, ge=0.0, le=145.0)
    ankle_point_deg: float = Field(default=0.0, ge=-30.0, le=50.0, description="Negative dorsiflex (toes up), positive plantarflex (heels up).")
    toe_bend_deg: float = Field(default=0.0, ge=-20.0, le=45.0)


class BodyPoseSpec(BaseModel):
    """Full-body declarative pose for rig verification."""

    model_config = ConfigDict(extra="forbid")

    pelvis_yaw_deg: float = Field(default=0.0, ge=-45.0, le=45.0)
    spine_pitch_deg: float = Field(default=0.0, ge=-35.0, le=35.0)
    spine_yaw_deg: float = Field(default=0.0, ge=-45.0, le=45.0)
    head_pitch_deg: float = Field(default=0.0, ge=-35.0, le=35.0)
    head_yaw_deg: float = Field(default=0.0, ge=-60.0, le=60.0)
    arm_r: ArmPoseSpec = Field(default_factory=ArmPoseSpec)
    arm_l: ArmPoseSpec = Field(default_factory=ArmPoseSpec)
    hand_r: HandGestureSpec = Field(default_factory=HandGestureSpec)
    hand_l: HandGestureSpec = Field(default_factory=HandGestureSpec)
    leg_r: LegPoseSpec = Field(default_factory=LegPoseSpec)
    leg_l: LegPoseSpec = Field(default_factory=LegPoseSpec)


class BodyBuildOptions(BaseModel):
    """Options controlling parametric body build, rigging, and preview rendering."""

    model_config = ConfigDict(extra="forbid")

    include_rig: bool = Field(default=True, description="Attach the 53-bone humanoid + 5-finger rig with Dual Quaternion weights.")
    subdiv_levels: int = Field(default=2, ge=0, le=3)
    views: list[BodyViewName] = Field(default_factory=lambda: ["front", "three_quarter", "side", "back"])
    resolution_x: int = Field(default=768, ge=256, le=2048)
    resolution_y: int = Field(default=1024, ge=256, le=2048)
    samples: int = Field(default=16, ge=4, le=128)
    save_blend: bool = Field(default=True)
    bake_preset_shape_keys: bool = Field(default=False, description="Bake stock presets as Blender Shape Keys (only when include_rig is False).")


class BodyTopologyReport(BaseModel):
    vertex_count: int
    face_count: int
    quad_count: int
    non_quad_count: int
    boundary_edges: int
    non_manifold_edges: int
    connected_components: int
    is_watertight_single_quad: bool


class BodyRigReport(BaseModel):
    bone_count: int
    unweighted_vertices: int
    preserve_volume: bool


class BodyBuildResult(BaseModel):
    build_id: str
    directory: str
    glb_path: str
    blend_path: str | None = None
    parameters_path: str
    topology: BodyTopologyReport
    rig: BodyRigReport | None = None
    joints: dict[str, list[float]]
    renders: dict[str, str]


class BodyVerificationResult(BaseModel):
    review_id: str
    directory: str
    blend_path: str | None = None
    topology: BodyTopologyReport
    rig: BodyRigReport
    renders: dict[str, str]
    motion_video: str | None = None


BODY_PRESETS: dict[BodyPresetName, BodyParameters] = {
    "anime_standard": BodyParameters(
        height_m=1.65,
        bust_size=0.38,
    ),
    "petite_slender": BodyParameters(
        height_m=1.52,
        head_scale=0.35,
        shoulder_width=-0.45,
        chest_width=-0.35,
        bust_size=0.12,
        waist_width=-0.35,
        hip_width=-0.30,
        arm_thickness=-0.35,
        thigh_thickness=-0.35,
        calf_thickness=-0.30,
        leg_length_ratio=-0.10,
    ),
    "curvy_tall": BodyParameters(
        height_m=1.72,
        head_scale=-0.18,
        leg_length_ratio=0.35,
        shoulder_width=-0.10,
        bust_size=0.88,
        waist_width=-0.45,
        waist_depth=-0.25,
        hip_width=0.65,
        hip_depth=0.55,
        thigh_thickness=0.38,
        calf_thickness=0.10,
    ),
    "athletic_masc": BodyParameters(
        height_m=1.80,
        head_scale=-0.25,
        neck_thickness=0.55,
        shoulder_width=0.85,
        chest_width=0.65,
        chest_depth=0.45,
        bust_size=0.0,
        waist_width=0.55,
        waist_depth=0.30,
        hip_width=-0.20,
        hip_depth=-0.15,
        arm_thickness=0.65,
        thigh_thickness=0.35,
        calf_thickness=0.40,
        hand_scale=0.35,
        foot_scale=0.40,
        muscle_tone=0.85,
    ),
}


def get_body_preset(preset: BodyPresetName) -> BodyParameters:
    """Return a fresh copy of a stock parametric body preset."""
    return BODY_PRESETS[preset].model_copy(deep=True)
