"""Selene's layered ribbon hair and celestial hair ornaments."""
from __future__ import annotations

import json
import math
from typing import Mapping

import bmesh
import bpy
from mathutils import Euler, Vector

from app.engine.blender.anime_face.head_mesh import HeadMetrics
from app.engine.blender.anime_face.shading import make_cel_flat_material
from app.engine.blender.anime_hair import (
    BuiltHairChain,
    HairChainSpec,
    HairStrandSpec,
    apply_hair_normal_transfer,
    build_anime_hair_material,
    build_scalp_crown_cap,
    clamp_strands_to_crown_dome,
    conform_strands_to_head,
    relax_hair_strands_with_bvh,
    sample_bezier_hair_ribbon,
    setup_hair_spring_chains,
)
from app.engine.blender.anime_hair.drape import (
    build_fitted_ribbon, enforce_hair_mesh_clearance, lift_crown_guide, seat_hair_attachment,
)
from app.engine.blender.anime_hair.guide_sweep import SweptHairLayer, sweep_hair_layer
from app.engine.blender.anime_hair.quiet_motion import smooth_baked_rotations
from app.engine.blender.motion_quality import measure_relative_steps


def _make_star_obj(
    name: str,
    center: Vector,
    r_outer: float,
    r_inner: float,
    thickness: float,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
) -> bpy.types.Object:
    bm = bmesh.new()
    pts_n = 8
    ring = []
    for i in range(pts_n):
        th = math.pi / 2.0 + 2.0 * math.pi * i / pts_n
        r = r_outer if i % 2 == 0 else r_inner
        ring.append(bm.verts.new((center.x + r * math.cos(th), center.y, center.z + r * math.sin(th))))
    vf = bm.verts.new((center.x, center.y - thickness, center.z))
    vb = bm.verts.new((center.x, center.y + thickness, center.z))
    for i in range(pts_n):
        ni = (i + 1) % pts_n
        bm.faces.new([ring[i], ring[ni], vf])
        bm.faces.new([ring[ni], ring[i], vb])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj.parent = parent
    return obj


def _make_crescent_hairpin(
    name: str,
    center: Vector,
    radius: float,
    max_thick: float,
    rot_euler: Euler,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    *,
    arc_deg: float = 220.0,
    segs: int = 28,
    ring_segs: int = 8,
) -> bpy.types.Object:
    """Build a gracefully tapered open crescent moon hairpin (never a stiff 360-degree torus)."""
    bm = bmesh.new()
    rot_m = rot_euler.to_matrix()
    half_arc = math.radians(arc_deg * 0.5)
    rings: list[list[bmesh.types.BMVert]] = []
    for i in range(segs + 1):
        u = i / segs
        ang = -half_arc + u * (2.0 * half_arc)
        # Taper cleanly to fine crescent tips at u=0 and u=1, fullest at u=0.5
        taper = math.sin(u * math.pi) ** 0.72
        r_tube = max(0.0005, max_thick * taper)
        # Local arc in XZ plane, opening toward -X (hugging the crown)
        c_local = Vector((radius * math.cos(ang), 0.0, radius * math.sin(ang)))
        rad_dir = Vector((math.cos(ang), 0.0, math.sin(ang)))
        y_dir = Vector((0.0, 1.0, 0.0))
        ring = []
        for k in range(ring_segs):
            phi = 2.0 * math.pi * k / ring_segs
            # Slightly flattened ribbon-like crescent cross-section (sleek & delicate)
            pt_local = c_local + rad_dir * (r_tube * math.cos(phi)) + y_dir * (r_tube * 0.65 * math.sin(phi))
            ring.append(bm.verts.new(center + rot_m @ pt_local))
        rings.append(ring)

    for i in range(segs):
        ra, rb = rings[i], rings[i + 1]
        for k in range(ring_segs):
            kn = (k + 1) % ring_segs
            bm.faces.new([ra[k], ra[kn], rb[kn], rb[k]])
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj.parent = parent
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def _build_ribbon_bow(
    prefix: str,
    center: Vector,
    rot_z_deg: float,
    parent: bpy.types.Object,
    ribbon_mat: bpy.types.Material,
    gem_mat: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Create a sculpted anime ribbon bow (2 folded wings, center cyan gem, 2 tails)."""
    parts: list[bpy.types.Object] = []
    rz = math.radians(rot_z_deg)

    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1.0, location=center + Vector((0.0, 0.003 * math.cos(rz), 0.0)))
    gem = bpy.context.active_object
    gem.name = f"{prefix}_Gem"
    gem.scale = (0.0055, 0.0055, 0.0085)
    bpy.ops.object.transform_apply(scale=True)
    gem.data.materials.append(gem_mat)
    gem.parent = parent
    parts.append(gem)

    rotation = Euler((0.0, 0.0, rz), "XYZ").to_matrix()
    for side, sign in (("R", -1.0), ("L", 1.0)):
        for piece in ("Wing", "Tail"):
            verts, faces = [], []
            rows, cols = 24, 6
            for j in range(rows + 1):
                t = j / rows
                arc = math.sin(math.pi * t)
                for k in range(cols + 1):
                    u = 2.0 * k / cols - 1.0
                    if piece == "Wing":
                        # Compact, crisp anime ribbon loop (never a puffy balloon)
                        x = sign * (0.002 + 0.022 * arc)
                        y = -0.005 * math.sin(math.tau * t) * (1 - 0.30 * u * u)
                        z = 0.006 * arc + u * (0.002 + 0.007 * arc)
                    else:
                        x = sign * (0.003 + 0.014 * t + u * (0.003 + 0.003 * t))
                        y = 0.003 - 0.004 * arc + 0.003 * u * t
                        z = -0.002 - 0.038 * t + 0.005 * (1 - abs(u)) * t ** 8
                    verts.append(center + rotation @ Vector((x, y, z)))
                    if j and k:
                        d = len(verts) - 1
                        faces.append((d - cols - 2, d - cols - 1, d, d - 1))
            name = f"{prefix}_{piece}_{side}"
            mesh = bpy.data.meshes.new(name)
            mesh.from_pydata(verts, [], faces)
            obj = bpy.data.objects.new(name, mesh)
            bpy.context.collection.objects.link(obj)
            obj.parent = parent
            mesh.materials.append(ribbon_mat)
            for poly in mesh.polygons:
                poly.use_smooth = True
            solid = obj.modifiers.new("Ribbon thickness", "SOLIDIFY")
            solid.thickness = 0.00065
            parts.append(obj)

    return parts


def build_selene_hair(
    head_obj: bpy.types.Object,
    metrics: HeadMetrics,
    *,
    settings: dict[str, float],
    collider_objs: list[bpy.types.Object] | None = None,
) -> list[bpy.types.Object]:
    """Build Selene's airy, fine-layered lavender ribbon hair with lifted crown roots & multi-tier S-waves."""
    created: list[bpy.types.Object] = []
    cz = metrics.center_z
    rx, ry, rz = metrics.head_rx, metrics.head_ry, metrics.head_rz

    length_scale = settings.get("length_pct", 100.0) / 100.0
    volume_scale = settings.get("volume_pct", 105.0) / 100.0
    wave_scale = settings.get("wave_pct", 110.0) / 100.0
    bang_spread = settings.get("bang_spread_pct", 105.0) / 100.0
    crown_puff = settings.get("crown_puff_pct", 95.0) / 100.0
    side_fluff = settings.get("side_fluff_pct", 96.0) / 100.0
    bang_gap_m = settings.get("bang_gap_mm", 3.5) / 1000.0
    moon_ring_scale = settings.get("moon_ring_pct", 100.0) / 100.0

    # Three subtly differentiated hair materials:
    # - Outer / fine wispy ribbons: brighter airy lilac catching studio rim & top light
    # - Bangs: same outer lilac with subtle lower-tip alpha softness so brows & lashes read softly through the fringe
    # - Inner / scalp / depth layers: slightly deeper plum-lavender so layers visibly separate (no flat wig!)
    hair_outer_mat = build_anime_hair_material(
        head_obj, cz,
        name="SeleneHairOuterMat",
        top_hex="#B599CF",
        mid_hex="#A485C2",
        tip_hex="#8464BE",
        fiber_strength=0.16,
        sheen_strength=0.20,
    )
    hair_bangs_mat = build_anime_hair_material(
        head_obj, cz,
        name="SeleneHairBangsMat",
        top_hex="#B599CF",
        mid_hex="#A485C2",
        tip_hex="#8464BE",
        fiber_strength=0.16,
        sheen_strength=0.20,
        bangs_alpha=0.88,
    )
    hair_inner_mat = build_anime_hair_material(
        head_obj, cz,
        name="SeleneHairInnerMat",
        top_hex="#896DA6",
        mid_hex="#785890",
        tip_hex="#6D4FA6",
        fiber_strength=0.18,
        sheen_strength=0.10,
    )
    gold_mat = make_cel_flat_material("HairGoldMat", "#E2C382", emission_mix=0.30, roughness=0.26, metallic=0.85, specular=0.25)
    ribbon_mat = make_cel_flat_material("HairRibbonMat", "#4A3260", emission_mix=0.35, roughness=0.55, specular=0.12)
    gem_mat = make_cel_flat_material("HairGemMat", "#5AE2FF", emission_mix=1.0, roughness=0.12, specular=0.12)

    # 1. Symmetric skull-hugging scalp crown cap (shared engine primitive — zero floating shelf behind ears!)
    cap = build_scalp_crown_cap(
        head_obj,
        cz,
        rx,
        ry,
        rz,
        hair_outer_mat,
        name="SeleneHair_Crown",
        crown_puff=crown_puff,
        part_x=0.005,
    )
    created.append(cap)

    strands: list[tuple[HairStrandSpec, bpy.types.Material]] = []

    # 2. Balanced Skull-Hugging Forehead Bangs (symmetric L/R silhouette framing + soft off-center parting)
    bs = bang_spread
    sf = side_fluff
    ws = wave_scale
    part_top = (0.005, -0.022, cz + rz * 1.085)

    def _snug_bang(
        name: str,
        pts: list[tuple[float, float, float]],
        widths: list[float],
        thicks: list[float],
        twists: list[float],
        mat: bpy.types.Material,
        cup: float = 0.42,
        profile: str = "sculpted",
        curve_samples: int = 16,
    ) -> None:
        # Spread gently around part_top.x while keeping Y strictly seated against forehead curvature
        adj = [
            (part_top[0] + (x - part_top[0]) * (1.0 + (bs - 1.0) * (idx / max(1, len(pts) - 1)) * 0.40), y, z)
            for idx, (x, y, z) in enumerate(pts)
        ]
        # Taper root width cleanly so wide rectangular corners never stick out above the crown
        tapered_w = [min(widths[0], 0.0075), *widths[1:]]
        tapered_th = [min(thicks[0], 0.0028), *thicks[1:]]
        strands.append((
            HairStrandSpec(
                name=name,
                points=adj,
                widths=tapered_w,
                thicknesses=tapered_th,
                twists_deg=twists,
                cup_depth=cup,
                drape=False,
                conform_to_head=True,
                profile=profile,
                curve_samples=curve_samples,
            ),
            mat,
        ))

    # Right-side (-X, viewer's left) bangs seated cleanly on forehead & temple
    _snug_bang(
        "Bang_R_Main1",
        [part_top, (-0.014, -0.076, cz + 0.083), (-0.038, -0.087, cz + 0.042), (-0.064, -0.068, cz - 0.010)],
        [0.007, 0.024, 0.019, 0.0022], [0.0026, 0.0050, 0.0038, 0.0010], [0.0, -5.0, -10.0, -6.0], hair_bangs_mat,
    )
    _snug_bang(
        "Bang_R_Main2",
        [part_top, (-0.036, -0.070, cz + 0.080), (-0.066, -0.074, cz + 0.034), (-0.082, -0.054, cz - 0.020)],
        [0.007, 0.025, 0.020, 0.0026], [0.0026, 0.0052, 0.0040, 0.0011], [0.0, -6.0, -11.0, -7.0], hair_outer_mat,
    )
    _snug_bang(
        "Bang_R_Crown",
        [(-0.003, -0.012, cz + rz * 1.080), (-0.044, -0.048, cz + 0.072), (-0.082, -0.044, cz + 0.022), (-0.091, -0.024, cz - 0.030)],
        [0.0075, 0.025, 0.021, 0.0030], [0.0028, 0.0052, 0.0040, 0.0012], [0.0, -4.0, -7.0, -5.0], hair_outer_mat,
    )
    # Left-side (+X, viewer's right) bangs — balanced 3-tier framing mirroring right side
    _snug_bang(
        "Bang_L_Main1",
        [part_top, (0.024, -0.076, cz + 0.083), (0.046, -0.086, cz + 0.042), (0.066, -0.067, cz - 0.008)],
        [0.007, 0.024, 0.019, 0.0022], [0.0026, 0.0050, 0.0038, 0.0010], [0.0, 5.0, 10.0, 6.0], hair_bangs_mat,
    )
    _snug_bang(
        "Bang_L_Main2",
        [part_top, (0.042, -0.070, cz + 0.080), (0.068, -0.074, cz + 0.034), (0.082, -0.054, cz - 0.020)],
        [0.007, 0.025, 0.020, 0.0026], [0.0026, 0.0052, 0.0040, 0.0011], [0.0, 6.0, 11.0, 7.0], hair_outer_mat,
    )
    _snug_bang(
        "Bang_L_Crown",
        [(0.011, -0.012, cz + rz * 1.080), (0.048, -0.048, cz + 0.072), (0.082, -0.044, cz + 0.022), (0.091, -0.024, cz - 0.030)],
        [0.0075, 0.025, 0.021, 0.0030], [0.0028, 0.0052, 0.0040, 0.0012], [0.0, 4.0, 7.0, 5.0], hair_outer_mat,
    )
    # Delicate forehead center & brow wisps resting flush against the forehead (translucent lower tips)
    _snug_bang(
        "Bang_C_Soft1",
        [part_top, (-0.001, -0.081, cz + 0.076), (-0.012, -0.090, cz + 0.028), (-0.005, -0.088, cz - 0.015)],
        [0.011, 0.020, 0.0165, 0.0007], [0.0036, 0.0032, 0.0024, 0.0008], [0.0, -3.0, -6.0, -3.0],
        hair_bangs_mat, cup=0.30, profile="wisp", curve_samples=14,
    )
    _snug_bang(
        "Bang_C_Soft2",
        [part_top, (0.016, -0.081, cz + 0.076), (0.020, -0.089, cz + 0.036), (0.006, -0.089, cz - 0.008)],
        [0.010, 0.016, 0.0125, 0.0008], [0.0034, 0.0030, 0.0023, 0.0008], [0.0, 3.0, 5.0, 2.0],
        hair_bangs_mat, cup=0.30, profile="wisp", curve_samples=14,
    )
    _snug_bang(
        "Bang_Fine_R1",
        [part_top, (-0.024, -0.079, cz + 0.074), (-0.048, -0.083, cz + 0.031), (-0.061, -0.073, cz - 0.006)],
        [0.009, 0.0105, 0.0072, 0.0012], [0.0032, 0.0028, 0.0021, 0.0008], [0.0, -5.0, -8.0, -5.0],
        hair_bangs_mat, cup=0.30, profile="wisp", curve_samples=14,
    )
    _snug_bang(
        "Bang_Fine_L1",
        [part_top, (0.030, -0.078, cz + 0.073), (0.050, -0.082, cz + 0.030), (0.061, -0.071, cz - 0.008)],
        [0.009, 0.0105, 0.0072, 0.0012], [0.0032, 0.0028, 0.0021, 0.0008], [0.0, 5.0, 8.0, 5.0],
        hair_bangs_mat, cup=0.30, profile="wisp", curve_samples=14,
    )

    # 3. Graceful, Close-Framing Side Locks + Sleek Head-Hugging Half-Up Braids (tucked roots, zero floating tubes!)
    for tag, sx in (("L", 1.0), ("R", -1.0)):
        # Soft cheek-hugging lock rooted deep inside the crown parting so no strand sprouts midway down the temple
        strands.append((
            sample_bezier_hair_ribbon(
                f"SideLock_Cheek_{tag}",
                (sx * 0.016, -0.018, cz + rz * 1.03),
                (sx * (0.078 + 0.003 * sf), -0.034, cz + 0.032),
                (sx * (0.076 + 0.003 * sf), -0.044, cz - 0.032),
                (sx * (0.066 + 0.004 * sf), -0.052, cz - 0.098),
                w_root=0.0035, w_mid=0.012, th_mid=0.0030, twist_peak=sx * -12.0, n_seg=9, cup=0.42,
            ),
            hair_outer_mat,
        ))
        # Balanced collarbone S-wave lock rooted seamlessly into crown parting and draping cleanly outside Capelet_Mantle
        collar_pts = [
            (sx * 0.018, -0.014, cz + rz * 1.03),
            (sx * (0.082 + 0.004 * sf), -0.030, cz + 0.022),
            (sx * (0.074 + 0.004 * sf), -0.034, cz - 0.044),
            (sx * (0.089 + 0.004 * sf), -0.049, cz - 0.098),
            (sx * (0.105 + 0.007 * sf * ws), -0.103, cz - 0.142),
            (sx * (0.082 + 0.005 * sf * ws), -0.127, cz - 0.178),
            (sx * (0.088 + 0.006 * sf * ws), -0.122, cz - (0.204 if tag == "L" else 0.212)),
        ]
        strands.append((
            HairStrandSpec(
                name=f"SideLock_Front_{tag}",
                points=collar_pts,
                subdiv_levels=1,
                widths=[0.0035, 0.015, 0.018, 0.017, 0.015, 0.009, 0.0014],
                thicknesses=[0.0014, 0.0040, 0.0040, 0.0036, 0.0030, 0.0022, 0.0010],
                twists_deg=[0.0, sx * -16.0, sx * -28.0, sx * -34.0, sx * -20.0, sx * 4.0, sx * 14.0],
                cup_depth=0.42,
                drape=True,
                profile="sculpted",
                curve_samples=16,
            ),
            hair_outer_mat,
        ))
        # Sleek head-hugging half-up braid (rooted inside crown parting, never sprouting midway down temple)
        strands.extend([
            (
                HairStrandSpec(
                    name=f"SideBraid_{tag}",
                    points=[
                        (sx * 0.016, -0.018, cz + rz * 1.03),
                        (sx * 0.078, -0.014, cz + 0.052),
                        (sx * 0.092,  0.010, cz + 0.024),
                        (sx * 0.080,  0.060, cz + 0.016),
                        (sx * 0.016,  0.098, cz + 0.014),
                    ],
                    widths=[0.0035, 0.010, 0.011, 0.0095, 0.0045],
                    thicknesses=[0.0014, 0.0038, 0.0040, 0.0036, 0.0018],
                    twists_deg=[0.0, sx * 10.0, sx * 18.0, sx * 10.0, 0.0],
                    cup_depth=0.25,
                    drape=False,
                    conform_to_head=True,
                    curve_samples=14,
                ),
                hair_outer_mat,
            ),
            # Inner temple bridge tucked cleanly beneath SideLock_Wave (separated in X/Y to prevent Z-fighting patches!)
            (
                HairStrandSpec(
                    name=f"TempleBridge_Upper_{tag}",
                    points=[
                        (sx * 0.018,  0.002, cz + rz * 1.03),
                        (sx * 0.060,  0.018, cz + 0.060),
                        (sx * 0.082,  0.044, cz + 0.004),
                        (sx * 0.094,  0.076, cz - 0.074),
                        (sx * 0.104,  0.098, cz - 0.184),
                        (sx * 0.110,  0.104, cz - 0.300),
                    ],
                    widths=[0.0035, 0.017, 0.021, 0.018, 0.013, 0.0018],
                    thicknesses=[0.0014, 0.0046, 0.0046, 0.0040, 0.0032, 0.0010],
                    twists_deg=[0.0, sx * 8.0, sx * 16.0, sx * 22.0, sx * 20.0, sx * 10.0],
                    drape=True,
                    profile="sculpted",
                    curve_samples=16,
                ),
                hair_inner_mat,
            ),
            # Outer side-back wave lock cleanly layered outside TempleBridge_Upper (zero coplanar intersection!)
            (
                HairStrandSpec(
                    name=f"SideLock_Wave_{tag}",
                    points=[
                        (sx * 0.022,  0.012, cz + rz * 1.03),
                        (sx * 0.078,  0.034, cz + 0.056),
                        (sx * 0.108,  0.068, cz - 0.040),
                        (sx * (0.122 + 0.006 * ws), 0.122, cz - 0.158),
                        (sx * (0.132 + 0.008 * ws), 0.149, cz - 0.268),
                        (sx * (0.140 + 0.010 * ws), 0.151, cz - 0.365),
                        (sx * (0.146 + 0.010 * ws), 0.139, cz - 0.436),
                    ],
                    widths=[0.0035, 0.018, 0.021, 0.019, 0.015, 0.009, 0.0016],
                    thicknesses=[0.0014, 0.0048, 0.0048, 0.0042, 0.0032, 0.0022, 0.0009],
                    twists_deg=[0.0, sx * 8.0, sx * 18.0, sx * 24.0, sx * 12.0, sx * -10.0, sx * -16.0],
                    cup_depth=0.48,
                    drape=True,
                    profile="sculpted",
                    curve_samples=16,
                ),
                hair_outer_mat,
            ),
            # Delicate nape wisps behind the ears so the ear-to-nape transition blends naturally in side & 3/4 views
            (
                HairStrandSpec(
                    name=f"NapeWisp_1_{tag}",
                    points=[
                        (sx * 0.068, 0.020, cz + 0.018),
                        (sx * 0.075, 0.024, cz - 0.014),
                        (sx * 0.068, 0.020, cz - 0.052),
                        (sx * 0.058, 0.014, cz - 0.088),
                    ],
                    widths=[0.0055, 0.0105, 0.0075, 0.0014],
                    thicknesses=[0.0022, 0.0030, 0.0022, 0.0008],
                    twists_deg=[0.0, sx * 8.0, sx * 12.0, sx * 6.0],
                    cup_depth=0.30,
                    drape=False,
                    conform_to_head=False,
                    profile="wisp",
                    curve_samples=12,
                ),
                hair_outer_mat,
            ),
            (
                HairStrandSpec(
                    name=f"NapeWisp_2_{tag}",
                    points=[
                        (sx * 0.062, 0.038, cz + 0.010),
                        (sx * 0.072, 0.048, cz - 0.028),
                        (sx * 0.068, 0.052, cz - 0.070),
                        (sx * 0.062, 0.056, cz - 0.112),
                    ],
                    widths=[0.0065, 0.0125, 0.0090, 0.0016],
                    thicknesses=[0.0024, 0.0034, 0.0024, 0.0008],
                    twists_deg=[0.0, sx * 10.0, sx * 14.0, sx * 8.0],
                    cup_depth=0.32,
                    drape=False,
                    conform_to_head=False,
                    profile="wisp",
                    curve_samples=12,
                ),
                hair_inner_mat,
            ),
        ])

    # Broad underlayers carry the volume. The surface and accent locks have
    # different widths and angular stations so the tips do not form a comb.
    layers = (
        (SweptHairLayer("BackInner", (-.90, -.44, 0, .44, .90),
                        .61, .016, 1.13, .0045, .010, .68, 75, .1, "crescent", 0,
                        shoulder_setback_m=.080), hair_inner_mat),
        (SweptHairLayer("BackMid", (-1, -.68, -.31, 0, .31, .68, 1),
                        .59, .038, .87, .0047, .022, .80, 77, 1.2, "sculpted",
                        shoulder_setback_m=.080), hair_outer_mat),
        (SweptHairLayer("BackWisp", (-.88, -.48, -.17, .17, .48, .88),
                        .51, .062, .41, .0030, .019, .84, 79, 2.5, "wisp",
                        shoulder_setback_m=.080), hair_outer_mat),
    )
    for layer, material in layers:
        strands.extend((spec, material) for spec in sweep_hair_layer(layer, cz, (rx, ry, rz), wave_scale=ws))

    # Apply global length & volume sliders to hanging strands
    shoulder_line = cz - 0.045
    for s, _mat in strands:
        if s.name.startswith(("Back", "SideLock_Wave_", "TempleBridge_")):
            s.garment_outward = (0.0, 1.0, 0.0)
        elif s.name.startswith("SideLock_Front_"):
            s.garment_outward = (0.0, -1.0, 0.0)
        if s.name.startswith(("Back", "SideLock_")):
            s.points = [(x, y, z + min(0.0, z - shoulder_line) * (length_scale - 1.0)) for x, y, z in s.points]
            s.widths = [w * volume_scale for w in s.widths]

    # Conform forehead bangs quantitatively to the head surface (exact mm clearance, zero floating helmet!)
    specs_only = [s for s, _ in strands]
    specs_only = conform_strands_to_head(
        specs_only,
        head_obj,
        root_gap_m=max(0.0015, bang_gap_m * 0.55),
        mid_gap_m=bang_gap_m,
        tip_gap_m=bang_gap_m + 0.0015,
    )

    specs_only = [
        lift_crown_guide(
            spec, cz, (rx, ry, rz), base_m=0.020, rise_m=0.075,
            lift_m=0.015 if "Fine" in spec.name else 0.012,
        ) if spec.conform_to_head else spec
        for spec in specs_only
    ]

    # Physics-drape long hair splines over Head + Body + Bodice + Capelet + Sleeves BEFORE lofting
    if collider_objs:
        specs_only = relax_hair_strands_with_bvh(specs_only, collider_objs, head_obj)

    non_head = [o for o in (collider_objs or []) if o != head_obj]
    strand_meshes: list[bpy.types.Object] = []
    garment_gaps = (
        (("SideLock_Wave_", "TempleBridge_"), 0.011),
        (("SideLock_Front_",), 0.0115),
        (("BackInner_", "BackMid_"), 0.014),
    )
    for spec, (_, strand_mat) in zip(specs_only, strands, strict=True):
        scalp_gap = max(0.0012, bang_gap_m * 0.35) if spec.conform_to_head else 0.004
        garment_gap = next((gap for prefixes, gap in garment_gaps if spec.name.startswith(prefixes)), 0.0085)
        strand_obj = build_fitted_ribbon(
            spec, cz, strand_mat, head_obj, non_head,
            scalp_gap_m=scalp_gap, garment_gap_m=0 if spec.conform_to_head else garment_gap,
        )
        created.append(strand_obj)
        strand_meshes.append(strand_obj)

    # Smoothly tuck any high strand root edges into the SeleneHair_Crown contour (zero crown spikes!)
    rooted = [obj for obj in strand_meshes if obj.name.startswith(("Back", "TempleBridge", "SideLock"))]
    clamp_strands_to_crown_dome(rooted, cap, head_obj, cz)
    for obj in rooted:
        rear = obj.name.startswith("Back")
        enforce_hair_mesh_clearance(
            obj, [head_obj], head_obj, cz + 0.30,
            min_gap=0.006 if rear else 0.004, outward=(0, 1, 0) if rear else None,
        )

    # Blend crown & forehead bang normals gently toward a radial head ellipsoid for unified anime halo highlights
    apply_hair_normal_transfer(
        [cap, *(obj for obj in strand_meshes if obj.name.startswith(("Bang_", "SideBraid_")))],
        head_obj,
        cz,
        rx,
        ry,
        rz,
        strength=0.38,
    )

    # 5. Selene's Signature Tapered Crescent Moon Hairpin + 4-Point Star + Side Plum Bow
    # Placed on anatomical left (+X, viewer's right in front view, matching mage.png!) and tilted cleanly
    # along the side-crown contour so it hugs the hair gracefully instead of sticking out at 90 degrees.
    moon_center = Vector((rx * 0.88, 0.004, cz + rz * 0.56))
    moon_rot = Euler((math.radians(14.0), math.radians(-34.0), math.radians(-22.0)), "XYZ")
    if moon_ring_scale > 0.05:
        created.append(
            _make_crescent_hairpin(
                "HairOrnament_MoonRing",
                moon_center,
                radius=0.032 * moon_ring_scale,
                max_thick=0.0034 * (0.75 + 0.25 * moon_ring_scale),
                rot_euler=moon_rot,
                mat=gold_mat,
                parent=head_obj,
            )
        )
    created.append(
        _make_star_obj(
            "HairOrnament_Star",
            moon_center + Vector((0.018, -0.010, 0.018)) * max(0.45, moon_ring_scale),
            0.012,
            0.0032,
            0.0024,
            gold_mat,
            head_obj,
        )
    )
    created.extend(
        _build_ribbon_bow(
            "HairRibbon_Side",
            moon_center + Vector((0.008, 0.016, -0.026)),
            rot_z_deg=-68.0,
            parent=head_obj,
            ribbon_mat=ribbon_mat,
            gem_mat=gem_mat,
        )
    )

    # Mount the rear bow on the centerline of the assembled hairstyle.
    back_hair_objs = [o for o in created if o.name.startswith(("Back", "SeleneHair_Crown"))]
    back_tie = seat_hair_attachment(
        back_hair_objs, Vector((0, ry + 0.25, cz + 0.024)), outward=(0, 1, 0), offset_m=0.001,
    )
    created.extend(_build_ribbon_bow("HairRibbon_Back", back_tie, rot_z_deg=180.0, parent=head_obj, ribbon_mat=ribbon_mat, gem_mat=gem_mat))

    return created


def bind_hanging_hair(
    rig: bpy.types.Object,
    parts: list[bpy.types.Object],
    neck_z: float,
) -> list[BuiltHairChain]:
    """Attach multi-segment spring bone chains to Selene's long back and side hair locks."""
    back_center: list[bpy.types.Object] = []
    back_left: list[bpy.types.Object] = []
    back_right: list[bpy.types.Object] = []
    side_wave_left: list[bpy.types.Object] = []
    side_wave_right: list[bpy.types.Object] = []
    front_left: list[bpy.types.Object] = []
    front_right: list[bpy.types.Object] = []

    for part in parts:
        name = part.name
        if name.startswith("Back"):
            verts = part.data.vertices
            avg_x = sum((part.matrix_world @ v.co).x for v in verts) / max(1, len(verts))
            if avg_x >= 0.042:
                back_left.append(part)
            elif avg_x <= -0.042:
                back_right.append(part)
            else:
                back_center.append(part)
        elif name.startswith(("SideLock_Wave_", "TempleBridge_")):
            verts = part.data.vertices
            avg_x = sum((part.matrix_world @ v.co).x for v in verts) / max(1, len(verts))
            if avg_x >= 0.0:
                side_wave_left.append(part)
            else:
                side_wave_right.append(part)
        elif name.startswith("SideLock_Front_"):
            verts = part.data.vertices
            avg_x = sum((part.matrix_world @ v.co).x for v in verts) / max(1, len(verts))
            if avg_x >= 0.0:
                front_left.append(part)
            else:
                front_right.append(part)

    root_z = neck_z + 0.115
    specs: list[HairChainSpec] = []
    if back_center:
        specs.append(HairChainSpec(
            name="BackCenter",
            meshes=tuple(back_center),
            segments=4,
            parent_bone="head",
            root_z_m=root_z,
            stiffness_hz=2.05,
            damping_ratio=0.42,
            air_drag=0.45,
            limit_deg=18.0,
            torso_follow=0.14,
        ))
    if back_left:
        specs.append(HairChainSpec(
            name="BackLeft",
            meshes=tuple(back_left),
            segments=4,
            parent_bone="head",
            root_z_m=root_z,
            stiffness_hz=2.05,
            damping_ratio=0.42,
            air_drag=0.45,
            limit_deg=18.0,
            torso_follow=0.14,
        ))
    if back_right:
        specs.append(HairChainSpec(
            name="BackRight",
            meshes=tuple(back_right),
            segments=4,
            parent_bone="head",
            root_z_m=root_z,
            stiffness_hz=2.05,
            damping_ratio=0.42,
            air_drag=0.45,
            limit_deg=18.0,
            torso_follow=0.14,
        ))
    if side_wave_left:
        specs.append(HairChainSpec(
            name="SideWaveL",
            meshes=tuple(side_wave_left),
            segments=4,
            parent_bone="head",
            root_z_m=root_z + 0.010,
            stiffness_hz=2.20,
            damping_ratio=0.44,
            air_drag=0.42,
            limit_deg=16.0,
            torso_follow=0.20,
        ))
    if side_wave_right:
        specs.append(HairChainSpec(
            name="SideWaveR",
            meshes=tuple(side_wave_right),
            segments=4,
            parent_bone="head",
            root_z_m=root_z + 0.010,
            stiffness_hz=2.20,
            damping_ratio=0.44,
            air_drag=0.42,
            limit_deg=16.0,
            torso_follow=0.20,
        ))
    if front_left:
        specs.append(HairChainSpec(
            name="FrontLockL",
            meshes=tuple(front_left),
            segments=2,
            parent_bone="head",
            root_z_m=root_z,
            stiffness_hz=2.60,
            damping_ratio=0.46,
            air_drag=0.35,
            limit_deg=12.0,
            outward_dir=(0.0, -1.0, 0.0),
            torso_follow=0.38,
        ))
    if front_right:
        specs.append(HairChainSpec(
            name="FrontLockR",
            meshes=tuple(front_right),
            segments=2,
            parent_bone="head",
            root_z_m=root_z,
            stiffness_hz=2.60,
            damping_ratio=0.46,
            air_drag=0.35,
            limit_deg=12.0,
            outward_dir=(0.0, -1.0, 0.0),
            torso_follow=0.38,
        ))
    return setup_hair_spring_chains(rig, specs)


def settle_breathe_hair(rig, clip, mantle):
    """Keep the quiet portrait's long locks moving continuously along the mantle."""
    start, end = clip["start"], clip["end"]
    if end - start >= 2:
        chains = json.loads(rig["assembly_hair_chains"])
        bones = [bone for chain in chains.values() for bone in chain]
        smooth_baked_rotations(rig, bones, start, end, sigma_frames=5)
    objects = [o for o in rig.children_recursive if o.type == "MESH" and
               o.name.startswith(("Back", "Bang_", "SideLock_", "SideBraid_", "TempleBridge_", "SeleneHair_Crown"))]
    peaks = measure_relative_steps(rig, "head", objects, start, end, blockers=(mantle,))
    if not peaks:
        raise ValueError("No hair surfaces found for the breathe clip.")
    for name, peak in peaks.items():
        if peak["intersection_frames"]:
            raise ValueError(f"Breathe hair intersects mantle on {name}: {peak}")
        if peak["max_step_mm"] > 2.0:
            raise ValueError(f"Breathe hair step exceeds 2 mm/frame on {name}: {peak}")
        if peak["max_acceleration_mm_per_frame2"] > 0.8:
            raise ValueError(f"Breathe hair acceleration exceeds 0.8 mm/frame² on {name}: {peak}")
    return peaks
