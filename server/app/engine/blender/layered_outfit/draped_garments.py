"""BVH contact clearance, colliders and a short cloth settle for fitted garments."""
from __future__ import annotations

import math
from typing import Iterable

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def add_collider(obj: bpy.types.Object, outer: float = 0.0028, inner: float = 0.0018) -> None:
    """Attach and configure a smooth non-stick-slip Blender COLLISION modifier on an inner mesh layer."""
    has_col = any(m.type == "COLLISION" for m in obj.modifiers)
    if not has_col:
        obj.modifiers.new("LayerCollider", "COLLISION")
    obj.collision.thickness_outer = outer
    obj.collision.thickness_inner = inner
    obj.collision.damping = 0.35
    obj.collision.cloth_friction = 5.0


def build_bvh_list(collider_objs: Iterable[bpy.types.Object]) -> list[BVHTree]:
    """Build world-space BVHTrees from current evaluated geometry of collider objects."""
    deps = bpy.context.evaluated_depsgraph_get()
    trees: list[BVHTree] = []
    for obj in collider_objs:
        ev = obj.evaluated_get(deps)
        bm = bmesh.new()
        bm.from_mesh(ev.data)
        bm.transform(obj.matrix_world)
        bm.normal_update()
        trees.append(BVHTree.FromBMesh(bm))
        bm.free()
    return trees


def sample_radial_surface(
    trees: list[BVHTree],
    center_xy: tuple[float, float],
    z: float,
    deg: float,
    fallback_r: float,
    radial_margin: float,
) -> Vector:
    """Raycast inward toward (cx, cy, z) to find the outermost collider surface along angle `deg`."""
    rad = math.radians(deg)
    # 0 is front (-Y), +90 is anatomical left (+X).
    out_dir = Vector((math.sin(rad), -math.cos(rad), 0.0)).normalized()
    origin = Vector((center_xy[0], center_xy[1], z)) + out_dir * 0.45
    ray_dir = -out_dir
    best_r = fallback_r
    for tree in trees:
        loc, _nrm, _idx, dist = tree.ray_cast(origin, ray_dir, 0.45)
        if loc is not None and dist < 0.44:
            hit_r = Vector((loc.x - center_xy[0], loc.y - center_xy[1], 0.0)).length
            if hit_r > best_r:
                best_r = hit_r
    return Vector((center_xy[0], center_xy[1], z)) + out_dir * (best_r + radial_margin)


def enforce_bvh_clearance(
    mesh_obj: bpy.types.Object,
    collider_objs: Iterable[bpy.types.Object],
    min_gap: float = 0.0028,
    pin_indices: set[int] | None = None,
    passes: int = 3,
    smooth_iters: int = 2,
) -> int:
    """Push any vertex violating `min_gap` outside inner colliders along outward surface normals."""
    trees = build_bvh_list(collider_objs)
    if not trees:
        return 0
    pinned = pin_indices or set()
    mw = mesh_obj.matrix_world
    mw_inv = mw.inverted()
    verts = mesh_obj.data.vertices

    adj: list[list[int]] = [[] for _ in verts]
    for e in mesh_obj.data.edges:
        a, b = e.vertices
        adj[a].append(b)
        adj[b].append(a)

    remaining = 0
    for p_idx in range(passes):
        hits = 0
        for idx, v in enumerate(verts):
            if idx in pinned:
                continue
            wp = mw @ v.co
            pushed = False
            for tree in trees:
                loc, nrm, _fidx, _dist = tree.find_nearest(wp, 0.045)
                if loc is not None and nrm.length > 1e-6:
                    n = nrm.normalized()
                    signed_d = (wp - loc).dot(n)
                    if signed_d < min_gap:
                        wp = loc + n * (min_gap + 0.0004)
                        pushed = True
                        hits += 1
            if pushed:
                v.co = mw_inv @ wp

        if hits > 0 and smooth_iters > 0:
            for _ in range(smooth_iters):
                new_cos = [v.co.copy() for v in verts]
                for idx, v in enumerate(verts):
                    if idx in pinned or not adj[idx]:
                        continue
                    avg = sum((verts[j].co for j in adj[idx]), Vector()) / len(adj[idx])
                    new_cos[idx] = v.co * 0.72 + avg * 0.28
                for idx, co in enumerate(new_cos):
                    verts[idx].co = co
        if p_idx == passes - 1:
            remaining = hits

    mesh_obj.data.update()
    return remaining


def simulate_blender_cloth(
    cloth_obj: bpy.types.Object,
    pin_weights: dict[int, float],
    frames: int = 24,
    bending_stiffness: float = 1.2,
    tension_stiffness: float = 18.0,
    mass: float = 0.28,
) -> None:
    """Run one-shot Blender CLOTH settle on `cloth_obj`, bake rest shape at `frames`, and remove modifier."""
    scene = bpy.context.scene
    vg = cloth_obj.vertex_groups.new(name="Pin")
    for idx, w in pin_weights.items():
        if w > 0.0:
            vg.add([idx], w, "REPLACE")

    mod = cloth_obj.modifiers.new("ClothSim", "CLOTH")
    settings = mod.settings
    settings.quality = 6
    settings.mass = mass
    settings.tension_stiffness = tension_stiffness
    settings.compression_stiffness = tension_stiffness
    settings.shear_stiffness = 10.0
    settings.bending_stiffness = bending_stiffness
    settings.air_damping = 1.6
    settings.vertex_group_mass = "Pin"
    settings.pin_stiffness = 1.0

    col = mod.collision_settings
    col.use_collision = True
    col.use_self_collision = False
    col.distance_min = 0.0025
    col.collision_quality = 4

    for f in range(1, frames + 1):
        scene.frame_set(f)

    deps = bpy.context.evaluated_depsgraph_get()
    ev = cloth_obj.evaluated_get(deps)
    sim_mesh = ev.to_mesh()
    for v, sv in zip(cloth_obj.data.vertices, sim_mesh.vertices):
        v.co = sv.co.copy()
    ev.to_mesh_clear()

    cloth_obj.modifiers.remove(mod)
    cloth_obj.data.update()
    scene.frame_set(1)
