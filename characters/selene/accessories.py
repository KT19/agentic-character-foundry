"""Surface-conforming waist belts, brooch, astrolabe ring, grimoire pouch, and astral staff."""
from __future__ import annotations

import math
from collections.abc import Callable

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree

from app.engine.blender.flexible_tether import FlexibleTether, make_flexible_tether
from app.engine.blender.layered_outfit.atlas_materials import UV_GOLD, UV_LEATHER, UV_PRIMARY_PLAIN, UV_SECONDARY_PLAIN
from app.engine.blender.layered_outfit.draped_garments import build_bvh_list, sample_radial_surface
from app.engine.blender.layered_outfit.body_shells import (
    assign_flat_uv, make_faceted_gem, make_star_emblem, sweep_tube_mesh,
)
from app.engine.blender.secondary_attachments import SwingAttachment, SwingContact, make_swing_attachment


def _build_surface_ribbon_belt(
    name: str,
    trees: list[BVHTree],
    z_fn: Callable[[float, Vector], float],
    half_h: float,
    thick: float,
    mat: bpy.types.Material,
    uv_rect: tuple[float, float, float, float],
    n_segs: int = 44,
    extra_r: float = 0.0035,
) -> tuple[bpy.types.Object, list[Vector]]:
    """Construct a closed rectangular-cross-section belt hugging the exact outer waist/skirt contour."""
    bm = bmesh.new()
    rings: list[list[bmesh.types.BMVert]] = []
    top_outer_pts: list[Vector] = []

    for i in range(n_segs):
        deg = -180.0 + (360.0 * i / n_segs)
        rad = math.radians(deg)
        out_dir = Vector((math.sin(rad), -math.cos(rad), 0.0)).normalized()
        z = z_fn(deg, out_dir)
        p_mid = sample_radial_surface(trees, (0.0, 0.0), z, deg, fallback_r=.075, radial_margin=extra_r)
        p_in = p_mid - out_dir * thick
        v_bot_out = bm.verts.new(p_mid + Vector((0.0, 0.0, -half_h)))
        v_top_out = bm.verts.new(p_mid + Vector((0.0, 0.0, half_h)))
        v_top_in = bm.verts.new(p_in + Vector((0.0, 0.0, half_h)))
        v_bot_in = bm.verts.new(p_in + Vector((0.0, 0.0, -half_h)))
        rings.append([v_bot_out, v_top_out, v_top_in, v_bot_in])
        top_outer_pts.append(p_mid + Vector((0.0, 0.0, half_h + 0.0008)))

    for i in range(n_segs):
        ra = rings[i]
        rb = rings[(i + 1) % n_segs]
        for k in range(4):
            kn = (k + 1) % 4
            bm.faces.new([ra[k], ra[kn], rb[kn], rb[k]])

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
    return obj, top_outer_pts


def _make_torus(
    name: str,
    center: tuple[float, float, float],
    major_r: float,
    minor_r: float,
    mat: bpy.types.Material,
    rot_xyz: tuple[float, float, float] = (0.0, 0.0, 0.0),
    major_seg: int = 36,
    minor_seg: int = 10,
    arc_deg: float = 360.0,
    arc_start_deg: float = 0.0,
    tube_depth_ratio: float = 1.0,
) -> bpy.types.Object:
    """Create a smooth torus/crescent tube in Blender XY plane then rotate & position."""
    bm = bmesh.new()
    closed = arc_deg >= 359.5
    u_steps = major_seg if closed else major_seg + 1
    rot = Euler(rot_xyz, "XYZ").to_matrix()
    c_vec = Vector(center)

    rings: list[list[bmesh.types.BMVert]] = []
    for i in range(u_steps):
        t = i / major_seg
        ang = math.radians(arc_start_deg + arc_deg * t)
        taper = 1.0 if closed else ((math.sin(math.pi * t) ** 0.55) * 0.85 + 0.15)
        cx_r = major_r * math.cos(ang)
        cz_r = major_r * math.sin(ang)
        ring = []
        for j in range(minor_seg):
            v = 2.0 * math.pi * j / minor_seg
            rr = major_r + minor_r * taper * math.cos(v)
            lx = rr * math.cos(ang)
            lz = rr * math.sin(ang)
            ly = minor_r * tube_depth_ratio * taper * math.sin(v)
            ring.append(bm.verts.new(c_vec + rot @ Vector((lx, ly, lz))))
        rings.append(ring)

    n_iter = major_seg if closed else u_steps - 1
    for i in range(n_iter):
        ra = rings[i]
        rb = rings[(i + 1) % len(rings)]
        for j in range(minor_seg):
            jn = (j + 1) % minor_seg
            bm.faces.new([ra[j], ra[jn], rb[jn], rb[j]])

    if not closed:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    assign_flat_uv(mesh, UV_GOLD)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def _make_box(
    name: str,
    size_xyz: tuple[float, float, float],
    mat: bpy.types.Material,
    uv_rect: tuple[float, float, float, float],
    loc: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size_xyz[0]
        v.co.y *= size_xyz[1]
        v.co.z *= size_xyz[2]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    assign_flat_uv(mesh, uv_rect)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = loc
    obj.data.materials.append(mat)
    return obj


def _build_astral_staff(
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    *,
    settings: dict[str, float],
    grip_height_m: float,
) -> list[bpy.types.Object]:
    """Build Selene's celestial staff positioned neatly beside her Right Hand (-X in Blender)."""
    wr_r = Vector(joints["wrist_R"])
    sx = wr_r.x - 0.075
    sy = wr_r.y - 0.025
    hy = 1.152
    created: list[bpy.types.Object] = []

    # Main vertical plum shaft
    created.append(
        sweep_tube_mesh(
            "Staff_Shaft",
            [Vector((sx, sy, 0.145)), Vector((sx, sy, 0.902))],
            [0.010, 0.0125],
            mats["leather"],
            UV_PRIMARY_PLAIN,
            closed=False,
            ring_segs=16,
        )
    )
    for idx, z_r in enumerate((0.16, 0.32, 0.54, 0.74, 0.88)):
        created.append(_make_torus(f"Staff_Ring_{idx}", (sx, sy, z_r), 0.0155, 0.0038, mats["gold"], rot_xyz=(math.pi / 2.0, 0.0, 0.0), major_seg=24))

    # Base finial + cyan crystal (safely above floor Z=0)
    created.append(
        sweep_tube_mesh(
            "Staff_BaseFinial",
            [Vector((sx, sy, 0.055)), Vector((sx, sy, 0.105)), Vector((sx, sy, 0.145))],
            [0.005, 0.020, 0.015],
            mats["gold"],
            UV_GOLD,
            closed=False,
            ring_segs=14,
        )
    )
    created.append(make_faceted_gem("Staff_BaseCrystal", (sx, sy, 0.068), 0.010, 0.010, 0.022, mats["crystal"]))

    # Head cradle + filigree + gem
    created.append(
        sweep_tube_mesh(
            "Staff_HeadCradle",
            [Vector((sx, sy, 0.892)), Vector((sx, sy, 0.927)), Vector((sx, sy, 0.977)), Vector((sx, sy, 1.017))],
            [0.016, 0.022, 0.014, 0.015],
            mats["gold"],
            UV_GOLD,
            closed=False,
            ring_segs=16,
        )
    )
    for side, tag in ((-1.0, "R"), (1.0, "L")):
        braid = [
            Vector((sx + side * dx, sy - 0.016, zq))
            for dx, zq in ((0.0, 0.910), (0.030, 0.950), (0.023, 0.992), (0.0, 1.020))
        ]
        created.append(sweep_tube_mesh(f"Staff_CradleFiligree_{tag}", braid, 0.0030, mats["gold"], UV_GOLD))
    created.append(make_faceted_gem("Staff_CradleGem", (sx, sy - 0.019, hy - 0.188), 0.012, 0.009, 0.025, mats["crystal"]))

    # Celestial Crescent, Halo, Orbit Rings, Core Crystal, 3 Stars & 2 Pendants
    created.append(
        _make_torus(
            "Staff_Crescent", (sx, sy, hy), 0.138, 0.012, mats["gold"],
            rot_xyz=(0.0, math.radians(-16.0), 0.0), major_seg=52, arc_deg=224.0, arc_start_deg=-109.0, tube_depth_ratio=0.48,
        )
    )
    created.append(_make_torus("Staff_Halo", (sx, sy, hy), 0.135, 0.0030, mats["gold"], rot_xyz=(0.0, 0.0, 0.0), major_seg=48))
    created.append(_make_torus("Staff_Orbit1", (sx, sy, hy), 0.120, 0.0055, mats["gold"], rot_xyz=(math.radians(68.0), math.radians(-18.0), math.radians(14.0)), major_seg=44))
    created.append(_make_torus("Staff_Orbit2", (sx, sy, hy), 0.086, 0.0038, mats["gold"], rot_xyz=(math.radians(25.0), math.radians(32.0), 0.0), major_seg=40))
    created.append(make_faceted_gem("Staff_CoreCrystal", (sx, sy, hy), 0.032, 0.025, 0.065, mats["crystal"]))

    created.append(make_star_emblem("Staff_Star_Top", (sx, sy, hy + 0.160), 0.034, 0.009, 4, 0.004, mats["gold"]))
    created.append(make_star_emblem("Staff_Star_R", (sx - 0.140, sy, hy), 0.022, 0.006, 4, 0.003, mats["gold"]))
    created.append(make_star_emblem("Staff_Star_L", (sx + 0.140, sy, hy), 0.022, 0.006, 4, 0.003, mats["gold"]))

    for side, tag in ((-1.0, "R"), (1.0, "L")):
        px = sx + side * 0.110
        created.append(
            sweep_tube_mesh(
                f"Staff_Chain_{tag}",
                [Vector((sx + side * 0.094, sy, hy - 0.082)), Vector((px, sy, hy - 0.148))],
                0.0018,
                mats["gold"],
                UV_GOLD,
            )
        )
        created.append(make_faceted_gem(f"Staff_Pendant_{tag}", (px, sy, hy - 0.168), 0.0085, 0.0085, 0.021, mats["crystal"]))

    length, head_size = settings["length_pct"] / 100, settings["head_pct"] / 100
    if length != 1 or head_size != 1:
        bpy.context.view_layer.update()
        grip = Vector((sx, sy, grip_height_m))
        length_transform = Matrix.Translation(grip) @ Matrix.Diagonal((1, 1, length, 1)) @ Matrix.Translation(-grip)
        head = Vector((sx, sy, hy))
        head_transform = Matrix.Translation(head) @ Matrix.Scale(head_size, 4) @ Matrix.Translation(-head)
        head_prefixes = ("Staff_Crescent", "Staff_Halo", "Staff_Orbit", "Staff_Core", "Staff_Star", "Staff_Chain", "Staff_Pendant")
        for obj in created:
            world = obj.matrix_world
            resize = length_transform @ head_transform if obj.name.startswith(head_prefixes) else length_transform
            obj.data.transform(world.inverted() @ resize @ world)
    return created


def build_accessories_and_staff(
    surface_objs: list[bpy.types.Object],
    collar_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    rig: bpy.types.Object,
    body: bpy.types.Object,
    bodice: bpy.types.Object,
    *,
    settings: dict[str, dict[str, float]],
    grip_height_m: float,
) -> tuple[list[bpy.types.Object], dict[str, str], list[SwingAttachment], list[FlexibleTether]]:
    """Build conforming double waist belts, brooch, astrolabe (+X), book pouch (-X), and staff (-X)."""
    trees = build_bvh_list(surface_objs)
    created: list[bpy.types.Object] = []
    bone_parents: dict[str, str] = {}
    swings: list[SwingAttachment] = []

    belt, charm, book_settings = settings["belt"], settings["waist_charm"], settings["grimoire"]
    waist_z = min(1.025, joints["spine_waist"][2] - .020) + belt["height_offset_mm"] / 1000

    # 1. Crossed Double Waist Belts hugging the outer waist/peplum contour
    belt_main, belt_top_pts = _build_surface_ribbon_belt(
        "Waist_Belt_Main",
        trees,
        lambda deg, od: waist_z + 0.006 * math.cos(math.radians(deg)),
        half_h=belt["width_mm"] / 2000,
        thick=0.0045,
        mat=mats["leather"],
        uv_rect=UV_LEATHER,
        extra_r=0.0045,
    )
    created.append(belt_main)
    bone_parents[belt_main.name] = "pelvis"

    belt_gold = sweep_tube_mesh("Waist_Belt_Gold", belt_top_pts, 0.0022, mats["gold"], UV_GOLD, closed=True)
    created.append(belt_gold)
    bone_parents[belt_gold.name] = "pelvis"

    # Diagonal draped hip belt (sloping gently down toward character's Right/+X hip where astrolabe hangs)
    belt_diag, _ = _build_surface_ribbon_belt(
        "Waist_Belt_Diagonal",
        trees,
        lambda deg, od: waist_z - 0.028 - 0.024 * od.x,
        half_h=0.009,
        thick=0.004,
        mat=mats["fabric"],
        uv_rect=UV_PRIMARY_PLAIN,
        extra_r=0.0050,
    )
    created.append(belt_diag)
    bone_parents[belt_diag.name] = "pelvis"

    # Front belt buckle star + cyan gem at deg=0 (-Y front)
    p_buckle = sample_radial_surface(trees, (0.0, 0.0), waist_z + 0.004, 0.0, fallback_r=.075, radial_margin=0.007)
    b_star = make_star_emblem("Belt_Buckle_Star", (p_buckle.x, p_buckle.y, p_buckle.z), 0.022, 0.008, 4, 0.0035, mats["gold"])
    b_gem = make_faceted_gem("Belt_Buckle_Gem", (p_buckle.x, p_buckle.y - 0.004, p_buckle.z), 0.0075, 0.0055, 0.012, mats["crystal"])
    created.extend([b_star, b_gem])
    bone_parents[b_star.name] = "pelvis"
    bone_parents[b_gem.name] = "pelvis"

    # 2. Front Throat Brooch anchored directly on Collar base front (-Y)
    col_trees = build_bvh_list([collar_obj])
    p_brooch = sample_radial_surface(col_trees, (0.0, 0.0), joints["neck"][2] - 0.022, 0.0, fallback_r=.075, radial_margin=0.005)
    c_star = make_star_emblem("Chest_Brooch_Star", (p_brooch.x, p_brooch.y - 0.003, p_brooch.z), 0.031, 0.009, 4, 0.004, mats["gold"])
    c_gem = make_faceted_gem("Chest_Brooch_Gem", (p_brooch.x, p_brooch.y - 0.008, p_brooch.z), 0.011, 0.0075, 0.019, mats["crystal"])
    created.extend([c_star, c_gem])
    bone_parents[c_star.name] = "spine_02"
    bone_parents[c_gem.name] = "spine_02"

    # 3. Front-right astrolabe charm beside the diagonal belt.
    charm_drop_m = charm["drop_mm"] / 1000
    charm_scale = charm["size_pct"] / 100
    angle = charm["angle_deg"]
    p_ast_anchor = sample_radial_surface(trees, (0.0, 0.0), waist_z - .038, angle, fallback_r=.075, radial_margin=.007)
    p_ast_c = sample_radial_surface(trees, (0.0, 0.0), p_ast_anchor.z - charm_drop_m, angle + 2, fallback_r=.075, radial_margin=.055)
    ast_rot_z = math.radians(angle + 2)
    ast_out = _make_torus("Hip_Astrolabe_Outer", tuple(p_ast_c), .032 * charm_scale, .0031 * charm_scale,
                          mats["gold"], rot_xyz=(math.radians(8), 0, ast_rot_z))
    ast_in = _make_torus("Hip_Astrolabe_Inner", tuple(p_ast_c), .019 * charm_scale, .002 * charm_scale,
                         mats["gold"], rot_xyz=(math.radians(24), math.radians(24), ast_rot_z))
    ast_gem = make_faceted_gem("Hip_Astrolabe_Gem", tuple(p_ast_c), .008 * charm_scale, .006 * charm_scale,
                               .013 * charm_scale, mats["crystal"])
    ast_outward = Vector((math.sin(ast_rot_z), -math.cos(ast_rot_z), 0))
    ast = make_swing_attachment(
        "Hip_Astrolabe_Hinge", (ast_out, ast_in, ast_gem), rig, p_ast_anchor,
        bone="pelvis", length_m=charm_drop_m + .036, damping_ratio=.59, limit_deg=13,
        center_of_mass=p_ast_c, slack_travel_m=.010,
        contact=SwingContact((ast_out, ast_in, ast_gem), (body, bodice), ast_outward, 25),
    )
    swings.append(ast)
    ast_link = make_flexible_tether(
        "Hip_Astrolabe_Cord", ast.mount, p_ast_c + Vector((0, 0, .031 * charm_scale)), ast_outward,
        slack_m=.004, radius=.00155, material=mats["gold"], uv_rect=UV_GOLD,
    )

    # 4. Front-left grimoire charm, fitted high beside the diagonal belt.
    book_angle = book_settings["angle_deg"]
    book_drop = book_settings["drop_mm"] / 1000
    book_scale = book_settings["size_pct"] / 100
    p_book_anchor = sample_radial_surface(trees, (0.0, 0.0), waist_z - .025, book_angle, fallback_r=.075, radial_margin=.009)
    p_book_c = sample_radial_surface(trees, (0.0, 0.0), p_book_anchor.z - book_drop, book_angle - 2, fallback_r=.075, radial_margin=.057)
    book_parts: list[bpy.types.Object] = [
        _make_box("Grimoire_Pages", (0.072, 0.020, 0.084), mats["fabric"], UV_SECONDARY_PLAIN),
        _make_box("Grimoire_Spine", (0.010, 0.026, 0.092), mats["leather"], UV_LEATHER, loc=(-0.034, 0.0, 0.0)),
        _make_box("Grimoire_Cover_Back", (0.080, 0.006, 0.094), mats["fabric"], UV_PRIMARY_PLAIN, loc=(0.0, 0.013, 0.0)),
        _make_box("Grimoire_Cover_Front", (0.080, 0.006, 0.094), mats["fabric"], UV_PRIMARY_PLAIN, loc=(0.0, -0.013, 0.0)),
        _make_torus("Grimoire_CompassRing", (0.0, -0.017, 0.0), 0.021, 0.0016, mats["gold"]),
        make_star_emblem("Grimoire_CompassStar", (0.0, -0.018, 0.0), 0.026, 0.006, 8, 0.0015, mats["gold"], rot_xyz=(math.pi / 2.0, 0.0, 0.0)),
        sweep_tube_mesh(
            "Grimoire_GoldFrame",
            [Vector((-0.034, -0.017, -0.041)), Vector((0.034, -0.017, -0.041)), Vector((0.034, -0.017, 0.041)), Vector((-0.034, -0.017, 0.041))],
            0.0018,
            mats["gold"],
            UV_GOLD,
            closed=True,
        ),
    ]
    # Rotate book to hang naturally outward tangent to Left Hip (-X, -Y)
    book_turn = math.radians(book_angle - 2)
    book_rot = Euler((math.radians(-6), math.radians(-8), book_turn), "XYZ").to_matrix().to_4x4()
    book_transform = Matrix.Translation(p_book_c) @ book_rot @ Matrix.Scale(book_scale, 4)
    for bp_obj in book_parts:
        bp_obj.matrix_world = book_transform @ bp_obj.matrix_world
        bpy.ops.object.select_all(action="DESELECT")
        bp_obj.select_set(True)
        bpy.context.view_layer.objects.active = bp_obj
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    book_outward = Vector((math.sin(book_turn), -math.cos(book_turn), 0))
    book = make_swing_attachment(
        "Grimoire_Hinge", book_parts, rig, p_book_anchor,
        bone="pelvis", length_m=book_drop + .028, damping_ratio=.74, limit_deg=9,
        center_of_mass=p_book_c, slack_travel_m=.008,
        contact=SwingContact(tuple(book_parts), (body, bodice), book_outward, 25),
    )
    swings.append(book)
    book_end = book_transform @ Vector((-.012, 0, .044))
    book_link = make_flexible_tether(
        "Grimoire_Strap", book.mount, book_end, book_outward,
        slack_m=.0035, radius=.00225, material=mats["leather"], uv_rect=UV_LEATHER,
    )

    # 5. Astral Staff beside Character's Left Hand (-X)
    staff_objs = _build_astral_staff(joints, mats, settings=settings["staff"], grip_height_m=grip_height_m)
    created.extend(staff_objs)

    return created, bone_parents, swings, [ast_link, book_link]
