"""Rig skinning weight transfer, bone parenting, and BVHTree collision audit for layered outfits."""
from __future__ import annotations

from collections.abc import Iterable

import bmesh
import bpy
from mathutils.bvhtree import BVHTree

from ..mesh_utils import limit_skin_influences


def bind_two_bone_skin(
    obj: bpy.types.Object, rig: bpy.types.Object, start_bone: str, end_bone: str, end_weights: tuple[float, ...],
) -> None:
    """Skin a tube with authored longitudinal weights shared by each cross-section."""
    if len(end_weights) != len(obj.data.vertices):
        raise ValueError(f"Weights for {obj.name} must cover every vertex.")
    obj.vertex_groups.clear()
    start = obj.vertex_groups.new(name=start_bone)
    end = obj.vertex_groups.new(name=end_bone)
    for index, weight in enumerate(end_weights):
        if weight < 1:
            start.add([index], 1 - weight, "REPLACE")
        if weight > 0:
            end.add([index], weight, "REPLACE")
    modifier = obj.modifiers.new("Armature", "ARMATURE")
    modifier.object = rig
    modifier.use_deform_preserve_volume = True
    obj.parent = rig


def bind_outfit_to_rig(
    rig_obj: bpy.types.Object,
    body_obj: bpy.types.Object,
    deform_objs: Iterable[bpy.types.Object],
    bone_parent_map: dict[str, str],
    *,
    smooth_prefixes: tuple[str, ...] = (),
) -> None:
    """Bind deformable garments to the rig via nearest-surface VGROUP_WEIGHTS + Armature, and parent rigid trim."""
    for obj in deform_objs:
        # Remove temporary CLOTH/COLLISION modifiers if any remain
        for m in list(obj.modifiers):
            if m.type in ("COLLISION", "CLOTH"):
                obj.modifiers.remove(m)

        if obj.name in bone_parent_map:
            bone_name = bone_parent_map[obj.name]
            w_mat = obj.matrix_world.copy()
            obj.parent = rig_obj
            obj.parent_type = "BONE"
            obj.parent_bone = bone_name
            bpy.context.view_layer.objects.update()
            obj.matrix_world = w_mat
            continue

        mod_dt = obj.modifiers.new("TransferWeights", "DATA_TRANSFER")
        mod_dt.object = body_obj
        mod_dt.use_vert_data = True
        mod_dt.data_types_verts = {"VGROUP_WEIGHTS"}
        mod_dt.vert_mapping = "POLYINTERP_NEAREST"
        mod_dt.layers_vgroup_select_src = "ALL"
        mod_dt.layers_vgroup_select_dst = "NAME"

        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.datalayout_transfer(modifier=mod_dt.name)
        bpy.ops.object.modifier_apply(modifier=mod_dt.name)

        if obj.name.startswith(smooth_prefixes) and obj.vertex_groups:
            bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
            bpy.ops.object.vertex_group_smooth(group_select_mode="ALL", factor=0.5, repeat=4)
            bpy.ops.object.mode_set(mode="OBJECT")

        limit_skin_influences(obj, rig_obj)
        arm_mod = obj.modifiers.new("Armature", "ARMATURE")
        arm_mod.object = rig_obj
        arm_mod.use_deform_preserve_volume = True
        obj.parent = rig_obj


def _mesh_bvh(obj: bpy.types.Object) -> BVHTree:
    deps = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(deps)
    bm = bmesh.new()
    bm.from_mesh(ev.data)
    bm.transform(obj.matrix_world)
    bm.normal_update()
    tree = BVHTree.FromBMesh(bm)
    bm.free()
    return tree


def count_deep_penetrations(
    outer_objs: Iterable[bpy.types.Object],
    inner_objs: Iterable[bpy.types.Object],
    depth_threshold: float = 0.0015,
    z_min_filter: float | None = None,
    z_max_filter: float | None = None,
) -> dict[str, int]:
    """Count vertices on `outer_objs` that lie deeper than `depth_threshold` inside `inner_objs`."""
    deps = bpy.context.evaluated_depsgraph_get()
    inner_trees = [(o.name, _mesh_bvh(o)) for o in inner_objs]
    total_verts = 0
    penetrating_verts = 0

    for out_obj in outer_objs:
        ev = out_obj.evaluated_get(deps)
        mw = out_obj.matrix_world
        for v in ev.data.vertices:
            wp = mw @ v.co
            if z_min_filter is not None and wp.z < z_min_filter:
                continue
            if z_max_filter is not None and wp.z > z_max_filter:
                continue
            total_verts += 1
            for _name, tree in inner_trees:
                loc, nrm, _fi, _d = tree.find_nearest(wp, 0.030)
                if loc is not None and nrm.length > 1e-6:
                    signed_d = (wp - loc).dot(nrm.normalized())
                    if signed_d < -depth_threshold:
                        penetrating_verts += 1
                        break

    return {"checked_verts": total_verts, "deep_penetrations": penetrating_verts}
