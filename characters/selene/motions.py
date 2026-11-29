"""Selene's authored poses, clip timings and staff swing."""
from __future__ import annotations

from dataclasses import replace
from functools import partial

import bpy
from app.catalog import assembly_recipe
from app.engine.blender.assembly_motion import FootStep, MotionClip, keyframe_assembly, place_footsteps
from app.engine.blender.cloth_shapes import keyframe_fabric_corrective
from app.engine.blender.combat_motion import SwingAttackProfile, sample_swing_attack
from app.engine.blender.handheld_prop import CylindricalGrip
from app.engine.blender.locomotion import (
    BreatheProfile, GaitProfile, JumpProfile, SpinProfile,
    place_spin_feet, pose_relaxed_arms, sample_breathe, sample_gait, sample_jump, sample_spin,
)
from app.engine.motion_catalog import resolve_motion_params


ARM_REST = -20.0
STAFF_GRIP_HEIGHT_M = .59
STAFF_GRIP = CylindricalGrip(
    center_m=(0, .081, -.020),
    shaft_axis=(-1, .26, 0),
    radius_m=.0115,
    half_span_m=.038,
    finger_rotations_deg={
        "thumb": ((-41.9, -30.9, -3.1), (-33.4, 0, -12.2), (-23, -9.4, -5.2)),
        "index": ((-47.8, 0, 0), (-65.3, 0, 0), (-46, 0, 0)),
        "middle": ((-68.5, 0, 0), (-71.6, 0, 0), (-62.4, 0, 0)),
        "ring": ((-64.6, 0, 0), (-72.9, 0, 0), (-51.3, 0, 0)),
        "pinky": ((-62.3, 0, 0), (-70.3, 0, 0), (-37.6, 0, 0)),
    },
)

_RECIPE_MOTIONS: dict[str, str] = assembly_recipe("selene_mage")["motions"]


def _load_breathe(slot: str) -> BreatheProfile:
    raw = dict(resolve_motion_params(_RECIPE_MOTIONS[slot]))
    if "blink_frames" in raw:
        raw["blink_frames"] = tuple(int(f) for f in raw["blink_frames"])
    return BreatheProfile(**raw)


def _load_gait(slot: str) -> GaitProfile:
    return GaitProfile(**resolve_motion_params(_RECIPE_MOTIONS[slot]))


def _load_jump(slot: str) -> JumpProfile:
    return JumpProfile(**resolve_motion_params(_RECIPE_MOTIONS[slot]))


def _load_spin(slot: str) -> SpinProfile:
    return SpinProfile(**resolve_motion_params(_RECIPE_MOTIONS[slot]))


def _load_swing_attack(slot: str, grip: CylindricalGrip) -> SwingAttackProfile:
    raw = dict(resolve_motion_params(_RECIPE_MOTIONS[slot]))
    for vec_key in (
        "ready_wrist_offset", "windup_wrist_offset", "strike_wrist_offset", "follow_wrist_offset",
        "ready_shaft", "windup_shaft", "strike_shaft", "follow_shaft", "elbow_pole",
    ):
        if vec_key in raw:
            raw[vec_key] = tuple(raw[vec_key])
    return SwingAttackProfile(grip=grip, **raw)


_BREATHE = _load_breathe("breathe")
BREATHE_PROFILE = _BREATHE
_WALK = _load_gait("walk")
_RUN = _load_gait("run")
_SPIN = _load_spin("spin")
_JUMP = _load_jump("jump")
_ATTACK = _load_swing_attack("attack", STAFF_GRIP)
ATTACK_FRAMES = _ATTACK.frames
_ATTACK_STEPS = (
    FootStep("L", 8, 18, (.09, -.35), .075),
    FootStep("R", 32, 46, (0, -.30), .065),
)


def _attack(rig: bpy.types.Object, frame: int, *, settings: dict[str, float]) -> tuple[float, float, float]:
    return sample_swing_attack(
        rig,
        frame,
        profile=_ATTACK,
        wrist_out_m=settings["wrist_out_mm"] / 1000.0,
        wrist_height_m=settings["wrist_height_mm"] / 1000.0,
        body_turn_scale=settings["body_turn_pct"] / 100.0,
        step_scale=settings["step_cm"] / 35.0,
        min_elbow_bend_deg=settings["elbow_min_deg"],
    )


def keyframe_attack_mantle(cape: bpy.types.Object, clip: dict[str, int]) -> None:
    """Lift the right edge (-X) as the shoulder opens, then lower it during recovery."""
    keyframe_fabric_corrective(
        cape, "Right shoulder clearance", clip["start"], clip["end"],
        axis=(-1, 0, 0), onset_m=.045, falloff_m=.130, offset_m=(-.0063, 0, .024),
        open_frames=(4, 12), close_frames=(38, 43),
    )


def _tuned_gait(profile: GaitProfile, settings: dict[str, float]) -> GaitProfile:
    return replace(
        profile, cycle_frames=round(settings["cycle_frames"]), speed=profile.speed * settings["speed_pct"] / 100,
        arm_swing_deg=settings["arm_swing_deg"], chest_pitch_deg=settings.get("lean_deg", profile.chest_pitch_deg),
    )


def keyframe_selene(rig, boots, motion_names, arm_offset_cm: float,
                     *, settings: dict[str, dict[str, float]]) -> dict[str, dict[str, int]]:
    """Bake the selected motion poses in Selene's review order."""
    walk = _tuned_gait(_WALK, settings["walk"])
    run = _tuned_gait(_RUN, settings["run"])
    jump = replace(_JUMP, height_m=settings["jump"]["height_cm"] / 100, arm_spread_deg=settings["jump"]["arm_spread_deg"])
    spin_clearance = settings["spin"]["arm_clearance_deg"]
    spin = replace(
        _SPIN,
        arm_raise_deg=_SPIN.arm_raise_deg + spin_clearance,
    )
    attack = settings["attack"]
    steps = tuple(replace(step, offset_xy=(step.offset_xy[0], step.offset_xy[1] * attack["step_cm"] / 35))
                  for step in _ATTACK_STEPS)
    clips = (
        MotionClip(
            "breathe", _BREATHE.frames,
            partial(sample_breathe, profile=_BREATHE, arm_rest_deg=ARM_REST + settings["idle"]["arm_lift_deg"]),
        ),
        MotionClip("walk", walk.frames, partial(sample_gait, profile=walk, arm_rest_deg=ARM_REST + settings["walk"]["arm_clearance_deg"])),
        MotionClip("jump", jump.frames + jump.hold_frames, partial(sample_jump, profile=jump, arm_rest_deg=ARM_REST + settings["jump"]["arm_clearance_deg"]),
                   touchdown_offset=jump.landing_frame - 1 + jump.hold_frames),
        MotionClip("run", run.frames, partial(sample_gait, profile=run, arm_rest_deg=ARM_REST)),
        MotionClip(
            "attack", ATTACK_FRAMES, partial(_attack, settings=attack), pose_with_shoulder_offset=True,
            place_feet=partial(place_footsteps, steps=steps),
        ),
        MotionClip(
            "spin", spin.frames, partial(sample_spin, profile=spin, arm_rest_deg=ARM_REST + spin_clearance),
            place_feet=partial(place_spin_feet, profile=spin),
        ),
    )
    soles = {
        side: [boot for boot in boots if boot.name in {f"{part}_{side}" for part in ("Boot", "BootHeel", "BootSoleGold")}]
        for side in ("L", "R")
    }
    return keyframe_assembly(
        rig, soles, [clip for clip in clips if clip.name in motion_names],
        relaxed_pose=partial(pose_relaxed_arms, arm_rest_deg=ARM_REST + settings["idle"]["arm_lift_deg"]),
        arm_offset_cm=arm_offset_cm, action_name="Selene_Cloth_Timeline",
    )
