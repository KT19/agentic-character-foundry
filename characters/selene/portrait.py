"""Selene-specific auricle placement, materials and earring construction."""
from typing import Mapping

import bpy
from mathutils import Vector

from app.engine.blender.anime_face.ear_mesh import EarShape, build_auricle
from app.engine.blender.anime_face.head_mesh import HeadMetrics
from app.engine.blender.anime_face.shading import make_cel_flat_material
from app.engine.blender.secondary_attachments import SwingAttachment, SwingContact, make_swing_attachment


def build_ears_and_earrings(
    head_obj: bpy.types.Object,
    metrics: HeadMetrics,
    params: Mapping[str, float | str],
    *,
    ear: dict[str, float],
    earring: dict[str, float],
) -> tuple[list[bpy.types.Object], list[SwingAttachment]]:
    """Fit the outer ear to the head mesh and suspend the drop from its stud."""
    ears: list[bpy.types.Object] = []
    swings: list[SwingAttachment] = []
    cz = metrics.center_z
    ear_scale = ear["size_pct"] / 100
    shape = EarShape(
        width_m=0.0148 * ear_scale,
        height_m=0.0245 * ear_scale,
        projection_m=ear["projection_mm"] / 1000 * ear_scale,
    )
    center_y = -0.004 - ear["front_offset_mm"] / 1000
    center_z = cz - 0.022 + ear["height_offset_mm"] / 1000
    drop = earring["drop_mm"] / 1000
    gem_scale = earring["size_pct"] / 100
    pin_scale = drop / 0.017

    skin_mat = make_cel_flat_material("AnimeEarSkinMat", str(params["skin_base_hex"]), emission_mix=0.30, roughness=0.65)
    gold_mat = make_cel_flat_material("SeleneGoldMat", "#E2C382", emission_mix=0.30, roughness=0.26, metallic=0.85)
    gem_mat = make_cel_flat_material("SeleneCyanGemMat", "#5AE2FF", emission_mix=1.05, roughness=0.12, metallic=0.05)

    for side_tag, sx in (("L", 1.0), ("R", -1.0)):
        ear_obj, lobe_pt = build_auricle(
            head_obj, skin_mat, side=side_tag, center_y=center_y, center_z=center_z, shape=shape,
        )
        ears.append(ear_obj)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.0026, location=lobe_pt)
        stud = bpy.context.active_object
        stud.name = f"Earring_Stud_{side_tag}"
        stud.data.materials.append(gold_mat)
        stud.parent = head_obj

        gem_pt = lobe_pt + Vector((sx * 0.0025, -0.003, -drop))
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1.0, location=gem_pt)
        gem = bpy.context.active_object
        gem.name = f"Earring_Gem_{side_tag}"
        gem.scale = Vector((0.004, 0.0035, 0.011)) * gem_scale
        bpy.ops.object.transform_apply(scale=True)
        gem.data.materials.append(gem_mat)
        gem.parent = head_obj

        bpy.ops.mesh.primitive_cylinder_add(
            vertices=8, radius=0.0009, depth=0.009 * pin_scale,
            location=lobe_pt + Vector((sx * 0.001, -0.001, -0.005 * pin_scale)),
        )
        pin = bpy.context.active_object
        pin.name = f"Earring_Pin_{side_tag}"
        pin.data.materials.append(gold_mat)
        pin.parent = head_obj
        swings.append(make_swing_attachment(
            f"Earring_Hinge_{side_tag}", (pin, gem), head_obj, head_obj.matrix_world @ lobe_pt,
            length_m=drop + 0.005, damping_ratio=0.55, limit_deg=22,
            contact=SwingContact((gem,), (head_obj, ear_obj), Vector((sx, 0, 0)), 20),
        ))

    return ears, swings
