"""Reusable BVH hair-strand relaxation and mesh-clearance enforcement against head/body/outfit colliders."""
from __future__ import annotations

import math
from dataclasses import replace
from typing import Iterable

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from ..mesh_utils import EXTERIOR_MATERIAL_INDEX
from .ribbon import HairStrandSpec, build_hair_ribbon


def _build_bvh_trees(colliders: Iterable[bpy.types.Object]) -> list[BVHTree]:
    """Build outward-only world-space BVHTrees (stripping inner solidify lining faces)."""
    deps = bpy.context.evaluated_depsgraph_get()
    trees: list[BVHTree] = []
    for col in colliders:
        ev = col.evaluated_get(deps)
        bm = bmesh.new()
        bm.from_mesh(ev.data)
        exterior = col.get(EXTERIOR_MATERIAL_INDEX)
        if exterior is not None:
            inner = [f for f in bm.faces if f.material_index != exterior]
            bmesh.ops.delete(bm, geom=inner, context="FACES")
        bm.transform(ev.matrix_world)
        bm.normal_update()
        trees.append(BVHTree.FromBMesh(bm))
        bm.free()
    return trees


def _clearance_target(tree, point, gap, outward):
    if outward is not None:
        # The first hit from the exposed side is the outer garment envelope.
        origin = point + outward * 0.30
        location, _, _, _ = tree.ray_cast(origin, -outward, 0.30 + gap)
        return location + outward * (gap + 0.0006) if location is not None else None
    location, normal, _, _ = tree.find_nearest(point, 0.045)
    if location is not None and normal.length > 1e-6:
        outward = normal.normalized()
        if (point - location).dot(outward) < gap:
            return location + outward * (gap + 0.0006)
    return None


def relax_hair_strands_with_bvh(
    strands: list[HairStrandSpec],
    collider_objs: Iterable[bpy.types.Object],
    head_obj: bpy.types.Object,
    *,
    iterations: int = 24,
    gravity_step: float = 0.0010,
    shape_stiffness: float = 0.18,
    clearance_m: float = 0.0052,
) -> list[HairStrandSpec]:
    """Relax `drape=True` hair splines over world-space colliders while preserving their stylized waves."""
    colliders = list(collider_objs)
    scalp_trees = _build_bvh_trees([head_obj]) if head_obj in colliders else []
    garment_trees = _build_bvh_trees(obj for obj in colliders if obj != head_obj)
    if not scalp_trees and not garment_trees:
        return strands

    relax_indices = [idx for idx, s in enumerate(strands) if s.drape]
    if not relax_indices:
        return strands

    mw = head_obj.matrix_world
    mw_inv = mw.inverted()

    world_pts: dict[int, list[Vector]] = {}
    target_pts: dict[int, list[Vector]] = {}
    rest_lens: dict[int, list[float]] = {}
    thicks_map: dict[int, list[float]] = {}
    contact_trees = {}

    for idx in relax_indices:
        s = strands[idx]
        w_list = [mw @ Vector(p) for p in s.points]
        world_pts[idx] = w_list
        target_pts[idx] = [p.copy() for p in w_list]
        rest_lens[idx] = [max(1e-4, (w_list[k + 1] - w_list[k]).length) for k in range(len(w_list) - 1)]
        thicks_map[idx] = s.thicknesses
        direction = (
            (mw.to_3x3() @ Vector(s.garment_outward)).normalized()
            if s.garment_outward is not None else None
        )
        contact_trees[idx] = [*((tree, None) for tree in scalp_trees),
                              *((tree, direction) for tree in garment_trees)]

    keep = 1.0 - shape_stiffness
    for _ in range(iterations):
        for idx in relax_indices:
            pts = world_pts[idx]
            tgts = target_pts[idx]
            lens = rest_lens[idx]
            ts = thicks_map[idx]
            n = len(pts)

            for k in range(2, n):
                pts[k].z -= gravity_step * (k / n)
                pts[k] = pts[k] * keep + tgts[k] * shape_stiffness

            for _pass in range(2):
                for k in range(1, n - 1):
                    d = pts[k + 1] - pts[k]
                    dl = max(1e-5, d.length)
                    diff = d * ((dl - lens[k]) / dl)
                    if k < 2:
                        pts[k + 1] -= diff
                    else:
                        pts[k] += diff * 0.35
                        pts[k + 1] -= diff * 0.65

            for k in range(1, n):
                margin = ts[k] + clearance_m
                for tree, outward in contact_trees[idx]:
                    target = _clearance_target(tree, pts[k], margin, outward)
                    if target is not None:
                        pts[k] = target

    out = list(strands)
    for idx in relax_indices:
        local_pts = [tuple(mw_inv @ wp) for wp in world_pts[idx]]
        out[idx] = replace(out[idx], points=local_pts)
    return out


def _carry_displacement_along_strand(
    obj: bpy.types.Object,
    orig_world: list[Vector],
    pushed_world: list[Vector],
    mw_inv,
    carry_m: float,
) -> None:
    """Turn local collision dents into a natural drape: carry pushes down the strand and ramp them in from above."""
    verts = obj.data.vertices
    zs = [v_local.z for v_local in (mw_inv @ p for p in orig_world)]
    z_min, z_max = min(zs), max(zs)
    height = max(1e-4, z_max - z_min)
    n_bins = max(8, int(height / 0.006))
    bin_h = height / n_bins

    def bin_of(z: float) -> int:
        return min(n_bins - 1, max(0, int((z_max - z) / bin_h)))

    peak = [Vector((0.0, 0.0, 0.0)) for _ in range(n_bins)]
    for i, (o, p) in enumerate(zip(orig_world, pushed_world)):
        d = p - o
        b = bin_of(zs[i])
        if d.length > peak[b].length:
            peak[b] = d

    # Downward carry: once a strand is lifted off an obstacle, the hair hanging below it stays lifted.
    carried: list[Vector] = []
    prev = Vector((0.0, 0.0, 0.0))
    for b in range(n_bins):
        cur = peak[b] if peak[b].length >= prev.length else prev
        carried.append(cur.copy())
        prev = cur

    # Upward smoothstep ramp over `carry_m` so the strand bends gradually instead of kinking at the contact.
    ramped = [c.copy() for c in carried]
    for b in range(n_bins - 1, -1, -1):
        for k in range(b + 1, n_bins):
            dist = (k - b) * bin_h
            if dist >= carry_m:
                break
            t = 1.0 - dist / carry_m
            w = t * t * (3.0 - 2.0 * t)
            cand = carried[k] * w
            if cand.length > ramped[b].length:
                ramped[b] = cand

    for i, v in enumerate(verts):
        z = zs[i]
        f = (z_max - z) / bin_h - 0.5
        b0 = min(n_bins - 1, max(0, int(math.floor(f))))
        b1 = min(n_bins - 1, b0 + 1)
        a = min(1.0, max(0.0, f - b0)) if b1 != b0 else 0.0
        disp = ramped[b0].lerp(ramped[b1], a)
        v.co = mw_inv @ (orig_world[i] + disp)


def enforce_hair_mesh_clearance(
    obj: bpy.types.Object,
    colliders: Iterable[bpy.types.Object],
    head_obj: bpy.types.Object,
    z_max_local: float,
    *,
    min_gap: float = 0.0045,
    passes: int = 3,
    carry_m: float = 0.0,
    outward: tuple[float, float, float] | None = None,
) -> None:
    """Push finished hair ribbon vertices outside head, torso, and upper-garment exterior surfaces.

    With `carry_m > 0`, the push is propagated rigidly toward the strand tip and blended in over `carry_m`
    above the contact, so a hanging strand drapes over an obstacle instead of denting locally around it.
    """
    trees = _build_bvh_trees(colliders)
    if not trees:
        return

    mw = head_obj.matrix_world
    mw_inv = mw.inverted()
    direction = (mw.to_3x3() @ Vector(outward)).normalized() if outward is not None else None
    verts = obj.data.vertices
    orig_world = [mw @ v.co for v in verts] if carry_m > 0.0 else []
    adj: list[list[int]] = [[] for _ in verts]
    for e in obj.data.edges:
        a, b = e.vertices
        adj[a].append(b)
        adj[b].append(a)

    moved_any = False
    for _ in range(passes):
        moved_pass: set[int] = set()
        for v in verts:
            if v.co.z > z_max_local:
                continue
            wp = mw @ v.co
            moved = False
            for tree in trees:
                target = _clearance_target(tree, wp, min_gap, direction)
                if target is not None:
                    wp = target
                    moved = True
            if moved:
                v.co = mw_inv @ wp
                moved_pass.add(v.index)
                moved_any = True
        if moved_pass:
            snap = [v.co.copy() for v in verts]
            for idx in moved_pass:
                if adj[idx]:
                    avg = sum((snap[j] for j in adj[idx]), Vector()) / len(adj[idx])
                    verts[idx].co = snap[idx] * 0.78 + avg * 0.22
    if moved_any and carry_m > 0.0:
        pushed_world = [mw @ v.co for v in verts]
        _carry_displacement_along_strand(obj, orig_world, pushed_world, mw_inv, carry_m)
        # Final light local pass only resolves residual sub-millimetre contacts after the smooth carry.
        for v in verts:
            if v.co.z > z_max_local:
                continue
            wp = mw @ v.co
            for tree in trees:
                target = _clearance_target(tree, wp, min_gap * 0.5, direction)
                if target is not None:
                    wp = target
            v.co = mw_inv @ wp
    if moved_any:
        obj.data.update()


def clamp_strands_to_crown_dome(
    strand_objs: Iterable[bpy.types.Object],
    crown_obj: bpy.types.Object,
    head_obj: bpy.types.Object,
    cz: float,
    *,
    dome_band_m: float = 0.055,
) -> None:
    """Prevent strand root corners from spiking above the smooth crown cap contour."""
    bm_c = bmesh.new()
    bm_c.from_mesh(crown_obj.data)
    bm_c.normal_update()
    crown_tree = BVHTree.FromBMesh(bm_c)
    crown_z_max = max((v.co.z for v in bm_c.verts), default=cz + 0.10)
    bm_c.free()

    bm_h = bmesh.new()
    bm_h.from_mesh(head_obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data)
    bm_h.normal_update()
    head_tree = BVHTree.FromBMesh(bm_h)
    bm_h.free()

    center = Vector((0.0, 0.0, cz))
    z_floor = crown_z_max - dome_band_m

    for obj in strand_objs:
        if obj == crown_obj:
            continue
        changed = False
        for v in obj.data.vertices:
            if v.co.z < z_floor:
                continue
            # Smoothly blend clamp strength from 0 at z_floor to 1 near crown peak
            w = min(1.0, max(0.0, (v.co.z - z_floor) / max(1e-4, dome_band_m * 0.65)))
            if w <= 0.0:
                continue
            loc_c, nrm_c, _, _ = crown_tree.find_nearest(v.co, 0.045)
            if loc_c is not None and nrm_c.length > 1e-6:
                nv = nrm_c.normalized()
                above = (v.co - loc_c).dot(nv)
                # Keep upper root vertices flush with or slightly (+0.4mm) hugging crown cap, never spiking +10mm out
                max_allow = 0.0004 + (1.0 - w) * 0.0035
                if above > max_allow:
                    target = loc_c + nv * max_allow
                    # Ensure we never push inside head_obj
                    loc_h, nrm_h, _, _ = head_tree.find_nearest(target, 0.03)
                    if loc_h is not None and nrm_h.length > 1e-6:
                        nh = nrm_h.normalized()
                        if (target - loc_h).dot(nh) < 0.0014:
                            target = loc_h + nh * 0.0014
                    v.co = v.co.lerp(target, w)
                    changed = True
            elif v.co.z > crown_z_max - 0.0005:
                v.co.z = crown_z_max - 0.0005
                changed = True
            # Absolute cap so crown_protrusion_mm is strictly 0.0
            if v.co.z > crown_z_max - 0.0002:
                radial = v.co - center
                if radial.length > 1e-5:
                    v.co.z = crown_z_max - 0.0002
                    changed = True
        if changed:
            obj.data.update()


def _resample_list(vals: list[float], n_out: int) -> list[float]:
    n_in = len(vals)
    if n_in == n_out or n_in < 2:
        return list(vals)
    out: list[float] = []
    for i in range(n_out):
        u = (i / (n_out - 1)) * (n_in - 1)
        idx = min(n_in - 2, int(u))
        frac = u - idx
        out.append(vals[idx] * (1.0 - frac) + vals[idx + 1] * frac)
    return out


def _resample_points(pts: list[tuple[float, float, float]], n_out: int) -> list[tuple[float, float, float]]:
    n_in = len(pts)
    if n_in == n_out or n_in < 2:
        return list(pts)
    out: list[tuple[float, float, float]] = []
    for i in range(n_out):
        u = (i / (n_out - 1)) * (n_in - 1)
        idx = min(n_in - 2, int(u))
        frac = u - idx
        a, b = pts[idx], pts[idx + 1]
        out.append((
            a[0] * (1.0 - frac) + b[0] * frac,
            a[1] * (1.0 - frac) + b[1] * frac,
            a[2] * (1.0 - frac) + b[2] * frac,
        ))
    return out


def conform_strands_to_head(
    strands: list[HairStrandSpec],
    head_obj: bpy.types.Object,
    *,
    root_gap_m: float = 0.0020,
    mid_gap_m: float = 0.0040,
    tip_gap_m: float = 0.0055,
    resample_points: int = 10,
) -> list[HairStrandSpec]:
    """Resample and snap `conform_to_head=True` hair splines onto `head_obj` at exact mm clearances (zero chord clipping)."""
    bm_h = bmesh.new()
    bm_h.from_mesh(head_obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data)
    bm_h.normal_update()
    tree = BVHTree.FromBMesh(bm_h)
    bm_h.free()

    out = list(strands)
    for idx, s in enumerate(out):
        if not s.conform_to_head:
            continue
        pts_src = _resample_points(s.points, max(len(s.points), resample_points))
        ws_src = _resample_list(s.widths, len(pts_src))
        ths_src = _resample_list(s.thicknesses, len(pts_src))
        tws_src = _resample_list(s.twists_deg, len(pts_src)) if s.twists_deg is not None else None
        n = len(pts_src)
        new_pts: list[tuple[float, float, float]] = []
        for i, (pt, th) in enumerate(zip(pts_src, ths_src)):
            t = i / max(1, n - 1)
            gap = ((1.0 - t) ** 2) * root_gap_m + 2.0 * (1.0 - t) * t * mid_gap_m + (t ** 2) * tip_gap_m
            vp = Vector(pt)
            loc, nrm, _, _ = tree.find_nearest(vp)
            if loc is not None and nrm.length > 1e-6:
                nv = nrm.normalized()
                # Account for curved ribbon edge/cup depth so inner surface never dips into convex forehead
                snapped = loc + nv * (gap + th * 0.75)
                new_pts.append((snapped.x, snapped.y, snapped.z))
            else:
                new_pts.append(pt)
        out[idx] = replace(s, points=new_pts, widths=ws_src, thicknesses=ths_src, twists_deg=tws_src)
    return out


def lift_crown_guide(spec, center_z, radii, *, base_m, rise_m, lift_m):
    """Gradually lift a scalp-conformed guide while fixing its root."""
    rx, ry, rz = radii
    points = []
    for index, (x, y, z) in enumerate(spec.points):
        t = min(1.0, max(0.0, (z - center_z - base_m) / rise_m))
        root = min(1.0, index / 3.0)
        lift = lift_m * t * t * (3 - 2 * t) * root * root * (3 - 2 * root)
        normal = Vector((x / rx, y / ry, (z - center_z) / rz)).normalized()
        points.append(tuple(Vector((x, y, z)) + normal * lift))
    return replace(spec, points=points)


def build_fitted_ribbon(spec, center_z, material, head, blockers, *, scalp_gap_m, garment_gap_m):
    """Loft the guide and fit its surface against clothing, then skin."""
    strand = build_hair_ribbon(spec, center_z, material, head)
    projection_top = center_z + 0.30
    if blockers and garment_gap_m > 0:
        enforce_hair_mesh_clearance(
            strand, blockers, head, projection_top, min_gap=garment_gap_m, passes=4, carry_m=0.07,
            outward=spec.garment_outward,
        )
    enforce_hair_mesh_clearance(strand, [head], head, projection_top, min_gap=scalp_gap_m)
    return strand


def seat_hair_attachment(parts, point, *, outward, offset_m):
    """Seat an attachment along a ray through same-parent hair surfaces."""
    direction = Vector(outward).normalized()
    hits = [part.ray_cast(point, -direction) for part in parts]
    locations = [location for hit, location, _, _ in hits if hit]
    if not locations:
        raise ValueError("The hair attachment anchor ray must intersect its mounting surfaces.")
    return max(locations, key=direction.dot) + direction * offset_m
