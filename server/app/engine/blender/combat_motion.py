"""Reusable handheld swing/cast attack generator for the parametric humanoid rig."""
from __future__ import annotations

import math
from dataclasses import dataclass

import bpy
from mathutils import Vector

from ..motion_timing import smoothstep, swing_phases
from .assembly_motion import reach_hand
from .handheld_prop import CylindricalGrip
from .parametric_body.rig import set_arm_pose, set_bone_deg, set_hand_gesture


@dataclass(frozen=True)
class SwingAttackProfile:
    """Reusable 4-phase weapon/staff swing profile (Ready -> Windup -> Strike -> Follow -> Ready).

    Coordinates follow Blender character convention (facing -Y, up +Z, Right = -X, Left = +X).
    """

    frames: int
    windup_frame: int
    strike_frame: int
    follow_frame: int
    side: str  # "R" (-X) or "L" (+X)
    grip: CylindricalGrip
    # Wrist targets relative to the rest shoulder in units of arm reach.
    # Positive first coordinate is outward on either side.
    ready_wrist_offset: tuple[float, float, float]
    windup_wrist_offset: tuple[float, float, float]
    strike_wrist_offset: tuple[float, float, float]
    follow_wrist_offset: tuple[float, float, float]
    # Key shaft directions (grip -> striking tip)
    ready_shaft: tuple[float, float, float]
    windup_shaft: tuple[float, float, float]
    strike_shaft: tuple[float, float, float]
    follow_shaft: tuple[float, float, float]
    # Natural elbow pole vector and IK constraints
    elbow_pole: tuple[float, float, float] = (-0.55, -0.25, -1.0)
    min_elbow_bend_deg: float = 32.0
    soft_reach_m: float = 0.035
    forearm_twist_share: float = 0.60
    max_wrist_bend_deg: float | None = None
    # Torso and pelvis coupling (degrees; right-handed convention: -ry windup, +ry strike)
    pelvis_windup_yaw_deg: float = -5.0
    pelvis_strike_yaw_deg: float = 11.0
    chest_windup_yaw_deg: float = -7.0
    chest_strike_yaw_deg: float = 13.0
    chest_windup_pitch_deg: float = -3.0
    chest_strike_pitch_deg: float = 5.0
    lower_spine_pitch_deg: float = 3.0
    # Neck and head follow-through (keeps gaze locked onto the target while adding natural motion)
    neck_windup_pitch_deg: float = -3.0
    neck_strike_pitch_deg: float = 5.0
    head_windup_pitch_deg: float = -4.0
    head_strike_pitch_deg: float = 7.0
    head_follow_roll_deg: float = 3.5
    head_counter_yaw_ratio: float = 0.55
    # Root displacement (meters; positive lateral = toward striking side)
    windup_dip_m: float = 0.035
    lunge_dip_m: float = 0.075
    step_forward_m: float = 0.35
    lateral_windup_m: float = 0.025
    lateral_lunge_m: float = -0.055
    # Off-hand balance arm
    offhand_arm_rest_deg: float = -20.0
    offhand_windup_forward_deg: float = 14.0
    offhand_lunge_forward_deg: float = -16.0
    offhand_elbow_bend_deg: float = 18.0
    offhand_finger_curl: float = 0.18
    offhand_thumb_oppose: float = 0.10
    stabilize_grip: bool = False


def _sample_swing_vector(
    frame: int,
    profile: SwingAttackProfile,
    ready: tuple[float, float, float],
    windup: tuple[float, float, float],
    strike: tuple[float, float, float],
    follow: tuple[float, float, float],
) -> Vector:
    """Interpolate with anticipation -> crisp snap strike -> damped hold -> smooth recovery."""
    v_ready, v_windup, v_strike, v_follow = map(Vector, (ready, windup, strike, follow))
    if frame <= profile.windup_frame:
        t = smoothstep((frame - 1) / max(1, profile.windup_frame - 1))
        return v_ready.lerp(v_windup, t)
    if frame <= profile.strike_frame:
        raw = (frame - profile.windup_frame) / max(1, profile.strike_frame - profile.windup_frame)
        # Fast snap acceleration with firm braking into the strike pose (no lateral drift).
        t = smoothstep(raw ** 0.78)
        return v_windup.lerp(v_strike, t)
    if frame <= profile.follow_frame:
        raw = (frame - profile.strike_frame) / max(1, profile.follow_frame - profile.strike_frame)
        # Quick settle into hold pose so the arm stops cleanly instead of drifting.
        t = 1.0 - (1.0 - raw) ** 3
        return v_strike.lerp(v_follow, t)
    t = smoothstep((frame - profile.follow_frame) / max(1, profile.frames - profile.follow_frame))
    return v_follow.lerp(v_ready, t)


def sample_swing_attack(
    rig: bpy.types.Object,
    frame: int,
    *,
    profile: SwingAttackProfile,
    wrist_out_m: float = 0.0,
    wrist_height_m: float = 0.0,
    body_turn_scale: float = 1.0,
    step_scale: float = 1.0,
    min_elbow_bend_deg: float | None = None,
) -> tuple[float, float, float]:
    """Pose a natural forward-arc weapon/staff swing and return (dip_m, forward_m, lateral_m)."""
    load, lunge, recover = swing_phases(
        frame,
        windup=profile.windup_frame,
        strike=profile.strike_frame,
        follow=profile.follow_frame,
        end=profile.frames,
    )
    transfer = smoothstep((frame - profile.windup_frame) / (profile.strike_frame - profile.windup_frame))
    # Right (-X) swing: outward is -X, windup yaw is -ry (clockwise from top), strike yaw is +ry (CCW).
    out_x_sign = -1.0 if profile.side == "R" else 1.0
    yaw_sign = 1.0 if profile.side == "R" else -1.0
    offhand = "L" if profile.side == "R" else "R"

    pelvis_yaw = (profile.pelvis_windup_yaw_deg * load + profile.pelvis_strike_yaw_deg * lunge) * body_turn_scale * yaw_sign
    chest_yaw = (profile.chest_windup_yaw_deg * load + profile.chest_strike_yaw_deg * lunge) * body_turn_scale * yaw_sign
    set_bone_deg(rig, "pelvis", ry=pelvis_yaw)
    set_bone_deg(rig, "spine_01", rx=1.5 + profile.lower_spine_pitch_deg * lunge)
    set_bone_deg(
        rig,
        "spine_02",
        rx=profile.chest_windup_pitch_deg * load + profile.chest_strike_pitch_deg * lunge,
        ry=chest_yaw,
    )

    # Natural neck + head coupling: track the target while nodding subtly into the strike.
    counter_yaw = -(pelvis_yaw + chest_yaw) * profile.head_counter_yaw_ratio
    set_bone_deg(
        rig,
        "neck",
        rx=profile.neck_windup_pitch_deg * load + profile.neck_strike_pitch_deg * lunge,
        ry=counter_yaw * 0.45,
    )
    set_bone_deg(
        rig,
        "head",
        rx=profile.head_windup_pitch_deg * load + profile.head_strike_pitch_deg * lunge,
        ry=counter_yaw * 0.55,
        rz=(-profile.head_follow_roll_deg * 0.5 * load + profile.head_follow_roll_deg * lunge) * yaw_sign,
    )

    set_arm_pose(
        rig,
        offhand,
        arm_raise_deg=profile.offhand_arm_rest_deg + 6.0 * load + 4.0 * lunge,
        arm_forward_deg=4.0 + profile.offhand_windup_forward_deg * load + profile.offhand_lunge_forward_deg * lunge,
        elbow_bend_deg=10.0 + profile.offhand_elbow_bend_deg * load + 8.0 * lunge,
    )
    set_hand_gesture(rig, offhand, curl=profile.offhand_finger_curl, thumb_oppose=profile.offhand_thumb_oppose)

    wrist_offset = _sample_swing_vector(
        frame, profile, profile.ready_wrist_offset, profile.windup_wrist_offset,
        profile.strike_wrist_offset, profile.follow_wrist_offset,
    )
    wrist_offset.x *= out_x_sign
    bones = rig.data.bones
    shoulder = bones[f"upper_arm.{profile.side}"].head_local
    reach = sum(bones[f"{name}.{profile.side}"].length for name in ("upper_arm", "forearm", "forearm_twist"))
    wrist = shoulder + wrist_offset * reach
    shaft = _sample_swing_vector(
        frame, profile, profile.ready_shaft, profile.windup_shaft, profile.strike_shaft, profile.follow_shaft,
    )
    envelope = smoothstep((frame - 1) / (profile.windup_frame - 1)) * (1.0 - recover)
    wrist.x += wrist_out_m * envelope * out_x_sign
    wrist.z += wrist_height_m * envelope

    reach_hand(
        rig,
        profile.side,
        wrist,
        shaft,
        Vector(profile.elbow_pole),
        hand_shaft_axis=Vector(profile.grip.shaft_axis),
        soft_reach_m=profile.soft_reach_m,
        min_elbow_bend_deg=profile.min_elbow_bend_deg if min_elbow_bend_deg is None else min_elbow_bend_deg,
        stabilize_grip=profile.stabilize_grip,
        forearm_twist_share=profile.forearm_twist_share,
        max_wrist_bend_deg=profile.max_wrist_bend_deg,
    )
    profile.grip.pose_fingers(rig, profile.side)

    dip = -(profile.windup_dip_m * load + profile.lunge_dip_m * lunge + 0.015 * math.sin(math.pi * recover))
    step_in = smoothstep((frame - 6) / max(1, profile.windup_frame - 4))
    travel = (0.20 * step_in + 0.80 * transfer) * profile.step_forward_m * step_scale
    lateral = (profile.lateral_windup_m * load + profile.lateral_lunge_m * lunge) * out_x_sign
    return dip, travel, lateral
