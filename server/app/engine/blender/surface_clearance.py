"""Reusable quantitative mesh-to-mesh signed surface clearance measurement via Blender BVHTree."""
from __future__ import annotations

from typing import Iterable

import bmesh
import bpy
from mathutils.bvhtree import BVHTree


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    pos = (len(sorted_vals) - 1) * pct
    lo = int(pos)
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def measure_mesh_clearance(
    source_objs: Iterable[bpy.types.Object],
    target_objs: Iterable[bpy.types.Object],
    *,
    evaluated: bool = True,
) -> dict[str, dict[str, float | int]]:
    """Measure exact signed surface distance (mm) from each source mesh to the nearest target surface.

    Positive values indicate clearance outside the target surface; negative values indicate penetration.
    Also reports vertical-third averages (`top_mm`, `mid_mm`, `bottom_mm`) useful for bangs, skirts, and sleeves.
    """
    deps = bpy.context.evaluated_depsgraph_get() if evaluated else None
    trees: list[BVHTree] = []
    for tgt in target_objs:
        if tgt.type != "MESH":
            continue
        ev = tgt.evaluated_get(deps) if deps is not None else tgt
        bm = bmesh.new()
        bm.from_mesh(ev.data)
        bm.transform(ev.matrix_world)
        bm.normal_update()
        trees.append(BVHTree.FromBMesh(bm))
        bm.free()

    if not trees:
        return {}

    report: dict[str, dict[str, float | int]] = {}
    for src in source_objs:
        if src.type != "MESH":
            continue
        ev = src.evaluated_get(deps) if deps is not None else src
        mw = ev.matrix_world
        verts = [mw @ v.co for v in ev.data.vertices]
        if not verts:
            continue

        zs = [v.z for v in verts]
        z_max, z_min = max(zs), min(zs)
        span = max(1e-5, z_max - z_min)

        all_d: list[float] = []
        top_d: list[float] = []
        mid_d: list[float] = []
        bot_d: list[float] = []
        pen_count = 0

        for v in verts:
            best_abs = float("inf")
            best_sd = 0.0
            found = False
            for tree in trees:
                loc, nrm, _, dist = tree.find_nearest(v)
                if loc is None or nrm.length < 1e-6:
                    continue
                if dist < best_abs:
                    best_abs = dist
                    best_sd = (v - loc).dot(nrm.normalized()) * 1000.0
                    found = True
            if not found:
                continue
            all_d.append(best_sd)
            if best_sd < 0.0:
                pen_count += 1
            frac = (z_max - v.z) / span
            if frac < 0.33:
                top_d.append(best_sd)
            elif frac < 0.67:
                mid_d.append(best_sd)
            else:
                bot_d.append(best_sd)

        if not all_d:
            continue

        sorted_d = sorted(all_d)

        def _avg(vals: list[float]) -> float:
            return round(sum(vals) / len(vals), 2) if vals else 0.0

        report[src.name] = {
            "vertex_count": len(all_d),
            "penetrating_verts": pen_count,
            "min_mm": round(sorted_d[0], 2),
            "p05_mm": round(_percentile(sorted_d, 0.05), 2),
            "mean_mm": _avg(all_d),
            "p95_mm": round(_percentile(sorted_d, 0.95), 2),
            "max_mm": round(sorted_d[-1], 2),
            "top_mm": _avg(top_d),
            "mid_mm": _avg(mid_d),
            "bottom_mm": _avg(bot_d),
        }
    return report
