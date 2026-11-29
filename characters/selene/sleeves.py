"""Fit Selene's puff sleeves and their trim."""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Vector

from app.engine.blender.mesh_utils import EXTERIOR_MATERIAL_INDEX
from app.engine.blender.layered_outfit.atlas_materials import UV_GOLD, UV_SECONDARY_PLAIN, pil_uv
from app.engine.blender.layered_outfit.body_shells import make_faceted_gem, sweep_tube_mesh
from app.engine.blender.layered_outfit.draped_garments import (
    build_bvh_list, enforce_bvh_clearance, simulate_blender_cloth,
)
from app.engine.blender.layered_outfit.rig_and_qa import bind_two_bone_skin
from app.engine.blender.secondary_attachments import FlexAttachment
from app.engine.motion_timing import smoothstep


def _lace_cuff(
    side: str, seam: list[Vector], axis: Vector, mat: bpy.types.Material, mid_flare_m: float, length_m: float,
) -> bpy.types.Object:
    center = sum(seam, Vector()) / len(seam)
    seam_flare, edge_flare = .0012, .004
    mid_delta = mid_flare_m - (seam_flare + edge_flare) / 2
    vertices = []
    for row in range(4):
        t = row / 3
        flare = seam_flare + (edge_flare - seam_flare) * t + mid_delta * 4 * t * (1 - t)
        for index, point in enumerate(seam):
            radial = (point - center - axis * (point - center).dot(axis)).normalized()
            scallop = .0016 * math.cos(math.tau * index / 4)
            vertices.append(point + axis * ((length_m + scallop) * t + .0006) + radial * flare)
    n = len(seam)
    faces = [(row * n + i, row * n + (i + 1) % n, (row + 1) * n + (i + 1) % n, (row + 1) * n + i)
             for row in range(3) for i in range(n)]
    name = f"Sleeve_Lace_{side}"
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    uv = mesh.uv_layers.new(name="UVMap")
    for loop in uv.data:
        loop.uv = pil_uv(.5, .5, UV_SECONDARY_PLAIN)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj.data.materials.append(mat)
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    thickness = obj.modifiers.new("Fabric thickness", "SOLIDIFY")
    thickness.thickness = .00065
    thickness.material_offset = 1
    thickness.material_offset_rim = 1
    obj[EXTERIOR_MATERIAL_INDEX] = 0
    return obj


def build_draped_puff_sleeves(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    rig: bpy.types.Object,
    *,
    sleeve: dict[str, float],
    lace_settings: dict[str, float],
) -> tuple[list[bpy.types.Object], list[FlexAttachment]]:
    """Build gathered lantern puff sleeves along actual upper-arm/forearm axes with cloth settle."""
    created: list[bpy.types.Object] = []
    flexes: list[FlexAttachment] = []
    trees = build_bvh_list([body_obj])
    n_len = 10
    n_seg = 28

    for side in ("R", "L"):
        sh = Vector(joints[f"shoulder_{side}"])
        el = Vector(joints[f"elbow_{side}"])
        wr = Vector(joints[f"wrist_{side}"])
        up_dir = (el - sh).normalized()
        lo_dir = (wr - el).normalized()

        p_start = sh + up_dir * 0.100
        p_end = el + lo_dir * (sleeve["forearm_mm"] / 1000)

        def _arm_axis_pt(t: float) -> Vector:
            if t <= 0.62:
                return p_start.lerp(el, t / 0.62)
            return el.lerp(p_end, (t - 0.62) / 0.38)

        bm = bmesh.new()
        uv_layer = bm.loops.layers.uv.new("UVMap")
        rings: list[list[bmesh.types.BMVert]] = []
        pin_weights: dict[int, float] = {}
        pin_ends: set[int] = set()

        for r_idx in range(n_len):
            t = r_idx / (n_len - 1)
            c = _arm_axis_pt(t)
            c_next = _arm_axis_pt(min(1.0, t + 0.04))
            c_prev = _arm_axis_pt(max(0.0, t - 0.04))
            tang = (c_next - c_prev).normalized()
            ref = Vector((0.0, -1.0, 0.0))
            b1 = tang.cross(ref).normalized()
            b2 = tang.cross(b1).normalized()

            bell = math.sin(t * math.pi) ** 0.68 * (0.78 + 0.45 * t)
            puff_extra = .009 + sleeve["puff_mm"] / 1000 * bell
            ring = []
            for k in range(n_seg):
                th = 2.0 * math.pi * k / n_seg
                r_dir = (b1 * math.cos(th) + b2 * math.sin(th)).normalized()
                origin = c + r_dir * 0.16
                hit_r = 0.033
                loc, _nrm, _fi, _d = trees[0].ray_cast(origin, -r_dir, 0.16)
                if loc is not None:
                    hit_r = max(hit_r, min(.046, (loc - c).length))
                th_sym = th if side == "L" else -th
                gather = 1.0 + 0.085 * (math.sin(t * math.pi) ** 0.9) * math.cos(7.0 * th_sym + 1.4 * t)
                vco = c + r_dir * ((hit_r + puff_extra) * gather)
                ring.append(bm.verts.new(vco))
            rings.append(ring)

        for r_idx in range(n_len - 1):
            ra, rb = rings[r_idx], rings[r_idx + 1]
            for k in range(n_seg):
                kn = (k + 1) % n_seg
                bm.faces.new([ra[k], ra[kn], rb[kn], rb[k]])

        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.verts.index_update()
        uv_sl = pil_uv(0.5, 0.5, UV_SECONDARY_PLAIN)
        for f in bm.faces:
            for lp in f.loops:
                lp[uv_layer].uv = uv_sl

        top_indices = [rings[0][k].index for k in range(n_seg)]
        ring1_indices = [rings[1][k].index for k in range(n_seg)]
        bot_indices = [rings[-1][k].index for k in range(n_seg)]
        for vi in top_indices + bot_indices:
            pin_ends.add(vi)
            pin_weights[vi] = 1.0

        sl_mesh = bpy.data.meshes.new(f"Sleeve_Puff_{side}")
        bm.to_mesh(sl_mesh)
        bm.free()
        sl_obj = bpy.data.objects.new(f"Sleeve_Puff_{side}", sl_mesh)
        bpy.context.collection.objects.link(sl_obj)
        sl_obj.data.materials.append(mats["fabric"])
        for p in sl_obj.data.polygons:
            p.use_smooth = True

        enforce_bvh_clearance(sl_obj, [body_obj], min_gap=0.0078, pin_indices=pin_ends, passes=2)
        simulate_blender_cloth(sl_obj, pin_weights, frames=14, bending_stiffness=1.6, tension_stiffness=16.0)
        enforce_bvh_clearance(sl_obj, [body_obj], min_gap=.009, passes=3, smooth_iters=0)
        created.append(sl_obj)

        top_loop = [sl_obj.data.vertices[vi].co.copy() for vi in top_indices]
        bot_loop = [sl_obj.data.vertices[vi].co.copy() for vi in bot_indices]
        created.append(sweep_tube_mesh(f"Sleeve_UpperGold_{side}", top_loop, 0.0018, mats["gold"], UV_GOLD, closed=True))
        created.append(sweep_tube_mesh(f"Sleeve_LowerGold_{side}", bot_loop, 0.0018, mats["gold"], UV_GOLD, closed=True))

        lace = _lace_cuff(
            side, bot_loop, lo_dir, mats["fabric"], lace_settings["mid_flare_mm"] / 1000, lace_settings["length_mm"] / 1000,
        )
        created.append(lace)
        # Each ring shares weights so the elbow bend preserves its cross-section.
        end_weights = tuple(smoothstep((row / (n_len - 1) - .17) / (.94 - .17))
                            for row in range(n_len) for _ in range(n_seg))
        bind_two_bone_skin(sl_obj, rig, f"upper_arm.{side}", f"forearm.{side}", end_weights)
        bind_two_bone_skin(lace, rig, f"upper_arm.{side}", f"forearm.{side}", (1.,) * len(lace.data.vertices))
        forearm = rig.pose.bones[f"forearm.{side}"]
        to_rest_bone = forearm.bone.matrix_local.inverted()

        def attachment_space(bone=forearm, inverse=to_rest_bone):
            return rig.matrix_world @ bone.matrix @ inverse

        side_axis = lo_dir.cross(Vector((0, -1, 0))).normalized()
        cross_axis = lo_dir.cross(side_axis).normalized()
        puff_weights = tuple(math.sin(math.pi * max(0, row - 1) / (n_len - 2)) ** 1.5
                             for row in range(n_len) for _ in range(n_seg))
        lace_weights = tuple((row / 3) ** 2 for row in range(4) for _ in range(n_seg))
        flexes.extend((
            FlexAttachment(sl_obj, attachment_space, el, puff_weights, (side_axis, cross_axis), .005, 3.4, .68),
            FlexAttachment(lace, attachment_space, p_end, lace_weights, (side_axis, cross_axis, lo_dir), .0026, 4.6, .56),
        ))

        front_v = min((sl_obj.data.vertices[vi].co for vi in ring1_indices), key=lambda v: v.y)
        created.append(make_faceted_gem(f"Sleeve_Gem_{side}", (front_v.x, front_v.y - 0.003, front_v.z), 0.006, 0.004, 0.010, mats["crystal"]))

    return created, flexes
