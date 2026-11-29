"""Construct Selene's skirt, cravat and mantle with their collision dependencies."""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

from app.engine.blender.layered_outfit.atlas_materials import UV_PRIMARY_FILIGREE, UV_SECONDARY_HEM
from app.engine.blender.layered_outfit.hanging_panel import HangingPanelSpec, bake_hanging_panel
from app.engine.blender.layered_outfit.hierarchical_cloth import (
    ClothLayerSpec,
    apply_layer_override,
    build_live_cloth_panel,
    collision_collection,
)
from app.engine.blender.secondary_attachments import FlexAttachment
from app.engine.motion_timing import smoothstep


_CRAVAT_ANCHOR = "spine_02"


def build_selene_hierarchical_cloth_stack(
    torso_legs_ref: bpy.types.Object,
    white_upper_obj: bpy.types.Object,
    bodice_obj: bpy.types.Object,
    collar_obj: bpy.types.Object,
    boot_objs: list[bpy.types.Object],
    sleeves: list[bpy.types.Object],
    rig_obj: bpy.types.Object,
    joints: dict[str, list[float]],
    mats: dict[str, bpy.types.Material],
    settings: dict[str, dict[str, float]],
    skirt_hem_z: float = 0.38,
    layer_overrides: dict[str, dict[str, float]] | None = None,
) -> dict[int, list[bpy.types.Object]]:
    """Construct Layers 1..5 with strictly acyclic one-way collision collections (Layer 0 -> 1 -> 2 -> 3 -> 4 -> 5)."""
    waist_z = min(1.022, joints["spine_waist"][2] - 0.022)
    neck_z = joints["neck"][2]
    sh_z = joints["shoulder_R"][2]
    base, outer = settings["skirt"], settings["overdress"]
    cravat, cape = settings["cravat"], settings["cape"]

    # Radial probes follow the moving pelvis throughout the locomotion clips.
    contact_origin = bpy.data.objects.new("_SkirtContactOrigin", None)
    bpy.context.collection.objects.link(contact_origin)
    contact_origin.parent = rig_obj
    contact_origin.parent_type = "BONE"
    contact_origin.parent_bone = "pelvis"
    bpy.context.view_layer.update()
    contact_origin.matrix_world = rig_obj.matrix_world.copy()

    # Strict DAG collision collections so Blender has ZERO dependency cycles!
    # Lower-body skirts collide strictly with the arm-free rigged `torso_legs_ref` + bodice + boots
    # so A-pose forearms/hands never snag or radially project onto skirt panels.
    boots = [obj for obj in boot_objs if obj.name in {"Boot_L", "Boot_R"}]
    skirt_col_base = [torso_legs_ref, *boots]
    col_l0_skirt = collision_collection("ClothColliders_L0_Skirt", skirt_col_base)

    layers: dict[int, list[bpy.types.Object]] = {1: [], 2: [], 3: [], 4: [], 5: []}

    # --- Layer 1: Continuous White Base Dress Skirt (clean all-quad C2 bell topology, zero sawtooth accordion pleats!) ---
    base_skirt_spec = apply_layer_override(
        ClothLayerSpec(
            name="WhiteDress_Skirt",
            layer_index=1,
            u_deg_range=(-180.0, 180.0),
            z_top=waist_z,
            z_bot=skirt_hem_z + base["hem_offset_mm"] / 1000,
            n_rows=14,
            u_segs=40,
            flare_r=.220 * base["flare_pct"] / 100,
            top_margin=0.012,
            outer_uv_rect=UV_SECONDARY_HEM,
            lining_mat_key="lining_lavender",
            pleat_amp=0.0,
            pleat_freq=0.0,
            envelope_smoothing=True,
            solidify_m=0.0018,
            # Keep proven low bending_damping (0.5) & mass/tension ratio so the skirt hangs crisp without rest ripples.
            mass=0.12,
            tension_stiffness=22.0,
            bending_stiffness=2.5,
            air_damping=1.15,
            bending_damping=0.5,
            pin_rows=1,
            min_init_gap=0.008,
            collision_distance=0.0040,
            collider_outer=0.0040,
            contact_gap_m=0.0060,
        ),
        layer_overrides,
    )
    white_skirt = build_live_cloth_panel(
        base_skirt_spec,
        [torso_legs_ref, bodice_obj],
        rig_obj,
        mats,
        anchor_bone="pelvis",
        collision_collection=col_l0_skirt,
        contact_targets=skirt_col_base,
        contact_origin=contact_origin,
    )
    layers[1].append(white_skirt)
    col_l1_skirt = collision_collection("ClothColliders_L1_Skirt", [*skirt_col_base, white_skirt])

    # --- Layer 2: Purple Overdress Side Panels strictly outside WhiteDress_Skirt ---
    l2_refs = [torso_legs_ref, bodice_obj, white_skirt]
    for tag, u_rng in (("R", (-132.0, -40.0)), ("L", (40.0, 132.0))):
        over_side_spec = apply_layer_override(
            ClothLayerSpec(
                name=f"PurpleDress_Side_{tag}",
                layer_index=2,
                u_deg_range=u_rng,
                z_top=waist_z - .004,
                z_bot=.495 + outer["side_hem_offset_mm"] / 1000,
                n_rows=12,
                u_segs=18,
                flare_r=.200 * outer["flare_pct"] / 100,
                top_margin=.014,
                outer_uv_rect=UV_PRIMARY_FILIGREE,
                lining_mat_key="lining_plum",
                hem_drop=0.052,
                solidify_m=0.0014,
                mass=0.13,
                tension_stiffness=28.0,
                bending_stiffness=3.3,
                air_damping=1.15,
                bending_damping=0.5,
                pin_rows=2,
                min_init_gap=0.011,
                collision_distance=0.0040,
                collider_outer=0.0040,
                contact_gap_m=0.0070,
            ),
            layer_overrides,
        )
        layers[2].append(build_live_cloth_panel(
            over_side_spec, l2_refs, rig_obj, mats, anchor_bone="pelvis",
            collision_collection=col_l1_skirt, contact_targets=[white_skirt], contact_origin=contact_origin, contact_limit=.018,
        ))

    # Layer 3: Rear tail with angular clearance from side panels and smooth C1 contact over WhiteDress_Skirt
    tail_colliders = collision_collection("ClothColliders_L2_Skirt", [*skirt_col_base, white_skirt, *layers[2]])
    back_tail_spec = apply_layer_override(
        ClothLayerSpec(
            name="PurpleDress_BackTail",
            layer_index=3,
            u_deg_range=(146.0, 214.0),
            z_top=waist_z - .004,
            z_bot=.453 + outer["tail_hem_offset_mm"] / 1000,
            n_rows=12,
            u_segs=20,
            flare_r=.235 * outer["flare_pct"] / 100,
            top_margin=0.013,
            outer_uv_rect=UV_PRIMARY_FILIGREE,
            lining_mat_key="lining_plum",
            hem_drop=0.068,
            solidify_m=0.0014,
            mass=0.14,
            tension_stiffness=28.0,
            bending_stiffness=3.3,
            air_damping=1.15,
            bending_damping=0.5,
            pin_rows=2,
            min_init_gap=0.013,
            collision_distance=0.0040,
            collider_outer=0.0040,
            contact_gap_m=0.0100,
        ),
        layer_overrides,
    )
    layers[3].append(build_live_cloth_panel(
        back_tail_spec, l2_refs, rig_obj, mats, anchor_bone="pelvis",
        collision_collection=tail_colliders, contact_targets=[white_skirt], contact_origin=contact_origin, contact_limit=.018,
    ))

    # Layer 4: The top of the cravat is sewn at the collar and its hem drapes freely.
    l4_refs = [torso_legs_ref, white_upper_obj, bodice_obj, collar_obj]
    tie_spec = apply_layer_override(
        ClothLayerSpec(
            name="WhiteTie_Cravat",
            layer_index=4,
            u_deg_range=(-cravat["width_deg"] / 2, cravat["width_deg"] / 2),
            z_top=neck_z - 0.028,
            z_bot=neck_z - .028 - cravat["length_mm"] / 1000,
            n_rows=9,
            u_segs=14,
            flare_r=0.017,
            top_margin=0.011,
            outer_uv_rect=UV_SECONDARY_HEM,
            lining_mat_key="lining_lavender",
            pleat_amp=0.0028,
            pleat_freq=6.0,
            hem_drop=0.022,
            solidify_m=0.0014,
            min_init_gap=.010,
        ),
        layer_overrides,
    )
    layers[4].append(build_live_cloth_panel(
        tie_spec, l4_refs, rig_obj, mats, anchor_bone=_CRAVAT_ANCHOR,
    ))

    # Layer 5: The short mantle retains its tailored shoulder profile as the chest turns.
    l5_refs = [torso_legs_ref, white_upper_obj, collar_obj]

    def _mantle_front_v(base_d: float, tv: float, u_n: float) -> float:
        if base_d < 72.0:
            prox = max(0.0, 1.0 - (base_d - 20.0) / 52.0)
            return base_d + 18.0 * tv * prox
        if base_d > 288.0:
            prox = max(0.0, 1.0 - (340.0 - base_d) / 52.0)
            return base_d - 18.0 * tv * prox
        return base_d

    capelet_spec = apply_layer_override(
        ClothLayerSpec(
            name="Capelet_Mantle",
            layer_index=5,
            u_deg_range=(20.0, 340.0),
            z_top=neck_z - 0.024,
            z_bot=sh_z - cape["hem_drop_mm"] / 1000,
            n_rows=11,
            u_segs=40,
            flare_r=cape["flare_mm"] / 1000,
            top_margin=.017,
            outer_uv_rect=UV_PRIMARY_FILIGREE,
            lining_mat_key="lining_plum",
            hem_drop=.007,
            hem_profile=lambda angle: -.047 * math.cos(angle)**2,
            flare_profile=lambda angle: .14 + .86 * math.sin(angle)**2,
            solidify_m=.0018,
            min_init_gap=.014,
            contact_gap_m=.004,
            deg_curve_fn=_mantle_front_v,
        ),
        layer_overrides,
    )
    layers[5].append(build_live_cloth_panel(
        capelet_spec, l5_refs, rig_obj, mats, anchor_bone="spine_02",
        contact_targets=[white_upper_obj, *sleeves], contact_axis=(0, 0, 1), contact_limit=.07, contact_subdivisions=2,
    ))

    return layers


def bake_selene_cravat(
    panel: bpy.types.Object, rig: bpy.types.Object, layer_overrides: dict[str, dict[str, float]] | None,
) -> None:
    overrides = (layer_overrides or {}).get(panel.name, {})
    bake_hanging_panel(panel, rig, HangingPanelSpec(
        anchor_bone=_CRAVAT_ANCHOR,
        outward_axis=(0, -1, 0),
        fixed_fraction=.20,
        mass=overrides.get("mass", .075),
        stiffness=overrides.get("bending_stiffness", 5.0),
        damping_ratio=.42,
        inward_limit=.001,
        outward_limit=.045,
        sideways_limit=.032,
    ))


def mantle_flex(panel: bpy.types.Object, rig: bpy.types.Object) -> FlexAttachment:
    """Leave the neckline in place as the shoulders and lower hem yield vertically."""
    chest = rig.pose.bones["spine_02"]
    inverse = chest.bone.matrix_local.inverted()
    neckline = max(vertex.co.z for vertex in panel.data.vertices)
    weights = tuple(
        smoothstep((neckline - vertex.co.z - .010) / .067) * smoothstep((abs(vertex.co.x) - .085) / .075)
        for vertex in panel.data.vertices
    )
    return FlexAttachment(
        panel, lambda: rig.matrix_world @ chest.matrix @ inverse, Vector((0, 0, neckline - .065)),
        weights, (Vector((0, 0, 1)),), .012, 2.8, .59, negative_limit_m=0,
    )
