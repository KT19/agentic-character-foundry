"""Fitted foundation garments and heavy multi-layered forged-iron armor & shaggy fur mantle for Thorgrim."""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from app.engine.blender.layered_outfit.atlas_materials import UV_GOLD
from app.engine.blender.layered_outfit.body_shells import (
    assign_flat_uv,
    extract_body_shell_bm,
    sweep_tube_mesh,
)


def _finalize_bm(
    bm: bmesh.types.BMesh,
    name: str,
    mat: bpy.types.Material,
    *,
    solidify_m: float = 0.0,
    solidify_offset: float = 1.0,
) -> bpy.types.Object:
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
    if solidify_m > 0.0:
        sol = obj.modifiers.new("Solidify", "SOLIDIFY")
        sol.thickness = solidify_m
        sol.offset = solidify_offset
        sol.use_even_offset = True
    return obj


def _make_box_part(
    name: str,
    center: Vector,
    size: tuple[float, float, float],
    mat: bpy.types.Material,
    *,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel_width: float = 0.005,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    if bevel_width > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel_width, segments=2, affect="EDGES")
    rot = Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation(center) @ rot, verts=bm.verts)
    return _finalize_bm(bm, name, mat)


def _make_cylinder_part(
    name: str,
    center: Vector,
    radius: float,
    depth: float,
    mat: bpy.types.Material,
    *,
    segments: int = 12,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel_width: float = 0.002,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=segments,
        radius1=radius, radius2=radius, depth=depth,
    )
    if bevel_width > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel_width, segments=2, affect="EDGES")
    rot = Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation(center) @ rot, verts=bm.verts)
    return _finalize_bm(bm, name, mat)


def build_under_garments(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
) -> tuple[list[bpy.types.Object], bpy.types.Object, bpy.types.Object]:
    """Build dark leather under-tunic and thick baggy dwarven trousers."""
    neck_z = joints["neck"][2]
    waist_z = joints["spine_waist"][2]
    hip_z = joints["hip_R"][2]
    ankle_z = joints["ankle_R"][2]
    sh_x = abs(joints["shoulder_R"][0])

    # Under-tunic covering torso AND full arms down into the forearm bracers (zero bare arm skin!)
    wrist_z = joints["wrist_R"][2]
    bm_tunic = extract_body_shell_bm(
        body_obj,
        cuts=[
            ((0.0, 0.0, neck_z + 0.012), (0.0, 0.0, 1.0)),
            ((0.0, 0.0, hip_z - 0.045), (0.0, 0.0, 1.0)),
        ],
        keep_face=lambda c: (hip_z - 0.045) <= c.z <= (neck_z + 0.012) and abs(c.x) <= sh_x + 0.055,
        offset_m=0.006,
    )
    tunic_obj = _finalize_bm(bm_tunic, "Thorgrim_UnderTunic", mats["leather_dark"], solidify_m=0.0025)

    # Full-length heavy quilted dark-leather sleeves from shoulder down into the forearm bracers
    sleeves: list[bpy.types.Object] = []
    for side, sign in (("L", 1.0), ("R", -1.0)):
        sh = Vector(joints[f"shoulder_{side}"])
        el = Vector(joints[f"elbow_{side}"])
        wr = Vector(joints[f"wrist_{side}"])
        # Build smooth tubular leather sleeve tucked cleanly into shoulder socket with extra elbow loops
        # so sharp elbow flexion in attack never exposes underlying arm skin!
        arm_pts = [
            sh + Vector((-sign * 0.018, 0.0, -0.006)),
            sh.lerp(el, 0.22),
            sh.lerp(el, 0.62),
            sh.lerp(el, 0.85),
            el,
            el.lerp(wr, 0.16),
            el.lerp(wr, 0.44),
        ]
        arm_rads = [0.066, 0.088, 0.088, 0.092, 0.095, 0.089, 0.078]
        slv = sweep_tube_mesh(
            f"Thorgrim_Sleeve_{side}", arm_pts, arm_rads, mats["leather_dark"], UV_GOLD,
            closed=False, ring_segs=16,
        )
        sleeves.append(slv)
        # Fur-lined elbow trim band just above the forearm bracer (matches thorgrim.png!)
        cuff_center = el.lerp(wr, 0.18)
        fore_dir = (wr - el).normalized()
        bx = fore_dir.cross(Vector((0.0, 1.0, 0.0))).normalized()
        by = fore_dir.cross(bx).normalized()
        cuff_pts = [
            cuff_center + (bx * math.cos(math.tau * i / 16) + by * math.sin(math.tau * i / 16)) * 0.079
            for i in range(16)
        ]
        slv_fur = sweep_tube_mesh(
            f"Thorgrim_SleeveFurCuff_{side}", cuff_pts, 0.014, mats["fur_mantle"], UV_GOLD,
            closed=True, ring_segs=8,
        )
        sleeves.append(slv_fur)
    _ = wrist_z

    knee_z = joints["knee_R"][2]
    boot_top_z = ankle_z + 0.76 * (knee_z - ankle_z)
    bm_trousers = extract_body_shell_bm(
        body_obj,
        cuts=[
            ((0.0, 0.0, waist_z + 0.018), (0.0, 0.0, 1.0)),
            ((0.0, 0.0, boot_top_z - 0.022), (0.0, 0.0, 1.0)),
        ],
        keep_face=lambda c: (boot_top_z - 0.022) <= c.z <= (waist_z + 0.018) and abs(c.x) <= sh_x + 0.03,
        offset_m=0.016,
    )
    hip_x = abs(joints["hip_R"][0])
    for v in bm_trousers.verts:
        leg_cx = math.copysign(hip_x, v.co.x)
        if boot_top_z <= v.co.z <= hip_z:
            bag = 0.014 * math.sin(math.pi * (v.co.z - boot_top_z) / max(0.05, hip_z - boot_top_z))
            radial = Vector((v.co.x - leg_cx, v.co.y, 0.0))
            if radial.length > 1e-4:
                v.co += radial.normalized() * bag
            if abs(v.co.z - knee_z) < 0.05:
                v.co.y -= 0.008
        elif v.co.z < boot_top_z:
            t_tuck = min(1.0, (boot_top_z - v.co.z) / 0.025)
            v.co.x = leg_cx + (v.co.x - leg_cx) * (1.0 - 0.22 * t_tuck)
            v.co.y = joints["ankle_R"][1] + (v.co.y - joints["ankle_R"][1]) * (1.0 - 0.22 * t_tuck)
    trousers_obj = _finalize_bm(bm_trousers, "Thorgrim_Trousers", mats["trousers"], solidify_m=0.003)

    return [tunic_obj, trousers_obj, *sleeves], tunic_obj, trousers_obj


def build_heavy_breastplate_and_belt(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
) -> tuple[list[bpy.types.Object], bpy.types.Object, float, float]:
    """Build massive forged-iron dwarven cuirass with runic bronze trim and wide utility belt."""
    neck_z = joints["neck"][2]
    chest_z = joints["spine_chest"][2]
    waist_z = joints["spine_waist"][2]
    pelvis_z = joints["pelvis"][2]
    sh_x = abs(joints["shoulder_R"][0])
    torso_max_x = sh_x * 0.84

    bm_plate = extract_body_shell_bm(
        body_obj,
        cuts=[
            ((0.0, 0.0, neck_z - 0.012), (0.0, 0.0, 1.0)),
            ((0.0, 0.0, waist_z - 0.020), (0.0, 0.0, 1.0)),
        ],
        keep_face=lambda c: (waist_z - 0.020) <= c.z <= (neck_z - 0.012) and abs(c.x) <= torso_max_x,
        offset_m=0.018,
    )
    for v in bm_plate.verts:
        t_chest = math.exp(-((v.co.z - chest_z) / 0.12) ** 2)
        if v.co.y < 0.0:
            v.co.y -= 0.018 * t_chest
        v.co.x *= 1.0 + 0.05 * t_chest
    plate_obj = _finalize_bm(bm_plate, "Thorgrim_Breastplate", mats["iron_dark"], solidify_m=0.008)

    parts: list[bpy.types.Object] = [plate_obj]

    # Embossed bronze runic bands around collar, mid-chest, and waist
    plate_verts = [v.co for v in plate_obj.data.vertices if abs(v.co.x) <= torso_max_x + 0.06]
    for tag, z_ring, r_tube in (
        ("CollarTrim", neck_z - 0.020, 0.007),
        ("ChestBand", chest_z - 0.015, 0.008),
        ("WaistTrim", waist_z - 0.014, 0.0085),
    ):
        band = [p for p in plate_verts if abs(p.z - z_ring) < 0.032]
        if not band:
            continue
        rx = max(abs(p.x) for p in band) + 0.010
        ry_f = max(-p.y for p in band) + (0.001 if tag == "CollarTrim" else 0.012)
        ry_b = max(p.y for p in band) + 0.012
        pts = []
        for i in range(32):
            ang = math.tau * i / 32
            sx = math.sin(ang)
            cy = -math.cos(ang)
            ry = ry_f if cy < 0 else ry_b
            pts.append(Vector((rx * sx, ry * cy, z_ring)))
        parts.append(sweep_tube_mesh(
            f"Thorgrim_Plate_{tag}", pts, r_tube, mats["bronze_rune"], UV_GOLD, closed=True, ring_segs=8,
        ))

    # Layered overlapping forged-iron chest chevron plates, bronze rivets, and diagonal chest harness strap
    front_pts = [p for p in plate_verts if p.y < -0.05]
    front_y_chest = min((p.y for p in front_pts if abs(p.z - chest_z) < 0.06 and abs(p.x) < 0.14), default=-0.20)
    front_y_mid = min((p.y for p in front_pts if abs(p.z - (0.5 * (chest_z + waist_z))) < 0.05 and abs(p.x) < 0.14), default=-0.19)
    for tier_idx, (t_tag, z_c, y_c, w_x, h_z) in enumerate((
        ("ChestPlateUpper", chest_z + 0.018, front_y_chest - 0.010, 0.23, 0.068),
        ("ChestPlateLower", 0.5 * (chest_z + waist_z) + 0.012, front_y_mid - 0.010, 0.20, 0.062),
    )):
        bm_cp = bmesh.new()
        cp_u, cp_v = 10, 3
        cp_grid: list[list[bmesh.types.BMVert]] = []
        for vi in range(cp_v + 1):
            tv = vi / cp_v
            row_cp = []
            for ui in range(cp_u + 1):
                tu = (ui / cp_u) * 2.0 - 1.0  # -1..+1
                x_v = tu * w_x * 0.5 * (1.0 - 0.10 * tv)
                # V-chevron dip at center + gentle wrap around chest curvature
                v_dip = -0.022 * (1.0 - abs(tu))
                z_v = z_c + h_z * (0.5 - tv) + v_dip
                y_v = y_c + 0.036 * (tu ** 2) - 0.005 * (1.0 - abs(tu))
                row_cp.append(bm_cp.verts.new(Vector((x_v, y_v, z_v))))
            cp_grid.append(row_cp)
        for vi in range(cp_v):
            for ui in range(cp_u):
                bm_cp.faces.new([cp_grid[vi][ui], cp_grid[vi + 1][ui], cp_grid[vi + 1][ui + 1], cp_grid[vi][ui + 1]])
        cp_obj = _finalize_bm(bm_cp, f"Thorgrim_Plate_{t_tag}", mats["iron_dark"], solidify_m=0.006)
        parts.append(cp_obj)
        # Bronze V-chevron bottom trim along each layered pectoral plate
        trim_pts = [
            Vector((
                ((ui / 10.0) * 2.0 - 1.0) * w_x * 0.45,
                y_c + 0.036 * (((ui / 10.0) * 2.0 - 1.0) ** 2) - 0.008 * (1.0 - abs((ui / 10.0) * 2.0 - 1.0)),
                z_c - h_z * 0.5 - 0.022 * (1.0 - abs((ui / 10.0) * 2.0 - 1.0)),
            ))
            for ui in range(11)
        ]
        parts.append(sweep_tube_mesh(
            f"Thorgrim_Plate_{t_tag}Trim", trim_pts, 0.0055, mats["bronze_rune"], UV_GOLD, closed=False, ring_segs=8,
        ))
        # Flanking forged bronze rivets on chest plates
        for sx in (-1.0, 1.0):
            rx_rv = sx * w_x * 0.36
            ry_rv = y_c + 0.036 * (0.72 ** 2) - 0.005
            parts.append(_make_cylinder_part(
                f"Thorgrim_Plate_Rivet_{tier_idx}_{'L' if sx > 0 else 'R'}",
                Vector((rx_rv, ry_rv, z_c + 0.006)), 0.006, 0.008, mats["bronze_rune"],
                segments=8, rot_euler=(math.radians(90.0), 0.0, sx * math.radians(18.0)), bevel_width=0.001,
            ))

    # Diagonal heavy forged-leather chest harness strap seated snugly against breastplate (right shoulder to left waist)
    strap_pts = []
    for s in range(10):
        ts = s / 9.0
        sx_s = -0.14 + 0.30 * ts
        sz_s = (neck_z - 0.035) * (1.0 - ts) + (waist_z + 0.010) * ts
        sy_s = front_y_chest - 0.001 + 0.042 * ((sx_s / 0.17) ** 2)
        strap_pts.append(Vector((sx_s, sy_s, sz_s)))
    parts.append(sweep_tube_mesh(
        "Thorgrim_Plate_ChestStrap", strap_pts, 0.0075, mats["leather_warm"], UV_GOLD, closed=False, ring_segs=8,
    ))

    # Wide heavy leather belt strictly fitted to torso (excludes A-pose arms!)
    belt_z = 0.5 * (waist_z + pelvis_z) + 0.014
    belt_band = [
        v.co for v in body_obj.data.vertices
        if abs(v.co.z - belt_z) < 0.040 and abs(v.co.x) <= torso_max_x
    ]
    belt_rx = (max(abs(p.x) for p in belt_band) if belt_band else 0.22) + 0.024
    belt_ry_f = (max(-p.y for p in belt_band) if belt_band else 0.17) + 0.026
    belt_ry_b = (max(p.y for p in belt_band) if belt_band else 0.17) + 0.024

    bm_belt = bmesh.new()
    n_seg = 36
    belt_h = 0.078
    rings_b: list[list[bmesh.types.BMVert]] = []
    for rz in (-belt_h * 0.5, belt_h * 0.5):
        ring = []
        for i in range(n_seg):
            ang = math.tau * i / n_seg
            sx = math.sin(ang)
            cy = -math.cos(ang)
            ry = belt_ry_f if cy < 0 else belt_ry_b
            ring.append(bm_belt.verts.new(Vector((belt_rx * sx, ry * cy, belt_z + rz))))
        rings_b.append(ring)
    for i in range(n_seg):
        inext = (i + 1) % n_seg
        bm_belt.faces.new([rings_b[0][i], rings_b[0][inext], rings_b[1][inext], rings_b[1][i]])
    belt_obj = _finalize_bm(bm_belt, "Thorgrim_Belt", mats["leather_warm"], solidify_m=0.012)
    parts.append(belt_obj)

    # Massive ornate hexagonal/diamond dwarven runic belt buckle + flanking bronze belt keepers
    buckle_pos = Vector((0.0, -(belt_ry_f + 0.018), belt_z))
    buckle = _make_box_part(
        "Thorgrim_Belt_Buckle", buckle_pos, (0.162, 0.030, 0.098), mats["bronze_rune"], bevel_width=0.010,
    )
    buckle_inner = _make_box_part(
        "Thorgrim_Belt_BuckleCore", buckle_pos + Vector((0.0, -0.011, 0.0)), (0.118, 0.016, 0.064),
        mats["iron_dark"], bevel_width=0.005,
    )
    buckle_rune = _make_box_part(
        "Thorgrim_Belt_Rune", buckle_pos + Vector((0.0, -0.018, 0.0)), (0.048, 0.010, 0.048),
        mats["bronze_rune"], rot_euler=(0.0, math.radians(45.0), 0.0), bevel_width=0.002,
    )
    buckle_glow = _make_box_part(
        "Thorgrim_Belt_RuneCenter", buckle_pos + Vector((0.0, -0.022, 0.0)), (0.022, 0.006, 0.022),
        mats["rune_glow"], rot_euler=(0.0, math.radians(45.0), 0.0), bevel_width=0.001,
    )
    parts.extend([buckle, buckle_inner, buckle_rune, buckle_glow])
    for sx, tag_k in ((-1.0, "R"), (1.0, "L")):
        keeper = _make_box_part(
            f"Thorgrim_Belt_Keeper_{tag_k}",
            Vector((sx * 0.105, -(belt_ry_f + 0.010), belt_z)),
            (0.018, 0.024, 0.090), mats["bronze_rune"],
            rot_euler=(0.0, 0.0, -sx * math.radians(18.0)), bevel_width=0.003,
        )
        parts.append(keeper)

    return parts, plate_obj, belt_rx, belt_ry_f


def build_pauldrons_and_fur_mantle(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    *,
    pauldron_scale: float = 1.0,
    fur_volume: float = 1.0,
) -> tuple[list[bpy.types.Object], dict[str, str], list[bpy.types.Object]]:
    """Build massive 3-tier forged-iron pauldrons, muscular forearm bracers, and sculpted shaggy-tuft fur mantle."""
    parts: list[bpy.types.Object] = []
    bone_parents: dict[str, str] = {}
    pauldron_shells: list[bpy.types.Object] = []

    neck_z = joints["neck"][2]

    for side, sign in (("L", 1.0), ("R", -1.0)):
        sh = Vector(joints[f"shoulder_{side}"])
        el = Vector(joints[f"elbow_{side}"])
        wr = Vector(joints[f"wrist_{side}"])

        # 1. Forged-iron shoulder gorget / yoke bridge on spine_02 connecting the breastplate into the shoulder socket
        bm_g = bmesh.new()
        g_u, g_v = 12, 6
        g_grid: list[list[bmesh.types.BMVert]] = []
        for vi in range(g_v + 1):
            tv = vi / g_v  # 0 = inner collarbone edge, 1 = outer shoulder socket edge
            gx = sign * (0.110 + (abs(sh.x) - 0.125) * tv)
            gz_top = sh.z + 0.068 - 0.014 * (tv ** 1.4)
            gy_span = 0.115 * (1.0 - 0.22 * tv)
            row_g = []
            for ui in range(g_u + 1):
                tu = ui / g_u  # 0 = front chest edge, 1 = back shoulder edge
                ang_g = math.radians(-70.0 + 140.0 * tu)
                gy = math.sin(ang_g) * gy_span
                gz = gz_top - (1.0 - math.cos(ang_g)) * 0.055
                row_g.append(bm_g.verts.new(Vector((gx, gy, gz))))
            g_grid.append(row_g)
        for vi in range(g_v):
            for ui in range(g_u):
                bm_g.faces.new([g_grid[vi][ui], g_grid[vi][ui + 1], g_grid[vi + 1][ui + 1], g_grid[vi + 1][ui]])
        gorget_obj = _finalize_bm(bm_g, f"Thorgrim_ShoulderGorget_{side}", mats["iron_dark"], solidify_m=0.008)
        for mod in gorget_obj.modifiers:
            if mod.type == "SOLIDIFY":
                mod.use_even_offset = False
        parts.append(gorget_obj)
        bone_parents[gorget_obj.name] = "spine_02"

        # 2. Snug arm-mounted forged-iron pauldron strapped directly to upper_arm (moves 1:1 with arm, zero floating gap!)
        arm_vec = el - sh
        arm_len = arm_vec.length
        arm_dir = arm_vec.normalized()
        fwd_n = Vector((0.0, -1.0, 0.0))
        fwd_n = (fwd_n - arm_dir * fwd_n.dot(arm_dir)).normalized()
        out_n = fwd_n.cross(arm_dir).normalized()
        if out_n.dot(Vector((sign, 0.0, 1.0))) < 0.0:
            out_n = -out_n

        bm = bmesh.new()
        u_segs, v_segs = 20, 12
        grid: list[list[bmesh.types.BMVert]] = []
        p_len = arm_len * 0.56 * pauldron_scale
        # Seat cleanly outside the breastplate socket (never intruding inward into chest even on cross-body smash!)
        sh_fit = sh + arm_dir * 0.034 + Vector((sign * 0.022, 0.0, 0.005))
        for vi in range(v_segs + 1):
            tv = vi / v_segs  # 0 = rounded upper deltoid dome cap, 1 = lower outer bicep rim
            center = sh_fit + arm_dir * (p_len * tv)
            cap_close = 0.62 + 0.38 * math.sin(min(1.0, tv * 1.70) * math.pi * 0.5)
            rad = (0.095 + 0.005 * math.sin(math.pi * tv)) * cap_close * pauldron_scale
            cap_shift = Vector((0.0, 0.0, 0.014 * ((1.0 - tv) ** 1.6)))
            row = []
            for ui in range(u_segs + 1):
                tu = ui / u_segs
                # Wraps -86..+98 deg snugly around outer deltoid (avoids front pectoral plate clash during smash!)
                theta = math.radians(-86.0 + 184.0 * tu)
                local_off = (out_n * math.cos(theta) + fwd_n * math.sin(theta)) * rad + cap_shift
                row.append(bm.verts.new(center + local_off))
            grid.append(row)
        for vi in range(v_segs):
            for ui in range(u_segs):
                bm.faces.new([grid[vi][ui], grid[vi][ui + 1], grid[vi + 1][ui + 1], grid[vi + 1][ui]])
        p_obj = _finalize_bm(bm, f"Thorgrim_Pauldron_{side}", mats["iron_dark"], solidify_m=0.008)
        for mod in p_obj.modifiers:
            if mod.type == "SOLIDIFY":
                mod.use_even_offset = False
        parts.append(p_obj)
        pauldron_shells.append(p_obj)
        bone_parents[p_obj.name] = f"upper_arm.{side}"

        # Embossed bronze border along the lower rim, mid-lame overlap, and upper dome crest (2-tier lamellar pauldron!)
        for tag, tv_trim, r_tube in (("LowerRim", 1.0, 0.0075), ("MidLame", 0.66, 0.0065), ("UpperRim", 0.30, 0.0062)):
            c_trim = sh_fit + arm_dir * (p_len * tv_trim)
            cap_c = 0.62 + 0.38 * math.sin(min(1.0, tv_trim * 1.70) * math.pi * 0.5)
            rad_t = (0.098 + 0.006 * math.sin(math.pi * tv_trim)) * cap_c * pauldron_scale
            shift_t = Vector((0.0, 0.0, 0.014 * ((1.0 - tv_trim) ** 1.6)))
            rim_pts = [
                c_trim + (out_n * math.cos(math.radians(-86.0 + 184.0 * u / u_segs))
                          + fwd_n * math.sin(math.radians(-86.0 + 184.0 * u / u_segs))) * rad_t + shift_t
                for u in range(u_segs + 1)
            ]
            trim_obj = sweep_tube_mesh(
                f"Thorgrim_PauldronTrim_{tag}_{side}", rim_pts, r_tube, mats["bronze_rune"], UV_GOLD,
                closed=False, ring_segs=8,
            )
            parts.append(trim_obj)
            bone_parents[trim_obj.name] = f"upper_arm.{side}"

        # Center bronze spine ridge & forged rivets running down the outer pauldron dome (matches SHOULDER ARMOR DETAIL!)
        ridge_pts = [
            sh_fit + arm_dir * (p_len * (0.12 + 0.86 * k / 7.0))
            + out_n * ((0.099 + 0.005 * math.sin(math.pi * (0.12 + 0.86 * k / 7.0)))
                       * (0.62 + 0.38 * math.sin(min(1.0, (0.12 + 0.86 * k / 7.0) * 1.70) * math.pi * 0.5)) * pauldron_scale)
            + Vector((0.0, 0.0, 0.014 * ((1.0 - (0.12 + 0.86 * k / 7.0)) ** 1.6)))
            for k in range(8)
        ]
        ridge_obj = sweep_tube_mesh(
            f"Thorgrim_PauldronRidge_{side}", ridge_pts, 0.0072, mats["bronze_rune"], UV_GOLD,
            closed=False, ring_segs=8,
        )
        parts.append(ridge_obj)
        bone_parents[ridge_obj.name] = f"upper_arm.{side}"

        for r_idx, ang_r in enumerate((-48.0, 0.0, 52.0)):
            c_rv = sh_fit + arm_dir * (p_len * 0.50)
            r_rv = 0.104 * pauldron_scale
            rv_dir = (out_n * math.cos(math.radians(ang_r)) + fwd_n * math.sin(math.radians(ang_r))).normalized()
            rv_obj = _make_cylinder_part(
                f"Thorgrim_PauldronRivet_{r_idx}_{side}", c_rv + rv_dir * r_rv, 0.0065, 0.009,
                mats["bronze_rune"], segments=8, bevel_width=0.001,
            )
            parts.append(rv_obj)
            bone_parents[rv_obj.name] = f"upper_arm.{side}"

        # Realistic dark-leather fastening strap anchoring the lower pauldron around the mid-bicep (clear of chest!)
        strap_c = sh_fit + arm_dir * (p_len * 0.92)
        strap_pts = [
            strap_c + (out_n * math.cos(math.tau * i / 16) + fwd_n * math.sin(math.tau * i / 16)) * 0.088
            for i in range(16)
        ]
        strap_obj = sweep_tube_mesh(
            f"Thorgrim_PauldronStrap_{side}", strap_pts, 0.007, mats["leather_warm"], UV_GOLD,
            closed=True, ring_segs=8,
        )
        parts.append(strap_obj)
        bone_parents[strap_obj.name] = f"upper_arm.{side}"

        # Ornate bronze runic roundel clasp seated cleanly on outer collarbone framing the braids
        clasp_pos = sh + Vector((-sign * 0.044, -0.104, 0.056))
        clasp = _make_cylinder_part(
            f"Thorgrim_ShoulderClasp_{side}", clasp_pos, 0.038 * pauldron_scale, 0.018,
            mats["bronze_rune"], segments=14, rot_euler=(math.radians(78.0), 0.0, sign * math.radians(-22.0)),
        )
        clasp_rune = _make_box_part(
            f"Thorgrim_ShoulderClaspRune_{side}", clasp_pos + Vector((0.0, -0.010, 0.002)),
            (0.022, 0.008, 0.022), mats["rune_glow"],
            rot_euler=(0.0, math.radians(45.0), 0.0), bevel_width=0.002,
        )
        parts.extend([clasp, clasp_rune])
        bone_parents[clasp.name] = "spine_02"
        bone_parents[clasp_rune.name] = "spine_02"

        # Massive armored forearm bracer fitted snugly around thickened muscular forearm
        fore_axis = wr - el
        fore_len = fore_axis.length
        fore_dir = fore_axis.normalized()
        ref = Vector((0.0, 1.0, 0.0))
        bx = fore_dir.cross(ref).normalized()
        by = fore_dir.cross(bx).normalized()

        bm_br = bmesh.new()
        n_rings, n_ang = 8, 16
        br_rings: list[list[bmesh.types.BMVert]] = []
        for ri in range(n_rings):
            t = 0.20 + 0.74 * (ri / (n_rings - 1))
            center = el + fore_dir * (fore_len * t)
            rad = 0.072 * (1.0 - 0.18 * t)
            ring = []
            for ai in range(n_ang):
                ang = math.tau * ai / n_ang
                ring.append(bm_br.verts.new(center + (bx * math.cos(ang) + by * math.sin(ang)) * rad))
            br_rings.append(ring)
        for ri in range(n_rings - 1):
            for ai in range(n_ang):
                an = (ai + 1) % n_ang
                bm_br.faces.new([br_rings[ri][ai], br_rings[ri][an], br_rings[ri + 1][an], br_rings[ri + 1][ai]])
        bracer = _finalize_bm(bm_br, f"Thorgrim_Bracer_{side}", mats["iron_dark"], solidify_m=0.008)
        parts.append(bracer)
        bone_parents[bracer.name] = f"forearm.{side}"

        for tag, t_ring in (("Upper", 0.22), ("Mid", 0.56), ("Lower", 0.92)):
            center = el + fore_dir * (fore_len * t_ring)
            rad = 0.077 * (1.0 - 0.18 * t_ring)
            cuff_pts = [
                center + (bx * math.cos(math.tau * ai / 16) + by * math.sin(math.tau * ai / 16)) * rad
                for ai in range(16)
            ]
            cuff = sweep_tube_mesh(
                f"Thorgrim_BracerTrim_{tag}_{side}", cuff_pts, 0.008, mats["bronze_rune"], UV_GOLD,
                closed=True, ring_segs=8,
            )
            parts.append(cuff)
            bone_parents[cuff.name] = f"forearm.{side}"

    _ = (neck_z, fur_volume)
    return parts, bone_parents, pauldron_shells


def build_heavy_boots(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
) -> tuple[list[bpy.types.Object], dict[str, str]]:
    """Build massive masculine iron-clad dwarven pillar boots, shin greaves, thigh cuisses, and knee guards."""
    parts: list[bpy.types.Object] = []
    bone_parents: dict[str, str] = {}

    for side, sign in (("L", 1.0), ("R", -1.0)):
        hip = Vector(joints[f"hip_{side}"])
        ankle = Vector(joints[f"ankle_{side}"])
        toe = Vector(joints[f"toe_{side}"])
        knee = Vector(joints[f"knee_{side}"])
        boot_top_z = ankle.z + 0.78 * (knee.z - ankle.z)

        # 1. Massive flared dwarven armored boot shaft starting ABOVE the ankle pivot (inside BootSabaton top)
        #    so deep shin lunges NEVER drive the shin cylinder below BootSole / ground!
        shin_pts = [
            Vector((ankle.x, ankle.y + 0.004, ankle.z + 0.024)),
            Vector((ankle.x, ankle.y + 0.005, ankle.z + 0.38 * (boot_top_z - ankle.z))),
            Vector((ankle.x, ankle.y + 0.006, ankle.z + 0.72 * (boot_top_z - ankle.z))),
            Vector((ankle.x, ankle.y + 0.006, boot_top_z)),
        ]
        shin_rads = [0.086, 0.092, 0.097, 0.102]
        boot_shaft = sweep_tube_mesh(
            f"Thorgrim_Boot_{side}", shin_pts, shin_rads, mats["iron_dark"], UV_GOLD,
            closed=False, ring_segs=16,
        )
        parts.append(boot_shaft)
        bone_parents[boot_shaft.name] = f"shin.{side}"

        # Embossed bronze cuff rings + 2 heavy leather buckled boot straps around the pillar boot
        for tag, z_ring, y_ring, r_ring, r_tub, m_key in (
            ("TopBand", boot_top_z - 0.008, ankle.y + 0.006, 0.104, 0.008, "bronze_rune"),
            ("UpperStrap", ankle.z + 0.68 * (boot_top_z - ankle.z), ankle.y + 0.006, 0.100, 0.008, "leather_warm"),
            ("MidBand", ankle.z + 0.44 * (boot_top_z - ankle.z), ankle.y + 0.005, 0.095, 0.0078, "bronze_rune"),
            ("LowerStrap", ankle.z + 0.25 * (boot_top_z - ankle.z), ankle.y + 0.005, 0.091, 0.008, "leather_warm"),
        ):
            ring_pts = [
                Vector((ankle.x + math.cos(math.tau * i / 16) * r_ring,
                        y_ring + math.sin(math.tau * i / 16) * r_ring, z_ring))
                for i in range(16)
            ]
            band = sweep_tube_mesh(
                f"Thorgrim_Boot{tag}_{side}", ring_pts, r_tub, mats[m_key], UV_GOLD,
                closed=True, ring_segs=8,
            )
            parts.append(band)
            bone_parents[band.name] = f"shin.{side}"

        # Outer-side forged bronze strap buckles on each leather boot strap (adds instant dwarven boot weight!)
        for b_tag, z_bk, r_bk in (
            ("Upper", ankle.z + 0.68 * (boot_top_z - ankle.z), 0.108),
            ("Lower", ankle.z + 0.25 * (boot_top_z - ankle.z), 0.098),
        ):
            bk = _make_box_part(
                f"Thorgrim_BootBuckle_{b_tag}_{side}",
                Vector((ankle.x + sign * r_bk, ankle.y - 0.012, z_bk)),
                (0.014, 0.032, 0.026), mats["bronze_rune"], bevel_width=0.003,
            )
            parts.append(bk)
            bone_parents[bk.name] = f"shin.{side}"

        # 2. Chunky armored steel sabaton foot shell + cleated/lugged heavy tread sole + instep armor + riveted toe cap
        sole_y_mid = 0.5 * (ankle.y + toe.y) - 0.012
        sole_len = abs(ankle.y - toe.y) + 0.110
        sole_obj = _make_box_part(
            f"Thorgrim_BootSole_{side}",
            Vector((ankle.x, sole_y_mid, 0.021)),
            (0.156, sole_len, 0.042),
            mats["leather_dark"],
            bevel_width=0.007,
        )
        sabaton = _make_box_part(
            f"Thorgrim_BootSabaton_{side}",
            Vector((ankle.x, sole_y_mid + 0.004, 0.075)),
            (0.146, sole_len * 0.96, 0.096),
            mats["iron_dark"],
            bevel_width=0.020,
        )
        # Overlapping beveled steel instep bridge plate + bronze crest over the top of the foot
        instep = _make_box_part(
            f"Thorgrim_BootInstep_{side}",
            Vector((ankle.x, sole_y_mid - 0.014, 0.106)),
            (0.132, 0.076, 0.046),
            mats["iron_dark"],
            rot_euler=(math.radians(22.0), 0.0, 0.0),
            bevel_width=0.010,
        )
        instep_trim = _make_box_part(
            f"Thorgrim_BootInstepTrim_{side}",
            Vector((ankle.x, sole_y_mid - 0.022, 0.118)),
            (0.024, 0.068, 0.014),
            mats["bronze_rune"],
            rot_euler=(math.radians(22.0), 0.0, 0.0),
            bevel_width=0.003,
        )
        toe_cap = _make_box_part(
            f"Thorgrim_BootToeCap_{side}",
            Vector((ankle.x, toe.y - 0.030, 0.064)),
            (0.136, 0.068, 0.068),
            mats["bronze_rune"],
            bevel_width=0.015,
        )
        toe_plate = _make_box_part(
            f"Thorgrim_BootToePlate_{side}",
            Vector((ankle.x, toe.y - 0.036, 0.070)),
            (0.096, 0.052, 0.050),
            mats["iron_dark"],
            bevel_width=0.010,
        )
        parts.extend([sole_obj, sabaton, instep, instep_trim, toe_cap, toe_plate])
        for fp in (sole_obj, sabaton, instep, instep_trim, toe_cap, toe_plate):
            bone_parents[fp.name] = f"foot.{side}"

        # Heavy forged iron/leather tread cleats along the sole perimeter (flush at z=0.002..0.034 -> zero ground dip!)
        for lug_i, ly_off in enumerate((-0.42, -0.14, 0.14, 0.42)):
            for sx_l, ltag in ((-1.0, "In"), (1.0, "Out")):
                # Keep inner lugs flush within 0.156m sole width so L/R clearance stays >= 44mm!
                lug = _make_box_part(
                    f"Thorgrim_BootLug_{lug_i}_{ltag}_{side}",
                    Vector((ankle.x + sx_l * 0.066, sole_y_mid + ly_off * sole_len, 0.017)),
                    (0.024, 0.032, 0.030),
                    mats["iron_dark"],
                    bevel_width=0.004,
                )
                parts.append(lug)
                bone_parents[lug.name] = f"foot.{side}"

        # 3. Layered forged-iron front shin greave with bold bronze V-chevron border + center ridge + knee cop
        greave_z = 0.5 * (ankle.z + 0.024 + boot_top_z) + 0.006
        greave_h = (boot_top_z - (ankle.z + 0.024)) * 0.90
        greave = _make_box_part(
            f"Thorgrim_BootGreave_{side}",
            Vector((ankle.x, ankle.y - 0.095, greave_z)),
            (0.114, 0.030, greave_h),
            mats["iron_dark"],
            bevel_width=0.008,
        )
        greave_ridge = _make_box_part(
            f"Thorgrim_BootGreaveRidge_{side}",
            Vector((ankle.x, ankle.y - 0.110, greave_z + 0.002)),
            (0.022, 0.012, greave_h * 0.92),
            mats["bronze_rune"],
            bevel_width=0.003,
        )
        # Bronze V-chevron border framing the top of the heavy shin greave (matches thorgrim.png!)
        chev_pts = [
            Vector((ankle.x - 0.056, ankle.y - 0.104, boot_top_z - 0.014)),
            Vector((ankle.x, ankle.y - 0.115, boot_top_z + 0.010)),
            Vector((ankle.x + 0.056, ankle.y - 0.104, boot_top_z - 0.014)),
        ]
        greave_chev = sweep_tube_mesh(
            f"Thorgrim_BootGreaveChevron_{side}", chev_pts, 0.0075, mats["bronze_rune"], UV_GOLD,
            closed=False, ring_segs=8,
        )
        knee_guard = _make_box_part(
            f"Thorgrim_KneeGuard_{side}",
            Vector((knee.x, knee.y - 0.088, knee.z + 0.004)),
            (0.118, 0.036, 0.096),
            mats["iron_dark"],
            rot_euler=(math.radians(-7.0), 0.0, 0.0),
            bevel_width=0.012,
        )
        knee_trim = _make_box_part(
            f"Thorgrim_KneeTrim_{side}",
            Vector((knee.x, knee.y - 0.106, knee.z + 0.005)),
            (0.072, 0.014, 0.062),
            mats["bronze_rune"],
            rot_euler=(math.radians(-7.0), 0.0, 0.0),
            bevel_width=0.004,
        )
        parts.extend([greave, greave_ridge, greave_chev, knee_guard, knee_trim])
        for sp in (greave, greave_ridge, greave_chev, knee_guard, knee_trim):
            bone_parents[sp.name] = f"shin.{side}"

        # 4. Contoured front-outer forged-iron & dark-leather thigh cuisse plate with bronze lower border
        bm_th = bmesh.new()
        th_u, th_v = 12, 6
        th_grid: list[list[bmesh.types.BMVert]] = []
        z_th_hi = hip.z - 0.045
        z_th_lo = knee.z + 0.055
        for vi in range(th_v + 1):
            tv = vi / th_v
            zc = z_th_hi * (1.0 - tv) + z_th_lo * tv
            xc = hip.x * (1.0 - tv) + knee.x * tv
            yc = hip.y * (1.0 - tv) + knee.y * tv
            rx_th = 0.114 - 0.010 * tv
            ry_th = 0.118 - 0.010 * tv
            row_th = []
            for ui in range(th_u + 1):
                deg = (-18.0 + 138.0 * (ui / th_u)) if side == "L" else (-120.0 + 138.0 * (ui / th_u))
                rad = math.radians(deg)
                row_th.append(bm_th.verts.new(Vector((xc + math.sin(rad) * rx_th, yc - math.cos(rad) * ry_th, zc))))
            th_grid.append(row_th)
        for vi in range(th_v):
            for ui in range(th_u):
                if side == "L":
                    bm_th.faces.new([th_grid[vi][ui], th_grid[vi + 1][ui], th_grid[vi + 1][ui + 1], th_grid[vi][ui + 1]])
                else:
                    bm_th.faces.new([th_grid[vi][ui], th_grid[vi][ui + 1], th_grid[vi + 1][ui + 1], th_grid[vi + 1][ui]])
        thigh_armor = _finalize_bm(bm_th, f"Thorgrim_ThighArmor_{side}", mats["iron_dark"], solidify_m=0.006)
        parts.append(thigh_armor)
        bone_parents[thigh_armor.name] = f"thigh.{side}"

        # Bronze lower rim trim on thigh cuisse (gives clear armored break between thigh cuisse and knee cop!)
        th_trim_pts = [
            Vector((
                knee.x + math.sin(math.radians((-18.0 + 138.0 * (ui / th_u)) if side == "L" else (-120.0 + 138.0 * (ui / th_u)))) * 0.102,
                knee.y - math.cos(math.radians((-18.0 + 138.0 * (ui / th_u)) if side == "L" else (-120.0 + 138.0 * (ui / th_u)))) * 0.106,
                z_th_lo,
            ))
            for ui in range(th_u + 1)
        ]
        th_trim = sweep_tube_mesh(
            f"Thorgrim_ThighArmorTrim_{side}", th_trim_pts, 0.0065, mats["bronze_rune"], UV_GOLD,
            closed=False, ring_segs=8,
        )
        parts.append(th_trim)
        bone_parents[th_trim.name] = f"thigh.{side}"

    # Tuck bare lower-shin/foot vertices of body_obj cleanly inside the rigid armored boots so heels never poke out
    boot_cut_z = joints["ankle_L"][2] + 0.75 * (joints["knee_L"][2] - joints["ankle_L"][2])
    for v in body_obj.data.vertices:
        if v.co.z < boot_cut_z:
            s_x = joints["ankle_L"][0] if v.co.x >= 0.0 else joints["ankle_R"][0]
            s_y = joints["ankle_L"][1]
            t_tuck = min(1.0, max(0.0, (boot_cut_z - v.co.z) / 0.045))
            scale_xy = 1.0 - 0.34 * t_tuck
            v.co.x = s_x + (v.co.x - s_x) * scale_xy
            v.co.y = s_y + (v.co.y - s_y) * scale_xy
            if v.co.z < 0.032:
                v.co.z = 0.032 + 0.35 * v.co.z
    body_obj.data.update()
    return parts, bone_parents


def build_armored_gauntlets(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
) -> tuple[list[bpy.types.Object], dict[str, str]]:
    """Build thick heavy dark-leather blacksmith gloves and bronze knuckle plates covering the hands."""
    parts: list[bpy.types.Object] = []
    bone_parents: dict[str, str] = {}

    for side, sign in (("L", 1.0), ("R", -1.0)):
        el = Vector(joints[f"elbow_{side}"])
        wr = Vector(joints[f"wrist_{side}"])
        palm = Vector(joints[f"palm_{side}"])
        fore_dir = (wr - el).normalized()
        cut_pt = wr - fore_dir * 0.025

        # Supple heavy dark-leather forge glove shell (3.5mm thickness so fingers wrap weapon shafts cleanly!)
        bm_glove = extract_body_shell_bm(
            body_obj,
            cuts=[(tuple(cut_pt), tuple(fore_dir))],
            keep_face=lambda c, pt=cut_pt, d=fore_dir, s=sign: (c - pt).dot(d) >= -0.005 and c.x * s > 0.15,
            offset_m=0.0035,
        )
        glove_obj = _finalize_bm(bm_glove, f"Thorgrim_Gauntlet_{side}", mats["leather_dark"])
        parts.append(glove_obj)

        # Heavy beveled bronze knuckle-guard plate seated flush on the dorsal back of the leather glove
        hand_dir = (palm - wr).normalized()
        glove_patch = [v for v in glove_obj.data.vertices if (v.co - palm).length < 0.036]
        if glove_patch:
            dorsal_dir = Vector((sign * 0.55, 0.20, 0.80)).normalized()
            dorsal_v = max(glove_patch, key=lambda v: (v.co - palm).dot(dorsal_dir))
            dorsal_n = dorsal_v.normal.normalized() if dorsal_v.normal.length > 1e-4 else dorsal_dir
            knuckle_pos = dorsal_v.co + dorsal_n * 0.004
        else:
            dorsal_n = Vector((sign * 0.55, 0.20, 0.80)).normalized()
            knuckle_pos = palm + dorsal_n * 0.016
        roll_y = math.atan2(-dorsal_n.x, max(1e-4, dorsal_n.z))
        knuckle = _make_box_part(
            f"Thorgrim_KnuckleGuard_{side}",
            knuckle_pos,
            (0.048, 0.052, 0.012),
            mats["bronze_rune"],
            rot_euler=(0.0, -roll_y, 0.0),
            bevel_width=0.003,
        )
        parts.append(knuckle)
        bone_parents[knuckle.name] = f"hand.{side}"
        _ = hand_dir

    return parts, bone_parents
