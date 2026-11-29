"""Fit Selene's stockings, gloves, dress bodice and boots to the rig."""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from app.engine.blender.layered_outfit.atlas_materials import (
    UV_GOLD,
    UV_LEATHER,
    UV_PRIMARY_PLAIN,
    UV_SECONDARY_PLAIN,
    UV_STOCKING,
    pil_uv,
)
from app.engine.blender.layered_outfit.body_shells import (
    extract_body_shell_bm,
    finalize_shell_obj,
    make_faceted_gem,
    make_star_emblem,
    ordered_boundary_loop,
    sweep_tube_mesh,
)


def build_fitted_stockings(
    body_obj: bpy.types.Object,
    mats: dict[str, bpy.types.Material],
    *,
    top_offset_m: float,
) -> list[bpy.types.Object]:
    """Build body-derived thigh-high plum stockings + gold diamond front line + top garter rings."""
    z_bot, z_top = .165, .625 + top_offset_m
    created: list[bpy.types.Object] = []

    for side, sgn in (("L", 1.0), ("R", -1.0)):
        bm = extract_body_shell_bm(
            body_obj,
            cuts=[((0.0, 0.0, z_bot), (0.0, 0.0, 1.0)), ((0.0, 0.0, z_top), (0.0, 0.0, 1.0))],
            keep_face=lambda c, sg=sgn: (c.x >= 0.0) == (sg > 0.0) and z_bot - 1e-4 <= c.z <= z_top + 1e-4,
            offset_m=0.0026,
            axis_xy_fn=lambda c, sg=sgn: (sg * 0.064, 0.0),
        )

        # Cylindrical leg UVs mapping front (-Y) cleanly to UV_STOCKING diamond star column (u_front ~ 0.215)
        uv_layer = bm.loops.layers.uv.new("UVMap")
        uv_front = 0.215
        for face in bm.faces:
            for loop in face.loops:
                co = loop.vert.co
                v_norm = max(0.0, min(1.0, (z_top - co.z) / (z_top - z_bot)))
                # Angle around leg center relative to -Y forward
                cx_leg = sgn * 0.064
                ang = math.atan2((co.x - cx_leg) * sgn, -co.y)  # 0 at front (-Y)
                u_norm = uv_front + (ang / (2.0 * math.pi)) * 0.72
                if u_norm < 0.0:
                    u_norm += 1.0
                elif u_norm > 1.0:
                    u_norm -= 1.0
                loop[uv_layer].uv = pil_uv(u_norm, v_norm, UV_STOCKING)

        rim_pts = ordered_boundary_loop(bm, lambda p: abs(p.z - z_top) < 0.006)
        st_obj = finalize_shell_obj(f"Stocking_{side}", bm, mats["fabric"], solidify_m=0.0008)
        created.append(st_obj)

        if len(rim_pts) >= 6:
            garter_pts = [Vector((p.x, p.y, z_top - 0.001)) + Vector((p.x - sgn * 0.064, p.y, 0.0)).normalized() * 0.0014 for p in rim_pts]
            created.append(sweep_tube_mesh(f"Stocking_Garter_{side}", garter_pts, 0.0028, mats["gold"], UV_GOLD, closed=True))

    return created


def build_fitted_gloves(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    *,
    settings: dict[str, float],
) -> list[bpy.types.Object]:
    """Assign matte plum gloves to body hands/wrists and build sculpted V-notched forearm cuffs & stars."""
    if "SeleneGloveMat" not in [m.name for m in body_obj.data.materials if m]:
        body_obj.data.materials.append(mats["glove"])
    glove_idx = [m.name for m in body_obj.data.materials].index(mats["glove"].name)
    created: list[bpy.types.Object] = []
    star_size = settings["star_size_pct"] / 100

    for side, sgn in (("L", 1.0), ("R", -1.0)):
        el = Vector(joints[f"elbow_{side}"])
        wr = Vector(joints[f"wrist_{side}"])
        palm = Vector(joints[f"palm_{side}"])
        arm_dir = (wr - el).normalized()
        cuff_lo = wr - arm_dir * (settings["cuff_length_mm"] / 1000)
        cuff_hi = wr - arm_dir * 0.025  # inner seam below wrist cuff fold

        # Paint distal forearm + hand + 5 fingers cleanly on SeleneBody
        for poly in body_obj.data.polygons:
            c = poly.center
            if (c.x >= 0.0) == (sgn > 0.0) and abs(c.x) > 0.25 and (c - cuff_lo).dot(arm_dir) > 0.0:
                poly.material_index = glove_idx

        # Sculpted flared cuff band wrapping forearm from cuff_lo to cuff_hi
        bm = extract_body_shell_bm(
            body_obj,
            cuts=[
                (tuple(cuff_lo), tuple(arm_dir)),
                (tuple(cuff_hi), tuple(arm_dir)),
            ],
            keep_face=lambda c, sg=sgn, lo=cuff_lo, hi=cuff_hi, ad=arm_dir: (
                (c.x >= 0.0) == (sg > 0.0)
                and abs(c.x) > 0.25
                and (c - lo).dot(ad) >= -1e-4
                and (hi - c).dot(ad) >= -1e-4
            ),
            offset_m=0.0022,
        )
        # Flare proximal opening slightly outward + add dorsal V-peak toward elbow
        for v in bm.verts:
            along = (v.co - cuff_lo).dot(arm_dir)
            t_prox = max(0.0, min(1.0, 1.0 - along / max(1e-4, (cuff_hi - cuff_lo).dot(arm_dir))))
            center_on_axis = cuff_lo + arm_dir * along
            radial = v.co - center_on_axis
            v.co += radial.normalized() * (0.0038 * t_prox)
            # Dorsal peak on outer/top forearm (+X/+Z relative to arm)
            dorsal = max(0.0, radial.normalized().dot(Vector((0.0, -0.35, 0.94)).normalized()))
            v.co -= arm_dir * (0.014 * t_prox * (dorsal ** 1.4))

        uv_layer = bm.loops.layers.uv.new("UVMap")
        uv_gl = pil_uv(0.5, 0.5, UV_PRIMARY_PLAIN)
        for f in bm.faces:
            for lp in f.loops:
                lp[uv_layer].uv = uv_gl

        top_loop = ordered_boundary_loop(bm, lambda p, lo=cuff_lo, ad=arm_dir: (p - lo).dot(ad) < 0.018)
        cuff_obj = finalize_shell_obj(f"Glove_Cuff_{side}", bm, mats["glove"], solidify_m=0.0014)
        created.append(cuff_obj)

        if len(top_loop) >= 6:
            created.append(sweep_tube_mesh(f"Glove_GoldTrim_{side}", top_loop, 0.0022, mats["gold"], UV_GOLD, closed=True))

        # Dorsal gold star on back of glove (perpendicular to arm & forward -Y)
        hand_dir = (palm - wr).normalized()
        out_back = Vector((sgn * 0.85, -0.15, 0.50)).normalized()
        back_vec = out_back - hand_dir * out_back.dot(hand_dir)
        back_vec.normalize()
        star_pos = (wr + palm) * 0.5 + back_vec * 0.012
        # Build small star aligned with back_vec normal
        rot_q = Vector((0.0, 0.0, 1.0)).rotation_difference(back_vec).to_euler("XYZ")
        created.append(
            make_star_emblem(
                f"Glove_Star_{side}",
                (star_pos.x, star_pos.y, star_pos.z),
                .014 * star_size,
                .004 * star_size,
                8,
                0.0020,
                mats["gold"],
                rot_xyz=(rot_q.x, rot_q.y, rot_q.z),
            )
        )

    return created


def build_fitted_collar_and_shirt(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    *,
    settings: dict[str, float],
) -> tuple[list[bpy.types.Object], bpy.types.Object, bpy.types.Object]:
    """Build continuous white base-dress upper bodice covering shoulders & upper arms, plus plum choker collar."""
    neck_z = joints["neck"][2]
    waist_z = joints["spine_waist"][2] - 0.065
    z_collar_lo = neck_z - 0.024
    z_collar_hi = neck_z + settings["upper_height_mm"] / 1000
    shoulder_cover = settings["shoulder_cover_mm"] / 1000

    sh_r = Vector(joints["shoulder_R"])
    el_r = Vector(joints["elbow_R"])
    dir_r = (el_r - sh_r).normalized()
    cut_r = sh_r + dir_r * shoulder_cover

    sh_l = Vector(joints["shoulder_L"])
    el_l = Vector(joints["elbow_L"])
    dir_l = (el_l - sh_l).normalized()
    cut_l = sh_l + dir_l * shoulder_cover

    def _upper_axis(c: Vector) -> tuple[float, float]:
        if abs(c.x) > 0.125:
            sh = sh_r if c.x > 0 else sh_l
            d = dir_r if c.x > 0 else dir_l
            proj = sh + d * max(0.0, (c - sh).dot(d))
            return (proj.x, proj.y)
        return (0.0, 0.0)

    # 1. Layer 1 White Base Dress Upper (continuous across chest, back, BOTH shoulders, and upper sleeves!)
    bm_sh = extract_body_shell_bm(
        body_obj,
        cuts=[
            ((0.0, 0.0, waist_z), (0.0, 0.0, 1.0)),
            ((0.0, 0.0, z_collar_lo + 0.008), (0.0, 0.0, 1.0)),
            (tuple(cut_r), tuple(dir_r)),
            (tuple(cut_l), tuple(dir_l)),
        ],
        keep_face=lambda c: (
            waist_z - 1e-4 <= c.z <= z_collar_lo + 0.0081
            and (c.x <= 0.12 or (c - cut_r).dot(dir_r) <= 1e-4)
            and (c.x >= -0.12 or (c - cut_l).dot(dir_l) <= 1e-4)
        ),
        offset_m=0.0028,
        axis_xy_fn=_upper_axis,
    )
    uv_s = bm_sh.loops.layers.uv.new("UVMap")
    uv_val_s = pil_uv(0.5, 0.5, UV_SECONDARY_PLAIN)
    for f in bm_sh.faces:
        for lp in f.loops:
            lp[uv_s].uv = uv_val_s
    shirt_obj = finalize_shell_obj("WhiteDress_Upper", bm_sh, mats["fabric"], solidify_m=0.0012)

    # 2. Layer 3 Tall Plum Choker Collar hugging upper neck cleanly
    bm_col = extract_body_shell_bm(
        body_obj,
        cuts=[
            ((0.0, 0.0, z_collar_lo), (0.0, 0.0, 1.0)),
            ((0.0, 0.0, z_collar_hi), (0.0, 0.0, 1.0)),
        ],
        keep_face=lambda c: z_collar_lo - 1e-4 <= c.z <= z_collar_hi + 1e-4 and abs(c.x) < 0.085,
        offset_m=0.0034,
        axis_xy_fn=lambda c: (0.0, 0.0),
    )
    uv_c = bm_col.loops.layers.uv.new("UVMap")
    uv_val_c = pil_uv(0.5, 0.5, UV_PRIMARY_PLAIN)
    for f in bm_col.faces:
        for lp in f.loops:
            lp[uv_c].uv = uv_val_c

    top_loop = ordered_boundary_loop(bm_col, lambda p: abs(p.z - z_collar_hi) < 0.004)
    bot_loop = ordered_boundary_loop(bm_col, lambda p: abs(p.z - z_collar_lo) < 0.004)
    collar_obj = finalize_shell_obj("Collar", bm_col, mats["fabric"], solidify_m=0.0015)

    created = [shirt_obj, collar_obj]
    if len(top_loop) >= 6:
        pts_top = [p + Vector((p.x, p.y, 0.0)).normalized() * 0.0010 for p in top_loop]
        created.append(sweep_tube_mesh("Collar_GoldTop", pts_top, 0.0024, mats["gold"], UV_GOLD, closed=True))
    if len(bot_loop) >= 6:
        pts_bot = [p + Vector((p.x, p.y, 0.0)).normalized() * 0.0010 for p in bot_loop]
        created.append(sweep_tube_mesh("Collar_GoldBot", pts_bot, 0.0024, mats["gold"], UV_GOLD, closed=True))

    return created, collar_obj, shirt_obj


def build_fitted_corset_bodice(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    *,
    settings: dict[str, float],
) -> tuple[list[bpy.types.Object], bpy.types.Object]:
    """Build Selene's high-waisted sweetheart plum corset bodice + vertical gold boning strictly on torso."""
    waist_z = min(1.022, joints["spine_waist"][2] - 0.022)
    z_bot = waist_z - 0.022  # ends neatly right under waist belt so it never pokes through WhiteDress_Skirt!
    z_top = joints["spine_chest"][2] + .035 + settings["neckline_offset_mm"] / 1000
    arm_cut_x = 0.128  # strictly encloses torso/hips/bust and cleanly excludes A-pose arms at ALL z!

    bm = extract_body_shell_bm(
        body_obj,
        cuts=[
            ((0.0, 0.0, z_bot), (0.0, 0.0, 1.0)),
            ((0.0, 0.0, z_top), (0.0, 0.0, 1.0)),
            ((arm_cut_x, 0.0, 0.0), (1.0, 0.0, 0.0)),
            ((-arm_cut_x, 0.0, 0.0), (1.0, 0.0, 0.0)),
        ],
        keep_face=lambda c: z_bot - 1e-4 <= c.z <= z_top + 1e-4 and abs(c.x) <= arm_cut_x + 1e-4,
        offset_m=settings["shell_gap_mm"] / 1000,
        axis_xy_fn=lambda c: (0.0, 0.0),
    )

    # Gently shape top vertices into Selene's front sweetheart neckline & lower underarm arch
    for v in bm.verts:
        if v.co.z > z_top - 0.035:
            t_top = max(0.0, min(1.0, (v.co.z - (z_top - 0.035)) / 0.035))
            if v.co.y < 0.0:
                # Front: slightly lower at center V dip, subtle rise over bust peaks, lower toward underarms
                ax = abs(v.co.x)
                sweetheart = 0.012 * math.exp(-((ax - 0.048) / 0.025) ** 2) - 0.016 * math.exp(-(ax / 0.022) ** 2) - 0.022 * max(0.0, (ax - 0.075) / 0.04)
                v.co.z += t_top * sweetheart
            else:
                v.co.z -= t_top * 0.018

    uv_layer = bm.loops.layers.uv.new("UVMap")
    uv_val = pil_uv(0.5, 0.5, UV_PRIMARY_PLAIN)
    for f in bm.faces:
        for lp in f.loops:
            lp[uv_layer].uv = uv_val

    top_loop = ordered_boundary_loop(bm, lambda p: p.z > z_top - 0.030)
    bodice_obj = finalize_shell_obj("Bodice", bm, mats["fabric"], solidify_m=0.0018)
    created = [bodice_obj]

    if len(top_loop) >= 6:
        top_pts = [p + Vector((p.x, p.y, 0.0)).normalized() * 0.0012 for p in top_loop]
        created.append(sweep_tube_mesh("Corset_TopGold", top_pts, 0.0022, mats["gold"], UV_GOLD, closed=True))

    # Build 4 vertical gold corset boning tubes directly raycast onto Bodice front surface
    deps = bpy.context.evaluated_depsgraph_get()
    bod_eval = bodice_obj.evaluated_get(deps)
    for tag, sx in (("R", -1.0), ("L", 1.0)):
        for bname, x_frac in ((f"Corset_PipingIn_{tag}", 0.030), (f"Corset_PipingOut_{tag}", 0.068)):
            pts: list[Vector] = []
            for k in range(8):
                t = k / 7.0
                zq = (z_bot + 0.04) * (1.0 - t) + (z_top - 0.012) * t
                # Waist curves slightly inward around spine_waist
                waist_w = 1.0 - 0.22 * math.exp(-((zq - joints["spine_waist"][2]) / 0.065) ** 2)
                xq = sx * x_frac * waist_w
                hit, loc, nrm, _ = bod_eval.ray_cast(Vector((xq, -0.35, zq)), Vector((0.0, 1.0, 0.0)), distance=0.45)
                if hit:
                    pts.append(loc + nrm.normalized() * 0.0014)
            if len(pts) >= 4:
                created.append(sweep_tube_mesh(bname, pts, 0.0020, mats["gold"], UV_GOLD, closed=False))

    # Ensure SeleneBody has an active UVMap set to dark plum on covered core areas (never bare UV=0)
    if not body_obj.data.uv_layers:
        uv_b = body_obj.data.uv_layers.new(name="UVMap")
        uv_skin = pil_uv(0.5, 0.5, UV_PRIMARY_PLAIN)
        for poly in body_obj.data.polygons:
            for li in poly.loop_indices:
                uv_b.data[li].uv = uv_skin

    # Assign dark plum under-suit on covered torso core inside bodice + feet below ankle
    if mats["fabric"].name not in [m.name for m in body_obj.data.materials if m]:
        body_obj.data.materials.append(mats["fabric"])
    fab_idx = [m.name for m in body_obj.data.materials].index(mats["fabric"].name)
    for poly in body_obj.data.polygons:
        c = poly.center
        if (z_bot + 0.01 <= c.z <= joints["spine_waist"][2] + 0.14 and abs(c.x) < 0.11) or c.z < 0.175:
            poly.material_index = fab_idx

    return created, bodice_obj


def build_high_heel_boots(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    *,
    cuff_height_m: float,
) -> list[bpy.types.Object]:
    """Build sleek closed almond-toe high-heeled ankle boots + gold sole, heel & cuff gem around body feet."""
    created: list[bpy.types.Object] = []
    segs = 20

    # Measure leg & foot cross-section centers directly from regressed joints
    for side, sgn in (("L", 1.0), ("R", -1.0)):
        ankle = Vector(joints[f"ankle_{side}"])
        ball = Vector(joints[f"ball_{side}"])
        toe = Vector(joints[f"toe_{side}"])
        cx = ankle.x

        # Closed loft from mid-calf (z = 0.245) through heel/arch down to pointed almond toe tip
        # Each ring: (center_vec, rx, ry_back, ry_front, tilt_x)
        top_z = ankle.z + cuff_height_m
        rings_spec = [
            (Vector((cx, ankle.y, top_z)),         0.041, 0.044, 0.044, 0.0),
            (Vector((cx, ankle.y, ankle.z + 0.05)), 0.035, 0.039, 0.039, 0.0),
            (Vector((cx, ankle.y - 0.005, ankle.z - 0.01)), 0.034, 0.042, 0.046, 0.12),
            (Vector((cx, ball.y * 0.55, 0.036)),   0.035, 0.050, 0.056, 0.42),
            (Vector((cx, ball.y - 0.010, 0.024)),  0.033, 0.042, 0.046, 0.65),
            (Vector((cx, toe.y + 0.012, 0.016)),   0.023, 0.022, 0.024, 0.85),
            (Vector((cx, toe.y - 0.018, 0.012)),   0.010, 0.009, 0.009, 1.05),
        ]

        bm = bmesh.new()
        uv_layer = bm.loops.layers.uv.new("UVMap")
        uv_boot = pil_uv(0.5, 0.5, UV_LEATHER)
        rings: list[list[bmesh.types.BMVert]] = []

        for r_idx, (c_pos, rx, ry_b, ry_f, tilt_x) in enumerate(rings_spec):
            rot = Matrix.Rotation(-tilt_x, 3, "X")
            ring = []
            for k in range(segs):
                th = 2.0 * math.pi * k / segs
                lx = rx * math.sin(th)
                cy_c = math.cos(th)
                ly = -(ry_f if cy_c >= 0.0 else ry_b) * cy_c
                # Flatten sole bottom lightly where ring approaches floor
                p = c_pos + rot @ Vector((lx, ly, 0.0))
                if r_idx >= 3:
                    p.z = max(0.004, p.z)
                ring.append(bm.verts.new(p))
            rings.append(ring)

        for r_idx in range(len(rings) - 1):
            ra, rb = rings[r_idx], rings[r_idx + 1]
            for k in range(segs):
                kn = (k + 1) % segs
                bm.faces.new([ra[k], ra[kn], rb[kn], rb[k]])

        # Cap toe tip with clean center fan -> 100% closed boot toe (no peep-toe hole!)
        tip_center = bm.verts.new(Vector((cx, toe.y - 0.025, 0.011)))
        tip_ring = rings[-1]
        for k in range(segs):
            kn = (k + 1) % segs
            bm.faces.new([tip_ring[k], tip_ring[kn], tip_center])
        # Subtle downward cap at top opening just under stocking
        top_center = bm.verts.new(Vector((cx, ankle.y, top_z - 0.015)))
        for k in range(segs):
            kn = (k + 1) % segs
            bm.faces.new([rings[0][kn], rings[0][k], top_center])

        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        for f in bm.faces:
            for lp in f.loops:
                lp[uv_layer].uv = uv_boot

        boot_obj = finalize_shell_obj(f"Boot_{side}", bm, mats["leather"])
        created.append(boot_obj)

        # Top gold cuff ring (angled V-peak down the front like mage.png!)
        cuff_pts: list[Vector] = []
        for k in range(segs):
            th = 2.0 * math.pi * k / segs
            lx = 0.043 * math.sin(th)
            ly = -0.046 * math.cos(th)
            dip = -0.016 * max(0.0, math.cos(th)) ** 1.6
            cuff_pts.append(Vector((cx + lx, ankle.y + ly, top_z + 0.002 + dip)))
        created.append(sweep_tube_mesh(f"BootCuff_{side}", cuff_pts, 0.0038, mats["gold"], UV_GOLD, closed=True))

        # Front cyan diamond crystal right below V-dip
        created.append(
            make_faceted_gem(
                f"BootGem_{side}",
                (cx, ankle.y - 0.047, top_z - 0.016),
                0.0085,
                0.006,
                0.015,
                mats["crystal"],
            )
        )

        # High heel (from z = 0.000 flat sole contact up to heel counter)
        bm_heel = bmesh.new()
        uv_h = bm_heel.loops.layers.uv.new("UVMap")
        uv_g = pil_uv(0.5, 0.5, UV_GOLD)
        heel_y = ankle.y + 0.020
        heel_specs = [
            (0.000, 0.0075, 0.009),
            (0.025, 0.0095, 0.011),
            (0.058, 0.0170, 0.019),
        ]
        hrings = []
        for hz, hrx, hry in heel_specs:
            hr = []
            for k in range(12):
                a = 2.0 * math.pi * k / 12
                hr.append(bm_heel.verts.new((cx + hrx * math.cos(a), heel_y + hry * math.sin(a), hz)))
            hrings.append(hr)
        for i in range(len(hrings) - 1):
            for k in range(12):
                kn = (k + 1) % 12
                bm_heel.faces.new([hrings[i][k], hrings[i][kn], hrings[i + 1][kn], hrings[i + 1][k]])
        bm_heel.faces.new(list(reversed(hrings[0])))
        bm_heel.faces.new(hrings[-1])
        bmesh.ops.recalc_face_normals(bm_heel, faces=bm_heel.faces)
        for f in bm_heel.faces:
            for lp in f.loops:
                lp[uv_h].uv = uv_g
        created.append(finalize_shell_obj(f"BootHeel_{side}", bm_heel, mats["gold"]))

        # Continuous gold sole piping along boot underside
        sole_pts = [
            Vector((cx, toe.y - 0.021, 0.006)),
            Vector((cx - sgn * 0.018, ball.y - 0.010, 0.005)),
            Vector((cx, ankle.y + 0.010, 0.032)),
            Vector((cx + sgn * 0.018, ball.y - 0.010, 0.005)),
        ]
        created.append(sweep_tube_mesh(f"BootSoleGold_{side}", sole_pts, 0.0024, mats["gold"], UV_GOLD, closed=True))

    # Tuck SeleneBody feet strictly inside closed boot interior as extra anti-poke-through guard
    bm_b = bmesh.new()
    bm_b.from_mesh(body_obj.data)
    for v in bm_b.verts:
        if v.co.z < 0.165:
            cx_l = 0.063 if v.co.x >= 0.0 else -0.063
            v.co.x = cx_l + (v.co.x - cx_l) * 0.72
            v.co.y *= 0.80
            v.co.z = max(0.025, v.co.z + 0.008)
    bm_b.to_mesh(body_obj.data)
    bm_b.free()
    body_obj.data.update()

    return created


def apply_high_heel_rest_posture(
    body_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    heel_lift_m: float = 0.034,
) -> None:
    """Lift SeleneBody into a clean high-heel resting stance and tuck toes strictly inside boot cavity."""
    ankle_z = joints["ankle_R"][2]
    ankle_y = joints["ankle_R"][1]

    def _transform_pt(pt: Vector) -> Vector:
        x, y, z = pt.x, pt.y, pt.z
        if z >= ankle_z:
            return Vector((x, y, z + heel_lift_m))
        # Smooth plantarflexion below ankle + clean tuck into boot cavity
        cx = 0.063 if x >= 0.0 else -0.063
        z_lifted = z + heel_lift_m
        t_foot = max(0.0, min(1.0, (ankle_z - z) / max(1e-4, ankle_z)))
        forward = max(0.0, (ankle_y - y) / 0.165)
        # Toe dips smoothly toward sole (z ~ 0.012), heel stays elevated (~0.042)
        pitch_drop = 0.024 * (forward ** 1.15) * (0.45 + 0.55 * t_foot)
        z_new = max(0.010, z_lifted - pitch_drop)
        # Slightly narrow forefoot/ankle so booted foot stays inside closed leather shell
        x_new = cx + (x - cx) * (1.0 - 0.18 * t_foot)
        y_new = y * (1.0 - 0.12 * t_foot)
        return Vector((x_new, y_new, z_new))

    for v in body_obj.data.vertices:
        v.co = _transform_pt(v.co)
    body_obj.data.update()

    for jname, jco in joints.items():
        if jname.startswith(("ankle_", "ball_", "toe_")):
            pt = _transform_pt(Vector(jco))
            joints[jname] = [round(pt.x, 5), round(pt.y, 5), round(pt.z, 5)]
        else:
            joints[jname] = [jco[0], jco[1], round(jco[2] + heel_lift_m, 5)]
