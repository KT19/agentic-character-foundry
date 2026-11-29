"""Procedural cupped-ribbon hair mesh builder and UV-driven stylized anime hair shader."""
from __future__ import annotations

import math
from dataclasses import dataclass

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from app.engine.blender.anime_face.shading import hex_srgb


@dataclass
class HairStrandSpec:
    """Declarative specification for one tapered, sculpted anime hair strand."""

    name: str
    points: list[tuple[float, float, float]]
    widths: list[float]
    thicknesses: list[float]
    twists_deg: list[float] | None = None
    cup_depth: float = 0.45
    drape: bool = False
    conform_to_head: bool = False
    subdiv_levels: int = 1
    profile: str = "crescent"  # "crescent" | "sculpted" | "wisp"
    curve_samples: int = 0     # > len(points) enables Catmull-Rom smooth spline resampling
    garment_outward: tuple[float, float, float] | None = None


def _catmull_rom_vec(p0: Vector, p1: Vector, p2: Vector, p3: Vector, t: float) -> Vector:
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


def _catmull_rom_scalar(v0: float, v1: float, v2: float, v3: float, t: float) -> float:
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * v1)
        + (-v0 + v2) * t
        + (2.0 * v0 - 5.0 * v1 + 4.0 * v2 - v3) * t2
        + (-v0 + 3.0 * v1 - 3.0 * v2 + v3) * t3
    )


def _resample_strand_catmull_rom(
    pts: list[tuple[float, float, float]],
    widths: list[float],
    thicks: list[float],
    twists: list[float],
    n_out: int,
) -> tuple[list[tuple[float, float, float]], list[float], list[float], list[float]]:
    n_in = len(pts)
    if n_in < 3 or n_out <= n_in:
        return pts, widths, thicks, twists
    vecs = [Vector(p) for p in pts]
    out_p: list[tuple[float, float, float]] = []
    out_w: list[float] = []
    out_t: list[float] = []
    out_tw: list[float] = []
    for k in range(n_out):
        u = (k / (n_out - 1)) * (n_in - 1)
        i1 = min(n_in - 2, int(u))
        t = u - i1
        i0 = max(0, i1 - 1)
        i2 = min(n_in - 1, i1 + 1)
        i3 = min(n_in - 1, i1 + 2)
        pv = _catmull_rom_vec(vecs[i0], vecs[i1], vecs[i2], vecs[i3], t)
        out_p.append((pv.x, pv.y, pv.z))
        out_w.append(max(0.0005, _catmull_rom_scalar(widths[i0], widths[i1], widths[i2], widths[i3], t)))
        out_t.append(max(0.0004, _catmull_rom_scalar(thicks[i0], thicks[i1], thicks[i2], thicks[i3], t)))
        out_tw.append(_catmull_rom_scalar(twists[i0], twists[i1], twists[i2], twists[i3], t))
    return out_p, out_w, out_t, out_tw


def build_anime_hair_material(
    head_obj: bpy.types.Object,
    cz: float,
    *,
    name: str = "AnimeHairMat",
    top_hex: str = "#C4AEF0",
    mid_hex: str = "#B296E6",
    tip_hex: str = "#8464BE",
    fiber_strength: float = 0.14,
    sheen_strength: float = 0.18,
    bangs_alpha: float = 1.0,
) -> bpy.types.Material:
    """Paint lock edges, longitudinal fibers and a broken silk highlight into portable albedo."""
    size = 512
    v, u = np.mgrid[0:size, 0:size].astype(np.float32) / (size - 1)
    top, mid, tip = (hex_srgb(color) for color in (top_hex, mid_hex, tip_hex))
    lower = np.clip(v / 0.55, 0, 1)[..., None]
    upper = np.clip((v - 0.55) / 0.42, 0, 1)[..., None]
    color = (tip * (1 - lower) + mid * lower) * (1 - upper) + top * upper

    # The exposed ribbon face spans U=0..0.83. Sweep the pigment grooves
    # along that face, with a narrow dark edge and a light neighboring ridge.
    flow = u + 0.018 * np.sin(9 * v + 4 * u) + 0.011 * np.sin(21 * v - 8 * u)
    shade = np.interp(u, [0, .07, .19, .37, .56, .71, .83, 1], [.66, .84, .99, 1.04, .99, .91, .64, .66])
    grooves = np.zeros_like(u)
    for axis, width, weight in ((.06, .009, .15), (.17, .014, .10), (.32, .007, .09), (.69, .009, .14)):
        grooves += weight * np.exp(-((flow - axis) / width) ** 2)
    fine = np.sin(math.tau * (flow * 34 + .18 * np.sin(flow * 51))) ** 6
    color *= (shade - grooves - fiber_strength * .22 * fine)[..., None]

    crest = .884 + .019 * np.cos(7 * u) + .008 * np.sin(flow * 39)
    ribbon = np.exp(-((v - crest) / .018) ** 2)
    gaps = np.clip(.55 + .52 * np.cos(10 * flow) + .30 * np.sin(24 * flow), 0, 1)
    light = (ribbon * gaps * min(0.42, 1.5 * sheen_strength))[..., None]
    color = color * (1 - light) + np.array([.98, .92, .99]) * light
    pixels = np.ones((size, size, 4), dtype=np.float32)
    pixels[..., :3] = np.clip(color, 0, 1)
    if bangs_alpha < 0.995:
        # Subtle anime brow/eye visibility through lower forehead bangs while keeping crown roots 100% opaque
        fade_mask = np.clip((0.78 - v) / 0.14, 0.0, 1.0)
        pixels[..., 3] = 1.0 - (1.0 - bangs_alpha) * fade_mask
    image = bpy.data.images.new(name + "_Albedo", width=size, height=size, alpha=(bangs_alpha < 0.995))
    image.pixels.foreach_set(pixels.ravel())
    image.pack()

    mat = bpy.data.materials.new(name)
    if bangs_alpha < 0.995:
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "DITHERED"
        elif hasattr(mat, "blend_method"):
            mat.blend_method = "HASHED"
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = "HairColor"
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    links.new(uv.outputs["UV"], tex.inputs["Vector"])
    bsdf = nodes.get("Principled BSDF")
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if bangs_alpha < 0.995:
        links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 0.10
    bsdf.inputs["Roughness"].default_value = 0.68
    bsdf.inputs["Specular IOR Level"].default_value = 0.08
    bsdf.inputs["Coat Weight"].default_value = sheen_strength * 0.06
    return mat


def map_hair_color_uv(obj: bpy.types.Object, center_z: float, wraps: int = 1) -> None:
    """Store bind-height and strand width for consistent Blender and glTF shading."""
    mesh = obj.data
    target = mesh.uv_layers.new(name="HairColor")
    source = mesh.uv_layers["UVMap"]
    for loop in mesh.loops:
        z = mesh.vertices[loop.vertex_index].co.z
        height = min(0.999, max(0.001, (z - center_z + 0.56) / 0.70))
        target.data[loop.index].uv = (source.data[loop.index].uv.x * wraps, height)



def build_hair_ribbon(
    spec: HairStrandSpec,
    cz: float,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
) -> bpy.types.Object:
    """Build a thin, smoothly cupped anime hair ribbon with automatic lengthwise (u, v) UVs and optional twist."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    pts = spec.points
    widths = spec.widths
    thicks = spec.thicknesses
    n_pts = len(pts)
    twists = spec.twists_deg if spec.twists_deg is not None else [0.0] * n_pts
    if spec.curve_samples > n_pts:
        pts, widths, thicks, twists = _resample_strand_catmull_rom(pts, widths, thicks, twists, spec.curve_samples)
        n_pts = len(pts)

    # Multi-profile cross-section library (normalized (side_s, out_o, u_coord)):
    cup = spec.cup_depth
    if spec.profile == "sculpted":
        profile = (
            (-1.00, -0.25 * cup, 0.00),
            (-0.74,  0.42,       0.12),
            (-0.40,  0.88,       0.25),
            ( 0.00,  1.05,       0.42),
            ( 0.40,  0.88,       0.58),
            ( 0.74,  0.42,       0.71),
            ( 1.00, -0.25 * cup, 0.83),
            ( 0.52, -0.42 * cup, 0.90),
            ( 0.00, -0.35 * cup, 0.95),
            (-0.52, -0.42 * cup, 0.98),
        )
    elif spec.profile == "wisp":
        profile = (
            (-1.00, -0.15 * cup, 0.00),
            (-0.36,  0.88,       0.28),
            ( 0.36,  0.88,       0.55),
            ( 1.00, -0.15 * cup, 0.83),
            ( 0.42, -0.35 * cup, 0.92),
            (-0.42, -0.35 * cup, 0.96),
        )
    else:
        profile = (
            (-1.00, -0.35 * cup, 0.00),  # left thin edge
            (-0.62,  0.55,       0.17),  # outer left shoulder
            (-0.22,  0.96,       0.33),  # outer left crest
            ( 0.22,  0.96,       0.50),  # outer right crest
            ( 0.62,  0.55,       0.67),  # outer right shoulder
            ( 1.00, -0.35 * cup, 0.83),  # right thin edge
            ( 0.45, -0.45 * cup, 0.92),  # inner right concave back
            (-0.45, -0.45 * cup, 0.96),  # inner left concave back
        )
    n_s = len(profile)

    rings: list[list[bmesh.types.BMVert]] = []
    v_coords: list[float] = []
    for i, (p, w, th, tw_deg) in enumerate(zip(pts, widths, thicks, twists)):
        vp = Vector(p)
        if i == 0:
            tang = (Vector(pts[1]) - vp).normalized()
        elif i == n_pts - 1:
            tang = (vp - Vector(pts[i - 1])).normalized()
        else:
            tang = (Vector(pts[i + 1]) - Vector(pts[i - 1])).normalized()

        out = Vector((vp.x, vp.y, (vp.z - cz) * 0.25))
        if out.length < 1e-4:
            out = Vector((0.0, -1.0, 0.0))
        else:
            out.normalize()

        side = tang.cross(out)
        if side.length < 1e-4:
            side = Vector((1.0, 0.0, 0.0))
        else:
            side.normalize()
        out = side.cross(tang).normalized()

        if abs(tw_deg) > 1e-3:
            rot = Matrix.Rotation(math.radians(tw_deg), 3, tang)
            side = (rot @ side).normalized()
            out = (rot @ out).normalized()

        ring = [bm.verts.new(vp + side * (w * ps) + out * (th * po)) for ps, po, _ in profile]
        rings.append(ring)
        v_coords.append(i / max(1, n_pts - 1))

    for k in range(len(rings) - 1):
        ra, rb = rings[k], rings[k + 1]
        va, vb = v_coords[k], v_coords[k + 1]
        for j in range(n_s):
            jn = (j + 1) % n_s
            f = bm.faces.new([ra[j], ra[jn], rb[jn], rb[j]])
            ua, ub = profile[j][2], profile[jn][2] if jn else 1.0
            for loop, uv in zip(f.loops, [(ua, va), (ub, va), (ub, vb), (ua, vb)]):
                loop[uv_layer].uv = uv

    # Project each end onto its own cross-section before triangulating the cap.
    caps = []
    for ring, reverse in ((rings[0], True), (rings[-1], False)):
        coords = {vertex: (0.5 + x * 0.49, 0.45 + y * 0.48)
                  for vertex, (x, y, _) in zip(ring, profile)}
        cap = bm.faces.new(list(reversed(ring)) if reverse else ring)
        for loop in cap.loops:
            loop[uv_layer].uv = coords[loop.vert]
        caps.append(cap)
    bmesh.ops.triangulate(bm, faces=caps)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(spec.name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(spec.name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj.parent = parent

    if spec.subdiv_levels > 0:
        mod = obj.modifiers.new("Subsurf", "SUBSURF")
        mod.levels = spec.subdiv_levels
        mod.render_levels = spec.subdiv_levels
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)

    for poly in obj.data.polygons:
        poly.use_smooth = True
    map_hair_color_uv(obj, cz)
    return obj


def sample_bezier_hair_ribbon(
    name: str,
    part_pt: tuple[float, float, float],
    arch_pt: tuple[float, float, float],
    mid_pt: tuple[float, float, float],
    tip_pt: tuple[float, float, float],
    w_root: float,
    w_mid: float,
    th_mid: float,
    twist_peak: float,
    *,
    n_seg: int = 8,
    cup: float = 0.50,
    drape: bool = False,
) -> HairStrandSpec:
    """Sample a smooth cubic-Bezier lifted-root hair ribbon with tapered belly and wispy tip."""
    p0, p1, p2, p3 = Vector(part_pt), Vector(arch_pt), Vector(mid_pt), Vector(tip_pt)
    pts: list[tuple[float, float, float]] = []
    ws: list[float] = []
    ths: list[float] = []
    tws: list[float] = []
    for i in range(n_seg):
        t = i / (n_seg - 1)
        mt = 1.0 - t
        pt = (mt ** 3) * p0 + 3.0 * (mt ** 2) * t * p1 + 3.0 * mt * (t ** 2) * p2 + (t ** 3) * p3
        pts.append((pt.x, pt.y, pt.z))
        # Taper cleanly from root -> soft belly -> fine wispy tip
        w = (w_root * (1.0 - t) + w_mid * math.sin(t * math.pi * 0.85)) * (1.0 - 0.90 * (t ** 2.3))
        th = th_mid * (0.75 + 0.35 * math.sin(t * math.pi)) * (1.0 - 0.85 * (t ** 2.2))
        tw = twist_peak * math.sin(t * math.pi * 1.1) * t
        ws.append(max(0.0011, w))
        ths.append(max(0.0007, th))
        tws.append(tw)
    return HairStrandSpec(name=name, points=pts, widths=ws, thicknesses=ths, twists_deg=tws, cup_depth=cup, drape=drape)


def build_scalp_crown_cap(
    head_obj: bpy.types.Object,
    cz: float,
    rx: float,
    ry: float,
    rz: float,
    mat: bpy.types.Material,
    *,
    name: str = "Hair_Crown",
    crown_puff: float = 0.95,
    part_x: float = 0.0,
) -> bpy.types.Object:
    """Build a strictly X-symmetric, skull-hugging scalp crown cap with zero floating lower rim."""
    from .drape import enforce_hair_mesh_clearance

    bm = bmesh.new()
    uv_cap = bm.loops.layers.uv.new("UVMap")
    n_u, n_v = 96, 24
    h_grid: list[list[bmesh.types.BMVert]] = []
    for j in range(n_v + 1):
        v = j / n_v
        row: list[bmesh.types.BMVert] = []
        for i in range(n_u + 1):
            u = i / n_u
            az = 2.0 * math.pi * u
            ear_arch = math.exp(-((abs(az - math.radians(80.0)) / 0.24) ** 2)) + math.exp(
                -((abs(az - math.radians(280.0)) / 0.24) ** 2)
            )
            front_arch = math.exp(-((min(az, 2.0 * math.pi - az) / 0.72) ** 2))
            back_nape = math.exp(-((abs(az - math.pi) / 1.15) ** 2))
            el_min = math.radians(-18.0 - 10.0 * back_nape + 15.0 * min(1.0, ear_arch) + 64.0 * front_arch)
            el = math.radians(90.0) * (1.0 - v) + el_min * v
            # Taper lower rim tightly onto skull as v -> 1 so no shelf ever sticks out behind the ears
            rim_tuck = 1.0 - 0.98 * (v ** 2.1)
            sin_el_pos = max(0.0, math.sin(el))
            # Soft rounded egg-like crown dome (prevents flat-topped trapezoid silhouette in front view)
            temple_tuck = 1.0 - 0.045 * (sin_el_pos ** 1.5)
            r_mult = (1.002 + 0.018 * math.sin(v * math.pi) * rim_tuck) * temple_tuck
            x = rx * r_mult * math.cos(el) * math.sin(az)
            y = 0.004 - ry * r_mult * math.cos(el) * math.cos(az)
            part_dip = 0.0020 * math.exp(-(((x - part_x) / 0.018) ** 2)) * (sin_el_pos ** 2)
            dome_lift = rz * (0.068 + (crown_puff - 0.95) * 0.12) * (sin_el_pos ** 1.75)
            z = cz + 0.004 + rz * 1.015 * math.sin(el) + dome_lift - part_dip
            row.append(bm.verts.new((x, y, z)))
        h_grid.append(row)

    for j in range(n_v):
        for i in range(n_u):
            f = bm.faces.new([h_grid[j][i], h_grid[j + 1][i], h_grid[j + 1][i + 1], h_grid[j][i + 1]])
            for loop, uv in zip(
                f.loops,
                [(i / n_u, j / n_v), (i / n_u, (j + 1) / n_v), ((i + 1) / n_u, (j + 1) / n_v), ((i + 1) / n_u, j / n_v)],
            ):
                loop[uv_cap].uv = uv

    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    cap = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(cap)
    cap.data.materials.append(mat)
    cap.parent = head_obj
    for poly in cap.data.polygons:
        poly.use_smooth = True
    enforce_hair_mesh_clearance(cap, [head_obj], head_obj, cz + 0.30, min_gap=0.0014, passes=2)
    map_hair_color_uv(cap, cz, wraps=12)
    return cap


def apply_hair_normal_transfer(
    hair_objs: list[bpy.types.Object],
    head_obj: bpy.types.Object,
    cz: float,
    rx: float,
    ry: float,
    rz: float,
    *,
    strength: float = 0.42,
) -> None:
    """Transfer smooth radial ellipsoid normals onto upper hair & bangs for seamless anime shading."""
    if not hair_objs or strength <= 0.0:
        return
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32, radius=1.0, location=(0.0, 0.0, cz))
    proxy = bpy.context.active_object
    proxy.name = "_AnimeHairNormalProxy"
    proxy.scale = (rx * 1.25, ry * 1.25, rz * 1.25)
    proxy.parent = head_obj
    bpy.ops.object.transform_apply(scale=True)
    for poly in proxy.data.polygons:
        poly.use_smooth = True
    bpy.context.view_layer.update()

    try:
        for obj in hair_objs:
            if obj.type != "MESH" or not obj.data.vertices:
                continue
            vg = obj.vertex_groups.new(name="_HairNormalBlend")
            for idx, v in enumerate(obj.data.vertices):
                # Stronger radial blend on crown/forehead, tapering down to keep free hanging tips crisp
                w = max(0.0, min(1.0, (v.co.z - (cz - rz * 0.65)) / max(1e-4, rz * 1.35)))
                vg.add([idx], w, "REPLACE")
            mod = obj.modifiers.new("HairNormalTransfer", "DATA_TRANSFER")
            mod.object = proxy
            mod.use_loop_data = True
            mod.data_types_loops = {"CUSTOM_NORMAL"}
            mod.loop_mapping = "NEAREST_POLYNOR"
            mod.mix_factor = strength
            mod.vertex_group = vg.name
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.modifier_apply(modifier=mod.name)
            vg_cleanup = obj.vertex_groups.get("_HairNormalBlend")
            if vg_cleanup is not None:
                obj.vertex_groups.remove(vg_cleanup)
    finally:
        proxy_mesh = proxy.data
        bpy.data.objects.remove(proxy, do_unlink=True)
        if proxy_mesh is not None and proxy_mesh.users == 0:
            bpy.data.meshes.remove(proxy_mesh)
