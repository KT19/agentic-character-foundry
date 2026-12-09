"""Thorgrim's authored heavy stomp walk, jump, breathing, and overhead warhammer smash attack."""
from __future__ import annotations

from dataclasses import replace
from functools import partial

import bpy

from app.catalog import assembly_recipe
from app.engine.blender.assembly_motion import FootStep, MotionClip, keyframe_assembly, place_footsteps
from app.engine.blender.combat_motion import SwingAttackProfile, sample_swing_attack
from app.engine.blender.handheld_prop import CylindricalGrip
from app.engine.blender.locomotion import (
    BreatheProfile,
    GaitProfile,
    JumpProfile,
    place_gait_feet,
    place_jump_feet,
    pose_relaxed_arms,
    sample_breathe,
    sample_gait,
    sample_jump,
)
from app.engine.blender.parametric_body.rig import set_arm_pose, set_hand_gesture
from app.engine.motion_catalog import resolve_motion_params

ARM_REST = -14.0

HAMMER_GRIP = CylindricalGrip(
    center_m=(0.0042, 0.0810, -0.0306),
    shaft_axis=(-0.894524, 0.446502, -0.021515),
    radius_m=0.0145,
    half_span_m=0.068,
    finger_rotations_deg={
        "thumb": ((-9.0, -7.0, -2.0), (-5.0, 0.0, -3.0), (-3.0, -2.0, -1.0)),
        "index": ((-41.0, 0.0, 0.0), (-58.0, 0.0, 0.0), (-36.0, 0.0, 0.0)),
        "middle": ((-63.0, 0.0, 0.0), (-70.0, 0.0, 0.0), (-55.0, 0.0, 0.0)),
        "ring": ((-61.0, 0.0, 0.0), (-70.0, 0.0, 0.0), (-48.0, 0.0, 0.0)),
        "pinky": ((-60.0, 0.0, 0.0), (-69.0, 0.0, 0.0), (-39.0, 0.0, 0.0)),
    },
    roll_deg=180.0,
)

_ATTACK_STEPS = (
    FootStep("L", 10, 21, (0.06, -0.28), 0.085),
    FootStep("R", 36, 50, (0.0, -0.24), 0.070),
)


def _load_breathe(slot: str, motions_map: dict[str, str]) -> BreatheProfile:
    raw = dict(resolve_motion_params(motions_map[slot]))
    if "blink_frames" in raw:
        raw["blink_frames"] = tuple(int(f) for f in raw["blink_frames"])
    return BreatheProfile(**raw)


def _load_gait(slot: str, motions_map: dict[str, str]) -> GaitProfile:
    return GaitProfile(**resolve_motion_params(motions_map[slot]))


def _load_jump(slot: str, motions_map: dict[str, str]) -> JumpProfile:
    return JumpProfile(**resolve_motion_params(motions_map[slot]))


def _load_attack(slot: str, motions_map: dict[str, str]) -> SwingAttackProfile:
    raw = dict(resolve_motion_params(motions_map[slot]))
    for vec_key in (
        "ready_wrist_offset", "windup_wrist_offset", "strike_wrist_offset", "follow_wrist_offset",
        "ready_shaft", "windup_shaft", "strike_shaft", "follow_shaft", "elbow_pole",
    ):
        if vec_key in raw:
            raw[vec_key] = tuple(raw[vec_key])
    return SwingAttackProfile(grip=HAMMER_GRIP, **raw)


def _pose_thorgrim_relaxed(rig: bpy.types.Object) -> None:
    """Grounded heavy dwarven stance with both armored fists clenched."""
    pose_relaxed_arms(rig, arm_rest_deg=ARM_REST)
    for side in ("L", "R"):
        set_arm_pose(rig, side, arm_raise_deg=ARM_REST + 2.0, arm_forward_deg=6.0, elbow_bend_deg=16.0, wrist_twist_deg=6.0)
        set_hand_gesture(rig, side, curl=0.68, thumb_oppose=0.55)


def _sample_heavy_walk(
    rig: bpy.types.Object,
    frame: int,
    *,
    profile: GaitProfile,
) -> tuple[float, float, float]:
    """Unarmed heavy high-knee stomping walk with both armored arms swinging powerfully."""
    res = sample_gait(rig, frame, profile=profile, arm_rest_deg=ARM_REST)
    for side in ("L", "R"):
        set_hand_gesture(rig, side, curl=0.72, thumb_oppose=0.60)
    return res


def keyframe_thorgrim(
    rig: bpy.types.Object,
    boots: list[bpy.types.Object],
    motion_names: list[str],
    arm_offset_cm: float,
    *,
    settings: dict[str, dict[str, float]],
) -> tuple[dict[str, dict[str, int]], BreatheProfile]:
    """Bake Thorgrim's idle, heavy stomp walk, heavy jump, and warhammer smash attack clips."""
    motions_map: dict[str, str] = assembly_recipe("thorgrim_warden")["motions"]
    breathe_profile = _load_breathe("breathe", motions_map)
    walk_base = _load_gait("walk", motions_map)
    jump_base = _load_jump("jump", motions_map)
    attack_profile = _load_attack("attack", motions_map)

    walk_cfg = settings["walk"]
    walk = replace(
        walk_base,
        cycle_frames=round(walk_cfg["cycle_frames"]),
        speed=walk_base.speed * walk_cfg["speed_pct"] / 100.0,
        stomp_drop_m=walk_cfg["stomp_drop_mm"] / 1000.0,
        arm_swing_deg=walk_cfg["arm_swing_deg"],
    )
    jump = replace(jump_base, height_m=settings["jump"]["height_cm"] / 100.0)

    clips = (
        MotionClip(
            "breathe",
            breathe_profile.frames,
            partial(sample_breathe, profile=breathe_profile, arm_rest_deg=ARM_REST),
        ),
        MotionClip(
            "walk",
            walk.frames,
            partial(_sample_heavy_walk, profile=walk),
            place_feet=partial(place_gait_feet, profile=walk, step_height_m=0.10),
        ),
        MotionClip(
            "jump",
            jump.frames + jump.hold_frames,
            partial(sample_jump, profile=jump, arm_rest_deg=ARM_REST),
            touchdown_offset=jump.landing_frame - 1 + jump.hold_frames,
            place_feet=partial(place_jump_feet, profile=jump),
        ),
        MotionClip(
            "attack",
            attack_profile.frames,
            partial(sample_swing_attack, profile=attack_profile),
            pose_with_shoulder_offset=True,
            place_feet=partial(place_footsteps, steps=_ATTACK_STEPS),
        ),
    )

    sole_prefixes = ("Thorgrim_BootSole_", "Thorgrim_Boot_", "Thorgrim_BootSabaton_", "Thorgrim_BootToeCap_")
    soles = {
        side: [b for b in boots if b.name.endswith(f"_{side}") and b.name.startswith(sole_prefixes)]
        for side in ("L", "R")
    }
    baked_clips = keyframe_assembly(
        rig,
        soles,
        [clip for clip in clips if clip.name in motion_names],
        relaxed_pose=_pose_thorgrim_relaxed,
        arm_offset_cm=arm_offset_cm,
        action_name="Thorgrim_Heavy_Timeline",
    )
    return baked_clips, breathe_profile
