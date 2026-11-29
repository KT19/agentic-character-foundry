"""Procedural parametric body deformation & joint regression (Blender-side, dependency-free).

Accepts plain dict[str, float] parameter maps so it runs directly inside Blender's embedded
Python without requiring Pydantic or external packages.
"""
from __future__ import annotations

import json
import math
from typing import Mapping

import bmesh
import bpy
from mathutils import Vector

from app.engine.motion_timing import smoothstep


def taper_horizontal_section(body, center: Vector, *, transition_m: float, radial_scale: float) -> None:
    """Reduce upper cross-sections smoothly around the supplied vertical axis."""
    for vertex in body.data.vertices:
        point = vertex.co
        scale = 1 - (1 - radial_scale) * smoothstep((point.z - center.z) / transition_m)
        point.x = center.x + (point.x - center.x) * scale
        point.y = center.y + (point.y - center.y) * scale
    body.data.update()


def taper_body_above(
    body: bpy.types.Object, joint_z: float, *, transition_m: float, cap_height_m: float,
    radial_scale: float, back_shift_m: float,
) -> None:
    """Compress a placeholder head inside the fitted portrait while retaining the neck surface."""
    bm = bmesh.new()
    try:
        bm.from_mesh(body.data)
        for vertex in bm.verts:
            if vertex.co.z > joint_z:
                t = min(1.0, (vertex.co.z - joint_z) / transition_m)
                scale = 1 - (1 - radial_scale) * t
                vertex.co.x *= scale
                vertex.co.y = vertex.co.y * scale + back_shift_m * t
                vertex.co.z = joint_z + cap_height_m * math.sin(t * math.pi * 0.5)
        bm.to_mesh(body.data)
    finally:
        bm.free()
    body.data.update()

DEFAULT_PARAMS: dict[str, float] = {
    "height_m": 1.65,
    "head_scale": 0.0,
    "neck_length": 0.0,
    "neck_thickness": 0.0,
    "leg_length_ratio": 0.0,
    "arm_length_ratio": 0.0,
    "shoulder_width": 0.0,
    "chest_width": 0.0,
    "chest_depth": 0.0,
    "bust_size": 0.38,
    "waist_width": 0.0,
    "waist_depth": 0.0,
    "hip_width": 0.0,
    "hip_depth": 0.0,
    "arm_thickness": 0.0,
    "thigh_thickness": 0.0,
    "calf_thickness": 0.0,
    "hand_scale": 0.0,
    "foot_scale": 0.0,
    "muscle_tone": 0.0,
}

CANONICAL_JOINTS: dict[str, Vector] = {
    "pelvis": Vector((0.0, 0.004, 0.890)),
    "spine_waist": Vector((0.0, 0.004, 1.045)),
    "spine_chest": Vector((0.0, 0.003, 1.210)),
    "neck": Vector((0.0, 0.006, 1.375)),
    "head": Vector((0.0, 0.002, 1.460)),
    "head_top": Vector((0.0, 0.002, 1.645)),
    # Blender convention (facing -Y, up +Z): -X is Right (R), +X is Left (L).
    "clavicle_R": Vector((-0.032, -0.018, 1.325)),
    "shoulder_R": Vector((-0.145, 0.004, 1.298)),
    "elbow_R": Vector((-0.292, 0.014, 1.080)),
    "wrist_R": Vector((-0.418, -0.013, 0.870)),
    "palm_R": Vector((-0.456, -0.019, 0.806)),
    "clavicle_L": Vector((0.032, -0.018, 1.325)),
    "shoulder_L": Vector((0.145, 0.004, 1.298)),
    "elbow_L": Vector((0.292, 0.014, 1.080)),
    "wrist_L": Vector((0.418, -0.013, 0.870)),
    "palm_L": Vector((0.456, -0.019, 0.806)),
    "hip_R": Vector((-0.064, 0.004, 0.840)),
    "knee_R": Vector((-0.062, -0.002, 0.422)),
    "ankle_R": Vector((-0.063, 0.004, 0.080)),
    "ball_R": Vector((-0.064, -0.105, 0.016)),
    "toe_R": Vector((-0.064, -0.165, 0.009)),
    "hip_L": Vector((0.064, 0.004, 0.840)),
    "knee_L": Vector((0.062, -0.002, 0.422)),
    "ankle_L": Vector((0.063, 0.004, 0.080)),
    "ball_L": Vector((0.064, -0.105, 0.016)),
    "toe_L": Vector((0.064, -0.165, 0.009)),
}


def _gauss(val: float, center: float, sigma: float) -> float:
    return math.exp(-((val - center) / sigma) ** 2)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / max(1e-8, edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _arm_region_weight(x: float, z: float) -> float:
    ax = abs(x)
    boundary_x = 0.150 if z > 1.15 else 0.175
    return _smoothstep(boundary_x - 0.022, boundary_x + 0.025, ax) * _smoothstep(0.68, 0.78, z)


def _merge_params(raw: Mapping[str, float]) -> dict[str, float]:
    out = dict(DEFAULT_PARAMS)
    for key, val in raw.items():
        if key in out:
            out[key] = float(val)
    return out


def deform_vertex(co: Vector, p: dict[str, float]) -> Vector:
    """Evaluate parametric displacement on a canonical 1.65 m template coordinate."""
    x, y, z = co.x, co.y, co.z
    ax = abs(x)
    sx = 1.0 if x >= 0.0 else -1.0

    w_arm = _arm_region_weight(x, z)
    w_torso = (1.0 - w_arm) * _smoothstep(0.76, 0.84, z) * (1.0 - _smoothstep(1.36, 1.43, z))
    w_leg = (1.0 - w_arm) * (1.0 - _smoothstep(0.76, 0.86, z))
    w_head = _smoothstep(1.44, 1.48, z)
    w_neck = _gauss(z, 1.415, 0.045) * (1.0 - w_arm)

    dx, dy, dz = 0.0, 0.0, 0.0

    # 1. Shoulder width
    w_sh_zone = _smoothstep(1.12, 1.30, z) * (1.0 - _smoothstep(1.35, 1.42, z))
    sh_shift = 0.032 * p["shoulder_width"]
    dx += sx * sh_shift * (w_sh_zone * (1.0 - w_arm) * min(1.0, ax / 0.12) + w_arm)

    # 2. Chest ribcage
    w_chest = _gauss(z, 1.21, 0.095) * w_torso
    dx += x * (0.14 * p["chest_width"]) * w_chest
    dy += y * (0.16 * p["chest_depth"]) * w_chest

    # 3. Bust
    bust = p["bust_size"]
    if bust > 0.0 and y < -0.010 and w_torso > 0.0:
        bx = 0.056 + 0.008 * p["shoulder_width"]
        bz = 1.188 - 0.008 * bust
        sigma_z = 0.060 if z >= bz else 0.042
        front_w = _smoothstep(0.015, 0.060, -y)
        w_lobe = _gauss(ax, bx, 0.048) * _gauss(z, bz, sigma_z) * front_w
        dy -= (0.068 * bust) * w_lobe * w_torso
        dz -= (0.014 * bust) * w_lobe * w_torso
        dx += sx * (0.010 * bust) * w_lobe * w_torso
        w_under = _gauss(ax, bx, 0.054) * _gauss(z, bz - 0.058, 0.018) * front_w
        dy += (0.009 * bust) * w_under * w_torso

    # 4. Waist
    w_waist = _gauss(z, 1.045, 0.078) * w_torso
    dx += x * (0.20 * p["waist_width"]) * w_waist
    dy += y * (0.18 * p["waist_depth"]) * w_waist

    # 5. Hip & glutes
    w_hip = _gauss(z, 0.875, 0.110) * (1.0 - w_arm)
    dx += x * (0.16 * p["hip_width"]) * w_hip
    dy += y * ((0.24 if y > 0.0 else 0.10) * p["hip_depth"]) * w_hip

    # 6. Neck
    dx += x * (0.20 * p["neck_thickness"]) * w_neck
    dy += y * (0.18 * p["neck_thickness"]) * w_neck
    dz += (0.024 * p["neck_length"]) * _smoothstep(1.37, 1.45, z)

    # 7. Head scale
    if w_head > 0.0 and abs(p["head_scale"]) > 1e-6:
        h_scale = 0.14 * p["head_scale"]
        dx += x * h_scale * w_head
        dy += y * h_scale * w_head
        dz += (z - 1.548) * h_scale * w_head

    # 8. Arms & hands
    if w_arm > 0.0:
        sh_origin = Vector((sx * 0.145, 0.004, 1.298))
        arm_dir = Vector((sx * 0.52, -0.08, -0.85)).normalized()
        rel = Vector((x, y, z)) - sh_origin
        along = max(0.0, rel.dot(arm_dir))
        radial = rel - arm_dir * along
        w_hand = _smoothstep(0.48, 0.54, along)
        rad_scale = (0.24 * p["arm_thickness"] + 0.12 * p["muscle_tone"] * _gauss(along, 0.12, 0.09)) * (1.0 - w_hand)
        disp_arm = arm_dir * (along * 0.12 * p["arm_length_ratio"]) + radial * rad_scale
        if w_hand > 0.0 and abs(p["hand_scale"]) > 1e-6:
            wrist_pt = sh_origin + arm_dir * 0.505
            disp_arm += (Vector((x, y, z)) - wrist_pt) * (0.18 * p["hand_scale"]) * w_hand
        dx += disp_arm.x * w_arm
        dy += disp_arm.y * w_arm
        dz += disp_arm.z * w_arm

    # 9. Legs & feet
    if w_leg > 0.0:
        leg_cx = sx * 0.066
        w_thigh = _gauss(z, 0.63, 0.13)
        w_calf = _gauss(z, 0.29, 0.10)
        w_foot = 1.0 - _smoothstep(0.055, 0.095, z)
        leg_rad = (0.22 * p["thigh_thickness"] * w_thigh + 0.24 * p["calf_thickness"] * w_calf) * (1.0 - w_foot)
        dx += (x - leg_cx) * leg_rad * w_leg
        dy += y * leg_rad * w_leg
        if w_foot > 0.0 and abs(p["foot_scale"]) > 1e-6:
            fs = 0.18 * p["foot_scale"] * w_foot
            dx += (x - leg_cx) * fs
            dy += y * fs
            dz += z * fs * 0.5

    # 10. Leg length ratio
    if abs(p["leg_length_ratio"]) > 1e-6:
        leg_stretch = 0.075 * p["leg_length_ratio"]
        dz += leg_stretch * (z / 0.80) if z < 0.80 else leg_stretch

    return Vector((x + dx, y + dy, z + dz))


def apply_body_parameters(
    obj: bpy.types.Object,
    canonical_coords: list[Vector],
    raw_params: Mapping[str, float],
) -> dict[str, list[float]]:
    """Apply parameters to mesh vertices in-place and return regressed joint coordinates J(beta)."""
    params = _merge_params(raw_params)
    mesh = obj.data
    deformed = [deform_vertex(co, params) for co in canonical_coords]

    min_z = min(v.z for v in deformed)
    max_z = max(v.z for v in deformed)
    h_scale = params["height_m"] / max(1e-6, max_z - min_z)

    for vert, co in zip(mesh.vertices, deformed):
        vert.co.x = co.x * h_scale
        vert.co.y = co.y * h_scale
        vert.co.z = (co.z - min_z) * h_scale
    mesh.update()

    joints: dict[str, list[float]] = {}
    for name, jco in CANONICAL_JOINTS.items():
        dj = deform_vertex(jco, params)
        joints[name] = [
            round(dj.x * h_scale, 5),
            round(dj.y * h_scale, 5),
            round((dj.z - min_z) * h_scale, 5),
        ]

    if "canonical_finger_joints" in obj:
        raw_fingers = json.loads(obj["canonical_finger_joints"])
        for key, pts in raw_fingers.items():
            for idx, pt in enumerate(pts):
                dj = deform_vertex(Vector(pt), params)
                joints[f"{key}_{idx}"] = [
                    round(dj.x * h_scale, 5),
                    round(dj.y * h_scale, 5),
                    round((dj.z - min_z) * h_scale, 5),
                ]
    return joints


def bake_preset_shape_keys(
    obj: bpy.types.Object,
    canonical_coords: list[Vector],
    presets: Mapping[str, Mapping[str, float]],
    base_params: Mapping[str, float],
) -> None:
    """Bake named parameter presets as Blender Shape Keys on the fixed-topology template."""
    obj.shape_key_clear()
    obj.shape_key_add(name="Basis", from_mix=False)
    for preset_name, preset_params in presets.items():
        apply_body_parameters(obj, canonical_coords, preset_params)
        sk = obj.shape_key_add(name=preset_name, from_mix=False)
        for sk_v, m_v in zip(sk.data, obj.data.vertices):
            sk_v.co = m_v.co.copy()
    apply_body_parameters(obj, canonical_coords, base_params)
