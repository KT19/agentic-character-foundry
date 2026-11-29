"""Contact relationships and rest-pose audit for Selene's assembly."""
from __future__ import annotations

import bpy

from app.engine.blender.assembly_inspection import register_physics_checks
from app.engine.blender.layered_outfit.rig_and_qa import count_deep_penetrations


def register_selene_checks(
    rig: bpy.types.Object,
    layers: dict[int, list[bpy.types.Object]],
    *,
    body: bpy.types.Object,
    lower_body: bpy.types.Object,
    boots: list[bpy.types.Object],
    upper: bpy.types.Object,
    bodice: bpy.types.Object,
    collar: bpy.types.Object,
    sleeves: list[bpy.types.Object],
    gloves: list[bpy.types.Object],
    hair: list[bpy.types.Object],
    head: bpy.types.Object,
    prop: list[bpy.types.Object],
    lace: list[bpy.types.Object],
    ears: list[bpy.types.Object],
    earring_pendants: list[bpy.types.Object],
    waist_pendants: list[bpy.types.Object],
    waist_links: list[bpy.types.Object],
) -> None:
    """Record the part pairs and panel surfaces to inspect in the saved Blend."""
    skirts = layers[1] + layers[2] + layers[3]
    cravat, cape = layers[4], layers[5]
    boot_shells = [obj for obj in boots if obj.name.startswith("Boot_")]
    glove_shells = [obj for obj in gloves if obj.name.startswith("Glove_Cuff_")]
    long_hair = [obj for obj in hair if obj.name.startswith(("Back", "SideLock_", "TempleBridge_", "SideBraid_"))]
    checks = {
        "skirt/lower_body": (layers[1], [lower_body, *boot_shells]),
        "skirts/body": (skirts, [body]),
        "overdress/base_skirt": (layers[2] + layers[3], layers[1]),
        "overdress/side_and_tail": (layers[2], layers[3]),
        "cravat/chest": (cravat, [lower_body, upper, bodice, collar]),
        "cravat/mantle": (cravat, cape),
        "cape/shoulders": (cape, [upper, *sleeves]),
        "sleeves/body": (sleeves, [body]),
        "lace/arm": (lace, [body, *glove_shells]),
        "earrings/head": (earring_pendants, [head, *ears]),
        "earrings/hair": (earring_pendants, [obj for obj in hair if obj.name.startswith(("SideLock_", "TempleBridge_"))]),
        "waist_pendants/outfit": (waist_pendants, [body, bodice, *skirts]),
        "waist_links/body": (waist_links, [body]),
        "hair/cape": (long_hair, cape),
        "hair/upper_body": (long_hair, [body, upper, bodice, collar, *sleeves]),
        "hair/head": (long_hair, [head]),
        "hands/skirt": (glove_shells, skirts),
        "prop/outfit": (prop, [*skirts, *cravat, *cape, *sleeves, *lace, *waist_pendants, upper, bodice]),
        "prop/head": (prop, [head]),
        "prop/legs": (prop, [lower_body, *boot_shells]),
    }
    register_physics_checks(
        rig, checks, [*skirts, *cravat, *cape, *sleeves, *lace],
        material_regions={"hands/skirt": (body, body.data.materials["SeleneGloveMat"])},
    )


def audit_layer_penetrations(
    body_obj: bpy.types.Object,
    stockings: list[bpy.types.Object],
    sleeves: list[bpy.types.Object],
    skirts_and_tails: list[bpy.types.Object],
    capelets: list[bpy.types.Object],
    hair_objs: list[bpy.types.Object],
    bodice_obj: bpy.types.Object,
) -> dict[str, dict[str, int]]:
    """Audit post-assembly clearance across clothing and hair layers."""
    inner_skirts = [o for o in skirts_and_tails if o.name.startswith(("WhiteDress_Skirt", "Skirt_InnerPleated", "Skirt_InnerRuffle"))]
    outer_skirts = [o for o in skirts_and_tails if o.name.startswith(("PurpleDress_Side", "PurpleDress_BackTail", "Skirt_CoatTail", "Skirt_BackTail", "Skirt_Peplum"))]
    return {
        "stockings_vs_body": count_deep_penetrations(stockings, [body_obj], depth_threshold=0.0015),
        "sleeves_vs_body": count_deep_penetrations(sleeves, [body_obj], depth_threshold=0.0015),
        "capelets_vs_body_and_bodice": count_deep_penetrations(capelets, [body_obj, bodice_obj, *sleeves], depth_threshold=0.0020),
        "skirts_vs_body": count_deep_penetrations(skirts_and_tails, [body_obj], depth_threshold=0.0020),
        "outer_skirts_vs_inner_skirts": count_deep_penetrations(outer_skirts, inner_skirts, depth_threshold=0.0020),
        "hair_vs_capelet_and_body": count_deep_penetrations(
            [o for o in hair_objs if "Back" in o.name or "SideLock" in o.name or "Temple" in o.name],
            [body_obj, bodice_obj, *capelets, *sleeves],
            depth_threshold=0.0020,
            z_max_filter=1.42,
        ),
    }
