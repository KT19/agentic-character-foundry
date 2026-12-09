"""Procedural gait and jump timing for the parametric humanoid rig."""
from __future__ import annotations

import math
from dataclasses import dataclass

import bpy
from mathutils import Vector

from ..motion_timing import hop_phases, ramped_travel, smootherstep, smoothstep, spin_phases
from .assembly_motion import reach_foot
from .parametric_body.rig import set_arm_pose, set_bone_deg, set_hand_gesture, set_leg_pose


def pose_relaxed_arms(rig: bpy.types.Object, *, arm_rest_deg: float = -20.0) -> None:
    """Apply a natural relaxed standing arm and finger pose on both sides."""
    for side in ("L", "R"):
        set_arm_pose(rig, side, arm_raise_deg=arm_rest_deg, arm_forward_deg=2, elbow_bend_deg=5, wrist_twist_deg=6)
        set_hand_gesture(rig, side, curl=.14, thumb_oppose=.10)


@dataclass(frozen=True)
class BreatheProfile:
    """Reusable standing idle breathing, subtle head/shoulder micro-sway, and blink timing."""

    frames: int = 120
    breath_cycle_frames: int = 60
    chest_pitch_deg: float = 1.8
    shoulder_lift_deg: float = 1.2
    head_pitch_deg: float = 1.1
    head_yaw_deg: float = 1.6
    sway_m: float = 0.004
    blink_frames: tuple[int, ...] = (26, 86)
    blink_duration: int = 6
    transition_frames: int = 16


def sample_breathe(
    rig: bpy.types.Object,
    frame: int,
    *,
    profile: BreatheProfile,
    arm_rest_deg: float = -20.0,
) -> tuple[float, float, float]:
    """Pose a calm standing breathing cycle with subtle shoulder rise, head micro-motion, and gentle sway."""
    transition = max(1, profile.transition_frames)
    ramp = smootherstep((frame - 1) / transition) * smootherstep((profile.frames - frame) / transition)
    phase = (frame - 1) * math.tau / max(1, profile.breath_cycle_frames)
    inhale = 0.5 - 0.5 * math.cos(phase)  # 0 at exhale trough, 1 at inhale peak
    sway = math.sin(phase * 0.5)

    set_bone_deg(rig, "spine_01", rx=-0.5 * profile.chest_pitch_deg * inhale * ramp, rz=0.6 * sway * ramp)
    set_bone_deg(rig, "spine_02", rx=-profile.chest_pitch_deg * inhale * ramp, ry=0.8 * sway * ramp)
    set_bone_deg(rig, "neck", rx=0.45 * profile.head_pitch_deg * inhale * ramp, ry=0.4 * profile.head_yaw_deg * sway * ramp)
    set_bone_deg(
        rig,
        "head",
        rx=profile.head_pitch_deg * (inhale - 0.35) * ramp,
        ry=profile.head_yaw_deg * sway * ramp,
        rz=-0.8 * sway * ramp,
    )
    for side, sign in (("L", 1.0), ("R", -1.0)):
        set_bone_deg(rig, f"clavicle.{side}", rz=sign * profile.shoulder_lift_deg * inhale * ramp)
        set_arm_pose(
            rig,
            side,
            arm_raise_deg=arm_rest_deg + 0.8 * inhale * ramp,
            arm_forward_deg=2.0 + 1.0 * inhale * ramp,
            elbow_bend_deg=5.0 + 1.5 * inhale * ramp,
            wrist_twist_deg=6.0,
        )
        set_hand_gesture(rig, side, curl=0.14 + 0.02 * inhale * ramp, thumb_oppose=0.10)
    return 0.0, 0.0, profile.sway_m * sway * ramp


@dataclass(frozen=True)
class JumpProfile:
    """Reusable two-foot hop timing and posture amplitudes."""

    frames: int = 32
    hold_frames: int = 5
    takeoff_frame: int = 9
    landing_frame: int = 23
    height_m: float = 0.20
    arm_spread_deg: float = 0.0
    extra_landing_clearance_deg: float = 6.0
    crouch_pitch_deg: float = 9.0
    landing_pitch_deg: float = 0.0
    landing_drop_m: float = 0.0
    finger_curl: float = 0.14
    thumb_oppose: float = 0.10


def _landing_impact(frame: int, profile: JumpProfile) -> float:
    landing = profile.landing_frame
    return smoothstep((frame - landing + 1) / 3) * (
        1.0 - smoothstep((frame - landing - 3) / max(2, profile.frames - landing - 2))
    )


def sample_jump(
    rig: bpy.types.Object,
    frame: int,
    *,
    profile: JumpProfile,
    arm_rest_deg: float = -20.0,
) -> tuple[float, float, float]:
    """Pose a two-foot hop with optional lead-in hold and return (sole_height_m, 0, 0)."""
    local = max(1, frame - profile.hold_frames)
    crouch, rise = hop_phases(local, takeoff=profile.takeoff_frame, landing=profile.landing_frame, end=profile.frames)
    landing = smoothstep((local - profile.landing_frame + 4) / 4) * (1.0 - smoothstep((local - profile.landing_frame) / 5))
    post_impact = _landing_impact(local, profile)
    arm_clearance = profile.extra_landing_clearance_deg * smoothstep((profile.height_m - .20) / .04) * landing
    impact_pitch = profile.landing_pitch_deg * post_impact
    if impact_pitch > 0.0:
        set_bone_deg(rig, "pelvis", rx=0.35 * impact_pitch)
        set_bone_deg(rig, "spine_01", rx=0.45 * impact_pitch + 0.30 * (profile.crouch_pitch_deg - 9.0) * crouch)
    set_bone_deg(rig, "spine_02", rx=profile.crouch_pitch_deg * crouch - 3 * rise + impact_pitch)
    set_bone_deg(rig, "head", rx=-4 * crouch + 2 * rise - 0.35 * impact_pitch)
    for side, bias in (("R", 1), ("L", -1)):
        set_leg_pose(
            rig, side,
            hip_forward_deg=18 * crouch + (8 + 3 * bias) * rise + 0.9 * impact_pitch,
            knee_bend_deg=34 * crouch + (20 + 6 * bias) * rise + 1.6 * impact_pitch,
            ankle_point_deg=(-10 * crouch + 9 * rise - 0.5 * impact_pitch),
        )
        set_arm_pose(
            rig, side,
            arm_raise_deg=arm_rest_deg + 3 * crouch + (6 + profile.arm_spread_deg) * rise + arm_clearance + 0.4 * impact_pitch,
            arm_forward_deg=2 - 16 * crouch + 22 * rise + 0.8 * impact_pitch,
            elbow_bend_deg=5 + 9 * crouch + 19 * rise + 0.7 * impact_pitch,
            wrist_twist_deg=6,
        )
        curl_anim = 0.1 * (crouch + rise) if profile.finger_curl < 0.45 else 0.04 * (crouch + rise)
        set_hand_gesture(rig, side, curl=min(1.0, profile.finger_curl + curl_anim), thumb_oppose=profile.thumb_oppose)
    return profile.height_m * rise, 0.0, 0.0


def place_jump_feet(
    rig: bpy.types.Object, frame: int, origin: Vector, *, profile: JumpProfile,
) -> None:
    """Keep both feet planted at origin during pre-jump crouch & post-landing impact absorption."""
    local = max(1, frame - profile.hold_frames)
    crouch, rise = hop_phases(local, takeoff=profile.takeoff_frame, landing=profile.landing_frame, end=profile.frames)
    if rise > 0.02:
        return
    grounded = 1.0 - smoothstep(rise / 0.02)
    post_impact = _landing_impact(local, profile)
    targets = {
        side: origin + rig.pose.bones[f"foot.{side}"].bone.head_local
        for side in ("L", "R")
    }
    drop = (profile.landing_drop_m * (0.65 * crouch + post_impact)) * grounded
    for side, target in targets.items():
        thigh, shin = (rig.pose.bones[f"{name}.{side}"] for name in ("thigh", "shin"))
        delta = thigh.head - target
        reach = thigh.bone.length + shin.bone.length - 0.001
        drop = max(drop, delta.z - math.sqrt(max(0.0, reach ** 2 - delta.xy.length_squared)))
    pelvis = rig.pose.bones["pelvis"]
    pelvis.location += pelvis.bone.matrix_local.to_3x3().inverted() @ Vector((0, 0, -drop * grounded))
    bpy.context.view_layer.update()
    for side, target in targets.items():
        reach_foot(rig, side, target, Vector((0, -1, 0)))
        rig.pose.bones[f"toe.{side}"].rotation_euler = (0, 0, 0)


@dataclass(frozen=True)
class GaitProfile:
    """Clip length, stride timing and pose amplitudes for a walk or run."""

    frames: int
    cycle_frames: int
    speed: float  # Forward meters per frame at full speed.
    sway_m: float
    hip_swing_deg: float
    knee_lift_deg: float
    lower_spine_pitch_deg: float
    chest_pitch_deg: float
    head_pitch_deg: float
    arm_lift_deg: float
    arm_ramp_deg: float
    arm_swing_deg: float
    elbow_flex_deg: float
    finger_curl: float
    bounce_m: float
    pelvis_yaw_deg: float = 6.0
    chest_yaw_deg: float = -6.7
    stomp_drop_m: float = 0.0
    pelvis_roll_deg: float = 0.0
    chest_roll_deg: float = 0.0
    knee_base_deg: float = 5.0
    stomp_sharpness: float = 1.0


def sample_gait(
    rig: bpy.types.Object, frame: int, *, profile: GaitProfile, arm_rest_deg: float,
) -> tuple[float, float, float]:
    """Apply an opposed arm and leg cycle and return lift, travel and sway."""
    travel = ramped_travel(frame - 1, profile.frames, profile.speed)
    ramp_in = smoothstep((frame - 4) / 7)
    activity = ramp_in * smoothstep((profile.frames - frame) / 9)
    phase = (frame - 6) * math.tau / profile.cycle_frames
    swing = math.sin(phase)

    # Heavy stomp impact pulse: sharp downward knee/pelvis sink right after each foot plant
    # (occurs twice per stride cycle when cos(2*phase) crosses into stance support).
    stomp_pulse = 0.0
    if profile.stomp_drop_m > 0.0:
        # Sharp asymmetric pulse peaking right after heel strike (phase ~ pi/4 and 5*pi/4).
        impact_wave = max(0.0, math.sin(2.0 * phase))
        stomp_pulse = (impact_wave ** (1.6 * profile.stomp_sharpness)) * activity

    set_bone_deg(
        rig,
        "pelvis",
        ry=profile.pelvis_yaw_deg * activity * swing,
        rz=profile.pelvis_roll_deg * activity * swing,
    )
    set_bone_deg(
        rig,
        "spine_01",
        rx=(profile.lower_spine_pitch_deg + 4.5 * stomp_pulse) * activity,
    )
    set_bone_deg(
        rig,
        "spine_02",
        rx=(profile.chest_pitch_deg + 3.0 * stomp_pulse) * activity,
        ry=profile.chest_yaw_deg * activity * swing,
        rz=profile.chest_roll_deg * activity * swing,
    )
    set_bone_deg(
        rig,
        "head",
        rx=(profile.head_pitch_deg - 2.0 * stomp_pulse) * activity,
        ry=1.2 * swing * activity,
    )
    stomp_knee_deg = 220.0 * profile.stomp_drop_m * stomp_pulse
    for side, angle in (("R", phase), ("L", phase + math.pi)):
        step = math.sin(angle)
        lift = (0.5 + 0.5 * math.cos(angle - .25)) ** (2.4 * profile.stomp_sharpness)
        stance_load = max(0.0, -math.cos(angle)) * stomp_pulse
        # High-knee thigh lift during heavy stomp swing phase so each step clearly marches and slams down
        thigh_lift_deg = 22.0 * lift if profile.stomp_drop_m > 0.0 else 0.0
        set_leg_pose(
            rig, side,
            hip_forward_deg=(profile.hip_swing_deg * step + 1 + thigh_lift_deg + 0.35 * stomp_knee_deg * stance_load) * activity,
            knee_bend_deg=(profile.knee_base_deg + profile.knee_lift_deg * lift + stomp_knee_deg * (0.45 + 0.55 * stance_load)) * activity,
            ankle_point_deg=(-8 * step + 4 * math.cos(angle + .5) - 0.30 * stomp_knee_deg * stance_load) * activity,
            toe_bend_deg=12 * ((.5 - .5 * step) ** 2.5) * activity,
        )
        set_arm_pose(
            rig, side, arm_raise_deg=arm_rest_deg + profile.arm_lift_deg * activity + profile.arm_ramp_deg * ramp_in,
            arm_forward_deg=2 - profile.arm_swing_deg * step * activity,
            elbow_bend_deg=5 + (profile.elbow_flex_deg + max(0, -8 * step)) * activity,
            wrist_twist_deg=6,
        )
        set_hand_gesture(rig, side, curl=.14 + profile.finger_curl * activity, thumb_oppose=.10)
    ground_lift = profile.bounce_m * activity * max(0.0, math.cos(phase * 2) - .46)**2
    return ground_lift, travel, profile.sway_m * activity * swing


def place_gait_feet(
    rig: bpy.types.Object, frame: int, origin: Vector, *, profile: GaitProfile, step_height_m: float,
) -> None:
    """Alternate planted feet and ease the swinging ankle between successive footprints."""
    duration = profile.frames - 1
    count = max(2, round(2 * duration / profile.cycle_frames))
    phase = (frame - 1) * count / duration
    step = min(count - 1, int(phase))
    progress = smootherstep(phase - step)

    def footprint(index: int) -> float:
        if index < 0:
            return 0.0
        offset = duration if index >= count - 2 else (index + 1.5) * duration / count
        return ramped_travel(offset, profile.frames, profile.speed)

    targets = {}
    for parity, side in enumerate(("R", "L")):
        swinging = step % 2 == parity
        if swinging:
            start, end = footprint(step - 2), footprint(step)
            distance = start + (end - start) * progress
            height = min(step_height_m, abs(end - start) / 3) * math.sin(math.pi * progress)
        else:
            distance, height = footprint(step - 1), 0.0
        foot = rig.pose.bones[f"foot.{side}"]
        targets[side] = origin + foot.bone.head_local + Vector((0, -distance, height))
        rig.pose.bones[f"toe.{side}"].rotation_euler = (0, 0, 0)

    # Lower the hips only as far as needed to keep both ankle targets within leg reach.
    # Absorb load just after touchdown, fading in and out at the ends of the clip.
    load = max(0.0, math.sin(2 * math.pi * (phase - step)))
    envelope = smoothstep((frame - 1) / 6) * smoothstep((profile.frames - frame) / 6)
    drop = profile.stomp_drop_m * load ** profile.stomp_sharpness * envelope
    for side, target in targets.items():
        thigh, shin = (rig.pose.bones[f"{name}.{side}"] for name in ("thigh", "shin"))
        delta = thigh.head - target
        reach = thigh.bone.length + shin.bone.length - 0.001
        drop = max(drop, delta.z - math.sqrt(max(0.0, reach ** 2 - delta.xy.length_squared)))
    pelvis = rig.pose.bones["pelvis"]
    pelvis.location += pelvis.bone.matrix_local.to_3x3().inverted() @ Vector((0, 0, -drop))
    bpy.context.view_layer.update()
    for side, target in targets.items():
        reach_foot(rig, side, target, Vector((0, -1, 0)))


@dataclass(frozen=True)
class SpinProfile:
    """Reusable in-place pirouette / spin profile with trailing settle frames for cloth QA."""

    frames: int = 96
    pushoff_frame: int = 12
    stop_frame: int = 66
    turns: float = 2.0
    pivot_side: str = "L"  # "L" (+X) or "R" (-X)
    arm_raise_deg: float = 16.0
    arm_forward_deg: float = 24.0
    elbow_bend_deg: float = 48.0
    finish_arm_open_deg: float = 12.0
    prep_drop_m: float = 0.020
    turn_drop_m: float = 0.008
    weight_transfer: float = 0.65
    free_foot_lift_m: float = 0.080
    free_foot_tuck_m: float = 0.055


def sample_spin(
    rig: bpy.types.Object,
    frame: int,
    *,
    profile: SpinProfile,
    arm_rest_deg: float,
) -> tuple[float, float, float]:
    """Push off one foot, spin smoothly around the pivot foot, decelerate to rest, and hold for cloth settle."""
    prep, progress, active = spin_phases(
        frame, pushoff=profile.pushoff_frame, stop=profile.stop_frame, end=profile.frames,
    )
    pivot = profile.pivot_side
    free = "R" if pivot == "L" else "L"
    # Spin toward the pivot side (CCW +ry when pivoting on L/+X).
    spin_dir = 1.0 if pivot == "L" else -1.0
    yaw_deg = spin_dir * profile.turns * 360.0 * progress

    # Single C2-continuous arm envelope: rises into the spin and glides down to rest
    # across the deceleration phase, finishing right as the rotation stops at stop_frame.
    arm_in = smootherstep((frame - (profile.pushoff_frame - 2)) / 10)
    arm_out = 1.0 - smootherstep((frame - (profile.stop_frame - 24)) / 24)
    arm_env = arm_in * arm_out
    # Subtle outward arc during the continuous descent (strictly monotonic as long as bloom < raise span).
    descent_arc = arm_in * arm_out * (1.0 - arm_out)

    set_bone_deg(rig, "pelvis", ry=yaw_deg)
    set_bone_deg(rig, "spine_01", rx=3.5 * prep - 1.5 * active)
    set_bone_deg(rig, "spine_02", rx=4.5 * prep - 2.5 * active, ry=-8.0 * spin_dir * prep)
    set_bone_deg(rig, "neck", rx=-2.0 * prep + 1.0 * arm_env)
    set_bone_deg(rig, "head", rx=-2.5 * prep + 1.5 * arm_env, ry=6.0 * spin_dir * prep)

    # Arms gather gracefully above skirt clearance during the spin, then glide down continuously to rest.
    raise_span = profile.arm_raise_deg - arm_rest_deg
    arc_lift = min(profile.finish_arm_open_deg, max(0.0, 0.30 * raise_span))
    for side in ("L", "R"):
        is_free = side == free
        raise_deg = (
            arm_rest_deg
            + (10.0 if is_free else 6.0) * prep
            + raise_span * arm_env
            + arc_lift * descent_arc
        )
        fwd_deg = (
            2.0
            + (-12.0 if is_free else 10.0) * prep
            + profile.arm_forward_deg * arm_env
        )
        elbow_deg = 5.0 + 14.0 * prep + profile.elbow_bend_deg * arm_env
        set_arm_pose(
            rig,
            side,
            arm_raise_deg=raise_deg,
            arm_forward_deg=fwd_deg,
            arm_roll_deg=-10.0 * arm_env,
            elbow_bend_deg=elbow_deg,
            wrist_twist_deg=6.0 + 14.0 * arm_env,
        )
        set_hand_gesture(rig, side, curl=0.14 - 0.06 * arm_env, splay=0.18 * descent_arc, thumb_oppose=0.10)

    return -profile.prep_drop_m * prep - profile.turn_drop_m * active, 0.0, 0.0


def place_spin_feet(rig: bpy.types.Object, frame: int, origin: Vector, *, profile: SpinProfile) -> None:
    """Keep one ankle fixed during the turn and ease the free foot back to the floor."""
    _, _, active = spin_phases(frame, pushoff=profile.pushoff_frame, stop=profile.stop_frame, end=profile.frames)
    pelvis = rig.pose.bones["pelvis"]
    pivot = profile.pivot_side
    free = "R" if pivot == "L" else "L"
    sign = 1 if pivot == "L" else -1
    feet = {side: rig.pose.bones[f"foot.{side}"].bone for side in (pivot, free)}
    center = pelvis.bone.head_local
    anchor = feet[pivot].head_local
    turn = (pelvis.matrix @ pelvis.bone.matrix_local.inverted()).to_quaternion()
    shift = anchor - center - turn @ ((anchor - center) * (1 - active * profile.weight_transfer))
    shift.z = 0
    pelvis.location += pelvis.bone.matrix_local.to_3x3().inverted() @ shift
    bpy.context.view_layer.update()

    tuck = Vector((sign * profile.free_foot_tuck_m, -profile.free_foot_tuck_m, profile.free_foot_lift_m))
    forward = turn @ Vector((0, -1, 0))
    reach_foot(rig, pivot, origin + anchor, forward, orientation=turn @ feet[pivot].matrix_local.to_quaternion())
    reach_foot(
        rig, free, origin + anchor + turn @ (feet[free].head_local - anchor + tuck * active),
        forward, orientation=turn @ feet[free].matrix_local.to_quaternion(),
    )
