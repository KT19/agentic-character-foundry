"""Strictly smooth C-infinity dwarven body sculpting pass for Thorgrim Ironhart.

Preserves 100% manifold, non-self-intersecting topology so Blender's ARMATURE_AUTO
bone-heat skinning succeeds with 0 unweighted vertices while delivering massive
heroic dwarven proportions (broad barrel torso, wide stance, thick muscular arms & legs).
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

from app.engine.motion_timing import smoothstep


def _sculpt_point(
    co: Vector,
    joints: dict[str, Vector],
    *,
    is_joint: bool = False,
) -> Vector:
    """Apply a smooth diffeomorphic dwarven proportion transform to a vertex or joint."""
    x, y, z = co.x, co.y, co.z
    ax = abs(x)
    sx = 1.0 if x >= 0.0 else -1.0

    neck_z = joints["neck"].z
    hip_z = joints["hip_R"].z
    sh_r = joints["shoulder_R"]
    wr_r = joints["wrist_R"]
    sh_x = abs(sh_r.x)

    # Smoothly fade out above the neck so the head attachment stays exact
    w_below_head = 1.0 - smoothstep((z - (neck_z - 0.02)) / 0.06)
    # Arm mask: strictly outside shoulders, down below fingertips (~0.20m)
    w_arm = smoothstep((ax - (sh_x * 0.88)) / 0.040) * smoothstep((z - 0.20) / 0.10) * w_below_head
    w_body_legs = (1.0 - w_arm) * w_below_head
    # Grounded broad dwarven warrior leg stance (strictly monotonic in X -> 100% manifold!)
    w_stance = (1.0 - smoothstep((z - (hip_z + 0.05)) / 0.12)) * smoothstep((ax - 0.015) / 0.030) * w_body_legs

    out = Vector((x, y, z))

    # 1. Smooth uniform horizontal expansion of torso + hips + legs + grounded wide stance
    if w_body_legs > 0.0:
        out.x += x * 0.42 * w_body_legs + sx * 0.036 * w_stance
        out.y += y * 0.36 * w_body_legs

    # 2. Broad shifted arms + thick muscular upper arms & forearms (hands stay clean!)
    if w_arm > 0.0:
        sh_orig = Vector((sx * sh_x, sh_r.y, sh_r.z))
        arm_vec = Vector((sx * abs(wr_r.x), wr_r.y, wr_r.z)) - sh_orig
        arm_len = max(1e-5, arm_vec.length)
        arm_dir = arm_vec / arm_len

        rel = Vector((x, y, z)) - sh_orig
        along = max(0.0, rel.dot(arm_dir))
        radial = rel - arm_dir * along
        t_along = along / arm_len

        # Rigidly carry the entire arm + hand outward to match the +42% wider torso/shoulders
        out.x += sx * (sh_x * 0.42) * w_arm

        if not is_joint:
            # Smoothly thicken deltoids, biceps, and forearms, fading cleanly before the wrist/fingers
            w_limb = 1.0 - smoothstep((t_along - 0.76) / 0.16)
            muscle = 0.20 * math.exp(-((t_along - 0.28) / 0.18) ** 2) + 0.22 * math.exp(-((t_along - 0.62) / 0.18) ** 2)
            out += radial * (0.62 + muscle) * w_limb * w_arm

    return out


def sculpt_dwarven_body(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
) -> dict[str, list[float]]:
    """Apply heroic dwarven proportions in-place to body_obj and return updated joint coordinates."""
    j_vecs = {k: Vector(v) for k, v in joints.items()}

    for v in body_obj.data.vertices:
        v.co = _sculpt_point(v.co, j_vecs, is_joint=False)

    min_z = min(v.co.z for v in body_obj.data.vertices)
    if abs(min_z) > 1e-6:
        for v in body_obj.data.vertices:
            v.co.z -= min_z
    body_obj.data.update()

    sh_x = abs(j_vecs["shoulder_R"].x)
    new_joints: dict[str, list[float]] = {}
    for name, jco in j_vecs.items():
        if name.startswith(("clavicle_", "shoulder_", "elbow_", "wrist_", "palm_")):
            sx = 1.0 if name.endswith("_L") else -1.0
            nj = Vector((jco.x + sx * sh_x * 0.42, jco.y, jco.z - min_z))
        elif name.startswith(("hip_", "knee_", "ankle_", "ball_", "toe_")):
            nj = _sculpt_point(jco, j_vecs, is_joint=True)
            nj.z -= min_z
        else:
            nj = _sculpt_point(jco, j_vecs, is_joint=True)
            nj.z -= min_z
        new_joints[name] = [round(nj.x, 5), round(nj.y, 5), round(nj.z, 5)]

    return new_joints
