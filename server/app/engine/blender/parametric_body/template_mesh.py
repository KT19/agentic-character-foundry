"""Watertight, single-component, all-quad anime base body template builder (Blender bmesh).

Topology overview (canonical 1.65 m A-pose, Z-up, -Y forward, +X character right):
- Torso / neck / head: 14-vertex symmetric rings with clean quad crown cap.
- Pelvis -> legs: 2-quad crotch bridge splitting into two independent 8-vertex leg loops,
  extruded down to ankles and forward into all-quad feet resting on Z = 0.
- Torso -> arms: 2x3 quad shoulder openings (10-vertex loops) extruded along an A-pose
  into arms, wrists, palms, and 5 articulated fingers (4 inset palm-tip quads + 1 thumb).
- Subdivision (Catmull-Clark level 2) + subtle anatomical sculpting produces a smooth,
  fixed-topology template mesh suitable for continuous parametric deformation.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import bmesh
import bpy
from mathutils import Vector


# 14-vertex ring angles (radians from -Y forward; +X is positive angle).
# Pairs (0,13) front-center and (6,7) back-center straddle X = 0 symmetrically.
# Indices 2,3,4 form the right side; 9,10,11 form the left side.
TORSO_ANGLES_DEG = [
    12.0, 40.0, 68.0, 90.0, 112.0, 140.0, 168.0,
    -168.0, -140.0, -112.0, -90.0, -68.0, -40.0, -12.0,
]


@dataclass
class TopologyReport:
    vertex_count: int
    face_count: int
    quad_count: int
    non_quad_count: int
    boundary_edges: int
    non_manifold_edges: int
    connected_components: int
    is_watertight_single_quad: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "vertex_count": self.vertex_count,
            "face_count": self.face_count,
            "quad_count": self.quad_count,
            "non_quad_count": self.non_quad_count,
            "boundary_edges": self.boundary_edges,
            "non_manifold_edges": self.non_manifold_edges,
            "connected_components": self.connected_components,
            "is_watertight_single_quad": self.is_watertight_single_quad,
        }


def _ring_xy(angle_deg: float, rx: float, ry_front: float, ry_back: float, power: float = 2.0) -> tuple[float, float]:
    rad = math.radians(angle_deg)
    s = math.sin(rad)
    c = math.cos(rad)
    e = 2.0 / power
    x = rx * math.copysign(abs(s) ** e, s)
    ry = ry_front if c >= 0.0 else ry_back
    y = -ry * math.copysign(abs(c) ** e, c)
    return x, y


def _new_face(bm: bmesh.types.BMesh, verts: list[bmesh.types.BMVert]) -> bmesh.types.BMFace:
    return bm.faces.new(verts)


def _bridge_loops(
    bm: bmesh.types.BMesh,
    loop_a: list[bmesh.types.BMVert],
    loop_b: list[bmesh.types.BMVert],
    skip_indices: set[int] | None = None,
) -> None:
    n = len(loop_a)
    assert len(loop_b) == n
    skip = skip_indices or set()
    for i in range(n):
        if i in skip:
            continue
        j = (i + 1) % n
        _new_face(bm, [loop_a[i], loop_a[j], loop_b[j], loop_b[i]])


def _build_leg(
    bm: bmesh.types.BMesh,
    start_loop: list[bmesh.types.BMVert],
    side: float,  # +1.0 right, -1.0 left
) -> None:
    """Extrude an 8-vertex leg loop down to ankle and forward into an all-quad foot."""
    # Canonical 8 angles around the leg center:
    # 0: front, 1: front-out, 2: out, 3: back-out, 4: back, 5: back-in, 6: in-back, 7: in-front
    # Note: start_loop from pelvis is ordered [0:front-in, 1:front, 2:front-out, 3:out,
    # 4:back-out, 5:back, 6:back-in, 7:crotch-in] for right (+1).
    leg_angles_deg = [18.0, 48.0, 82.0, 118.0, 152.0, 188.0, -130.0, -52.0]

    # (z, cx_abs, cy, rx, ry)
    sections = [
        (0.752, 0.060, 0.002, 0.064, 0.068),  # upper thigh (fuller, closer inner thigh)
        (0.640, 0.065, 0.002, 0.058, 0.061),  # mid thigh
        (0.525, 0.064, 0.001, 0.048, 0.050),  # lower thigh
        (0.458, 0.063, -0.003, 0.041, 0.044), # above knee
        (0.422, 0.062, -0.005, 0.039, 0.042), # knee
        (0.386, 0.062, 0.002, 0.038, 0.040),  # below knee
        (0.300, 0.064, 0.011, 0.044, 0.048),  # calf peak (natural curve)
        (0.185, 0.063, 0.008, 0.032, 0.035),  # lower shin
        (0.080, 0.063, 0.004, 0.027, 0.030),  # ankle
        (0.036, 0.063, 0.006, 0.028, 0.033),  # heel mid
        (0.000, 0.063, 0.006, 0.026, 0.031),  # sole rear
    ]

    rings: list[list[bmesh.types.BMVert]] = [start_loop]
    for z, cx_abs, cy, rx, ry in sections:
        ring: list[bmesh.types.BMVert] = []
        for deg in leg_angles_deg:
            rad = math.radians(deg)
            lx = rx * math.sin(rad)
            ly = -ry * math.cos(rad)
            x = side * (cx_abs + lx)
            y = cy + ly
            ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)

    # Bridge leg rings down to heel_mid; skip the front 2 quads between ankle->heel_mid->sole_rear
    # Wait: keep ankle->heel_mid closed, open the front 2 quads between heel_mid and sole_rear!
    for idx in range(len(rings) - 1):
        is_last = idx == len(rings) - 2
        # Front-facing edges on our leg_angles_deg are (0,1) and (7,0)
        skip = {0, 7} if is_last else None
        if side > 0:
            _bridge_loops(bm, rings[idx], rings[idx + 1], skip_indices=skip)
        else:
            _bridge_loops(bm, rings[idx + 1], rings[idx], skip_indices=skip)

    # Close sole_rear (8-vertex loop) with 3 quads: (0,1,2,7), (2,3,6,7), (3,4,5,6)
    sr = rings[-1]
    sole_quads = [
        [sr[0], sr[1], sr[2], sr[7]],
        [sr[2], sr[3], sr[6], sr[7]],
        [sr[3], sr[4], sr[5], sr[6]],
    ]
    for q in sole_quads:
        _new_face(bm, q if side < 0 else list(reversed(q)))

    # Extrude foot forward (-Y) from the 6-vertex opening between heel_mid (hm) and sole_rear (sr):
    # Top 3 verts: hm[7], hm[0], hm[1]; Bottom 3 verts: sr[7], sr[0], sr[1]
    hm = rings[-2]
    foot_loop_0 = [hm[7], hm[0], hm[1], sr[1], sr[0], sr[7]]

    cx = side * 0.066
    # Foot profiles going forward: (y_front, z_top_mid, z_top_side, half_w_in, half_w_out)
    foot_sections = [
        (-0.048, 0.042, 0.032, 0.025, 0.029),  # instep
        (-0.105, 0.028, 0.021, 0.028, 0.033),  # ball of foot
        (-0.148, 0.019, 0.014, 0.023, 0.026),  # toe box
        (-0.165, 0.011, 0.008, 0.016, 0.018),  # toe tip
    ]

    foot_loops = [foot_loop_0]
    for yf, z_mid, z_side, w_in, w_out in foot_sections:
        x_in = cx - side * w_in
        x_mid = cx + side * (w_out - w_in) * 0.2
        x_out = cx + side * w_out
        z_bot = 0.0 if yf > -0.155 else 0.003
        loop = [
            bm.verts.new((x_in, yf, z_side)),
            bm.verts.new((x_mid, yf, z_mid)),
            bm.verts.new((x_out, yf, z_side)),
            bm.verts.new((x_out, yf, z_bot)),
            bm.verts.new((x_mid, yf, z_bot)),
            bm.verts.new((x_in, yf, z_bot)),
        ]
        foot_loops.append(loop)

    for idx in range(len(foot_loops) - 1):
        a, b = foot_loops[idx], foot_loops[idx + 1]
        if side > 0:
            _bridge_loops(bm, a, b)
        else:
            _bridge_loops(bm, b, a)

    # Cap toe tip (6-vertex loop: top [0,1,2], bottom [5,4,3]) with 2 quads
    tip = foot_loops[-1]
    cap_quads = [
        [tip[0], tip[1], tip[4], tip[5]],
        [tip[1], tip[2], tip[3], tip[4]],
    ]
    for q in cap_quads:
        _new_face(bm, q if side > 0 else list(reversed(q)))


def _extrude_finger(
    bm: bmesh.types.BMesh,
    base_face: bmesh.types.BMFace,
    direction: Vector,
    up_vec: Vector,
    lengths: list[float],
    tapers: list[float],
    round_radius: float | None = None,
) -> list[Vector]:
    """Extrude a 4-vertex quad into a 3-segment tapered finger and return its 4 joint centers."""
    # Optional: reshape base face into a rounder cross-section (especially for thumb)
    if round_radius is not None:
        c0 = base_face.calc_center_median()
        u_ax = up_vec - direction * up_vec.dot(direction)
        u_ax = u_ax.normalized() if u_ax.length > 1e-6 else Vector((0.0, 0.0, 1.0))
        v_ax = direction.cross(u_ax).normalized()
        for v in base_face.verts:
            rel = v.co - c0
            pu = rel.dot(u_ax)
            pv = rel.dot(v_ax)
            mag = math.hypot(pu, pv)
            if mag > 1e-6:
                v.co = c0 + (u_ax * (pu / mag) + v_ax * (pv / mag)) * round_radius

    # Short knuckle cushion segment so bending at MCP stays smooth on the back of the hand
    res0 = bmesh.ops.extrude_discrete_faces(bm, faces=[base_face])
    cur_face = res0["faces"][0]
    c_kn = cur_face.calc_center_median()
    for v in cur_face.verts:
        v.co = c_kn + (v.co - c_kn) * 0.94 + direction * 0.0045

    joint_centers: list[Vector] = [cur_face.calc_center_median().copy()]
    for seg_len, taper in zip(lengths, tapers):
        res = bmesh.ops.extrude_discrete_faces(bm, faces=[cur_face])
        new_face = res["faces"][0]
        center = new_face.calc_center_median()
        for v in new_face.verts:
            rel = v.co - center
            v.co = center + rel * taper + direction * seg_len
        cur_face = new_face
        joint_centers.append(cur_face.calc_center_median().copy())
    # Slightly round the fingertip by one tiny inset-like bevel extrusion
    res = bmesh.ops.extrude_discrete_faces(bm, faces=[cur_face])
    tip_face = res["faces"][0]
    center = tip_face.calc_center_median()
    for v in tip_face.verts:
        v.co = center + (v.co - center) * 0.72 + direction * (lengths[-1] * 0.22) + up_vec * 0.0005
    joint_centers[-1] = tip_face.calc_center_median().copy()
    return joint_centers


def _build_arm_and_hand(
    bm: bmesh.types.BMesh,
    start_loop: list[bmesh.types.BMVert],
    side: float,  # +1.0 right, -1.0 left
) -> dict[str, list[Vector]]:
    """Extrude a 10-vertex shoulder loop along an A-pose into arm, wrist, palm and 5 fingers."""
    # Shoulder opening start_loop is 10 vertices ordered around the arm axis:
    # 0: top-front, 1: top-mid, 2: top-back,
    # 3: back-upper, 4: back-lower,
    # 5: bot-back, 6: bot-mid, 7: bot-front,
    # 8: front-lower, 9: front-upper
    # Parametric local coordinates around the arm centerline:
    # (fwd_u in [-1, 1] along -Y, up_v in [-1, 1] along local up)
    local_profile = [
        (0.62, 0.92),   # 0: top-front (dorsal-thumb)
        (0.00, 1.00),   # 1: top-mid   (dorsal)
        (-0.62, 0.92),  # 2: top-back  (dorsal-pinky)
        (-0.98, 0.36),  # 3: back-upper
        (-0.98, -0.36), # 4: back-lower
        (-0.62, -0.92), # 5: bot-back  (palmar-pinky)
        (0.00, -1.00),  # 6: bot-mid   (palmar)
        (0.62, -0.92),  # 7: bot-front (palmar-thumb)
        (0.98, -0.36),  # 8: front-lower
        (0.98, 0.36),   # 9: front-upper
    ]

    # A-pose arm centerline points (refined ~30 deg A-pose, wrist near upper thigh)
    arm_sections = [
        (0.152, 0.004, 1.298, 0.042, 0.044),  # deltoid
        (0.192, 0.006, 1.236, 0.035, 0.036),  # upper arm high
        (0.236, 0.010, 1.168, 0.032, 0.033),  # upper arm mid
        (0.272, 0.012, 1.112, 0.030, 0.031),  # above elbow
        (0.292, 0.014, 1.080, 0.029, 0.029),  # elbow
        (0.312, 0.010, 1.046, 0.030, 0.029),  # below elbow
        (0.352, 0.001, 0.980, 0.027, 0.026),  # forearm mid
        (0.394, -0.008, 0.910, 0.021, 0.019), # lower forearm
        (0.418, -0.013, 0.870, 0.020, 0.015), # wrist
    ]

    arm_dir = Vector((side * 0.52, -0.08, -0.85)).normalized()
    # Local basis at arm: axis = arm_dir, fwd = mostly -Y, up = dorsal (outward-up)
    fwd_base = Vector((0.0, -1.0, 0.0))
    fwd_vec = (fwd_base - arm_dir * fwd_base.dot(arm_dir)).normalized()
    up_vec = arm_dir.cross(fwd_vec).normalized()
    if up_vec.z < 0:
        up_vec = -up_vec

    rings: list[list[bmesh.types.BMVert]] = [start_loop]
    for x_abs, y, z, r_fwd, r_up in arm_sections:
        center = Vector((side * x_abs, y, z))
        ring: list[bmesh.types.BMVert] = []
        for fu, uv in local_profile:
            pt = center + fwd_vec * (fu * r_fwd) + up_vec * (uv * r_up)
            ring.append(bm.verts.new(pt))
        rings.append(ring)

    # Palm sections (still 10-vertex rings, sculpted with natural dorsal arch & knuckle curve)
    palm_dorsal_t = {9: 1.0, 0: 0.5, 1: 0.0, 2: -0.5, 3: -1.0}
    palm_palmar_t = {8: 1.0, 7: 0.5, 6: 0.0, 5: -0.5, 4: -1.0}
    # Anatomical knuckle arc along arm_dir: middle is longest, pinky steps back
    knuckle_arc = {9: -0.002, 0: 0.002, 1: 0.004, 2: 0.000, 3: -0.008,
                   8: -0.002, 7: 0.002, 6: 0.004, 5: 0.000, 4: -0.008}

    palm_specs = [
        (0.436, -0.016, 0.840, 0.032, 0.0135, 0.0025, 0.3),  # palm base (fuller thenar/hypothenar)
        (0.454, -0.019, 0.810, 0.034, 0.0120, 0.0030, 0.7),  # mid-palm
        (0.468, -0.021, 0.786, 0.034, 0.0110, 0.0032, 1.0),  # palm knuckles
    ]
    for x_abs, y, z, half_w, half_t, arch_h, arc_w in palm_specs:
        center = Vector((side * x_abs, y, z))
        ring = []
        for idx in range(10):
            if idx in palm_dorsal_t:
                fu = palm_dorsal_t[idx]
                # Gentle transverse arch across the back of the hand
                arch = arch_h * (1.0 - fu * fu)
                uv = (1.0 if abs(fu) < 0.9 else 0.78) * half_t + arch
            else:
                fu = palm_palmar_t[idx]
                # Slight hollow in center of palm, fuller at thumb pad (fu > 0)
                thenar = 0.0022 * max(0.0, fu) * (1.0 - arc_w * 0.6)
                uv = -(1.0 if abs(fu) < 0.9 else 0.78) * half_t - thenar + arch_h * 0.35 * (1.0 - fu * fu)
            along_off = knuckle_arc[idx] * arc_w
            pt = center + arm_dir * along_off + fwd_vec * (fu * half_w) + up_vec * uv
            ring.append(bm.verts.new(pt))
        rings.append(ring)

    for idx in range(len(rings) - 1):
        if side > 0:
            _bridge_loops(bm, rings[idx], rings[idx + 1])
        else:
            _bridge_loops(bm, rings[idx + 1], rings[idx])

    # Cap the palm tip with 4 quads (index, middle, ring, pinky):
    # Dorsal 5: [9, 0, 1, 2, 3], Palmar 5: [8, 7, 6, 5, 4]
    tip = rings[-1]
    dorsal = [tip[9], tip[0], tip[1], tip[2], tip[3]]
    palmar = [tip[8], tip[7], tip[6], tip[5], tip[4]]
    finger_faces: list[bmesh.types.BMFace] = []
    for k in range(4):
        quad = [dorsal[k], dorsal[k + 1], palmar[k + 1], palmar[k]]
        if side < 0:
            quad = list(reversed(quad))
        finger_faces.append(_new_face(bm, quad))

    # Inset each of the 4 knuckle quads so fingers separate cleanly while staying all-quad
    bmesh.ops.inset_individual(
        bm,
        faces=finger_faces,
        thickness=0.0022,
        depth=0.002,
        use_even_offset=True,
    )

    finger_names = ["index", "middle", "ring", "pinky"]
    finger_lengths = [
        [0.028, 0.020, 0.015],  # index
        [0.031, 0.022, 0.016],  # middle
        [0.028, 0.020, 0.015],  # ring
        [0.022, 0.016, 0.012],  # pinky
    ]
    finger_splay = [0.07, 0.01, -0.05, -0.12]
    finger_joints: dict[str, list[Vector]] = {}
    for fname, f_face, flens, splay in zip(finger_names, finger_faces, finger_lengths, finger_splay):
        f_dir = (arm_dir + fwd_vec * splay - up_vec * 0.08).normalized()
        finger_joints[fname] = _extrude_finger(bm, f_face, f_dir, up_vec, flens, [0.88, 0.86, 0.82])

    # Thumb: find the thumb-side quad between palm_base (rings[-3]) and mid_palm (rings[-2])
    # Edge (8, 9) is the thumb edge. Shift slightly palmar and round cross-section to prevent flat blade thumb.
    r_pb = rings[-3]
    r_mp = rings[-2]
    thumb_verts = {r_pb[8], r_pb[9], r_mp[8], r_mp[9]}
    thumb_face = next(f for f in bm.faces if set(f.verts) == thumb_verts)
    bmesh.ops.inset_individual(
        bm,
        faces=[thumb_face],
        thickness=0.0020,
        depth=0.0035,
        use_even_offset=True,
    )
    # Shift inset slightly toward palmar side for natural thumb root placement
    for v in thumb_face.verts:
        v.co -= up_vec * 0.0025
    thumb_dir = (arm_dir * 0.62 + fwd_vec * 0.70 - up_vec * 0.35).normalized()
    finger_joints["thumb"] = _extrude_finger(
        bm,
        thumb_face,
        thumb_dir,
        up_vec,
        [0.020, 0.017, 0.014],
        [0.92, 0.90, 0.86],
        round_radius=0.0085,
    )
    return finger_joints


def build_base_body_mesh(name: str = "ParametricBody", subdiv_levels: int = 2) -> tuple[bpy.types.Object, TopologyReport]:
    """Construct the canonical watertight all-quad anime base body mesh."""
    bm = bmesh.new()

    # Torso + neck + head 14-vertex rings:
    # (z, rx, ry_front, ry_back, y_offset, superellipse_power)
    torso_specs = [
        (0.805, 0.122, 0.086, 0.094, 0.004, 2.15),  # 0: pelvis_bottom
        (0.855, 0.140, 0.089, 0.105, 0.006, 2.20),  # 1: hip_low
        (0.905, 0.144, 0.088, 0.104, 0.005, 2.20),  # 2: hip_peak
        (0.965, 0.122, 0.081, 0.086, 0.003, 2.15),  # 3: pelvis_top
        (1.045, 0.096, 0.072, 0.075, 0.004, 2.10),  # 4: waist
        (1.125, 0.110, 0.084, 0.082, 0.003, 2.20),  # 5: underbust
        (1.190, 0.124, 0.096, 0.088, 0.002, 2.25),  # 6: chest_mid
        (1.242, 0.132, 0.086, 0.084, 0.002, 2.25),  # 7: armpit (arm opening bottom)
        (1.280, 0.142, 0.078, 0.078, 0.003, 2.25),  # 8: sh_low
        (1.318, 0.136, 0.070, 0.072, 0.004, 2.20),  # 9: sh_high
        (1.352, 0.108, 0.060, 0.062, 0.005, 2.10),  # 10: shoulder_top (arm opening top)
        (1.380, 0.048, 0.046, 0.048, 0.006, 2.00),  # 11: neck_base
        (1.418, 0.041, 0.040, 0.042, 0.006, 2.00),  # 12: neck_mid
        (1.456, 0.040, 0.041, 0.042, 0.005, 2.00),  # 13: neck_top
        # Clean anime-proportioned head placeholder (connected seamlessly to neck)
        (1.472, 0.056, 0.074, 0.058, -0.004, 2.05), # 14: jaw_low
        (1.505, 0.074, 0.088, 0.074, -0.004, 2.15), # 15: mouth_line
        (1.545, 0.084, 0.094, 0.088, -0.002, 2.20), # 16: cheek_line
        (1.585, 0.086, 0.092, 0.094, 0.000, 2.15),  # 17: eye_line
        (1.622, 0.078, 0.082, 0.088, 0.002, 2.05),  # 18: forehead
        (1.646, 0.054, 0.056, 0.062, 0.003, 2.00),  # 19: crown_ring
    ]

    torso_rings: list[list[bmesh.types.BMVert]] = []
    for z, rx, ry_f, ry_b, y_off, pwr in torso_specs:
        ring = []
        for deg in TORSO_ANGLES_DEG:
            x, y = _ring_xy(deg, rx, ry_f, ry_b, pwr)
            ring.append(bm.verts.new((x, y + y_off, z)))
        torso_rings.append(ring)

    # Bridge torso rings, leaving 2x3 shoulder openings on right (edges 2,3) and left (edges 9,10)
    # between rings 7..10 (armpit -> sh_low -> sh_high -> shoulder_top)
    for idx in range(len(torso_rings) - 1):
        skip = {2, 3, 9, 10} if idx in (7, 8, 9) else None
        _bridge_loops(bm, torso_rings[idx], torso_rings[idx + 1], skip_indices=skip)

    # Cap head crown (14-vertex ring 19) with a rounded inset ring + 6 center quads
    crown = torso_rings[-1]
    crown_inner = []
    for deg in TORSO_ANGLES_DEG:
        x, y = _ring_xy(deg, 0.026, 0.028, 0.030, 2.0)
        crown_inner.append(bm.verts.new((x, y + 0.003, 1.656)))
    _bridge_loops(bm, crown, crown_inner)
    for k in range(6):
        _new_face(bm, [crown_inner[13 - k], crown_inner[k], crown_inner[k + 1], crown_inner[12 - k]])

    # Crotch bridge (2 quads) + leg extrusions
    r0 = torso_rings[0]
    cR = bm.verts.new((0.010, 0.004, 0.782))
    cL = bm.verts.new((-0.010, 0.004, 0.782))
    _new_face(bm, [r0[13], r0[0], cR, cL])
    _new_face(bm, [cL, cR, r0[6], r0[7]])

    r_leg_start = [r0[0], r0[1], r0[2], r0[3], r0[4], r0[5], r0[6], cR]
    l_leg_start = [r0[13], r0[12], r0[11], r0[10], r0[9], r0[8], r0[7], cL]
    _build_leg(bm, r_leg_start, side=1.0)
    _build_leg(bm, l_leg_start, side=-1.0)

    # Shoulder openings -> arms + hands + 5 fingers
    r_arm_start = [
        torso_rings[10][2], torso_rings[10][3], torso_rings[10][4],
        torso_rings[9][4], torso_rings[8][4],
        torso_rings[7][4], torso_rings[7][3], torso_rings[7][2],
        torso_rings[8][2], torso_rings[9][2],
    ]
    l_arm_start = [
        torso_rings[10][11], torso_rings[10][10], torso_rings[10][9],
        torso_rings[9][9], torso_rings[8][9],
        torso_rings[7][9], torso_rings[7][10], torso_rings[7][11],
        torso_rings[8][11], torso_rings[9][11],
    ]
    pos_x_fingers = _build_arm_and_hand(bm, r_arm_start, side=1.0)
    neg_x_fingers = _build_arm_and_hand(bm, l_arm_start, side=-1.0)

    # Remove the 4 unused interior vertices from the skipped 2x3 shoulder openings
    loose_verts = [v for v in bm.verts if not v.link_edges]
    if loose_verts:
        bmesh.ops.delete(bm, geom=loose_verts, context="VERTS")

    # Recalculate normals outward and convert to mesh object
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    if subdiv_levels > 0:
        mod = obj.modifiers.new("Subsurf", "SUBSURF")
        mod.levels = subdiv_levels
        mod.render_levels = subdiv_levels
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)

    # Subtle canonical anatomical sculpting (clavicle, spine groove, knee/glute definition)
    _apply_canonical_sculpt(obj.data)

    # Normalize exact floor Z = 0.0 and canonical height = 1.65 m
    zs = [v.co.z for v in obj.data.vertices]
    min_z, max_z = min(zs), max(zs)
    scale = 1.65 / max(1e-6, max_z - min_z)
    for v in obj.data.vertices:
        v.co.x *= scale
        v.co.y *= scale
        v.co.z = (v.co.z - min_z) * scale

    # Store normalized canonical finger joint coordinates on the object for exact joint regression
    import json
    norm_fingers: dict[str, list[list[float]]] = {}
    # Blender convention (facing -Y, up +Z): +X is anatomical Left (L), -X is anatomical Right (R).
    for side_tag, fdict in (("L", pos_x_fingers), ("R", neg_x_fingers)):
        for fname, pts in fdict.items():
            norm_fingers[f"{fname}_{side_tag}"] = [
                [pt.x * scale, pt.y * scale, (pt.z - min_z) * scale] for pt in pts
            ]
    obj["canonical_finger_joints"] = json.dumps(norm_fingers)

    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj.data.update()

    report = verify_topology(obj.data)
    return obj, report


def _apply_canonical_sculpt(mesh: bpy.types.Mesh) -> None:
    """Add gentle anatomical surface cues on the subdivided canonical template."""
    for v in mesh.vertices:
        x, y, z = v.co.x, v.co.y, v.co.z
        ax = abs(x)

        # Gentle spine groove on back (+Y) between waist and upper back
        if y > 0.02 and 0.90 < z < 1.32:
            w_z = math.exp(-((z - 1.10) / 0.16) ** 2)
            w_x = math.exp(-(ax / 0.026) ** 2)
            y -= 0.009 * w_z * w_x

        # Subtle glute cleft & lower glute crease on back (+Y)
        if y > 0.03 and 0.78 < z < 0.96:
            w_z = math.exp(-((z - 0.87) / 0.065) ** 2)
            cleft = math.exp(-(ax / 0.022) ** 2)
            cheek = math.exp(-((ax - 0.062) / 0.048) ** 2)
            y += (0.011 * cheek - 0.012 * cleft) * w_z

        # Subtle collarbone ridge on upper chest (-Y)
        if y < -0.02 and 1.30 < z < 1.38 and ax < 0.12:
            z_clav = 1.338 + 0.012 * (ax / 0.11)
            w_clav = math.exp(-((z - z_clav) / 0.012) ** 2) * math.exp(-((ax - 0.055) / 0.048) ** 2)
            y -= 0.0045 * w_clav

        # Gentle anime chin taper & nose hint on placeholder head
        if z > 1.455 and y < 0.0:
            # Chin point
            w_chin = math.exp(-((z - 1.468) / 0.022) ** 2) * math.exp(-(ax / 0.038) ** 2)
            y -= 0.006 * w_chin
            # Nose bridge/tip hint
            w_nose = math.exp(-((z - 1.534) / 0.013) ** 2) * math.exp(-(ax / 0.011) ** 2)
            y -= 0.009 * w_nose

        v.co.y = y


def verify_topology(mesh: bpy.types.Mesh) -> TopologyReport:
    """Verify watertightness, all-quad faces, manifoldness, and single connected component."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    quad_count = sum(1 for f in bm.faces if len(f.verts) == 4)
    non_quad_count = len(bm.faces) - quad_count
    boundary_edges = sum(1 for e in bm.edges if e.is_boundary)
    non_manifold_edges = sum(1 for e in bm.edges if not e.is_manifold)

    # Count connected components via BFS
    visited: set[int] = set()
    components = 0
    for v in bm.verts:
        if v.index in visited:
            continue
        components += 1
        stack = [v]
        visited.add(v.index)
        while stack:
            cur = stack.pop()
            for e in cur.link_edges:
                other = e.other_vert(cur)
                if other.index not in visited:
                    visited.add(other.index)
                    stack.append(other)

    report = TopologyReport(
        vertex_count=len(bm.verts),
        face_count=len(bm.faces),
        quad_count=quad_count,
        non_quad_count=non_quad_count,
        boundary_edges=boundary_edges,
        non_manifold_edges=non_manifold_edges,
        connected_components=components,
        is_watertight_single_quad=(
            non_quad_count == 0
            and boundary_edges == 0
            and non_manifold_edges == 0
            and components == 1
        ),
    )
    bm.free()
    return report
