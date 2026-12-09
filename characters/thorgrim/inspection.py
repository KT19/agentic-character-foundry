"""Contact relationships and rest-pose penetration audit for Thorgrim Ironhart."""
from __future__ import annotations

from itertools import combinations

import bpy

from app.engine.blender.assembly_inspection import register_physics_checks
from app.engine.blender.layered_outfit.rig_and_qa import count_deep_penetrations


def register_thorgrim_checks(
    rig: bpy.types.Object,
    cloth_layers: dict[int, list[bpy.types.Object]],
    *,
    body: bpy.types.Object,
    lower_body: bpy.types.Object,
    trousers: bpy.types.Object,
    breastplate: bpy.types.Object,
    tassets: list[bpy.types.Object],
    pauldrons: list[bpy.types.Object],
    boots: list[bpy.types.Object],
    beard_groups: dict[str, list[bpy.types.Object]],
    beard_undercoat: list[bpy.types.Object],
    hair_meshes: list[bpy.types.Object],
    head: bpy.types.Object,
    lantern_meshes: list[bpy.types.Object],
    belt_accessories: list[bpy.types.Object],
    chest_all: list[bpy.types.Object] | None = None,
    hammer_meshes: list[bpy.types.Object],
) -> None:
    """Record mesh pairs and cloth panels to inspect across every frame of the saved Blend."""
    tabards = cloth_layers.get(1, [])
    fur_cloak = cloth_layers.get(2, [])
    thigh_armor = [obj for obj in boots if obj.name.startswith("Thorgrim_ThighArmor_")]
    boots_l = [obj for obj in boots if obj.name.endswith("_L")]
    boots_r = [obj for obj in boots if obj.name.endswith("_R")]
    chest_targets = chest_all if chest_all else [breastplate]

    beard_meshes = [mesh for group in beard_groups.values() for mesh in group]
    checks = {
        "boots_L/boots_R": (boots_l, boots_r),
        "tassets/legs": (tassets, [trousers, *thigh_armor]),
        "accessories/outfit": (belt_accessories, [trousers, *tassets, *tabards, *lantern_meshes]),
        "pauldrons/chest": (pauldrons, chest_targets),
        "beard/breastplate": (beard_meshes, chest_targets),
        "beard_undercoat/armor": (beard_undercoat, [*chest_targets, *pauldrons]),
        "beard/head": (beard_meshes, [head]),
        "hair/mantle": (hair_meshes, [*fur_cloak, breastplate, *pauldrons]),
        "tabards/legs": (tabards, [lower_body, trousers, *boots]),
        "fur_cloak/armor": (fur_cloak, [breastplate, trousers, *tabards]),
        "lantern/outfit": (lantern_meshes, [body, trousers, *tabards, *tassets]),
        "hammer/outfit": (hammer_meshes, [lower_body, trousers, breastplate, *pauldrons, *tabards]),
    }
    for left, right in combinations(beard_groups, 2):
        checks[f"{left}/{right}"] = (beard_groups[left], beard_groups[right])
    register_physics_checks(rig, checks, [*tabards, *fur_cloak])


def audit_thorgrim_penetrations(
    *,
    body_obj: bpy.types.Object,
    trousers_obj: bpy.types.Object,
    breastplate_obj: bpy.types.Object,
    tabards: list[bpy.types.Object],
    fur_cloak: list[bpy.types.Object],
    beard_meshes: list[bpy.types.Object],
) -> dict[str, dict[str, int]]:
    """Audit rest-pose clearances at Frame 12."""
    return {
        "beard_vs_breastplate": count_deep_penetrations(
            beard_meshes, [breastplate_obj], depth_threshold=0.0025,
        ),
        "tabards_vs_legs": count_deep_penetrations(
            tabards, [body_obj, trousers_obj], depth_threshold=0.0025,
        ),
        "fur_cloak_vs_armor": count_deep_penetrations(
            fur_cloak, [breastplate_obj, trousers_obj], depth_threshold=0.0025,
        ),
    }
