"""Semantic anime eye, eyelid, and eyebrow parts with synchronized expression Shape Keys.

Builds 6 clean, meaningful child objects under the anime head (3 per side):
- `Eye_L` / `Eye_R`: cohesive multi-material 3D eyeball (Sclera + concentric Iris + Catchlights),
  with its object origin at the eyeball center so gaze or blink operates on one unit.
- `Eyelid_L` / `Eyelid_R`: cohesive multi-material eyelid trim (3D thickened Upper Lash + Lower Lash
  + Eyelid Crease) with corner-pinned sinusoidal blink deformation.
- `Eyebrow_L` / `Eyebrow_R`: independent expressive eyebrows.

All objects share synchronized Shape Keys (`Basis`, `smile`, `surprised`, `serious`, `blink`)
with `Basis` active by default.
"""
from __future__ import annotations

import math
from typing import Callable, Mapping

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from .head_mesh import HeadMetrics, _eval_anime_head_surface
from .shading import hex_srgb, make_cel_flat_material


def _build_iris_texture(top_hex: str, bottom_hex: str, size: int = 512) -> bpy.types.Image:
    """Generate a high-resolution luminous anime iris texture."""
    img = bpy.data.images.new("AnimeIrisTex", width=size, height=size, alpha=True)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    nx = (xx / (size - 1) - 0.5) * 2.0
    ny = (yy / (size - 1) - 0.5) * 2.0
    r = np.hypot(nx, ny)
    ang = np.arctan2(ny, nx)

    c_top = hex_srgb(top_hex)
    c_bot = hex_srgb(bottom_hex)
    c_rim = c_top * 0.56
    c_pupil = c_top * 0.34

    grad = np.clip((0.46 - ny) / 1.18, 0.0, 1.0)[..., None]
    fibers = (0.93 + 0.07 * np.sin(ang * 28.0) ** 2 + 0.04 * np.cos(ang * 14.0))[..., None]
    col = (c_top * (1.0 - grad) + c_bot * grad) * fibers

    crescent = np.exp(-((nx / 0.56) ** 2) - (((ny + 0.44) / 0.28) ** 2)) * np.clip(1.0 - r, 0.0, 1.0)
    col = np.clip(col + crescent[..., None] * np.array([0.34, 0.48, 0.54]), 0.0, 1.0)
    halo = np.exp(-(((r - 0.44) / 0.11) ** 2)) * np.clip(0.35 - ny, 0.0, 1.0)
    col = np.clip(col + halo[..., None] * np.array([0.18, 0.30, 0.36]), 0.0, 1.0)

    rim_w = np.clip((r - 0.72) / 0.22, 0.0, 1.0)[..., None] * 0.72
    col = col * (1.0 - rim_w) + c_rim * rim_w

    r_pupil = np.hypot(nx / 0.30, (ny - 0.04) / 0.44)
    pupil_w = np.clip((1.0 - r_pupil) / 0.26, 0.0, 1.0)[..., None] * 0.85
    col = col * (1.0 - pupil_w) + c_pupil * pupil_w

    lid_shadow = np.clip((ny - 0.12) / 0.62, 0.0, 1.0)[..., None]
    col *= 1.0 - 0.53 * lid_shadow

    alpha = np.clip((1.0 - r) / 0.08, 0.0, 1.0)

    rgba = np.zeros((size, size, 4), dtype=np.float32)
    rgba[..., :3] = col
    rgba[..., 3] = alpha
    img.pixels.foreach_set(rgba.ravel())
    img.pack()
    return img


def _make_iris_material(top_hex: str, bottom_hex: str) -> bpy.types.Material:
    """Clean luminous 3D anime iris without accidental studio-lamp glare."""
    mat = bpy.data.materials.new("AnimeIrisMat")
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    elif hasattr(mat, "blend_method"):
        mat.blend_method = "CLIP"
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = _build_iris_texture(top_hex, bottom_hex)
    tex.extension = "CLIP"
    if bsdf:
        links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.24
        bsdf.inputs["Roughness"].default_value = 0.42
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.12
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.0
            bsdf.inputs["Coat Roughness"].default_value = 0.25
    return mat


def _make_sclera_material() -> bpy.types.Material:
    """Matte-satin 3D anime sclera with subtle top eyelid ambient gradient."""
    mat = bpy.data.materials.new("AnimeScleraMat")
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    uv = nodes.new("ShaderNodeTexCoord")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(uv.outputs["UV"], sep.inputs["Vector"])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.42
    ramp.color_ramp.elements[0].color = (0.94, 0.93, 0.96, 1.0)
    ramp.color_ramp.elements[1].position = 0.82
    ramp.color_ramp.elements[1].color = (0.72, 0.70, 0.79, 1.0)
    links.new(sep.outputs["Y"], ramp.inputs["Fac"])

    if bsdf:
        links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        links.new(ramp.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.16
        bsdf.inputs["Roughness"].default_value = 0.48
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.14
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.12
            bsdf.inputs["Coat Roughness"].default_value = 0.25
    return mat


def _make_highlight_material() -> bpy.types.Material:
    """Crisp white anime catchlight visible only to camera rays (zero eyelid GI bleed)."""
    mat = bpy.data.materials.new("AnimeHighlightMat")
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    mix = nodes.new("ShaderNodeMixShader")
    lp = nodes.new("ShaderNodeLightPath")
    transp = nodes.new("ShaderNodeBsdfTransparent")
    emis = nodes.new("ShaderNodeEmission")
    emis.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    emis.inputs["Strength"].default_value = 1.25
    links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
    links.new(transp.outputs["BSDF"], mix.inputs[1])
    links.new(emis.outputs["Emission"], mix.inputs[2])
    links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def _append_dome(
    bm: bmesh.types.BMesh,
    uv_layer: bmesh.types.BMLayerItem,
    center: Vector,
    rx: float,
    rz: float,
    curve_depth: float,
    mat_idx: int,
    tags: list[str],
    tag: str,
    segs: int = 24,
    rings: int = 4,
) -> None:
    """Append a smooth multi-ring convex spherical dome facing -Y into `bm`."""
    c_vert = bm.verts.new((center.x, center.y, center.z))
    tags.append(tag)
    ring_verts: list[list[bmesh.types.BMVert]] = []
    ring_uvs: list[list[tuple[float, float]]] = []
    for r_idx in range(1, rings + 1):
        frac = r_idx / rings
        verts_r = []
        uvs_r = []
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            ca, sa = math.cos(ang), math.sin(ang)
            x = center.x + ca * rx * frac
            z = center.z + sa * rz * frac
            y = center.y + curve_depth * (frac * frac) * (ca * ca + sa * sa * 0.85)
            verts_r.append(bm.verts.new((x, y, z)))
            tags.append(tag)
            uvs_r.append((0.5 + 0.5 * ca * frac, 0.5 + 0.5 * sa * frac))
        ring_verts.append(verts_r)
        ring_uvs.append(uvs_r)

    for i in range(segs):
        j = (i + 1) % segs
        f = bm.faces.new([c_vert, ring_verts[0][i], ring_verts[0][j]])
        f.material_index = mat_idx
        for loop, uv in zip(f.loops, [(0.5, 0.5), ring_uvs[0][i], ring_uvs[0][j]]):
            loop[uv_layer].uv = uv

    for r_idx in range(rings - 1):
        va, vb = ring_verts[r_idx], ring_verts[r_idx + 1]
        ua, ub = ring_uvs[r_idx], ring_uvs[r_idx + 1]
        for i in range(segs):
            j = (i + 1) % segs
            f = bm.faces.new([va[i], vb[i], vb[j], va[j]])
            f.material_index = mat_idx
            for loop, uv in zip(f.loops, [ua[i], ub[i], ub[j], ua[j]]):
                loop[uv_layer].uv = uv


def _append_curved_grid(
    bm: bmesh.types.BMesh,
    uv_layer: bmesh.types.BMLayerItem,
    center: Vector,
    rx: float,
    rz: float,
    curve_depth: float,
    mat_idx: int,
    tags: list[str],
    tag: str,
    segs_u: int = 16,
    segs_v: int = 12,
) -> None:
    """Append a curved UV-mapped quad grid facing -Y into `bm`."""
    grid: list[list[bmesh.types.BMVert]] = []
    for j in range(segs_v + 1):
        nv = (j / segs_v - 0.5) * 2.0
        row = []
        for i in range(segs_u + 1):
            nu = (i / segs_u - 0.5) * 2.0
            x = center.x + nu * rx
            z = center.z + nv * rz
            y = center.y + curve_depth * (nu * nu + nv * nv * 0.6)
            row.append(bm.verts.new((x, y, z)))
            tags.append(tag)
        grid.append(row)

    for j in range(segs_v):
        for i in range(segs_u):
            f = bm.faces.new([grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]])
            f.material_index = mat_idx
            uvs = [
                (i / segs_u, j / segs_v),
                ((i + 1) / segs_u, j / segs_v),
                ((i + 1) / segs_u, (j + 1) / segs_v),
                (i / segs_u, (j + 1) / segs_v),
            ]
            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv


def _append_ribbon(
    bm: bmesh.types.BMesh,
    top_pts: list[Vector],
    bot_pts: list[Vector],
    t_vals: list[float],
    mat_idx: int,
    meta: list[tuple[str, float]],
    tag: str,
    thickness_y: float = 0.0,
) -> None:
    """Append a clean polygon ribbon (optionally extruded backward +Y by `thickness_y`) into `bm`."""
    n = len(top_pts)
    f_top = [bm.verts.new(p) for p in top_pts]
    f_bot = [bm.verts.new(p) for p in bot_pts]
    meta.extend((tag, t) for t in t_vals)
    meta.extend((tag, t) for t in t_vals)

    for i in range(n - 1):
        f = bm.faces.new([f_bot[i], f_bot[i + 1], f_top[i + 1], f_top[i]])
        f.material_index = mat_idx

    if thickness_y > 0.0:
        off = Vector((0.0, thickness_y, 0.0))
        b_top = [bm.verts.new(p + off) for p in top_pts]
        b_bot = [bm.verts.new(p + off) for p in bot_pts]
        meta.extend((tag, t) for t in t_vals)
        meta.extend((tag, t) for t in t_vals)
        for i in range(n - 1):
            for verts in (
                [b_top[i], b_top[i + 1], b_bot[i + 1], b_bot[i]],  # back
                [f_top[i], f_top[i + 1], b_top[i + 1], b_top[i]],  # top rim
                [b_bot[i], b_bot[i + 1], f_bot[i + 1], f_bot[i]],  # bottom rim
            ):
                f = bm.faces.new(verts)
                f.material_index = mat_idx
        for verts in (
            [f_bot[0], f_top[0], b_top[0], b_bot[0]],
            [f_top[-1], f_bot[-1], b_bot[-1], b_top[-1]],
        ):
            f = bm.faces.new(verts)
            f.material_index = mat_idx


def _finalize_mesh_object(
    name: str,
    bm: bmesh.types.BMesh,
    materials: list[bpy.types.Material],
    parent: bpy.types.Object,
    origin: Vector | None = None,
) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if origin is not None:
        for v in bm.verts:
            v.co -= origin
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    if origin is not None:
        obj.location = origin
    bpy.context.collection.objects.link(obj)
    for mat in materials:
        obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    obj.parent = parent
    return obj


def _reset_shape_keys_to_basis(obj: bpy.types.Object) -> None:
    obj.active_shape_key_index = 0
    if obj.data and getattr(obj.data, "shape_keys", None):
        for kb in obj.data.shape_keys.key_blocks:
            if kb.name != "Basis":
                kb.value = 0.0


def _add_eyeball_shape_keys(
    obj: bpy.types.Object,
    tags: list[str],
    iris_local_center: Vector,
    surface_y: Callable[[float, float], float],
) -> None:
    """Add synchronized expression shape keys to a unified `Eye_L`/`Eye_R` eyeball object."""
    obj.shape_key_clear()
    obj.shape_key_add(name="Basis", from_mix=False)
    base_cos = [v.co.copy() for v in obj.data.vertices]

    for expr in ("smile", "surprised", "serious", "blink"):
        sk = obj.shape_key_add(name=expr, from_mix=False)
        for v_sk, co, tag in zip(sk.data, base_cos, tags):
            dx, dy, dz = 0.0, 0.0, 0.0
            if expr == "blink":
                dy += 0.014 if tag == "highlight" else 0.012
            elif expr == "smile":
                dy += 0.0018
            elif expr == "surprised" and tag in ("iris", "highlight"):
                rel = co - iris_local_center
                dx, dz = -rel.x * 0.16, -rel.z * 0.16
                x, z = co.x + obj.location.x, co.z + obj.location.z
                dy = surface_y(x + dx, z + dz) - surface_y(x, z)
            v_sk.co = Vector((co.x + dx, co.y + dy, co.z + dz))

    _reset_shape_keys_to_basis(obj)


def _add_eyelid_shape_keys(
    obj: bpy.types.Object,
    meta: list[tuple[str, float]],
    metrics: HeadMetrics,
) -> None:
    """Add anatomically corner-pinned expression shape keys to `Eyelid_L`/`Eyelid_R`."""
    obj.shape_key_clear()
    obj.shape_key_add(name="Basis", from_mix=False)
    base_cos = [v.co.copy() for v in obj.data.vertices]
    eye_h = metrics.eye_rz

    for expr in ("smile", "surprised", "serious", "blink"):
        sk = obj.shape_key_add(name=expr, from_mix=False)
        for v_sk, co, (tag, t) in zip(sk.data, base_cos, meta):
            dz = 0.0
            t_clamped = max(0.0, min(1.0, t))
            arch_w = math.sin(t_clamped * math.pi) ** 0.85
            if tag == "upper_lash":
                if expr == "blink":
                    # Inner & outer corners stay pinned; middle of upper lash arcs smoothly down to meet lower lid
                    dz -= eye_h * (0.14 + 1.46 * arch_w)
                elif expr == "smile":
                    dz -= eye_h * 0.12 * arch_w
                elif expr == "surprised":
                    dz += eye_h * 0.22 * arch_w
                elif expr == "serious":
                    dz -= eye_h * (0.30 * (1.0 - t_clamped) + 0.10 * t_clamped)
            elif tag == "lower_lash":
                if expr == "blink":
                    # Lower lid stays gently pinned so upper lash closes cleanly onto it without crossing
                    dz += eye_h * 0.06 * arch_w
                elif expr == "smile":
                    dz += eye_h * 0.26 * arch_w
                elif expr == "surprised":
                    dz -= eye_h * 0.14 * arch_w
            elif tag == "crease":
                if expr == "blink":
                    dz -= eye_h * (0.12 + 1.05 * arch_w)
                elif expr == "surprised":
                    dz += eye_h * 0.24 * arch_w
                elif expr == "serious":
                    dz -= eye_h * 0.20 * arch_w
            v_sk.co = Vector((co.x, co.y, co.z + dz))

    _reset_shape_keys_to_basis(obj)


def _add_eyebrow_shape_keys(
    obj: bpy.types.Object,
    meta: list[tuple[str, float]],
    metrics: HeadMetrics,
) -> None:
    """Add synchronized expression shape keys to `Eyebrow_L`/`Eyebrow_R`."""
    obj.shape_key_clear()
    obj.shape_key_add(name="Basis", from_mix=False)
    base_cos = [v.co.copy() for v in obj.data.vertices]
    eye_h = metrics.eye_rz

    for expr in ("smile", "surprised", "serious", "blink"):
        sk = obj.shape_key_add(name=expr, from_mix=False)
        for v_sk, co, (_, t) in zip(sk.data, base_cos, meta):
            dz = 0.0
            if expr == "surprised":
                dz += eye_h * 0.42
            elif expr == "smile":
                dz += eye_h * 0.18 * (1.0 - 0.3 * t)
            elif expr == "serious":
                dz += eye_h * (-0.42 * (1.0 - t) + 0.14 * t)
            elif expr == "blink":
                dz -= eye_h * 0.10
            v_sk.co = Vector((co.x, co.y, co.z + dz))

    _reset_shape_keys_to_basis(obj)


def build_anime_face_features(
    head_obj: bpy.types.Object,
    metrics: HeadMetrics,
    params: Mapping[str, float | str],
) -> list[bpy.types.Object]:
    """Create 6 semantic anime eye/eyelid/eyebrow objects parented to `head_obj`."""
    created: list[bpy.types.Object] = []
    face_geometry = {k: float(v) for k, v in params.items() if isinstance(v, (int, float))}

    sclera_mat = _make_sclera_material()
    iris_mat = _make_iris_material(str(params["iris_top_hex"]), str(params["iris_bottom_hex"]))
    hl_mat = _make_highlight_material()
    lash_mat = make_cel_flat_material("AnimeLashMat", str(params["lash_hex"]), emission_mix=0.28, roughness=0.45)
    crease_mat = make_cel_flat_material("AnimeCreaseMat", str(params["skin_shadow_hex"]), emission_mix=0.35, roughness=0.55)
    brow_mat = make_cel_flat_material("AnimeBrowMat", str(params["brow_hex"]), emission_mix=0.72)

    lash_w_scale = float(params["lash_thickness"])
    iris_sc = float(params["iris_scale"])
    brow_h_off = float(params["brow_height_mm"]) * 0.001
    brow_th = float(params["brow_thickness"])

    for side_tag, contour_raw, sx in (("L", metrics.eye_contour_l, 1.0), ("R", metrics.eye_contour_r, -1.0)):
        contour = [Vector(c) for c in contour_raw]
        eye_center = sum(contour, Vector((0.0, 0.0, 0.0))) / len(contour)
        socket_base_y = max(eye_center.y - 0.0003, min(c.y for c in contour) + 0.0016)

        # --- 1. Unified 3D Eyeball (`Eye_L` / `Eye_R`: Sclera + concentric Iris + Catchlights) ---
        sclera_center = Vector((eye_center.x, socket_base_y + 0.0010, eye_center.z))
        sclera_rx = metrics.eye_rx * 1.12
        sclera_rz = metrics.eye_rz * 1.08
        sclera_curve = 0.0090

        iris_rx = metrics.eye_rx * 0.64 * iris_sc
        iris_rz = metrics.eye_rz * 1.02 * iris_sc
        iris_curve = sclera_curve * ((iris_rx / sclera_rx) ** 2) * 0.92
        iris_center = Vector((
            eye_center.x + sx * metrics.eye_rx * 0.01,
            socket_base_y + 0.0009,
            eye_center.z + metrics.eye_rz * 0.14,
        ))

        eye_bm = bmesh.new()
        eye_uv = eye_bm.loops.layers.uv.new("UVMap")
        eye_tags: list[str] = []

        _append_dome(eye_bm, eye_uv, sclera_center, sclera_rx, sclera_rz, sclera_curve, 0, eye_tags, "sclera", segs=24, rings=4)
        _append_curved_grid(eye_bm, eye_uv, iris_center, iris_rx, iris_rz, iris_curve, 1, eye_tags, "iris")
        _append_dome(
            eye_bm, eye_uv,
            Vector((iris_center.x - iris_rx * 0.29, socket_base_y + 0.0006, iris_center.z + iris_rz * 0.20)),
            iris_rx * 0.21, iris_rz * 0.155, 0.0004, 2, eye_tags, "highlight", segs=16, rings=2,
        )
        _append_dome(
            eye_bm, eye_uv,
            Vector((iris_center.x + iris_rx * 0.26, socket_base_y + 0.0006, iris_center.z - iris_rz * 0.30)),
            iris_rx * 0.085, iris_rz * 0.065, 0.0003, 2, eye_tags, "highlight", segs=12, rings=2,
        )

        # Seat all three optical layers on one curved surface. A front-facing
        # dome cuts through the temporal lid and disappears behind the nasal lid.
        inner, outer = contour[0], contour[8]
        slope = (outer.y - inner.y) / (outer.x - inner.x)
        def surface_y(x: float, z: float) -> float:
            u = (x - eye_center.x) / metrics.eye_rx
            v = (z - eye_center.z) / metrics.eye_rz
            return inner.y + (x - inner.x) * slope + 0.0045 * (u * u + 1.20 * v * v - 0.90)

        layer_offsets = {"sclera": 0.0, "iris": -0.00022, "highlight": -0.00052}
        for vert, tag in zip(eye_bm.verts, eye_tags):
            vert.co.y = surface_y(vert.co.x, vert.co.z) + layer_offsets[tag]

        eye_obj = _finalize_mesh_object(
            f"Eye_{side_tag}", eye_bm, [sclera_mat, iris_mat, hl_mat], head_obj, origin=sclera_center,
        )
        _add_eyeball_shape_keys(eye_obj, eye_tags, iris_center - sclera_center, surface_y)
        created.append(eye_obj)

        # --- 2. Unified Eyelid Trim (`Eyelid_L` / `Eyelid_R`: 3D Upper Lash + Lower Lash + Crease) ---
        lid_bm = bmesh.new()
        lid_meta: list[tuple[str, float]] = []

        upper_rim = contour[0:9]  # inner corner (0) -> upper peak (4) -> outer corner (8)
        lash_top: list[Vector] = []
        lash_bot: list[Vector] = []
        lash_t: list[float] = []
        for idx, pt in enumerate(upper_rim):
            t = idx / 8.0
            th = (0.00035 + 0.00225 * (math.sin(t * math.pi) ** 0.72) + 0.00135 * (t ** 2.0)) * lash_w_scale
            p_float = Vector((pt.x, pt.y - 0.0015, pt.z))
            lash_bot.append(p_float - Vector((0.0, 0.0, th * 0.25)))
            lash_top.append(p_float + Vector((0.0, -0.0004, th * 0.80)))
            lash_t.append(t)
        outer_pt = upper_rim[-1]
        wing_tip = Vector((
            outer_pt.x + sx * metrics.eye_rx * 0.24,
            outer_pt.y + 0.0006,
            outer_pt.z + metrics.eye_rz * (0.24 + 0.42 * float(params["eye_outer_lift"])),
        ))
        hit, point, _, _ = head_obj.ray_cast((wing_tip.x, -0.3, wing_tip.z), (0, 1, 0))
        if hit:
            wing_tip.y = point.y - 0.0004
        lash_top.append(wing_tip)
        lash_bot.append(wing_tip - Vector((sx * 0.0008, 0.0, 0.00040)))
        lash_t.append(1.0)
        _append_ribbon(lid_bm, lash_top, lash_bot, lash_t, 0, lid_meta, "upper_lash", thickness_y=0.0014)

        for start in (5, 6):
            a, b = lash_top[start:start + 2]
            tip = b.lerp(wing_tip, 0.30)
            tip.z += metrics.eye_rz * (0.24 if start == 6 else 0.18)
            tip.y -= 0.0002
            face = lid_bm.faces.new([lid_bm.verts.new(p) for p in (a, b, tip)])
            face.material_index = 0
            lid_meta.extend(("upper_lash", t) for t in (start / 8, (start + 1) / 8, (start + 1) / 8))

        lower_rim = contour[8:13]
        ll_top, ll_bot, ll_t = [], [], []
        for idx, pt in enumerate(lower_rim):
            t = idx / max(1, len(lower_rim) - 1)
            th = (0.0011 * (1.0 - t) + 0.00025) * lash_w_scale
            pf = Vector((pt.x, pt.y - 0.0012, pt.z))
            ll_top.append(pf)
            ll_bot.append(pf - Vector((0.0, 0.0, th)))
            ll_t.append(1.0 - t * 0.5)
        _append_ribbon(lid_bm, ll_top, ll_bot, ll_t, 0, lid_meta, "lower_lash")

        cr_top, cr_bot, cr_t = [], [], []
        for idx, pt in enumerate(upper_rim[1:8]):
            t = (idx + 1) / 8.0
            lift = metrics.eye_rz * (0.24 + 0.14 * math.sin(t * math.pi))
            pf = Vector((pt.x, pt.y - 0.0012, pt.z + lift))
            cr_bot.append(pf)
            cr_top.append(pf + Vector((0.0, 0.0, 0.00075)))
            cr_t.append(t)
        _append_ribbon(lid_bm, cr_top, cr_bot, cr_t, 1, lid_meta, "crease")

        eyelid_obj = _finalize_mesh_object(f"Eyelid_{side_tag}", lid_bm, [lash_mat, crease_mat], head_obj)
        _add_eyelid_shape_keys(eyelid_obj, lid_meta, metrics)
        created.append(eyelid_obj)

        # --- 3. Independent Eyebrow (`Eyebrow_L` / `Eyebrow_R`) ---
        brow_bm = bmesh.new()
        brow_meta: list[tuple[str, float]] = []
        brow_top, brow_bot, brow_t = [], [], []
        n_b = 10
        ex_norm = metrics.eye_center_x / metrics.head_rx
        ez_norm = (metrics.eye_center_z - metrics.center_z) / metrics.head_rz
        erx_norm = metrics.eye_rx / metrics.head_rx
        erz_norm = metrics.eye_rz / metrics.head_rz
        for i in range(n_b + 1):
            t = i / n_b
            nx = sx * (ex_norm + (-0.98 + 2.15 * t) * erx_norm)
            arch = 0.28 * math.sin((t ** 0.85) * math.pi) - 0.16 * (t ** 2.0)
            nz = ez_norm + erz_norm * (1.72 + arch) + (brow_h_off / metrics.head_rz)
            pt = _eval_anime_head_surface(nx, nz, face_geometry)
            hit, point, _, _ = head_obj.ray_cast((pt.x, -0.3, pt.z), (0, 1, 0))
            if hit:
                pt.y = point.y
            pt.y -= 0.0006
            th = (0.0012 + 0.0014 * math.sin(t * math.pi) * (1.0 - 0.3 * t)) * brow_th
            brow_bot.append(pt - Vector((0.0, 0.0, th * 0.5)))
            brow_top.append(pt + Vector((0.0, 0.0, th * 0.5)))
            brow_t.append(t)
        _append_ribbon(brow_bm, brow_top, brow_bot, brow_t, 0, brow_meta, "brow")

        brow_obj = _finalize_mesh_object(f"Eyebrow_{side_tag}", brow_bm, [brow_mat], head_obj)
        _add_eyebrow_shape_keys(brow_obj, brow_meta, metrics)
        created.append(brow_obj)

    return created


def keyframe_blink_cycle(
    face_objs: list[bpy.types.Object],
    clip: Mapping[str, int],
    *,
    blink_frames: tuple[int, ...] = (26, 86),
    blink_duration: int = 6,
) -> None:
    """Keyframe natural anime eye blinks ('blink' shape key) across a clip while keeping frame 1/rest open."""
    start = int(clip["start"])
    end = int(clip["end"])
    close_frames = max(1, blink_duration // 3)
    open_frames = max(2, blink_duration - close_frames)

    blink_targets: list[bpy.types.ShapeKey] = []
    for obj in face_objs:
        sk_data = getattr(obj.data, "shape_keys", None)
        if sk_data is None:
            continue
        kb = sk_data.key_blocks.get("blink")
        if kb is not None:
            blink_targets.append(kb)

    if not blink_targets:
        return

    def _set_all(frame: int, value: float) -> None:
        for kb in blink_targets:
            kb.value = value
            kb.keyframe_insert(data_path="value", frame=frame)

    _set_all(1, 0.0)
    _set_all(start, 0.0)
    for rel_peak in blink_frames:
        peak = start + int(rel_peak) - 1
        if peak - close_frames <= start or peak + open_frames >= end:
            continue
        _set_all(peak - close_frames, 0.0)
        _set_all(peak, 1.0)
        _set_all(peak + 1, 1.0)
        _set_all(peak + open_frames, 0.0)
    _set_all(end, 0.0)
    for kb in blink_targets:
        kb.value = 0.0
