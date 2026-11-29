"""Sample an evaluated mesh surface on parallel rays in object-local coordinates."""
from __future__ import annotations

from collections.abc import Iterable

import bpy
from mathutils import Vector


def sample_surface_profile(obj, origins: Iterable[Vector], direction: Vector) -> list[Vector | None]:
    """Return the first surface point for each ray, retaining gaps in the section."""
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    hits = []
    for origin in origins:
        hit, point, _, _ = evaluated.ray_cast(origin, direction)
        hits.append(point.copy() if hit else None)
    return hits


def measure_midline_section(head, heights_mm: Iterable[float]) -> list[float | None]:
    """Return the forwardmost Y at each height in the head mesh's coordinates."""
    front = min(corner[1] for corner in head.bound_box) - 0.02
    origins = [Vector((0, front, height / 1000)) for height in heights_mm]
    hits = sample_surface_profile(head, origins, Vector((0, 1, 0)))
    return [round(point.y * 1000, 2) if point is not None else None for point in hits]


def measure_underside_section(head, depths_mm: Iterable[float]) -> list[float | None]:
    """Return the lowest sagittal surface Z at each head-local Y depth."""
    below = min(corner[2] for corner in head.bound_box) - 0.02
    origins = [Vector((0, depth / 1000, below)) for depth in depths_mm]
    hits = sample_surface_profile(head, origins, Vector((0, 0, 1)))
    return [round(point.z * 1000, 2) if point is not None else None for point in hits]


def evaluate_face_profile_eline(
    head_obj: bpy.types.Object,
    center_z: float,
    head_rz: float,
) -> dict[str, float | None]:
    """Quantitatively measure sagittal anime face E-line landmarks (mm, -Y forward)."""
    stations = (
        ("glabella", 0.04),
        ("nose_tip", -0.245),
        ("philtrum", -0.37),
        ("upper_lip", -0.48),
        ("lower_lip", -0.57),
        ("mentolabial", -0.68),
    )
    origins = [Vector((0.0, -0.35, center_z + head_rz * nz)) for _, nz in stations]
    hits = sample_surface_profile(head_obj, origins, Vector((0.0, 1.0, 0.0)))
    ys: dict[str, float | None] = {
        name: round(hit.y * 1000.0, 2) if hit is not None else None
        for (name, _), hit in zip(stations, hits)
    }
    # Scan chin region dynamically (works for any chin_length_scale) before the jawline drops back into the neck
    chin_nzs = [-0.70 - 0.02 * k for k in range(12)]
    chin_hits = sample_surface_profile(
        head_obj, [Vector((0.0, -0.35, center_z + head_rz * nz)) for nz in chin_nzs], Vector((0.0, 1.0, 0.0)),
    )
    mento_y = ys["mentolabial"]
    chin_y: float | None = None
    for hit in chin_hits:
        if hit is None:
            continue
        hy = hit.y * 1000.0
        # Stop once rays drop past the chin underside onto the neck (>10 mm behind mentolabial fold)
        if mento_y is not None and hy > mento_y + 10.0:
            break
        chin_y = round(hy, 2)
    ys["chin_tip"] = chin_y
    if ys["nose_tip"] is not None and ys["philtrum"] is not None:
        ys["nose_ahead_of_philtrum_mm"] = round(ys["philtrum"] - ys["nose_tip"], 2)
    if ys["lower_lip"] is not None and ys["chin_tip"] is not None:
        # Positive means lower lip sits gracefully ahead of chin tip (ideal anime E-line: +1.5..+7.0 mm)
        ys["lower_lip_ahead_of_chin_mm"] = round(ys["chin_tip"] - ys["lower_lip"], 2)
    return ys


def measure_portrait_balance(
    head_obj: bpy.types.Object,
    hair_objs: Iterable[bpy.types.Object] = (),
    ear_objs: Iterable[bpy.types.Object] = (),
) -> dict[str, object]:
    """Measure sagittal E-line profile, ear front/back placement, and front-view hair X-symmetry in head-local frame."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    head_eval = head_obj.evaluated_get(depsgraph)
    head_mesh = head_eval.to_mesh()
    try:
        head_verts = [v.co.copy() for v in head_mesh.vertices]
    finally:
        head_eval.to_mesh_clear()

    if not head_verts:
        return {"eline_mm": {}, "ear_balance": None, "hair_symmetry": {}}

    z_top = max(v.z for v in head_verts)
    front_chin_zs = [v.z for v in head_verts if v.y < -0.045 and abs(v.x) < 0.025]
    if front_chin_zs:
        head_rz = max(0.05, (z_top - min(front_chin_zs)) / 1.92)
    else:
        upper_rx = max((abs(v.x) for v in head_verts if v.z > z_top - 0.16), default=0.086)
        head_rz = max(0.05, upper_rx * 1.23)
    center_z = float(head_obj.get("head_center_z", z_top - head_rz))
    head_rz = float(head_obj.get("head_rz", head_rz))

    eline_mm = evaluate_face_profile_eline(head_obj, center_z, head_rz)

    head_inv = head_obj.matrix_world.inverted()
    cranium_verts = [v for v in head_verts if v.z > center_z - head_rz * 0.95]
    head_front_y_mm = round(min(v.y for v in cranium_verts) * 1000.0, 2)
    head_back_y_mm = round(max(v.y for v in cranium_verts) * 1000.0, 2)
    head_depth_mm = max(1.0, head_back_y_mm - head_front_y_mm)

    ear_pts: list[Vector] = []
    for obj in ear_objs:
        ev = obj.evaluated_get(depsgraph)
        m = ev.to_mesh()
        try:
            to_head = head_inv @ ev.matrix_world
            ear_pts.extend(to_head @ v.co for v in m.vertices)
        finally:
            ev.to_mesh_clear()

    ear_balance: dict[str, float] | None = None
    if ear_pts:
        ear_y_mm = round(sum(p.y for p in ear_pts) / len(ear_pts) * 1000.0, 2)
        ear_z_mm = round((sum(p.z for p in ear_pts) / len(ear_pts) - center_z) * 1000.0, 2)
        ear_balance = {
            "ear_y_mm": ear_y_mm,
            "ear_z_rel_mm": ear_z_mm,
            "head_front_y_mm": head_front_y_mm,
            "head_back_y_mm": head_back_y_mm,
            "ear_front_ratio": round((ear_y_mm - head_front_y_mm) / head_depth_mm, 3),
        }

    hair_pts: list[Vector] = []
    for obj in hair_objs:
        ev = obj.evaluated_get(depsgraph)
        m = ev.to_mesh()
        try:
            to_head = head_inv @ ev.matrix_world
            hair_pts.extend(to_head @ v.co for v in m.vertices)
        finally:
            ev.to_mesh_clear()

    bands = (
        ("upper_crown", center_z + head_rz * 0.35, z_top + 0.15),
        ("mid_face", center_z - head_rz * 0.45, center_z + head_rz * 0.35),
        ("lower_jaw", center_z - head_rz * 1.25, center_z - head_rz * 0.45),
    )
    hair_symmetry: dict[str, dict[str, float]] = {}
    for band_name, z_lo, z_hi in bands:
        xs = [p.x * 1000.0 for p in hair_pts if z_lo <= p.z < z_hi]
        if not xs:
            continue
        min_x = round(min(xs), 2)
        max_x = round(max(xs), 2)
        hair_symmetry[band_name] = {
            "min_x_mm": min_x,
            "max_x_mm": max_x,
            "width_bias_mm": round(max_x + min_x, 2),
            "mean_x_mm": round(sum(xs) / len(xs), 2),
        }

    return {
        "eline_mm": eline_mm,
        "ear_balance": ear_balance,
        "hair_symmetry": hair_symmetry,
    }
