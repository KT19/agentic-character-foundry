"""Runic Warhammer, swinging glowing forge lantern, and blacksmith belt tools for Thorgrim."""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from app.engine.blender.layered_outfit.atlas_materials import UV_GOLD
from app.engine.blender.layered_outfit.body_shells import assign_flat_uv, sweep_tube_mesh
from app.engine.blender.secondary_attachments import SwingAttachment, SwingContact, make_swing_attachment


def _make_part(
    bm: bmesh.types.BMesh,
    name: str,
    mat: bpy.types.Material,
) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    assign_flat_uv(mesh, UV_GOLD)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def _create_cylinder(
    name: str,
    center: Vector,
    radius1: float,
    radius2: float,
    depth: float,
    mat: bpy.types.Material,
    *,
    segments: int = 12,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel_width: float = 0.002,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=segments,
        radius1=radius1, radius2=radius2, depth=depth,
    )
    if bevel_width > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel_width, segments=1, affect="EDGES")
    rot = Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation(center) @ rot, verts=bm.verts)
    return _make_part(bm, name, mat)


def _create_box(
    name: str,
    center: Vector,
    size: tuple[float, float, float],
    mat: bpy.types.Material,
    *,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel_width: float = 0.004,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    if bevel_width > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel_width, segments=2, affect="EDGES")
    rot = Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation(center) @ rot, verts=bm.verts)
    return _make_part(bm, name, mat)


def build_warhammer(
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
) -> tuple[list[bpy.types.Object], Vector]:
    """Build Thorgrim's massive runic warhammer upright along +Z (head at top) for animate_handheld_prop attack!"""
    palm_r = Vector(joints["palm_R"])
    hx = palm_r.x - 0.08
    hy = palm_r.y - 0.04
    # Compact, dense, stocky one-handed dwarven forge warhammer (matches thorgrim.png HAMMER DETAIL!)
    grip_z = 0.42
    pommel_z = grip_z - 0.11
    head_z = grip_z + 0.34
    shaft_len = head_z - pommel_z
    shaft_mid_z = 0.5 * (head_z + pommel_z)

    parts: list[bpy.types.Object] = []
    # Leather-wrapped heavy shaft along +Z (grip radius 0.014m fits Thorgrim's clenched palm cleanly!)
    shaft = _create_cylinder(
        "Hammer_Shaft", Vector((hx, hy, shaft_mid_z)), 0.014, 0.016, shaft_len,
        mats["leather_warm"], segments=14, bevel_width=0.002,
    )
    parts.append(shaft)

    pommel = _create_cylinder(
        "Hammer_Pommel", Vector((hx, hy, pommel_z)), 0.032, 0.028, 0.044,
        mats["bronze_rune"], segments=12, bevel_width=0.003,
    )
    collar = _create_cylinder(
        "Hammer_Collar", Vector((hx, hy, head_z - 0.105)), 0.036, 0.032, 0.056,
        mats["bronze_rune"], segments=12, bevel_width=0.003,
    )
    parts.extend([pommel, collar])

    # Compact, heavy beveled octagonal forged-iron warhammer head oriented along +/-Y (swing plane)
    head = _create_cylinder(
        "Hammer_Head", Vector((hx, hy, head_z)), 0.098, 0.098, 0.195,
        mats["iron_dark"], segments=8, rot_euler=(math.radians(90.0), 0.0, 0.0), bevel_width=0.013,
    )
    parts.append(head)

    for sy, tag in ((-1.0, "Front"), (1.0, "Back")):
        band = _create_cylinder(
            f"Hammer_HeadBand_{tag}", Vector((hx, hy + sy * 0.086, head_z)), 0.101, 0.101, 0.022,
            mats["bronze_rune"], segments=8, rot_euler=(math.radians(90.0), 0.0, 0.0), bevel_width=0.004,
        )
        parts.append(band)

    for sx, tag in ((-1.0, "SideR"), (1.0, "SideL")):
        rune = _create_box(
            f"Hammer_Rune_{tag}",
            Vector((hx + sx * 0.092, hy, head_z)),
            (0.012, 0.064, 0.064),
            mats["rune_glow"],
            rot_euler=(math.radians(45.0), 0.0, 0.0),
            bevel_width=0.002,
        )
        parts.append(rune)

    for sy, tag in ((-1.0, "FaceFront"), (1.0, "FaceBack")):
        rune_face = _create_box(
            f"Hammer_Rune_{tag}",
            Vector((hx, hy + sy * 0.098, head_z)),
            (0.058, 0.012, 0.058),
            mats["rune_glow"],
            rot_euler=(0.0, math.radians(45.0), 0.0),
            bevel_width=0.002,
        )
        parts.append(rune_face)

    return parts, Vector((hx, hy, grip_z))


def build_belt_accessories(
    rig_obj: bpy.types.Object,
    belt_blockers: list[bpy.types.Object],
    tasset_parts: list[bpy.types.Object],
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    *,
    belt_rx: float = 0.24,
    belt_ry_f: float = 0.20,
) -> tuple[list[bpy.types.Object], dict[str, str], list[SwingAttachment], dict[str, list[bpy.types.Object]]]:
    """Build interlocking ring-hook forge lantern, tasset-mounted leather pouches, and 2-jaw blacksmith tools."""
    waist_z = joints["spine_waist"][2]
    pelvis_z = joints["pelvis"][2]
    belt_z = 0.5 * (waist_z + pelvis_z) + 0.014

    parts: list[bpy.types.Object] = []
    bone_parents: dict[str, str] = {}
    swings: list[SwingAttachment] = []
    tasset_mounted: dict[str, list[bpy.types.Object]] = {"L": [], "R": []}

    # 1. Interlocking Ring-Hook Glowing Forge Lantern on front-right belt (-X, -Y)
    #    Anchored strictly outside Thorgrim_Belt (zero trousers clipping!) and terminating in a Y-Z iron
    #    eye-ring through whose center hole the orthogonal X-Z bronze bail hooks with >6mm air clearance!
    ang_br = math.radians(-33.0)
    sx_br, cy_br = math.sin(ang_br), -math.cos(ang_br)
    bracket_root = Vector((sx_br * (belt_rx + 0.022), cy_br * (belt_ry_f + 0.022), belt_z + 0.012))
    lantern_pivot = Vector((sx_br * (belt_rx + 0.068), cy_br * (belt_ry_f + 0.072), belt_z - 0.010))
    eye_r = 0.0135
    eye_center = lantern_pivot + Vector((0.0, 0.0, 0.0090))

    bracket_arm_end = eye_center + Vector((0.0, eye_r * 0.72, eye_r * 0.70))
    bracket = sweep_tube_mesh(
        "Thorgrim_BeltLanternBracket",
        [
            bracket_root,
            bracket_root.lerp(bracket_arm_end, 0.55) + Vector((0.0, 0.0, 0.008)),
            bracket_arm_end,
        ],
        [0.009, 0.007, 0.0045],
        mats["iron_dark"],
        UV_GOLD,
    )
    eye_pts = [
        eye_center + Vector((0.0, math.cos(math.tau * i / 16) * eye_r, math.sin(math.tau * i / 16) * eye_r))
        for i in range(16)
    ]
    bracket_eye = sweep_tube_mesh(
        "Thorgrim_BeltLanternEye", eye_pts, 0.0024, mats["iron_dark"], UV_GOLD, closed=True, ring_segs=8,
    )
    parts.extend([bracket, bracket_eye])
    bone_parents[bracket.name] = "pelvis"
    bone_parents[bracket_eye.name] = "pelvis"

    # Orthogonal X-Z bronze bail hooking cleanly OVER the bottom wire of the Y-Z iron eye-ring (true chain link!)
    bail_pts = [
        lantern_pivot + Vector((-0.016, 0.0, -0.020)),
        lantern_pivot + Vector((-0.0145, 0.0, -0.005)),
        lantern_pivot + Vector((-0.008, 0.0, 0.0005)),
        lantern_pivot + Vector((0.000, 0.0, 0.0015)),
        lantern_pivot + Vector((0.008, 0.0, 0.0005)),
        lantern_pivot + Vector((0.0145, 0.0, -0.005)),
        lantern_pivot + Vector((0.016, 0.0, -0.020)),
    ]
    bail = sweep_tube_mesh(
        "Thorgrim_Lantern_Bail", bail_pts, 0.0022, mats["bronze_rune"], UV_GOLD, closed=False, ring_segs=8,
    )
    lantern_len = 0.105
    l_cap = _create_cylinder(
        "Thorgrim_Lantern_Cap", lantern_pivot + Vector((0.0, 0.0, -0.024)), 0.034, 0.019, 0.022,
        mats["bronze_rune"], segments=8, bevel_width=0.002,
    )
    l_core = _create_cylinder(
        "Thorgrim_Lantern_Core", lantern_pivot + Vector((0.0, 0.0, -0.070)), 0.026, 0.026, 0.070,
        mats["rune_glow"], segments=8, bevel_width=0.001,
    )
    l_base = _create_cylinder(
        "Thorgrim_Lantern_Base", lantern_pivot + Vector((0.0, 0.0, -0.110)), 0.034, 0.030, 0.018,
        mats["bronze_rune"], segments=8, bevel_width=0.002,
    )
    lantern_pieces = [bail, l_cap, l_core, l_base]
    parts.extend(lantern_pieces)

    lantern_swing = make_swing_attachment(
        "Thorgrim_Lantern_Swing",
        lantern_pieces,
        rig_obj,
        lantern_pivot,
        length_m=lantern_len,
        damping_ratio=0.52,
        limit_deg=18.0,
        bone="pelvis",
        slack_travel_m=0.0015,
        contact=SwingContact(
            pieces=tuple(lantern_pieces),
            blockers=tuple(belt_blockers),
            outward=Vector((sx_br, cy_br, 0.0)).normalized(),
            limit_deg=32.0,
        ),
        center_of_mass=lantern_pivot + Vector((-0.004, -0.008, -0.072)),
    )
    swings.append(lantern_swing)

    # Helper to sample outer surface & outward normal on Upper Hip Tasset so pouches/tools ride flush & clear!
    def _sample_tasset_surface(side: str, deg_target: float) -> tuple[Vector, Vector, float]:
        upper = next(o for o in tasset_parts if o.name == f"Thorgrim_Tasset_Upper_{side}")
        rad = math.radians(deg_target)
        dir_xy = Vector((math.sin(rad), -math.cos(rad), 0.0)).normalized()
        best_v = max(upper.data.vertices, key=lambda v: Vector((v.co.x, v.co.y, 0.0)).dot(dir_xy))
        z_mid = sum(v.co.z for v in upper.data.vertices) / len(upper.data.vertices)
        z_top = max(v.co.z for v in upper.data.vertices)
        # Outer solidified surface is +8mm beyond base mesh along dir_xy
        surf = Vector((best_v.co.x, best_v.co.y, z_mid)) + dir_xy * 0.008
        yaw = math.atan2(dir_xy.y, dir_xy.x)
        _ = z_top
        return surf, dir_xy, yaw

    # 2. Snug Tasset-Mounted Leather Pouches at rear-quarter hip (±127 deg: completely behind forearm swing corridor!)
    for side, deg_p, mat_key in (("R", -127.0, "leather_warm"), ("L", 127.0, "leather_dark")):
        surf_p, out_p, yaw_p = _sample_tasset_surface(side, deg_p)
        # Box thickness 0.028 -> half-thickness 0.014; center at +0.016 sits flush (+2mm) against tasset (zero floating!)
        pouch_center = surf_p + out_p * 0.016 + Vector((0.0, 0.0, -0.006))
        pouch = _create_box(
            f"Thorgrim_BeltPouch_{side}", pouch_center, (0.028, 0.064, 0.074),
            mats[mat_key], rot_euler=(0.0, 0.0, yaw_p), bevel_width=0.006,
        )
        clasp = _create_box(
            f"Thorgrim_BeltPouchClasp_{side}", pouch_center + out_p * 0.015 + Vector((0.0, 0.0, 0.006)),
            (0.006, 0.018, 0.020), mats["bronze_rune"], rot_euler=(0.0, 0.0, yaw_p), bevel_width=0.002,
        )
        strap = _create_box(
            f"Thorgrim_BeltPouchStrap_{side}", pouch_center - out_p * 0.004 + Vector((0.0, 0.0, 0.036)),
            (0.016, 0.022, 0.032), mats["leather_dark"], rot_euler=(0.0, 0.0, yaw_p), bevel_width=0.003,
        )
        parts.extend([pouch, clasp, strap])
        tasset_mounted[side].extend([pouch, clasp, strap])

    # 3. Snug Tasset-Mounted Blacksmith Tool Loop + Compact 2-Jaw Pincer Tongs & Chisel at front-quarter (-50 deg)
    #    (seated flush against front of Tasset_Upper_R, well forward of forearm swing and clear of -33 deg lantern!)
    surf_tr, out_tr, yaw_tr = _sample_tasset_surface("R", -50.0)
    tang_tr = Vector((-out_tr.y, out_tr.x, 0.0)).normalized()
    holster_center = surf_tr + out_tr * 0.011 + Vector((0.0, 0.0, -0.004))
    holster = _create_box(
        "Thorgrim_ToolHolster_R", holster_center, (0.016, 0.048, 0.034),
        mats["leather_dark"], rot_euler=(0.0, 0.0, yaw_tr), bevel_width=0.003,
    )
    tongs_base = holster_center + out_tr * 0.003 - tang_tr * 0.010
    tongs_l = sweep_tube_mesh(
        "Thorgrim_BeltTool_TongsA",
        [
            tongs_base + Vector((0.0, 0.0, -0.056)) - tang_tr * 0.004,
            tongs_base + Vector((0.0, 0.0, 0.008)),
            tongs_base + Vector((0.0, 0.0, 0.032)) + tang_tr * 0.007,
            tongs_base + Vector((0.0, 0.0, 0.046)) + tang_tr * 0.003,
        ],
        [0.0032, 0.0038, 0.0035, 0.0028], mats["iron_dark"], UV_GOLD,
    )
    tongs_r = sweep_tube_mesh(
        "Thorgrim_BeltTool_TongsB",
        [
            tongs_base + Vector((0.0, 0.0, -0.056)) + tang_tr * 0.004,
            tongs_base + Vector((0.0, 0.0, 0.008)),
            tongs_base + Vector((0.0, 0.0, 0.032)) - tang_tr * 0.007,
            tongs_base + Vector((0.0, 0.0, 0.046)) - tang_tr * 0.003,
        ],
        [0.0032, 0.0038, 0.0035, 0.0028], mats["iron_dark"], UV_GOLD,
    )
    chisel = _create_box(
        "Thorgrim_BeltTool_Chisel",
        holster_center + out_tr * 0.003 + tang_tr * 0.011 + Vector((0.0, 0.0, -0.008)),
        (0.008, 0.011, 0.096),
        mats["iron_dark"],
        rot_euler=(0.0, 0.0, yaw_tr),
        bevel_width=0.002,
    )
    tool_group = [holster, tongs_l, tongs_r, chisel]
    parts.extend(tool_group)
    tasset_mounted["R"].extend(tool_group)

    return parts, bone_parents, swings, tasset_mounted
