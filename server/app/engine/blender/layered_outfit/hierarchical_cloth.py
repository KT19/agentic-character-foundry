"""Build fitted and simulated garment layers, then bake cloth from inside out."""
from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import bmesh
import bpy
from mathutils import Vector

from ..cloth_shapes import write_cloth_modes
from ..layer_contact import build_contact
from .atlas_materials import pil_uv
from ..mesh_utils import EXTERIOR_MATERIAL_INDEX
from .draped_garments import build_bvh_list, sample_radial_surface, add_collider, enforce_bvh_clearance


@dataclass
class ClothLayerSpec:
    """Shape, material, and optional Cloth settings for one garment panel."""

    name: str
    layer_index: int
    u_deg_range: tuple[float, float]
    z_top: float
    z_bot: float
    n_rows: int
    u_segs: int
    flare_r: float
    top_margin: float
    outer_uv_rect: tuple[float, float, float, float]
    lining_mat_key: str
    pleat_amp: float = 0.0
    pleat_freq: float = 0.0
    hem_drop: float = 0.0
    solidify_m: float = 0.0022
    mass: float = 0.35
    tension_stiffness: float = 18.0
    bending_stiffness: float = 1.6
    air_damping: float = 1.15
    bending_damping: float = 0.5
    pin_rows: int = 1
    min_init_gap: float = 0.0080
    collision_distance: float = 0.0060
    collider_outer: float = 0.0070
    contact_gap_m: float = 0.0075
    envelope_smoothing: bool = False
    hem_profile: Callable[[float], float] | None = None
    flare_profile: Callable[[float], float] | None = None
    deg_curve_fn: Callable[[float, float, float], float] | None = None


def collision_collection(name: str, objs: Iterable[bpy.types.Object]) -> bpy.types.Collection:
    """Create a Blender collision collection from independently evaluated blockers."""
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    for obj in objs:
        if obj.name not in col.objects:
            col.objects.link(obj)
    return col


def add_moving_cloth_collider(
    name: str, mount: bpy.types.Object, pieces: list[bpy.types.Object], *, gap_m: float,
    snapshot_animation: bool = False,
) -> bpy.types.Object:
    """Fit a convex collider, optionally retaining the mount's keys for a separate cloth bake."""
    if not pieces or gap_m <= 0:
        raise ValueError("A moving cloth collider needs rigid pieces and a positive gap.")
    bpy.context.view_layer.update()
    to_mount = mount.matrix_world.inverted()
    bm = bmesh.new()
    try:
        for obj in pieces:
            transform = to_mount @ obj.matrix_world
            for vertex in obj.data.vertices:
                bm.verts.new(transform @ vertex.co)
        hull = bmesh.ops.convex_hull(bm, input=list(bm.verts), use_existing_faces=False)
        unused = {element for category in ("geom_unused", "geom_interior")
                  for element in hull[category] if isinstance(element, bmesh.types.BMVert) and not element.link_faces}
        if unused:
            bmesh.ops.delete(bm, geom=list(unused), context="VERTS")
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
    finally:
        bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if snapshot_animation:
        driver = mount.copy()
        driver.name = f"{name}_Driver"
        driver.hide_render = True
        for key in tuple(driver.keys()):
            del driver[key]
        animation = driver.animation_data
        if animation is not None and animation.action is not None:
            animation.action = animation.action.copy()
        bpy.context.collection.objects.link(driver)
        mount = driver
    obj.parent = mount
    obj.hide_render = True
    obj.display_type = "WIRE"
    obj["moving_cloth_collider"] = True
    add_collider(obj, outer=gap_m, inner=gap_m)
    return obj


def add_cloth_collision_targets(panels: Iterable[bpy.types.Object], blockers: Iterable[bpy.types.Object]) -> None:
    """Register independent moving blockers with the supplied simulated panels."""
    blockers = tuple(blockers)
    collections = set()
    for panel in panels:
        cloth = next((modifier for modifier in panel.modifiers if modifier.type == "CLOTH"), None)
        if cloth is None or cloth.collision_settings.collection is None:
            raise ValueError(f"{panel.name} needs a Cloth modifier with a collision collection.")
        collections.add(cloth.collision_settings.collection)
    for collection in collections:
        for obj in blockers:
            if obj.name not in collection.objects:
                collection.objects.link(obj)


def build_live_cloth_panel(
    spec: ClothLayerSpec,
    ref_colliders: list[bpy.types.Object],
    rig_obj: bpy.types.Object,
    mats: dict[str, bpy.types.Material],
    *,
    anchor_bone: str,
    collision_collection: bpy.types.Collection | None = None,
    contact_targets: list[bpy.types.Object] | None = None,
    contact_origin: bpy.types.Object | None = None,
    contact_axis: tuple[float, float, float] | None = None,
    contact_limit: float = .010,
    contact_subdivisions: int = 1,
) -> bpy.types.Object:
    """Build a bone-anchored panel with optional cloth and local contact before thickness."""
    if spec.z_bot >= spec.z_top:
        raise ValueError(f"{spec.name} hem must be below its anchor ({spec.z_top:.3f} m).")
    trees = build_bvh_list(ref_colliders)
    ny = spec.n_rows
    nu = spec.u_segs + 1
    is_closed = abs(spec.u_deg_range[1] - spec.u_deg_range[0] - 360.0) < 0.5

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    verts_grid: list[list[bmesh.types.BMVert]] = []

    def _deg_at(r: int, c: int) -> float:
        tv = r / max(1, ny - 1)
        u_norm = c / spec.u_segs
        base_d = spec.u_deg_range[0] + (spec.u_deg_range[1] - spec.u_deg_range[0]) * u_norm
        return spec.deg_curve_fn(base_d, tv, u_norm) if spec.deg_curve_fn is not None else base_d

    def _smooth_radial_envelope(raw_r: list[float], closed: bool, passes: int = 12) -> list[float]:
        """Smooth raycasted radii into a C2 bell contour while strictly preserving outward collider clearance."""
        n = len(raw_r)
        if n < 3:
            return list(raw_r)
        cur = list(raw_r)
        # Convex outer-envelope smoothing eliminates thigh-gap / pleat canyons without shrinking clearance
        for _ in range(passes):
            nxt = list(cur)
            for idx in range(n):
                if closed:
                    prev_v = cur[(idx - 1) % n]
                    next_v = cur[(idx + 1) % n]
                else:
                    prev_v = cur[max(0, idx - 1)]
                    next_v = cur[min(n - 1, idx + 1)]
                filt = 0.25 * prev_v + 0.50 * cur[idx] + 0.25 * next_v
                nxt[idx] = max(raw_r[idx], filt)
            cur = nxt
        # Final gentle C2 polish (+0.8mm safety buffer) so adjacent quad edges have uniform smooth curvature
        for _ in range(4):
            nxt = list(cur)
            for idx in range(n):
                if closed:
                    prev_v = cur[(idx - 1) % n]
                    next_v = cur[(idx + 1) % n]
                else:
                    if idx in (0, n - 1):
                        continue
                    prev_v = cur[idx - 1]
                    next_v = cur[idx + 1]
                nxt[idx] = max(raw_r[idx], 0.25 * prev_v + 0.50 * cur[idx] + 0.25 * next_v + 0.0002)
            cur = nxt
        return cur

    n_cols = nu - int(is_closed)
    raw_top_r: list[float] = []
    top_z_list: list[float] = []
    for c in range(n_cols):
        d0 = _deg_at(0, c)
        pt = sample_radial_surface(trees, (0.0, 0.0), spec.z_top, d0, fallback_r=0.068, radial_margin=spec.top_margin)
        raw_top_r.append(Vector((pt.x, pt.y, 0.0)).length)
        top_z_list.append(pt.z)
    smooth_top_r = _smooth_radial_envelope(raw_top_r, is_closed, passes=12) if spec.envelope_smoothing else raw_top_r

    for r in range(ny):
        tv = r / max(1, ny - 1)
        row_raw_r: list[float] = []
        row_z: list[float] = []
        row_dirs: list[Vector] = []
        for c in range(n_cols):
            deg = _deg_at(r, c)
            u_norm = c / spec.u_segs
            rad = math.radians(deg)
            out_dir = Vector((math.sin(rad), -math.cos(rad), 0.0)).normalized()
            r0 = smooth_top_r[c]

            pleat = spec.pleat_amp * math.cos(rad * (spec.pleat_freq * 0.5)) * (tv ** 0.72) if spec.pleat_freq > 0.0 else 0.0
            drop = -spec.hem_drop * (math.sin(u_norm * math.pi) ** 1.30) * (tv ** 1.40) if spec.hem_drop != 0.0 else 0.0
            flare = spec.flare_profile(rad) if spec.flare_profile else 1.0
            hem = spec.hem_profile(rad) if spec.hem_profile else 0.0
            r_cur = r0 + spec.flare_r * flare * (tv ** 0.90) + pleat
            z_cur = top_z_list[c] * (1.0 - tv) + (spec.z_bot + hem) * tv + drop

            if r > 0:
                p_surf = sample_radial_surface(trees, (0.0, 0.0), z_cur, deg, fallback_r=0.05, radial_margin=spec.min_init_gap + 0.004)
                r_min = Vector((p_surf.x, p_surf.y, 0.0)).length
                if r_cur < r_min:
                    r_cur = r_min
            row_raw_r.append(r_cur)
            row_z.append(z_cur)
            row_dirs.append(out_dir)

        # Envelope smoothing is opt-in: it only rounds out pleat-free closed skirts. Open panels and capes
        # keep their raycast profile so the max-biased filter never inflates them away from the body.
        use_envelope = spec.envelope_smoothing and spec.pleat_freq <= 0.0
        row_smooth_r = _smooth_radial_envelope(row_raw_r, is_closed, passes=10) if use_envelope else row_raw_r
        row_verts: list[bmesh.types.BMVert] = [
            bm.verts.new(out_dir * r_val + Vector((0.0, 0.0, z_val)))
            for out_dir, r_val, z_val in zip(row_dirs, row_smooth_r, row_z)
        ]
        if is_closed:
            row_verts.append(row_verts[0])
        verts_grid.append(row_verts)

    for r in range(ny - 1):
        for c in range(spec.u_segs):
            v00 = verts_grid[r][c]
            v01 = verts_grid[r][c + 1]
            v10 = verts_grid[r + 1][c]
            v11 = verts_grid[r + 1][c + 1]
            face = bm.faces.new([v00, v10, v11, v01])
            grid_uv = ((c, r), (c, r + 1), (c + 1, r + 1), (c + 1, r))
            for loop, (col, row) in zip(face.loops, grid_uv):
                loop[uv_layer].uv = pil_uv(col / spec.u_segs, row / (ny - 1), spec.outer_uv_rect)

    # Guarantee strictly outward face normals relative to Z axis
    bm.normal_update()
    dot_sum = sum(
        f.normal.dot(Vector((f.calc_center_median().x, f.calc_center_median().y, 0.0)).normalized())
        for f in bm.faces
        if Vector((f.calc_center_median().x, f.calc_center_median().y, 0.0)).length > 1e-4
    )
    if dot_sum < 0.0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.normal_update()
    bm.verts.index_update()

    rows = [[v.index for v in row[:nu - int(is_closed)]] for row in verts_grid]

    mesh = bpy.data.meshes.new(spec.name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(spec.name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["fabric"])
    obj.data.materials.append(mats[spec.lining_mat_key])
    for p in obj.data.polygons:
        p.use_smooth = True

    anchor = obj.vertex_groups.new(name=anchor_bone)
    anchor.add(list(range(len(mesh.vertices))), 1.0, "REPLACE")
    armature = obj.modifiers.new("Armature", "ARMATURE")
    armature.object = rig_obj
    armature.use_deform_preserve_volume = True
    obj.parent = rig_obj

    if collision_collection is not None:
        enforce_bvh_clearance(obj, ref_colliders, min_gap=spec.min_init_gap, pin_indices=set(rows[0]), passes=2, smooth_iters=5)
        pin = obj.vertex_groups.new(name="Pin")
        for row, weight in zip(rows[:spec.pin_rows + 1], (1.0, .78, .35)):
            pin.add(row, weight, "REPLACE")
        cloth = obj.modifiers.new("LiveCloth", "CLOTH")
        settings = cloth.settings
        settings.quality = 10
        settings.mass = spec.mass
        settings.tension_stiffness = spec.tension_stiffness
        settings.compression_stiffness = spec.tension_stiffness
        settings.shear_stiffness = 10.0
        settings.bending_stiffness = spec.bending_stiffness
        settings.bending_damping = spec.bending_damping
        settings.air_damping = spec.air_damping
        settings.vertex_group_mass = pin.name

        collisions = cloth.collision_settings
        collisions.use_collision = True
        collisions.use_self_collision = True
        collisions.self_distance_min = .003
        collisions.collection = collision_collection
        collisions.distance_min = spec.collision_distance
        collisions.collision_quality = 5

    if contact_targets:
        contact = obj.modifiers.new("LayerContactGN", "NODES")
        contact.node_group = build_contact(
            f"{spec.name}_LayerContact",
            rig=contact_origin or rig_obj,
            blockers=contact_targets,
            scale=1.0,
            axis=contact_axis,
            gap=spec.contact_gap_m,
            local_limit=contact_limit,
            subdivisions=contact_subdivisions,
        )
    if collision_collection is not None:
        add_collider(obj, outer=spec.collider_outer, inner=.003)

    sol_mod = obj.modifiers.new("ClothSolidify", "SOLIDIFY")
    sol_mod.thickness = spec.solidify_m
    sol_mod.offset = -1.0
    sol_mod.use_even_offset = False
    sol_mod.material_offset = 1
    sol_mod.material_offset_rim = 1
    sol_mod.use_rim = True
    obj[EXTERIOR_MATERIAL_INDEX] = obj.data.materials.find(mats["fabric"].name)
    return obj


def apply_layer_override(spec: ClothLayerSpec, overrides: dict[str, dict[str, float]] | None) -> ClothLayerSpec:
    """Apply optional declarative overrides (e.g. flare_r, z_bot, bending_stiffness) by layer name."""
    if not overrides or spec.name not in overrides:
        return spec
    allowed = {
        "flare_r", "z_bot", "bending_stiffness", "bending_damping", "air_damping",
        "tension_stiffness", "mass", "solidify_m", "contact_gap_m",
    }
    for key, val in overrides[spec.name].items():
        if key in allowed and val is not None:
            setattr(spec, key, float(val))
    return spec


def bake_hierarchical_cloth_layers(
    layer_groups: dict[int, list[bpy.types.Object]],
    frame_start: int = 1,
    frame_end: int = 80,
) -> None:
    """Bake cloth from inner to outer and expose each completed layer as a collider."""
    scene = bpy.context.scene
    scene.frame_start = frame_start
    scene.frame_end = frame_end

    # Disable all cloth & collision modifiers on layered cloth first
    for objs in layer_groups.values():
        for obj in objs:
            for m in obj.modifiers:
                if m.type in ("CLOTH", "COLLISION"):
                    m.show_viewport = False
                    m.show_render = False

    # Bake from the inside out. Independently animated colliders are already available.
    for layer_idx in sorted(layer_groups.keys()):
        objs = layer_groups[layer_idx]
        for obj in objs:
            cloth_mod = next((m for m in obj.modifiers if m.type == "CLOTH"), None)
            if cloth_mod is None:
                continue
            cloth_mod.show_viewport = True
            cloth_mod.show_render = True
            with bpy.context.temp_override(
                scene=scene,
                active_object=obj,
                object=obj,
                point_cache=cloth_mod.point_cache,
            ):
                if cloth_mod.point_cache.is_baked:
                    bpy.ops.ptcache.free_bake()
                cloth_mod.point_cache.frame_start = frame_start
                cloth_mod.point_cache.frame_end = frame_end
                bpy.ops.ptcache.bake(bake=True)
            if not cloth_mod.point_cache.is_baked:
                raise RuntimeError(f"Cloth cache bake failed for {obj.name}")

        # Now enable COLLISION on all baked objects of this layer for the next outer layer
        for obj in objs:
            col_mod = next((m for m in obj.modifiers if m.type == "COLLISION"), None)
            if col_mod is not None:
                col_mod.show_viewport = True
                col_mod.show_render = True


def release_panel_cache(panel, cloth):
    """Discard the consumed simulation and retain the collider provenance for inspection."""
    collection = cloth.collision_settings.collection
    if collection is not None:
        moving = sorted(obj.name for obj in collection.objects if obj.get("moving_cloth_collider"))
        if moving:
            panel["baked_moving_colliders"] = json.dumps(moving)
    panel.modifiers.remove(cloth)


def stabilize_baked_cloth_panels(
    panels: Iterable[bpy.types.Object],
    frame_start: int = 1,
    frame_end: int = 80,
    *,
    weights: tuple[float, ...] = (0.12, 0.22, 0.32, 0.22, 0.12),
) -> None:
    """Apply a zero-phase bone-local temporal filter to baked Cloth panels and fit relative deformation modes."""
    if frame_end < frame_start or not weights:
        return
    scene = bpy.context.scene
    prev_frame = scene.frame_current
    frames = list(range(frame_start, frame_end + 1))
    n_frames = len(frames)
    half = len(weights) // 2
    w_sum = sum(weights) or 1.0
    norm_weights = tuple(w / w_sum for w in weights)

    try:
        for panel in panels:
            cloth_mod = next((m for m in panel.modifiers if m.type == "CLOTH"), None)
            arm_mod = next((m for m in panel.modifiers if m.type == "ARMATURE"), None)
            if cloth_mod is None or arm_mod is None or arm_mod.object is None or not cloth_mod.point_cache.is_baked:
                continue

            rig = arm_mod.object
            deform_bones = [
                vg.name for vg in panel.vertex_groups
                if (pb := rig.pose.bones.get(vg.name)) is not None and pb.bone.use_deform
            ]
            if len(deform_bones) != 1:
                continue
            bone_name = deform_bones[0]

            saved_states: list[tuple[bpy.types.Modifier, bool, bool]] = []
            for mod in panel.modifiers:
                if mod.type in ("NODES", "SOLIDIFY", "COLLISION"):
                    saved_states.append((mod, mod.show_viewport, mod.show_render))
                    mod.show_viewport = False
                    mod.show_render = False

            cloth_mod.show_viewport = True
            cloth_mod.show_render = True

            raw_frames: list[list[Vector]] = []
            try:
                for f in frames:
                    scene.frame_set(f)
                    graph = bpy.context.evaluated_depsgraph_get()
                    ev_panel = panel.evaluated_get(graph)
                    ev_rig = rig.evaluated_get(graph)
                    pb = ev_rig.pose.bones[bone_name]
                    mesh_to_rig = ev_rig.matrix_world.inverted() @ ev_panel.matrix_world
                    to_bind = mesh_to_rig.inverted() @ pb.bone.matrix_local @ pb.matrix.inverted() @ mesh_to_rig
                    raw_frames.append([to_bind @ v.co for v in ev_panel.data.vertices])
            finally:
                for mod, sv, sr in saved_states:
                    mod.show_viewport = sv
                    mod.show_render = sr

            n_verts = len(raw_frames[0]) if raw_frames else 0
            if n_verts != len(panel.data.vertices):
                continue

            smoothed_frames: list[list[Vector]] = []
            for t in range(n_frames):
                row = [Vector((0.0, 0.0, 0.0)) for _ in range(n_verts)]
                for offset, wk in enumerate(norm_weights, start=-half):
                    src_t = max(0, min(n_frames - 1, t + offset))
                    src_pts = raw_frames[src_t]
                    for vi in range(n_verts):
                        row[vi] += src_pts[vi] * wk
                smoothed_frames.append(row)

            write_cloth_modes(panel, frames, smoothed_frames)

            release_panel_cache(panel, cloth_mod)
    finally:
        scene.frame_set(prev_frame)
