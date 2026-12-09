"""Clean single-layer Front_Tabard (arc-hinged runic tapestry), unified soft Fur_Cloak (4-bone spring chain),
and rigid lamellar hip tassets.
"""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Vector

from app.engine.blender.layered_outfit.atlas_materials import UV_GOLD, UV_PRIMARY_FILIGREE
from app.engine.blender.layered_outfit.body_shells import assign_flat_uv, sweep_tube_mesh
from app.engine.blender.layered_outfit.draped_garments import build_bvh_list, sample_radial_surface


def _ensure_outward_normals(bm: bmesh.types.BMesh) -> None:
    """Guarantee face normals point radially outward from the Z axis on an open panel."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    dot_sum = sum(
        f.normal.dot(Vector((f.calc_center_median().x, f.calc_center_median().y, 0.0)).normalized())
        for f in bm.faces
        if Vector((f.calc_center_median().x, f.calc_center_median().y, 0.0)).length > 1e-4
    )
    if dot_sum < 0.0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)


def _build_runic_tabard_panel(
    name: str,
    ref_objs: list[bpy.types.Object],
    u_deg_range: tuple[float, float],
    z_top: float,
    z_bot: float,
    mats: dict[str, bpy.types.Material],
    *,
    top_margin: float = 0.044,
    flare_r: float = 0.095,
    v_point_drop: float = 0.068,
    n_rows: int = 12,
    u_segs: int = 10,
    solidify_m: float = 0.0055,
) -> bpy.types.Object:
    """Build a heavy V-chevron runic tapestry tabard mesh (metallic border painted in PBR texture)."""
    trees = build_bvh_list(ref_objs)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    u0, u1 = u_deg_range
    grid: list[list[bmesh.types.BMVert]] = []
    for ri in range(n_rows + 1):
        tv = ri / n_rows  # 0 = belt top, 1 = pointed hem
        row: list[bmesh.types.BMVert] = []
        for ui in range(u_segs + 1):
            tu = ui / u_segs
            deg = u0 + (u1 - u0) * tu
            center_w = 1.0 - abs(2.0 * tu - 1.0)
            z_hem_local = z_bot - v_point_drop * center_w
            z_val = z_top * (1.0 - tv) + z_hem_local * tv
            p_top = sample_radial_surface(trees, (0.0, 0.0), z_top, deg, 0.16, top_margin)
            rad_dir = Vector((p_top.x, p_top.y, 0.0))
            r_top = rad_dir.length
            rad_n = rad_dir.normalized() if r_top > 1e-5 else Vector((0.0, -1.0, 0.0))
            r_cur = r_top + flare_r * (tv ** 1.15)
            row.append(bm.verts.new(Vector((rad_n.x * r_cur, rad_n.y * r_cur, z_val))))
        grid.append(row)

    for ri in range(n_rows):
        for ui in range(u_segs):
            f = bm.faces.new([grid[ri][ui], grid[ri + 1][ui], grid[ri + 1][ui + 1], grid[ri][ui + 1]])
            uvs = [
                (ui / u_segs, 1.0 - ri / n_rows),
                (ui / u_segs, 1.0 - (ri + 1) / n_rows),
                ((ui + 1) / u_segs, 1.0 - (ri + 1) / n_rows),
                ((ui + 1) / u_segs, 1.0 - ri / n_rows),
            ]
            for loop, uv in zip(f.loops, uvs, strict=True):
                loop[uv_layer].uv = uv

    _ensure_outward_normals(bm)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["tabard_crimson"])
    obj.data.materials.append(mats["tabard_lining"])
    for poly in obj.data.polygons:
        poly.use_smooth = True

    sol = obj.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = solidify_m
    sol.offset = 1.0
    sol.use_even_offset = False
    sol.material_offset = 1
    return obj


def _build_shaggy_fur_cloak(
    name: str,
    ref_objs: list[bpy.types.Object],
    z_top: float,
    z_bot: float,
    mats: dict[str, bpy.types.Material],
    *,
    n_rows: int = 20,
    u_segs: int = 26,
    solidify_m: float = 0.011,
) -> bpy.types.Object:
    """Build a fur pelt with integrated shoulder hackles and a ragged hem."""
    trees = build_bvh_list(ref_objs)
    bm = bmesh.new()
    grid: list[list[bmesh.types.BMVert]] = []

    top_r_by_u: list[float] = []
    max_r_by_u: list[float] = []
    for ui in range(u_segs + 1):
        tu = ui / u_segs
        deg_top = 132.0 + 96.0 * tu
        p_t = sample_radial_surface(trees, (0.0, 0.0), z_top, deg_top, 0.14, 0.024)
        r_t = Vector((p_t.x, p_t.y, 0.0)).length
        top_r_by_u.append(r_t)
        r_max = r_t
        for s in range(1, 7):
            zs = z_top + (z_bot - z_top) * (s / 6.0)
            ps = sample_radial_surface(trees, (0.0, 0.0), zs, deg_top, 0.16, 0.042)
            r_max = max(r_max, Vector((ps.x, ps.y, 0.0)).length)
        max_r_by_u.append(r_max)

    def _pelt_point(tu: float, tv: float) -> tuple[Vector, Vector]:
        ruff_bump = 0.036 * math.exp(-((tv - 0.14) / 0.12) ** 2)
        u0 = 132.0 - 14.0 * tv - 10.0 * math.exp(-((tv - 0.13) / 0.12) ** 2)
        u1 = 228.0 + 14.0 * tv + 10.0 * math.exp(-((tv - 0.13) / 0.12) ** 2)
        deg = u0 + (u1 - u0) * tu
        rad_ang = math.radians(deg)
        rad_n = Vector((math.sin(rad_ang), -math.cos(rad_ang), 0.0))
        # Asymmetric wild wolf-pelt tail tears (multi-harmonic organic silhouette, NOT regular sawtooth!)
        jag = (
            0.048 * abs(math.sin(tu * math.pi * 5.0 + 0.45))
            + 0.026 * math.sin(tu * math.pi * 11.0 + 1.2)
            + 0.022 * math.exp(-((tu - 0.48) / 0.16) ** 2)
        ) * (tv ** 1.8)
        z_val = z_top * (1.0 - tv) + (z_bot - jag) * tv
        # Deep directional shaggy fur ridges running down the pelt
        strand_ridge = (
            0.015 * math.sin(tu * math.pi * 13.0 + 0.7 * tv) * math.exp(-((tv - 0.16) / 0.16) ** 2)
            + 0.009 * math.sin(tu * math.pi * 17.0 - 1.5 * tv) * (0.35 + 0.65 * tv)
            + 0.006 * math.cos(tu * math.pi * 7.0 + 2.0 * tv)
        )
        ui_f = tu * u_segs
        u_lo = min(u_segs, max(0, int(ui_f)))
        u_hi = min(u_segs, u_lo + 1)
        f_u = ui_f - u_lo
        r_top = top_r_by_u[u_lo] * (1.0 - f_u) + top_r_by_u[u_hi] * f_u
        r_max = max_r_by_u[u_lo] * (1.0 - f_u) + max_r_by_u[u_hi] * f_u
        r_base = r_top + (r_max - r_top) * (tv ** 0.65)
        # Leave room at the flanks for the thighs to rotate under the pelt.
        flank_clearance = 0.026 * (abs(2 * tu - 1) ** 4) * (tv ** 1.25)
        r_cur = r_base + ruff_bump + 0.056 * (tv ** 1.25) + strand_ridge + flank_clearance
        return Vector((rad_n.x * r_cur, rad_n.y * r_cur, z_val)), rad_n

    for ri in range(n_rows + 1):
        tv = ri / n_rows
        row: list[bmesh.types.BMVert] = []
        for ui in range(u_segs + 1):
            pt, _ = _pelt_point(ui / u_segs, tv)
            row.append(bm.verts.new(pt))
        grid.append(row)

    # Raise individual cells along the ruff and the flanks. Each tuft shares its
    # boundary with the pelt and stays within the cell's angular and vertical span.
    tuft_cells = {}
    for row_index, fraction in enumerate((0.06, 0.17, 0.29)):
        row = round(fraction * (n_rows - 1))
        for column in range(row_index % 2, u_segs, 2):
            spread = abs((column + 0.5) / u_segs - 0.5) * 2
            tuft_cells[row, column] = (0.011 + 0.010 * spread) * (0.85 + 0.15 * math.sin(column * 2.3))
    for index in range(6):
        row = round((0.34 + 0.11 * index) * (n_rows - 1))
        for column in (0, u_segs - 1):
            tuft_cells[row, column] = 0.012 + 0.004 * (index % 2)

    for ri in range(n_rows):
        for ui in range(u_segs):
            corners = [grid[ri][ui], grid[ri + 1][ui], grid[ri + 1][ui + 1], grid[ri][ui + 1]]
            if (relief := tuft_cells.get((ri, ui))) is None:
                bm.faces.new(corners)
                continue
            point, radial = _pelt_point((ui + 0.5) / u_segs, (ri + 0.72) / n_rows)
            tip = bm.verts.new(point + radial * relief)
            for edge, corner in enumerate(corners):
                bm.faces.new((corner, corners[(edge + 1) % 4], tip))

    _ensure_outward_normals(bm)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    assign_flat_uv(mesh, UV_PRIMARY_FILIGREE)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["fur_mantle"])
    obj.data.materials.append(mats["fur_lining"])
    for poly in obj.data.polygons:
        poly.use_smooth = True

    sol = obj.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = solidify_m
    sol.offset = 1.0
    sol.use_even_offset = False
    sol.material_offset = 1
    return obj


def build_thorgrim_cloth_stack(
    torso_legs_ref: bpy.types.Object,
    breastplate_obj: bpy.types.Object,
    trousers_obj: bpy.types.Object,
    boot_objs: list[bpy.types.Object],
    pauldron_objs: list[bpy.types.Object],
    rig_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    settings: dict[str, dict[str, float]],
    skirt_hem_z: float = 0.40,
    layer_overrides: dict[str, dict[str, float]] | None = None,
) -> tuple[dict[int, list[bpy.types.Object]], dict[str, list[bpy.types.Object]]]:
    """Build Front_Tabard (Layer 1) and unified full-length Fur_Cloak (Layer 2)."""
    waist_z = joints["spine_waist"][2]
    pelvis_z = joints["pelvis"][2]
    neck_z = joints["neck"][2]
    belt_z = 0.5 * (waist_z + pelvis_z) + 0.002
    hem_z = skirt_hem_z + settings["tabard"]["hem_offset_mm"] / 1000.0
    belt_objs = [o for o in bpy.data.objects if o.name == "Thorgrim_Belt"]

    front_tabard = _build_runic_tabard_panel(
        "Front_Tabard",
        [torso_legs_ref, trousers_obj],
        (-25.0, 25.0),
        belt_z - 0.012,
        hem_z,
        mats,
    )
    fur_cloak = _build_shaggy_fur_cloak(
        "Fur_Cloak",
        [torso_legs_ref, breastplate_obj, *belt_objs, trousers_obj],
        neck_z - 0.014,
        pelvis_z - 0.18,
        mats,
    )

    layers: dict[int, list[bpy.types.Object]] = {
        1: [front_tabard],
        2: [fur_cloak],
    }
    trims: dict[str, list[bpy.types.Object]] = {
        "Front_Tabard": [],
        "Fur_Cloak": [],
    }
    _ = (boot_objs, pauldron_objs, rig_obj, layer_overrides)
    return layers, trims


def build_hip_tassets(
    trousers_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
) -> tuple[list[bpy.types.Object], dict[str, str]]:
    """Build sleek 2-tier bronze-trimmed forged-iron lamellar hip tassets below the belt pouches."""
    waist_z = joints["spine_waist"][2]
    pelvis_z = joints["pelvis"][2]
    knee_z = joints["knee_R"][2]
    tasset_top = 0.5 * (waist_z + pelvis_z) - 0.055
    tasset_bot = 0.58 * pelvis_z + 0.42 * knee_z

    trouser_verts = [v.co for v in trousers_obj.data.vertices]
    parts: list[bpy.types.Object] = []
    bone_parents: dict[str, str] = {}

    for side, sign in (("L", 1.0), ("R", -1.0)):
        u_start, u_end = (48.0, 122.0) if side == "L" else (-122.0, -48.0)
        tiers = (
            ("Upper", tasset_top, 0.52 * tasset_top + 0.48 * tasset_bot, 0.030),
            ("Lower", 0.58 * tasset_top + 0.42 * tasset_bot, tasset_bot, 0.030),
        )
        for tier_name, z_hi, z_lo, rad_off in tiers:
            bm = bmesh.new()
            n_rows, n_u = 4, 10
            grid: list[list[bmesh.types.BMVert]] = []
            for ri in range(n_rows + 1):
                tv = ri / n_rows
                z_val = z_hi * (1.0 - tv) + z_lo * tv
                band = [p for p in trouser_verts if abs(p.z - z_val) < 0.04 and p.x * sign > 0.0]
                base_rx = (max(abs(p.x) for p in band) if band else 0.22) + rad_off + 0.016 * tv
                base_ry = (max(abs(p.y) for p in band) if band else 0.16) + rad_off + 0.012 * tv
                row = []
                for ui in range(n_u + 1):
                    deg = u_start + (u_end - u_start) * (ui / n_u)
                    rad = math.radians(deg)
                    row.append(bm.verts.new(Vector((math.sin(rad) * base_rx, -math.cos(rad) * base_ry, z_val))))
                grid.append(row)
            for ri in range(n_rows):
                for ui in range(n_u):
                    bm.faces.new([grid[ri][ui], grid[ri][ui + 1], grid[ri + 1][ui + 1], grid[ri + 1][ui]])
            _ensure_outward_normals(bm)
            mesh = bpy.data.meshes.new(f"Thorgrim_Tasset_{tier_name}_{side}")
            bm.to_mesh(mesh)
            bm.free()
            assign_flat_uv(mesh, UV_PRIMARY_FILIGREE)
            obj = bpy.data.objects.new(f"Thorgrim_Tasset_{tier_name}_{side}", mesh)
            bpy.context.collection.objects.link(obj)
            obj.data.materials.append(mats["iron_dark"])
            for poly in obj.data.polygons:
                poly.use_smooth = True
            sol = obj.modifiers.new("Solidify", "SOLIDIFY")
            sol.thickness = 0.008
            sol.offset = 1.0
            sol.use_even_offset = False
            parts.append(obj)
            bone_parents[obj.name] = "pelvis"

            band_lo = [p for p in trouser_verts if abs(p.z - z_lo) < 0.04 and p.x * sign > 0.0]
            brx = (max(abs(p.x) for p in band_lo) if band_lo else 0.22) + rad_off + 0.019
            bry = (max(abs(p.y) for p in band_lo) if band_lo else 0.16) + rad_off + 0.015
            trim_pts = [
                Vector((
                    math.sin(math.radians(u_start + (u_end - u_start) * ui / n_u)) * brx,
                    -math.cos(math.radians(u_start + (u_end - u_start) * ui / n_u)) * bry,
                    z_lo,
                ))
                for ui in range(n_u + 1)
            ]
            trim_obj = sweep_tube_mesh(
                f"Thorgrim_TassetTrim_{tier_name}_{side}", trim_pts, 0.007, mats["bronze_rune"], UV_GOLD,
                closed=False, ring_segs=8,
            )
            parts.append(trim_obj)
            bone_parents[trim_obj.name] = "pelvis"

    return parts, bone_parents
