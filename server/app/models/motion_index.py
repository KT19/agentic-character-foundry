"""Pydantic v2 contracts for the reusable Motion Index catalog."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

MotionGenerator = Literal["breathe", "gait", "jump", "spin", "swing_attack"]
MotionId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$"),
]
MotionTag = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=32, pattern=r"^[a-z0-9][a-z0-9_-]*$"),
]

# Allowed parameter keys per engine generator so typos fail fast before Blender runs.
GENERATOR_PARAM_KEYS: dict[MotionGenerator, frozenset[str]] = {
    "breathe": frozenset({
        "frames", "breath_cycle_frames", "chest_pitch_deg", "shoulder_lift_deg",
        "head_pitch_deg", "head_yaw_deg", "sway_m", "blink_frames", "blink_duration",
        "transition_frames",
    }),
    "gait": frozenset({
        "frames", "cycle_frames", "speed", "sway_m", "hip_swing_deg", "knee_lift_deg",
        "lower_spine_pitch_deg", "chest_pitch_deg", "head_pitch_deg", "arm_lift_deg",
        "arm_ramp_deg", "arm_swing_deg", "elbow_flex_deg", "finger_curl", "bounce_m",
        "pelvis_yaw_deg", "chest_yaw_deg",
        "stomp_drop_m", "pelvis_roll_deg", "chest_roll_deg", "knee_base_deg", "stomp_sharpness",
    }),
    "jump": frozenset({
        "frames", "hold_frames", "takeoff_frame", "landing_frame",
        "height_m", "arm_spread_deg", "extra_landing_clearance_deg",
        "crouch_pitch_deg", "landing_pitch_deg", "landing_drop_m",
        "finger_curl", "thumb_oppose",
    }),
    "spin": frozenset({
        "frames", "pushoff_frame", "stop_frame", "turns", "pivot_side",
        "arm_raise_deg", "arm_forward_deg", "elbow_bend_deg", "finish_arm_open_deg",
        "prep_drop_m", "turn_drop_m", "weight_transfer", "free_foot_lift_m", "free_foot_tuck_m",
    }),
    "swing_attack": frozenset({
        "frames", "windup_frame", "strike_frame", "follow_frame", "side",
        "ready_wrist_offset", "windup_wrist_offset", "strike_wrist_offset", "follow_wrist_offset",
        "ready_shaft", "windup_shaft", "strike_shaft", "follow_shaft",
        "elbow_pole", "min_elbow_bend_deg", "soft_reach_m", "forearm_twist_share",
        "max_wrist_bend_deg", "stabilize_grip",
        "pelvis_windup_yaw_deg", "pelvis_strike_yaw_deg",
        "chest_windup_yaw_deg", "chest_strike_yaw_deg",
        "chest_windup_pitch_deg", "chest_strike_pitch_deg",
        "lower_spine_pitch_deg",
        "neck_windup_pitch_deg", "neck_strike_pitch_deg",
        "head_windup_pitch_deg", "head_strike_pitch_deg",
        "windup_dip_m", "lunge_dip_m", "step_forward_m",
        "lateral_windup_m", "lateral_lunge_m",
        "offhand_arm_rest_deg", "offhand_windup_forward_deg",
        "offhand_lunge_forward_deg", "offhand_elbow_bend_deg",
        "offhand_finger_curl", "offhand_thumb_oppose",
    }),
}


class MotionProfileEntry(BaseModel):
    """A single reusable motion entry stored in motions/index.json."""

    model_config = ConfigDict(extra="forbid")

    id: MotionId
    generator: MotionGenerator
    base: MotionId | None = Field(
        default=None,
        description="Optional parent motion ID whose params are inherited and overridden by this entry.",
    )
    description: str = Field(default="", max_length=400)
    tags: tuple[MotionTag, ...] = Field(default=(), max_length=16)
    params: dict[str, Any] = Field(default_factory=dict)


class MotionSummary(BaseModel):
    """Compact catalog listing row for discovering reusable motions."""

    model_config = ConfigDict(extra="forbid")

    id: MotionId
    generator: MotionGenerator
    base: MotionId | None = None
    description: str = ""
    tags: tuple[MotionTag, ...] = ()


class ResolvedMotionProfile(BaseModel):
    """Motion entry with all inherited base parameters merged in order."""

    model_config = ConfigDict(extra="forbid")

    id: MotionId
    generator: MotionGenerator
    base: MotionId | None = None
    lineage: tuple[MotionId, ...] = Field(
        default=(),
        description="Ordered inheritance chain from root base to this motion.",
    )
    description: str = ""
    tags: tuple[MotionTag, ...] = ()
    params: dict[str, Any] = Field(default_factory=dict)


class SaveMotionProfileRequest(BaseModel):
    """Create a new motion profile or derive an improved variant from an existing base."""

    model_config = ConfigDict(extra="forbid")

    motion_id: MotionId
    generator: MotionGenerator | None = Field(
        default=None,
        description="Engine generator ('gait', 'jump', 'spin', 'swing_attack'). Inherited from base if omitted.",
    )
    base: MotionId | None = Field(
        default=None,
        description="Optional existing motion ID to inherit params from and override.",
    )
    params: dict[str, Any] = Field(default_factory=dict)
    description: str = Field(default="", max_length=400)
    tags: tuple[MotionTag, ...] = Field(default=(), max_length=16)
    overwrite: bool = Field(
        default=False,
        description="Set true only when intentionally replacing an existing motion ID.",
    )
