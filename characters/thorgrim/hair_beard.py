"""Wild full copper-red dwarven hair, bushy furrowed brows, seamless mustache, and 3-braid bounce-physics beard."""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Quaternion, Vector

from app.engine.blender.anime_face.head_mesh import HeadMetrics
from app.engine.blender.anime_hair import (
    BuiltHairChain,
    HairChainSpec,
    setup_hair_spring_chains,
)
from app.engine.blender.layered_outfit.atlas_materials import UV_GOLD
from app.engine.blender.layered_outfit.body_shells import assign_flat_uv
from app.engine.motion_timing import smootherstep


BEARD_CHAIN_NAMES = ("Beard_Center", "Beard_L", "Beard_R")


def _finalize_hair_mesh(bm: bmesh.types.BMesh, name: str, mat: bpy.types.Material) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    assign_flat_uv(mesh, UV_GOLD)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def _reflect_lock(source: bpy.types.Object, name: str) -> bpy.types.Object:
    """Copy a rest-space hair piece across the sagittal plane with outward normals."""
    bm = bmesh.new()
    bm.from_mesh(source.data)
    for vertex in bm.verts:
        vertex.co.x = -vertex.co.x
    bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
    return _finalize_hair_mesh(bm, name, source.data.materials[0])


def _build_tapered_lock(
    name: str,
    spine_pts: list[Vector],
    widths: list[float],
    thicknesses: list[float],
    mat: bpy.types.Material,
    *,
    ring_segs: int = 10,
    ridge_amp: float = 0.16,
    width_axis: Vector | None = None,
) -> bpy.types.Object:
    """Build a sculpted organic hair lock with flattened ribbon-like cross-section and sharp tapered tip."""
    bm = bmesh.new()
    n = len(spine_pts)
    rings: list[list[bmesh.types.BMVert]] = []

    for i in range(n):
        p = spine_pts[i]
        p_prev = spine_pts[max(0, i - 1)]
        p_next = spine_pts[min(n - 1, i + 1)]
        tang = (p_next - p_prev)
        tang = tang.normalized() if tang.length > 1e-6 else Vector((0.0, 1.0, 0.0))
        ref = Vector((0.0, 0.0, 1.0)) if abs(tang.z) < 0.85 else Vector((1.0, 0.0, 0.0))
        bx = tang.cross(ref).normalized()
        if width_axis is not None:
            projected = width_axis - tang * width_axis.dot(tang)
            if projected.length_squared > 1e-6:
                bx = projected.normalized()
        by = tang.cross(bx).normalized()

        w = widths[i]
        th = thicknesses[i]
        ring = []
        for k in range(ring_segs):
            ang = math.tau * k / ring_segs
            mod = 1.0 + ridge_amp * math.cos(3.0 * ang)
            vco = p + bx * (math.cos(ang) * w * mod) + by * (math.sin(ang) * th * mod)
            ring.append(bm.verts.new(vco))
        rings.append(ring)

    for i in range(n - 1):
        for k in range(ring_segs):
            kn = (k + 1) % ring_segs
            bm.faces.new([rings[i][k], rings[i + 1][k], rings[i + 1][kn], rings[i][kn]])

    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    return _finalize_hair_mesh(bm, name, mat)


def _build_braided_strand(
    name: str,
    spine_pts: list[Vector],
    radii: list[float],
    mat: bpy.types.Material,
    *,
    twist_turns: float = 4.5,
    lobe_depth: float = 0.24,
    ring_segs: int = 16,
) -> bpy.types.Object:
    """Build a sculpted 3-lobe braided mesh along a 3D spine curve with a bushy tapered tassel tip."""
    bm = bmesh.new()
    n = len(spine_pts)
    rings: list[list[bmesh.types.BMVert]] = []

    for i in range(n):
        t = i / max(1, n - 1)
        p = spine_pts[i]
        p_prev = spine_pts[max(0, i - 1)]
        p_next = spine_pts[min(n - 1, i + 1)]
        tang = (p_next - p_prev)
        tang = tang.normalized() if tang.length > 1e-6 else Vector((0.0, 0.0, -1.0))
        ref = Vector((1.0, 0.0, 0.0)) if abs(tang.x) < 0.85 else Vector((0.0, 1.0, 0.0))
        bx = tang.cross(ref).normalized()
        by = tang.cross(bx).normalized()

        in_tassel = t > 0.78
        lobe_amp = lobe_depth * (0.35 if in_tassel else 1.0)
        twist_phase = math.tau * twist_turns * t
        r_base = radii[i]
        ring = []
        for k in range(ring_segs):
            ang = math.tau * k / ring_segs
            braid_mod = 1.0 + lobe_amp * math.cos(3.0 * ang + twist_phase)
            flute = 1.0 + 0.07 * math.cos(9.0 * ang)
            r = r_base * braid_mod * flute
            vco = p + bx * (math.cos(ang) * r * 0.78) + by * (math.sin(ang) * r * 1.12)
            ring.append(bm.verts.new(vco))
        rings.append(ring)

    for i in range(n - 1):
        for k in range(ring_segs):
            kn = (k + 1) % ring_segs
            bm.faces.new([rings[i][k], rings[i + 1][k], rings[i + 1][kn], rings[i][kn]])

    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    return _finalize_hair_mesh(bm, name, mat)


def _build_beard_cuff(
    name: str,
    center: Vector,
    axis: Vector,
    radius: float,
    height: float,
    mat: bpy.types.Material,
) -> bpy.types.Object:
    """Build an ornate flanged runic bronze cuff wrapping cleanly around a beard braid."""
    bm = bmesh.new()
    tang = axis.normalized()
    ref = Vector((1.0, 0.0, 0.0)) if abs(tang.x) < 0.85 else Vector((0.0, 1.0, 0.0))
    bx = tang.cross(ref).normalized()
    by = tang.cross(bx).normalized()

    n_seg = 16
    z_prof = [
        (-0.50, 1.12),
        (-0.36, 1.00),
        (0.00, 1.06),
        (0.36, 1.00),
        (0.50, 1.12),
    ]
    rings: list[list[bmesh.types.BMVert]] = []
    for zf, rf in z_prof:
        c = center + tang * (zf * height)
        ring = []
        for k in range(n_seg):
            ang = math.tau * k / n_seg
            vco = c + (bx * math.cos(ang) * 0.84 + by * math.sin(ang) * 1.12) * (radius * rf)
            ring.append(bm.verts.new(vco))
        rings.append(ring)

    for i in range(len(rings) - 1):
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            bm.faces.new([rings[i][k], rings[i + 1][k], rings[i + 1][kn], rings[i][kn]])

    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    return _finalize_hair_mesh(bm, name, mat)


def _build_dwarven_scalp_cap(
    head_obj: bpy.types.Object,
    metrics: HeadMetrics,
    mat: bpy.types.Material,
) -> bpy.types.Object:
    """Full thick dwarven scalp cap built in world space around head center and locked to head_obj."""
    bm = bmesh.new()
    head_world = head_obj.matrix_world.copy()
    hc = head_world @ Vector((0.0, 0.0, metrics.center_z))
    rx, ry, rz = metrics.head_rx, metrics.head_ry, metrics.head_rz
    n_u, n_v = 48, 14
    grid: list[list[bmesh.types.BMVert]] = []
    for j in range(n_v + 1):
        v = j / n_v
        row = []
        for i in range(n_u):
            az = math.tau * i / n_u  # 0 = front (-Y), pi = back (+Y)
            front_w = math.exp(-((min(az, math.tau - az) / 0.85) ** 2))
            el_min = math.radians(-42.0 + 64.0 * front_w)
            el = math.radians(90.0) * (1.0 - v) + el_min * v
            puff = 1.015 + 0.025 * math.sin(v * math.pi) + 0.008 * math.sin(az * 7.0) * v
            x = hc.x + rx * puff * math.cos(el) * math.sin(az)
            y = hc.y + 0.003 - ry * puff * math.cos(el) * math.cos(az)
            z = hc.z + rz * (1.01 * math.sin(el) + 0.04 * max(0.0, math.sin(el)) ** 1.4)
            row.append(bm.verts.new(Vector((x, y, z))))
        grid.append(row)
    for j in range(n_v):
        for i in range(n_u):
            inext = (i + 1) % n_u
            bm.faces.new([grid[j][i], grid[j + 1][i], grid[j + 1][inext], grid[j][inext]])
    cap = _finalize_hair_mesh(bm, "Thorgrim_HairCrown", mat)
    cap.parent = head_obj
    cap.matrix_parent_inverse = head_world.inverted()
    return cap


def _world_points(objects: list[bpy.types.Object]) -> list[Vector]:
    points = []
    for obj in objects:
        transform = obj.matrix_world
        points.extend(transform @ vertex.co for vertex in obj.data.vertices)
    return points


def build_thorgrim_hair_and_beard(
    head_obj: bpy.types.Object,
    metrics: HeadMetrics,
    chest_blockers: list[bpy.types.Object],
    mats: dict[str, bpy.types.Material],
    *,
    beard_settings: dict[str, float],
    back_blockers: list[bpy.types.Object] | None = None,
) -> tuple[list[bpy.types.Object], dict[str, list[bpy.types.Object]]]:
    """Build full wild swept-back dwarven hair, bushy brows, sideburns, mustache, and 3-braid bounce beard."""
    hair_mat = mats["hair_copper"]
    bronze_mat = mats["bronze_rune"]

    head_world = head_obj.matrix_world.copy()
    hc = head_world @ Vector((0.0, 0.0, metrics.center_z))
    rx, ry, rz = metrics.head_rx, metrics.head_ry, metrics.head_rz
    len_scale = beard_settings["length_pct"] / 100.0
    vol_scale = beard_settings["volume_pct"] / 100.0

    all_objs: list[bpy.types.Object] = []
    chain_groups: dict[str, list[bpy.types.Object]] = {
        "Beard_Center": [],
        "Beard_L": [],
        "Beard_R": [],
        "Hair_Back_0": [],
        "Hair_Back_1": [],
        "Hair_Back_2": [],
        "Hair_Back_3": [],
        "Hair_Back_4": [],
    }

    # 1. Full thick dwarven scalp base (low rugged hairline — zero baldness!)
    crown = _build_dwarven_scalp_cap(head_obj, metrics, hair_mat)
    all_objs.append(crown)

    # 2. Sculpted bushy furrowed dwarven eyebrows (fierce warrior gaze!)
    for side, sign in (("L", 1.0), ("R", -1.0)):
        b_pts = []
        b_w = []
        b_t = []
        for s in range(7):
            ts = s / 6.0
            x = sign * (rx * (0.12 + 0.56 * ts))
            y = hc.y - ry * (1.03 - 0.16 * (ts ** 1.6)) - 0.008
            # Furrowed low at inner brow, rising fiercely outward
            z = hc.z + rz * (0.04 + 0.14 * ts - 0.04 * (ts ** 2))
            b_pts.append(Vector((x, y, z)))
            b_w.append(0.011 * (0.75 + 0.45 * math.sin(math.pi * ts)))
            b_t.append(0.012 * (0.8 + 0.35 * math.sin(math.pi * ts)))
        brow = _build_tapered_lock(f"Thorgrim_Brow_{side}", b_pts, b_w, b_t, hair_mat, ring_segs=8)
        brow.parent = head_obj
        brow.matrix_parent_inverse = head_world.inverted()
        all_objs.append(brow)

    # 3. Natural gravity-draped wild dwarven lion's mane (flows over skull and cascades smoothly over the fur cloak!)
    rear_points = [point for point in _world_points(back_blockers or chest_blockers) if point.y > 0]

    def _drape_back_y(x_val: float, y_base: float, z_val: float, clearance: float) -> float:
        """Keep hair cleanly outside the skull occiput and draping smoothly OVER the fur cloak & collar."""
        # Only enforce rear cloak clearance below the skull base & behind the ear line (never yank side-head hair back!)
        if z_val < hc.z - rz * 0.55 and y_base > hc.y + ry * 0.35:
            back_y = max(
                (point.y for point in rear_points if abs(point.z - z_val) < 0.065 and abs(abs(point.x) - abs(x_val)) < 0.090),
                default=0.12,
            )
            return max(y_base, back_y + clearance)
        return y_base

    # Tier A: 15 wide overlapping crown & temple ribbons embedded cleanly into the scalp (zero visible end-caps!)
    for idx in range(7, 15):
        frac = (idx / 14.0) * 2.0 - 1.0  # -1..+1
        tier_hi = idx % 2 == 1
        az = frac * math.radians(78.0)
        seed = (idx * 1.73 + 0.4)
        x0 = math.sin(az) * rx * (0.82 if tier_hi else 0.90)
        y0 = hc.y - math.cos(az) * ry * (0.72 if tier_hi else 0.84)
        z0 = hc.z + rz * ((0.62 if tier_hi else 0.38) + 0.14 * (1.0 - abs(frac)) + 0.02 * math.sin(seed * 2.1))
        crest_lift = (0.048 if tier_hi else 0.042) + 0.010 * math.sin(seed * 3.1)
        tail_drop = 0.29 + 0.09 * (0.5 + 0.5 * math.cos(seed * 2.7))
        tail_reach = ry * (1.80 if tier_hi else 1.70) + 0.04 + 0.02 * math.sin(seed * 1.9)
        pts, ws, ths = [], [], []
        n_seg = 16
        for s in range(n_seg):
            ts = s / (n_seg - 1)
            swirl = math.sin(ts * 3.4 + seed * 1.7) * 0.012 * (ts ** 1.2)
            x = x0 * (1.0 + (0.38 + 0.08 * math.sin(seed)) * (ts ** 1.15)) + (swirl if frac else 0.0)
            z = (
                z0
                + crest_lift * math.sin(math.pi * min(1.0, ts * 1.35))
                - tail_drop * (ts ** 1.55)
                + 0.007 * math.sin(ts * 3.2 + seed) * (ts ** 1.2)
            )
            y_raw = y0 + tail_reach * math.sin(ts * math.pi * 0.54) + 0.022 * (ts ** 1.8)
            y = _drape_back_y(x, y_raw, z, 0.028)
            pts.append(Vector((x, y, z)))
            root_env = 0.72 + 0.28 * math.sin(min(1.0, ts * 3.0) * math.pi * 0.5)
            tip_env = 1.0 - 0.84 * (ts ** 1.45)
            w0 = (0.042 + 0.010 * (1.0 - 0.5 * abs(frac))) * (1.06 if tier_hi else 0.96)
            t0 = 0.013 + 0.003 * (1.0 - 0.5 * abs(frac))
            ws.append(w0 * root_env * tip_env)
            ths.append(t0 * root_env * tip_env)
        for _ in range(2):
            for s in range(1, n_seg - 1):
                pts[s].y = max(pts[s].y, 0.25 * pts[s - 1].y + 0.50 * pts[s].y + 0.25 * pts[s + 1].y)
        lock = _build_tapered_lock(
            f"Thorgrim_FrontHairLock_{idx:02d}", pts, ws, ths, hair_mat, ring_segs=12, ridge_amp=0.08 if frac else 0.0,
        )
        all_objs.append(lock)
        chain_idx = min(4, int(idx * 5 / 15))
        chain_groups[f"Hair_Back_{chain_idx}"].append(lock)
        if frac:
            mirrored = _reflect_lock(lock, f"Thorgrim_FrontHairLock_{14 - idx:02d}")
            all_objs.append(mirrored)
            chain_groups[f"Hair_Back_{4 - chain_idx}"].append(mirrored)

    # Tier C: 14 side-temple swept locks (7 per side) hugging the sides of the skull & draping into the back mane!
    for k in range(7):
        tk = k / 6.0  # 0 = upper temple, 1 = lower behind-ear
        x0 = rx * (0.94 + 0.05 * math.sin(tk * math.pi))
        y0 = hc.y - ry * (0.58 - 0.52 * tk)
        z0 = hc.z + rz * (0.44 - 0.66 * tk)
        pts, ws, ths = [], [], []
        n_seg = 14
        for s in range(n_seg):
            ts = s / (n_seg - 1)
            # Hug the side of the skull smoothly (s=0..0.55), then curve gently back over the fur shoulder ruff
            x = x0 * (1.0 + 0.08 * math.sin(ts * math.pi * 0.7) + 0.18 * (ts ** 1.6))
            z = z0 + 0.012 * math.sin(ts * math.pi * 0.6) - (0.20 - 0.06 * tk) * (ts ** 1.35)
            y_raw = y0 + (ry * (1.55 - 0.45 * tk) + 0.04) * (ts ** 0.92)
            y = _drape_back_y(x, y_raw, z, 0.032)
            pts.append(Vector((x, y, z)))
            root_env = 0.70 + 0.30 * math.sin(min(1.0, ts * 3.0) * math.pi * 0.5)
            tip_env = 1.0 - 0.84 * (ts ** 1.35)
            ws.append(0.036 * root_env * tip_env)
            ths.append(0.013 * root_env * tip_env)
        for _ in range(2):
            for s in range(1, n_seg - 1):
                pts[s].y = max(pts[s].y, 0.25 * pts[s - 1].y + 0.50 * pts[s].y + 0.25 * pts[s + 1].y)
        slock = _build_tapered_lock(
            f"Thorgrim_SideHairLock_L_{k:02d}", pts, ws, ths, hair_mat, ring_segs=10, ridge_amp=0.07,
        )
        mirrored = _reflect_lock(slock, f"Thorgrim_SideHairLock_R_{k:02d}")
        all_objs.extend((slock, mirrored))
        chain_groups["Hair_Back_4"].append(slock)
        chain_groups["Hair_Back_0"].append(mirrored)

    # Tier B: 23 lush layered crown-to-back mane locks (covering the entire back dome & draping over the fur ruff!)
    for idx in range(11, 23):
        frac = (idx / 22.0) * 2.0 - 1.0
        is_outer = idx % 2 == 0
        seed = idx * 2.17 + 0.9
        az = frac * math.radians(92.0)
        x0 = math.sin(az) * rx * (0.98 if is_outer else 0.90)
        y0 = hc.y - math.cos(az) * ry * 0.20 + ry * (0.52 if is_outer else 0.44)
        z0 = hc.z + rz * ((0.90 if is_outer else 0.72) - 0.18 * abs(frac) + 0.03 * math.sin(seed * 1.8))
        len_var = 0.30 + 0.10 * (0.5 + 0.5 * math.sin(seed * 2.3)) + 0.04 * (1.0 - abs(frac))
        back_var = ry * (0.86 if is_outer else 0.76) + (0.045 if is_outer else 0.030) * (1.0 - 0.18 * abs(frac))
        pts, ws, ths = [], [], []
        n_seg = 16
        for s in range(n_seg):
            ts = s / (n_seg - 1)
            flare = 1.0 + (0.38 if is_outer else 0.24) * (ts ** 1.15)
            wave_x = math.sin(ts * 3.6 + seed) * (0.016 if is_outer else 0.010) * (ts ** 1.0)
            wave_y = math.cos(ts * 3.2 + seed * 1.3) * (0.008 if is_outer else 0.005) * (ts ** 1.1)
            x = x0 * flare + (wave_x if frac else 0.0)
            z = z0 + (0.022 if is_outer else 0.012) * math.sin(math.pi * ts * 0.65) - len_var * (ts ** 1.25)
            y_raw = y0 + back_var * math.sin(ts * math.pi * 0.56) + 0.018 * (ts ** 1.6) + wave_y
            y = _drape_back_y(x, y_raw, z, 0.030 if is_outer else 0.024)
            pts.append(Vector((x, y, z)))
            root_env = 0.45 + 0.55 * math.sin(min(1.0, ts * 3.5) * math.pi * 0.5)
            tip_env = 1.0 - 0.84 * (ts ** 1.35)
            w_base = (0.030 if is_outer else 0.034) * (0.88 + 0.18 * (0.5 + 0.5 * math.cos(seed * 1.9)))
            ws.append(w_base * root_env * tip_env)
            ths.append(0.011 * root_env * tip_env)
        for _ in range(2):
            for s in range(1, n_seg - 1):
                pts[s].y = max(pts[s].y, 0.25 * pts[s - 1].y + 0.50 * pts[s].y + 0.25 * pts[s + 1].y)
        mane_lock = _build_tapered_lock(
            f"Thorgrim_HairMane_{idx:02d}", pts, ws, ths, hair_mat, ring_segs=12, ridge_amp=0.08 if frac else 0.0,
        )
        all_objs.append(mane_lock)
        chain_idx = min(4, idx * 5 // 23)
        chain_groups[f"Hair_Back_{chain_idx}"].append(mane_lock)
        if frac:
            mirrored = _reflect_lock(mane_lock, f"Thorgrim_HairMane_{22 - idx:02d}")
            all_objs.append(mirrored)
            chain_groups[f"Hair_Back_{4 - chain_idx}"].append(mirrored)

    # Matched warrior braids drape over the rear shoulder ruff.
    hb_pts, hb_rads = [], []
    for s in range(14):
        ts = s / 13.0
        x = rx * (0.80 + 0.34 * ts) + 0.010 * math.sin(ts * 3.5)
        z = hc.z + rz * 0.26 - 0.28 * (ts ** 1.15)
        y_raw = hc.y + ry * 0.62 + (ry * 0.62 + 0.04) * math.sin(ts * math.pi * 0.55) + 0.018 * (ts ** 1.5)
        y = _drape_back_y(x, y_raw, z, 0.034)
        hb_pts.append(Vector((x, y, z)))
        hb_rads.append(0.015 * (1.0 - 0.40 * (ts ** 1.5)))
    for _ in range(2):
        for s in range(1, len(hb_pts) - 1):
            hb_pts[s].y = max(hb_pts[s].y, 0.25 * hb_pts[s - 1].y + 0.50 * hb_pts[s].y + 0.25 * hb_pts[s + 1].y)
    hair_braid = _build_braided_strand(
        "Thorgrim_HairMane_WarriorBraid_L", hb_pts, hb_rads, hair_mat, twist_turns=3.8, lobe_depth=0.22, ring_segs=12,
    )
    hb_axis = (hb_pts[9] - hb_pts[7]).normalized()
    hb_cuff = _build_beard_cuff(
        "Thorgrim_HairMane_BraidCuff_L", hb_pts[8], hb_axis, radius=hb_rads[8] * 1.28, height=0.022, mat=bronze_mat,
    )
    all_objs.extend([hair_braid, hb_cuff])
    chain_groups["Hair_Back_4"].extend([hair_braid, hb_cuff])
    braid_right = _reflect_lock(hair_braid, "Thorgrim_HairMane_WarriorBraid_R")
    cuff_right = _reflect_lock(hb_cuff, "Thorgrim_HairMane_BraidCuff_R")
    all_objs.extend([braid_right, cuff_right])
    chain_groups["Hair_Back_0"].extend([braid_right, cuff_right])

    # 4. Sleek, flat sculpted sideburns blending temples smoothly into the cheek beard
    for side, sign in (("L", 1.0), ("R", -1.0)):
        sb_pts, sb_w, sb_t = [], [], []
        for s in range(10):
            ts = s / 9.0
            x = sign * (rx * (0.99 + 0.04 * math.sin(math.pi * ts)))
            y = hc.y - ry * (0.24 + 0.54 * ts)
            z = hc.z + rz * (0.26 - 1.08 * ts)
            sb_pts.append(Vector((x, y, z)))
            env = 0.55 + 0.45 * math.sin(math.pi * ts)
            sb_w.append(0.012 * vol_scale * env)
            sb_t.append(0.015 * vol_scale * (0.75 + 0.30 * ts))
        sb = _build_tapered_lock(f"Thorgrim_Sideburn_{side}", sb_pts, sb_w, sb_t, hair_mat, ring_segs=10, ridge_amp=0.06)
        sb.parent = head_obj
        sb.matrix_parent_inverse = head_world.inverted()
        all_objs.append(sb)

    # 5. Thick sculpted dwarven mustache (snug below nose, sweeping cleanly into side braids!)
    mouth_z = hc.z - rz * 0.54
    mouth_y = hc.y - ry * 1.00
    for side, sign in (("L", 1.0), ("R", -1.0)):
        m_pts, m_rads = [], []
        for s in range(11):
            ts = s / 10.0
            x = sign * (0.005 + (rx * 1.12) * ts)
            y = mouth_y - 0.012 * math.sin(math.pi * ts) + 0.024 * (ts ** 2)
            z = mouth_z + 0.006 * math.sin(math.pi * ts * 0.6) - 0.068 * (ts ** 1.5)
            m_pts.append(Vector((x, y, z)))
            m_rads.append((0.022 * vol_scale) * (0.85 + 0.34 * math.sin(math.pi * ts)) * (1.0 - 0.42 * (ts ** 2)))
        must = _build_braided_strand(
            f"Thorgrim_Mustache_{side}", m_pts, m_rads, hair_mat,
            twist_turns=0.7, lobe_depth=0.14, ring_segs=12,
        )
        must.parent = head_obj
        must.matrix_parent_inverse = head_world.inverted()
        all_objs.append(must)

    # 6. Lush full upper beard apron (snug along jaw & chin, cleanly outside head mesh!)
    jaw_pts, jaw_rads = [], []
    for s in range(11):
        ang = math.radians(-82.0 + 164.0 * (s / 10.0))
        x = math.sin(ang) * rx * 1.15
        y = hc.y - math.cos(ang) * ry * 1.10 - 0.015
        z = hc.z - rz * (0.74 - 0.24 * (abs(ang) / math.radians(82.0)))
        jaw_pts.append(Vector((x, y, z)))
        jaw_rads.append(0.027 * vol_scale * (1.10 - 0.28 * abs(math.sin(ang))))
    cheek_beard = _build_braided_strand(
        "Thorgrim_Beard_JawBase", jaw_pts, jaw_rads, hair_mat,
        twist_turns=1.2, lobe_depth=0.14, ring_segs=12,
    )
    cheek_beard.parent = head_obj
    cheek_beard.matrix_parent_inverse = head_world.inverted()
    all_objs.append(cheek_beard)

    # 7. Three articulated braided beard chains draping naturally over the breastplate (sleek side profile!)
    chest_points = [point for point in _world_points(chest_blockers) if point.y < 0]
    chin_z = hc.z - rz * 0.76
    # Start the side braids inside the jaw apron, then separate the free strands
    # by the braid radii, including the sculpted lobes and their cuffs.
    side_root_x = max(rx * 0.78, 0.088 * vol_scale)
    braid_paths = {}
    braid_defs = (
        ("Beard_Center", 0.0, 0.34 * len_scale, 0.042 * vol_scale, 0.020, (0.66,)),
        ("Beard_L", side_root_x, 0.29 * len_scale, 0.027 * vol_scale, 0.021, (0.44, 0.70)),
        ("Beard_R", -side_root_x, 0.29 * len_scale, 0.027 * vol_scale, 0.021, (0.44, 0.70)),
    )
    for cname, x_off, drop_len, base_rad, clearance_m, cuff_fracs in braid_defs:
        n_pts = 18
        root_radius = 0.62 if x_off else 0.74
        pts, rads = [], []
        for s in range(n_pts):
            ts = s / (n_pts - 1)
            z = chin_z - drop_len * ts
            x = x_off * (1.0 + 0.34 * smootherstep(ts / 0.42) + 0.12 * ts)
            chest_y = min(
                (point.y for point in chest_points if abs(point.z - z) < 0.060 and abs(point.x - x) < 0.085),
                default=-0.22,
            )
            y_root = hc.y - ry * 1.02 - 0.008 - 0.010 * abs(x_off) / rx
            # Elliptical braid depth is ~0.78*base_rad*(1+lobe_depth) ≈ 0.97*base_rad; sit snugly ~10-12mm off chest!
            y_target = min(y_root, chest_y - base_rad * 0.98 - clearance_m)
            root_weight = (1.0 - ts) ** 4
            y = y_root * root_weight + y_target * (1.0 - root_weight)
            pts.append(Vector((x, y, z)))
            if ts < 0.76:
                r = base_rad * (1.06 - 0.16 * ts)
            elif ts < 0.86:
                r = base_rad * (0.90 + 0.20 * math.sin(math.pi * (ts - 0.76) / 0.10))
            else:
                r = base_rad * max(0.18, 1.02 * (1.0 - (ts - 0.86) / 0.14) ** 0.75)
            rads.append(r * (root_radius + (1.0 - root_radius) * smootherstep(ts / 0.38)))

        braid_paths[cname] = pts
        braid_obj = _build_braided_strand(
            f"Thorgrim_{cname}", pts, rads, hair_mat,
            twist_turns=4.5, lobe_depth=0.24, ring_segs=16,
        )
        all_objs.append(braid_obj)
        chain_groups[cname].append(braid_obj)

        for c_idx, cf in enumerate(cuff_fracs):
            si = min(n_pts - 2, max(1, round(cf * (n_pts - 1))))
            axis = (pts[si + 1] - pts[si - 1]).normalized()
            cuff = _build_beard_cuff(
                f"Thorgrim_{cname}_Cuff_{c_idx}",
                pts[si],
                axis,
                radius=rads[si] * 1.30,
                height=0.042 if cname == "Beard_Center" else 0.028,
                mat=bronze_mat,
            )
            all_objs.append(cuff)
            chain_groups[cname].append(cuff)

    def guide_depth(path: list[Vector], z: float) -> float:
        """Interpolate Y along a descending braid guide at height z."""
        offset = (len(path) - 1) * max(0.0, min(1.0, (path[0].z - z) / (path[0].z - path[-1].z)))
        index = min(len(path) - 2, int(offset))
        return path[index].lerp(path[index + 1], offset - index).y

    # Interleaved loose locks fill the silhouette behind the three foreground braids.
    # Overlapping locks share a groom and leave the lower tips deliberately irregular.
    undercoat = []
    for index in range(17):
        u = (index - 8) / 8
        seed = index * 2.39996
        pts, widths, depths = [], [], []
        # The longer locks behind the two braid seams cover the backing
        # down to the cuffs before breaking into staggered tips.
        seam_length = 0.030 * math.exp(-((abs(u) - 0.52) / 0.22) ** 2)
        fall = (0.230 + 0.078 * (1 - abs(u)) + 0.026 * math.sin(seed) + seam_length) * len_scale
        for station in range(13):
            t = station / 12
            x = u * (0.095 + 0.053 * math.sin(t * 1.8)) * vol_scale
            x += 0.014 * t * math.sin(4.6 * t + seed)
            z = chin_z + 0.024 * abs(u) - fall * t
            depth = (0.012 + 0.003 * math.cos(seed)) * vol_scale * (1.0 - 0.85 * t ** 6)
            center_y = guide_depth(braid_paths["Beard_Center"], z)
            side_y = guide_depth(braid_paths["Beard_L" if u >= 0 else "Beard_R"], z)
            guide_y = center_y + (side_y - center_y) * abs(u)
            root_blend = smootherstep(t / 0.24)
            y = guide_y + 0.026 * root_blend + 0.005 * t * math.sin(seed + t * 6)
            chest_y = min(
                (p.y for p in chest_points if abs(p.z - z) < 0.055 and abs(p.x - x) < 0.065),
                default=math.inf,
            )
            y = min(y, chest_y - depth - 0.021)
            pts.append(Vector((x, y, z)))
            widths.append((0.020 + 0.004 * math.cos(seed * 1.6)) * vol_scale * (1.0 - 0.93 * t ** 6))
            depths.append(depth)
        # Remove station-to-station depth steps while preserving clearance.
        smoothed = [p.y for p in pts]
        for j in range(1, len(pts) - 1):
            pts[j].y = min(smoothed[j], (smoothed[j - 1] + 2 * smoothed[j] + smoothed[j + 1]) / 4)
        undercoat.append(_build_tapered_lock(
            f"Thorgrim_BeardUndercoat_{index:02d}", pts, widths, depths, hair_mat,
            ring_segs=10, ridge_amp=0.13, width_axis=Vector((1, 0, 0)),
        ))
    all_objs.extend(undercoat)
    chain_groups["Beard_Undercoat"] = undercoat

    return all_objs, chain_groups


def hold_quiet_groom(
    rig: bpy.types.Object, chains: list[BuiltHairChain], ranges: list[tuple[int, int]],
) -> None:
    """Hold the hair and beard in their head-local shape during quiet poses."""
    bones = [rig.pose.bones[name] for chain in chains for name in chain.bone_names]
    scene = bpy.context.scene
    previous_frame = scene.frame_current
    rest_rotation = Quaternion()
    rest_scale = Vector((1, 1, 1))
    transition = 6
    try:
        for frame in range(scene.frame_start, scene.frame_end + 1):
            distance = min(max(start - frame, frame - end, 0) for start, end in ranges)
            if distance >= transition:
                continue
            scene.frame_set(frame)
            weight = 1.0 - smootherstep(distance / transition)
            for bone in bones:
                bone.rotation_quaternion = bone.rotation_quaternion.slerp(rest_rotation, weight)
                bone.scale = bone.scale.lerp(rest_scale, weight)
                bone.keyframe_insert(data_path="rotation_quaternion", frame=frame)
                bone.keyframe_insert(data_path="scale", frame=frame)
    finally:
        scene.frame_set(previous_frame)


def bind_thorgrim_hair_and_beard_chains(
    rig_obj: bpy.types.Object,
    chain_groups: dict[str, list[bpy.types.Object]],
    *,
    stiffness_hz: float = 2.1,
) -> list[BuiltHairChain]:
    """Bind the beard braids and back locks to spring chains."""
    specs: list[HairChainSpec] = []

    # Dense braids follow the chest with limited independent sway.
    for cname, segs, stiff_mul, limit_deg, clear_m in (
        ("Beard_Center", 4, 2.20, 22.0, 0.058),
        ("Beard_L", 4, 2.35, 22.0, 0.050),
        ("Beard_R", 4, 2.35, 22.0, 0.050),
    ):
        meshes = tuple(chain_groups.get(cname, ()))
        if not meshes:
            continue
        specs.append(HairChainSpec(
            name=cname,
            meshes=(*meshes, *chain_groups["Beard_Undercoat"]) if cname == "Beard_Center" else meshes,
            segments=segs,
            parent_bone="head",
            torso_bone="spine_02",
            stiffness_hz=stiffness_hz * stiff_mul,
            damping_ratio=0.78,
            air_drag=1.85,
            gravity_scale=1.05,
            limit_deg=limit_deg,
            outward_dir=(0.0, -1.0, 0.0),
            collider_clearance_m=clear_m,
            torso_follow=0.78,
            axial_bounce=0.10,
        ))

    # 5 independent 4-segment weighty back-hair chains draping naturally over the nape and upper cloak ruff:
    back_chain_defs = (
        ("Hair_Back_0", 0.82, (-0.30, 0.95, 0.0)),
        ("Hair_Back_1", 0.88, (-0.15, 0.99, 0.0)),
        ("Hair_Back_2", 0.78, (0.00, 1.00, 0.0)),
        ("Hair_Back_3", 0.88, (0.15, 0.99, 0.0)),
        ("Hair_Back_4", 0.82, (0.30, 0.95, 0.0)),
    )
    for cname, stiff_mul, out_dir in back_chain_defs:
        back_meshes = tuple(chain_groups.get(cname, ()))
        if not back_meshes:
            continue
        specs.append(HairChainSpec(
            name=cname,
            meshes=back_meshes,
            segments=4,
            parent_bone="head",
            torso_bone="spine_02",
            root_z_m=None,
            stiffness_hz=stiffness_hz * stiff_mul,
            damping_ratio=0.68,
            air_drag=2.20,
            gravity_scale=1.05,
            limit_deg=18.0,
            outward_dir=out_dir,
            collider_clearance_m=0.044,
            torso_follow=0.25,
            axial_bounce=0.08,
        ))
    return setup_hair_spring_chains(rig_obj, specs)
