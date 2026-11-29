"""Character-agnostic quantitative diagnostics for mesh topology, surface waviness, chattering, and teleportation."""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from .mesh_utils import EXTERIOR_MATERIAL_INDEX, surface_tree, world_vertices


def _authoring_metrics(obj):
    """Count issues on the editable cage, including every material slot."""
    mesh = obj.data
    degrees = [0] * len(mesh.vertices)
    for edge in mesh.edges:
        for vertex in edge.vertices:
            degrees[vertex] += 1
    bones = {bone.name for mod in obj.modifiers if mod.type == "ARMATURE" and mod.object
             for bone in mod.object.data.bones if bone.use_deform}
    deform = {group.index for group in obj.vertex_groups if group.name in bones}
    return {
        "faces": len(mesh.polygons),
        "ngons": sum(poly.loop_total > 4 for poly in mesh.polygons),
        "zero_area_faces": sum(poly.area <= 1e-14 for poly in mesh.polygons),
        "valence_six_or_more": sum(degree >= 6 for degree in degrees),
        "vertices_over_four_influences": sum(
            sum(weight.group in deform and weight.weight > 0 for weight in vertex.groups) > 4
            for vertex in mesh.vertices
        ),
        "uv_sets": len(mesh.uv_layers),
        "shape_keys_excluding_basis": len(mesh.shape_keys.key_blocks) - 1 if mesh.shape_keys else 0,
    }


def _exterior_topology_and_dihedral(
    mesh: bpy.types.Mesh, material_index: int | None,
) -> tuple[int, float, float, float, float]:
    """Compute exterior face count, quad ratio, edge length CV, and mean/p95 dihedral angles (deg)."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    if material_index is not None:
        inner = [f for f in bm.faces if f.material_index != material_index]
        if inner:
            bmesh.ops.delete(bm, geom=inner, context="FACES")
    bm.normal_update()

    n_faces = len(bm.faces)
    if n_faces == 0:
        bm.free()
        return 0, 1.0, 0.0, 0.0, 0.0

    quads = sum(1 for f in bm.faces if len(f.verts) == 4)
    quad_ratio = quads / n_faces

    edge_lens = [e.calc_length() for e in bm.edges if len(e.link_faces) > 0]
    if edge_lens:
        mean_l = sum(edge_lens) / len(edge_lens)
        var_l = sum((l - mean_l) ** 2 for l in edge_lens) / len(edge_lens)
        edge_cv = math.sqrt(var_l) / max(1e-6, mean_l)
    else:
        edge_cv = 0.0

    dihedrals = [math.degrees(e.calc_face_angle(0.0)) for e in bm.edges if len(e.link_faces) == 2]
    dihedrals.sort()
    if dihedrals:
        mean_d = sum(dihedrals) / len(dihedrals)
        p95_d = dihedrals[min(len(dihedrals) - 1, int(len(dihedrals) * 0.95))]
    else:
        mean_d, p95_d = 0.0, 0.0

    bm.free()
    return n_faces, quad_ratio, edge_cv, mean_d, p95_d


def _hem_radial_ripple_mm(world_pts: Sequence[Vector]) -> float | None:
    """Measure p95 radial residual (mm) along the bottom 10% hem band against a 5-tap angular moving average."""
    if len(world_pts) < 12:
        return None
    zs = [p.z for p in world_pts]
    z_min, z_max = min(zs), max(zs)
    span = z_max - z_min
    if span < 0.05:
        return None
    band = [p for p in world_pts if (p.z - z_min) <= span * 0.10]
    if len(band) < 6:
        return None
    band.sort(key=lambda p: math.atan2(p.x, -p.y))
    rads = [math.hypot(p.x, p.y) for p in band]
    n = len(rads)
    residuals: list[float] = []
    for i in range(n):
        win = rads[max(0, i - 2): min(n, i + 3)]
        residuals.append(abs(rads[i] - sum(win) / len(win)) * 1000.0)
    residuals.sort()
    return round(residuals[min(n - 1, int(0.95 * (n - 1)))], 2)


def _max_centerline_turn_deg(world_pts: Sequence[Vector], bins: int = 12) -> float | None:
    """Measure the steepest turning angle (deg) along a vertically binned mesh centerline (detects strand kinks)."""
    if len(world_pts) < 12:
        return None
    zs = [p.z for p in world_pts]
    z_min, z_max = min(zs), max(zs)
    span = z_max - z_min
    if span < 0.08:
        return None
    centroids: list[Vector] = []
    for b in range(bins):
        hi = z_max - span * (b / bins)
        lo = z_max - span * ((b + 1) / bins)
        sel = [p for p in world_pts if lo <= p.z <= hi]
        if sel:
            centroids.append(sum(sel, Vector()) / len(sel))
    if len(centroids) < 3:
        return None
    max_turn = 0.0
    for i in range(1, len(centroids) - 1):
        a = centroids[i] - centroids[i - 1]
        c = centroids[i + 1] - centroids[i]
        if a.length > 1e-5 and c.length > 1e-5:
            max_turn = max(max_turn, math.degrees(a.angle(c, 0.0)))
    return round(max_turn, 2)


def measure_motion_and_surface_quality(
    meshes: Sequence[bpy.types.Object],
    frame_start: int,
    frame_end: int,
    *,
    chatter_step_threshold_mm: float = 1.8,
    crown_ref_objs: Sequence[bpy.types.Object] = (),
) -> tuple[dict[str, dict[str, Any]], dict[str, float] | None]:
    """Evaluate topology regularity, dihedral waviness, teleportation step spikes, and chattering across frames."""
    scene = bpy.context.scene
    prev_frame = scene.frame_current
    step_thresh_m = chatter_step_threshold_mm / 1000.0

    try:
        scene.frame_set(frame_start)
        graph0 = bpy.context.evaluated_depsgraph_get()

        crown_z_max: float | None = None
        if crown_ref_objs:
            czs = [
                (co.evaluated_get(graph0).matrix_world @ v.co).z
                for co in crown_ref_objs
                for v in co.evaluated_get(graph0).data.vertices
            ]
            if czs:
                crown_z_max = max(czs)

        all_xs: list[float] = []
        base_stats: dict[str, dict[str, Any]] = {}
        sample_indices: dict[str, list[int]] = {}
        trajectories: dict[str, list[list[Vector]]] = {obj.name: [] for obj in meshes}

        for obj in meshes:
            ev0 = obj.evaluated_get(graph0)
            wm0 = ev0.matrix_world
            verts0 = ev0.data.vertices
            n_v = len(verts0)
            world_pts0 = [wm0 @ v.co for v in verts0]
            for pt in world_pts0:
                all_xs.append(pt.x)

            n_faces, q_ratio, e_cv, mean_d, p95_d = _exterior_topology_and_dihedral(ev0.data, ev0.get(EXTERIOR_MATERIAL_INDEX))
            protrusion_mm: float | None = None
            if crown_z_max is not None and obj not in crown_ref_objs and n_v > 0:
                mz = max(pt.z for pt in world_pts0)
                protrusion_mm = round(max(0.0, (mz - crown_z_max) * 1000.0), 3)

            stride = max(1, n_v // 256)
            s_idx = list(range(0, n_v, stride))
            sample_indices[obj.name] = s_idx
            base_stats[obj.name] = {
                "authoring": _authoring_metrics(obj),
                "vertex_count": n_v,
                "face_count": n_faces,
                "quad_ratio": round(q_ratio, 4),
                "edge_length_cv": round(e_cv, 4),
                "mean_dihedral_deg": mean_d,
                "p95_dihedral_deg": p95_d,
                "crown_protrusion_mm": protrusion_mm,
                "hem_radial_ripple_mm": _hem_radial_ripple_mm(world_pts0),
                "max_centerline_turn_deg": _max_centerline_turn_deg(world_pts0),
            }

        symmetry: dict[str, float] | None = None
        if all_xs:
            min_x = min(all_xs)
            max_x = max(all_xs)
            mean_x = sum(all_xs) / len(all_xs)
            symmetry = {
                "min_x_mm": round(min_x * 1000.0, 2),
                "max_x_mm": round(max_x * 1000.0, 2),
                "sum_bias_mm": round((max_x + min_x) * 1000.0, 2),
                "mean_x_mm": round(mean_x * 1000.0, 2),
            }

        mid_frame = (frame_start + frame_end) // 2
        dihedral_sample_frames = {frame_start, mid_frame, frame_end}

        for f in range(frame_start, frame_end + 1):
            scene.frame_set(f)
            graph = bpy.context.evaluated_depsgraph_get()
            for obj in meshes:
                ev = obj.evaluated_get(graph)
                wm = ev.matrix_world
                ev_verts = ev.data.vertices
                s_idx = sample_indices[obj.name]
                trajectories[obj.name].append([wm @ ev_verts[i].co for i in s_idx if i < len(ev_verts)])
                if f in dihedral_sample_frames and f != frame_start:
                    _, _, _, md, p95d = _exterior_topology_and_dihedral(ev.data, ev.get(EXTERIOR_MATERIAL_INDEX))
                    st = base_stats[obj.name]
                    st["mean_dihedral_deg"] = max(st["mean_dihedral_deg"], md)
                    st["p95_dihedral_deg"] = max(st["p95_dihedral_deg"], p95d)

        results: dict[str, dict[str, Any]] = {}
        for obj in meshes:
            name = obj.name
            st = base_stats[name]
            frames_pts = trajectories[name]
            max_step_m = 0.0
            max_step_f = frame_start
            chatter_verts = 0
            n_sampled = len(frames_pts[0]) if frames_pts else 0

            if len(frames_pts) >= 2 and n_sampled > 0:
                for vi in range(n_sampled):
                    flips = 0
                    prev_dv: Vector | None = None
                    for t in range(1, len(frames_pts)):
                        if vi >= len(frames_pts[t]) or vi >= len(frames_pts[t - 1]):
                            continue
                        dv = frames_pts[t][vi] - frames_pts[t - 1][vi]
                        step_len = dv.length
                        if step_len > max_step_m:
                            max_step_m = step_len
                            max_step_f = frame_start + t
                        if prev_dv is not None and step_len >= step_thresh_m and prev_dv.length >= step_thresh_m:
                            if dv.dot(prev_dv) < -0.20 * step_len * prev_dv.length:
                                flips += 1
                        prev_dv = dv
                    if flips >= 3:
                        chatter_verts += 1

            results[name] = {
                "authoring": st["authoring"],
                "vertex_count": st["vertex_count"],
                "face_count": st["face_count"],
                "quad_ratio": st["quad_ratio"],
                "edge_length_cv": st["edge_length_cv"],
                "mean_dihedral_deg": round(st["mean_dihedral_deg"], 2),
                "p95_dihedral_deg": round(st["p95_dihedral_deg"], 2),
                "max_step_mm": round(max_step_m * 1000.0, 2),
                "max_step_frame": max_step_f,
                "chatter_vertices": chatter_verts,
                "chatter_ratio": round(chatter_verts / max(1, n_sampled), 4),
                "crown_protrusion_mm": st["crown_protrusion_mm"],
                "hem_radial_ripple_mm": st["hem_radial_ripple_mm"],
                "max_centerline_turn_deg": st["max_centerline_turn_deg"],
            }
        return results, symmetry
    finally:
        scene.frame_set(prev_frame)


def measure_relative_steps(rig, parent_bone, objects, start, end, *, blockers=()):
    """Measure peak vertex displacement and change in velocity in the parent's reference frame."""
    scene = bpy.context.scene
    current = scene.frame_current
    previous = {}
    previous_steps = {}
    peaks = {
        obj.name: {"max_step_mm": 0.0, "frame": start, "max_acceleration_mm_per_frame2": 0.0,
                   "acceleration_frame": start, "intersection_frames": []}
        for obj in objects
    }
    try:
        for frame in range(start, end + 1):
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            parent = (rig.matrix_world @ rig.pose.bones[parent_bone].matrix).inverted()
            surfaces = [obj.evaluated_get(graph) for obj in blockers]
            target = surface_tree([(obj.data, world_vertices(obj)) for obj in surfaces]) if surfaces else None
            for obj in objects:
                evaluated = obj.evaluated_get(graph)
                if target is not None:
                    tree = surface_tree([(evaluated.data, world_vertices(evaluated))])
                    if tree is not None and tree.overlap(target):
                        peaks[obj.name]["intersection_frames"].append(frame)
                coords = np.empty((len(evaluated.data.vertices), 3), dtype=np.float32)
                evaluated.data.vertices.foreach_get("co", coords.ravel())
                matrix = np.asarray(parent @ evaluated.matrix_world)
                points = coords @ matrix[:3, :3].T + matrix[:3, 3]
                name = obj.name
                if name in previous:
                    steps = (points - previous[name]) * 1000
                    step = float(np.linalg.norm(steps, axis=1).max())
                    if step > peaks[name]["max_step_mm"]:
                        peaks[name].update(max_step_mm=step, frame=frame)
                    if name in previous_steps:
                        acceleration = float(np.linalg.norm(steps - previous_steps[name], axis=1).max())
                        if acceleration > peaks[name]["max_acceleration_mm_per_frame2"]:
                            peaks[name].update(max_acceleration_mm_per_frame2=acceleration, acceleration_frame=frame - 1)
                    previous_steps[name] = steps
                previous[name] = points
    finally:
        scene.frame_set(current)
    return peaks
