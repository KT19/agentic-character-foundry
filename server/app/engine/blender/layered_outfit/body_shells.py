"""Mesh primitives and body shells for fitted garments."""
from __future__ import annotations

import math
from collections.abc import Callable

import bmesh
import bpy
from mathutils import Euler, Vector

from .atlas_materials import UV_CRYSTAL, UV_GOLD


def assign_flat_uv(mesh: bpy.types.Mesh, rect: tuple[float, float, float, float]) -> None:
    u0, v0_pil, u1, v1_pil = rect
    uv_mid = ((u0 + u1) * 0.5, 1.0 - (v0_pil + v1_pil) * 0.5)
    uv_layer = mesh.uv_layers.new(name="UVMap") if not mesh.uv_layers else mesh.uv_layers.active
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            uv_layer.data[li].uv = uv_mid


def sweep_tube_mesh(
    name: str,
    pts: list[Vector],
    radius: float | list[float],
    mat: bpy.types.Material,
    uv_rect: tuple[float, float, float, float],
    closed: bool = False,
    ring_segs: int = 10,
) -> bpy.types.Object:
    """Create a smooth quad-mesh tube along a 3D polyline or closed loop."""
    bm = bmesh.new()
    n = len(pts)
    radii = [radius] * n if isinstance(radius, (int, float)) else list(radius)
    rings: list[list[bmesh.types.BMVert]] = []

    for i in range(n):
        p = pts[i]
        p_prev = pts[(i - 1) % n] if closed else pts[max(0, i - 1)]
        p_next = pts[(i + 1) % n] if closed else pts[min(n - 1, i + 1)]
        tang = (p_next - p_prev)
        tang = tang.normalized() if tang.length > 1e-6 else Vector((0.0, 0.0, 1.0))

        ref = Vector((0.0, 0.0, 1.0)) if abs(tang.z) < 0.9 else Vector((1.0, 0.0, 0.0))
        binorm = tang.cross(ref).normalized()
        norm = binorm.cross(tang).normalized()

        r = radii[i]
        ring = []
        for k in range(ring_segs):
            ang = 2.0 * math.pi * k / ring_segs
            vco = p + (binorm * math.cos(ang) + norm * math.sin(ang)) * r
            ring.append(bm.verts.new(vco))
        rings.append(ring)

    count = n if closed else n - 1
    for i in range(count):
        ra = rings[i]
        rb = rings[(i + 1) % n]
        for k in range(ring_segs):
            kn = (k + 1) % ring_segs
            bm.faces.new([ra[k], rb[k], rb[kn], ra[kn]])

    if not closed:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    assign_flat_uv(mesh, uv_rect)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def ordered_boundary_loop(
    bm: bmesh.types.BMesh,
    pred: Callable[[Vector], bool],
) -> list[Vector]:
    """Extract ordered boundary vertex loop matching predicate (e.g., top/bottom rim)."""
    cand_edges = [
        e for e in bm.edges
        if len(e.link_faces) == 1 and pred((e.verts[0].co + e.verts[1].co) * 0.5)
    ]
    if not cand_edges:
        return []
    adj: dict[bmesh.types.BMVert, list[bmesh.types.BMVert]] = {}
    for e in cand_edges:
        a, b = e.verts[0], e.verts[1]
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    start = cand_edges[0].verts[0]
    ordered = [start]
    prev = None
    cur = start
    for _ in range(len(adj) + 2):
        nbrs = [v for v in adj.get(cur, ()) if v != prev]
        if not nbrs:
            break
        nxt = nbrs[0]
        if nxt == start:
            break
        ordered.append(nxt)
        prev, cur = cur, nxt
    return [v.co.copy() for v in ordered]


def extract_body_shell_bm(
    body_obj: bpy.types.Object,
    cuts: list[tuple[tuple[float, float, float], tuple[float, float, float]]],
    keep_face: Callable[[Vector], bool],
    offset_m: float,
    axis_xy_fn: Callable[[Vector], tuple[float, float]] | None = None,
) -> bmesh.types.BMesh:
    """Slice a copy of body_obj cleanly, enforce outward normals against axis_xy_fn, and offset outward."""
    bm = bmesh.new()
    bm.from_mesh(body_obj.data)
    for plane_co, plane_no in cuts:
        geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
        bmesh.ops.bisect_plane(
            bm,
            geom=geom,
            dist=1e-5,
            plane_co=plane_co,
            plane_no=plane_no,
            clear_inner=False,
            clear_outer=False,
        )
    del_faces = [f for f in bm.faces if not keep_face(f.calc_center_median())]
    if del_faces:
        bmesh.ops.delete(bm, geom=del_faces, context="FACES")
    loose_verts = [v for v in bm.verts if len(v.link_faces) == 0]
    if loose_verts:
        bmesh.ops.delete(bm, geom=loose_verts, context="VERTS")
    bm.normal_update()

    # Explicitly guarantee every face normal points outward relative to limb/torso centerline!
    if axis_xy_fn is not None and len(bm.faces) > 0:
        dot_sum = 0.0
        for f in bm.faces:
            c = f.calc_center_median()
            ax_x, ax_y = axis_xy_fn(c)
            rad = Vector((c.x - ax_x, c.y - ax_y, 0.0))
            if rad.length > 1e-5:
                dot_sum += f.normal.dot(rad.normalized())
        if dot_sum < 0.0:
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
            bm.normal_update()

    if abs(offset_m) > 1e-6:
        for v in bm.verts:
            if axis_xy_fn is not None:
                ax_x, ax_y = axis_xy_fn(v.co)
                rad = Vector((v.co.x - ax_x, v.co.y - ax_y, 0.0))
                dir_v = v.normal if rad.length < 1e-5 or v.normal.dot(rad) >= 0.0 else rad.normalized()
                v.co += dir_v * offset_m
            else:
                v.co += v.normal * offset_m
    bm.normal_update()
    return bm


def finalize_shell_obj(
    name: str,
    bm: bmesh.types.BMesh,
    mat: bpy.types.Material,
    solidify_m: float = 0.0,
) -> bpy.types.Object:
    cut_faces = [face for face in bm.faces if len(face.verts) > 4]
    if cut_faces:
        bmesh.ops.triangulate(bm, faces=cut_faces, ngon_method="BEAUTY")
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    if solidify_m > 1e-5:
        mod = obj.modifiers.new("Thickness", "SOLIDIFY")
        mod.thickness = solidify_m
        mod.offset = -1.0
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def make_faceted_gem(
    name: str,
    center: tuple[float, float, float],
    rx: float,
    ry: float,
    rz: float,
    mat: bpy.types.Material,
) -> bpy.types.Object:
    """Create a crisp hexagonal elongated diamond gem centered at `center`."""
    bm = bmesh.new()
    cx, cy, cz = center
    girdle = []
    for i in range(6):
        th = math.pi / 6.0 + 2.0 * math.pi * i / 6.0
        girdle.append(bm.verts.new((cx + rx * math.cos(th), cy + ry * math.sin(th), cz)))
    v_top = bm.verts.new((cx, cy, cz + rz))
    v_bot = bm.verts.new((cx, cy, cz - rz))
    for i in range(6):
        ni = (i + 1) % 6
        bm.faces.new([girdle[i], girdle[ni], v_top])
        bm.faces.new([girdle[ni], girdle[i], v_bot])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    assign_flat_uv(mesh, UV_CRYSTAL)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def make_star_emblem(
    name: str,
    center: tuple[float, float, float],
    r_outer: float,
    r_inner: float,
    points: int,
    thickness: float,
    mat: bpy.types.Material,
    rot_xyz: tuple[float, float, float] = (math.pi / 2.0, 0.0, 0.0),
) -> bpy.types.Object:
    """Create a sharp beveled 3D 4-point or 8-point gold star emblem."""
    bm = bmesh.new()
    n = points * 2
    ring = []
    for i in range(n):
        th = math.pi / 2.0 + 2.0 * math.pi * i / n
        r = r_outer if i % 2 == 0 else r_inner
        ring.append(bm.verts.new((r * math.cos(th), r * math.sin(th), 0.0)))
    v_front = bm.verts.new((0.0, 0.0, thickness))
    v_back = bm.verts.new((0.0, 0.0, -thickness))
    for i in range(n):
        ni = (i + 1) % n
        bm.faces.new([ring[i], ring[ni], v_front])
        bm.faces.new([ring[ni], ring[i], v_back])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    assign_flat_uv(mesh, UV_GOLD)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj.rotation_euler = Euler(rot_xyz, "XYZ")
    obj.location = center
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return obj
