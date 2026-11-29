"""Assemble and frame the Selene character using shared Blender tools."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import bpy
from mathutils import Vector

from app.engine.blender.anime_face.eye_parts import build_anime_face_features, keyframe_blink_cycle
from app.engine.blender.anime_face.head_mesh import CANONICAL_HEAD_CENTER_Z, build_anime_head_mesh
from app.engine.blender.anime_face.neck import bind_head_and_neck, create_head_frame, sample_neck_section
from app.engine.blender.anime_face.shading import build_anime_face_material, make_cel_flat_material
from app.engine.blender.anime_hair import HairBoneColliderSpec, bake_hair_spring_chains
from app.engine.blender.assembly_export import AssemblyScene
from app.engine.blender.surface_profile import evaluate_face_profile_eline, measure_midline_section
from app.engine.blender.flexible_tether import bake_flexible_tethers
from app.engine.blender.mesh_utils import copy_mesh_region
from app.engine.blender.pose_controls import add_limb_handle
from app.engine.blender.handheld_prop import animate_handheld_prop
from app.engine.blender.layered_outfit.draped_garments import add_collider
from app.engine.blender.layered_outfit.hierarchical_cloth import (
    add_cloth_collision_targets, add_moving_cloth_collider, bake_hierarchical_cloth_layers,
    stabilize_baked_cloth_panels,
)
from app.engine.blender.layered_outfit.rig_and_qa import bind_outfit_to_rig
from app.engine.blender.parametric_body.deform import apply_body_parameters, taper_body_above, taper_horizontal_section
from app.engine.blender.parametric_body.rig import build_rig_for_body
from app.engine.blender.parametric_body.studio import aim_camera, setup_showroom_studio
from app.engine.blender.parametric_body.template_mesh import build_base_body_mesh
from app.engine.blender.secondary_attachments import bake_attachments, bake_swing_contacts_against

from .accessories import build_accessories_and_staff
from .garments import (
    apply_high_heel_rest_posture,
    build_fitted_collar_and_shirt,
    build_fitted_corset_bodice,
    build_fitted_gloves,
    build_fitted_stockings,
    build_high_heel_boots,
)
from .hair import bind_hanging_hair, build_selene_hair, settle_breathe_hair
from .inspection import audit_layer_penetrations, register_selene_checks
from .materials import build_selene_outfit_materials
from .motions import BREATHE_PROFILE, STAFF_GRIP, STAFF_GRIP_HEIGHT_M, keyframe_attack_mantle, keyframe_selene
from .outfit import bake_selene_cravat, build_selene_hierarchical_cloth_stack, mantle_flex
from .portrait import build_ears_and_earrings
from .sleeves import build_draped_puff_sleeves

_SMOOTH_WEIGHT_PREFIXES = (
    "Skirt_", "Capelet_", "Ivory_Cravat_", "Cravat_GoldHem_",
    "Peplum_GoldHem_", "CoatTail_", "BackTail_", "Waist_Belt_",
)


def _setup_assembly_studio(
    res_x: int = 840,
    res_y: int = 1024,
    samples: int = 24,
    render_engine: str = "eevee",
) -> tuple[bpy.types.Object, bpy.types.Object]:
    return setup_showroom_studio(res_x=res_x, res_y=res_y, samples=samples, render_engine=render_engine, lens=75.0)


def assemble(job: dict[str, Any], out_dir: Path) -> AssemblyScene:
    """Build Selene, bake the requested poses, and render the review stills."""
    atlas_dir = Path(job["atlas_dir"])
    cam, key_obj = _setup_assembly_studio(samples=job["samples"], render_engine=job.get("render_engine", "eevee"))

    components = job["component_settings"]
    body_params = job["body_parameters"].copy()
    body_params["height_m"] += components["body"]["height_offset_cm"] / 100
    body_params["shoulder_width"] += components["body"]["shoulder_offset"]
    face_params = job["face_parameters"].copy()
    proportions = components["face"]
    for field, control in (
        ("head_width_scale", "head_width_pct"), ("jaw_width_scale", "jaw_width_pct"),
        ("eye_width_scale", "eye_width_pct"), ("eye_spacing_scale", "eye_spacing_pct"),
    ):
        face_params[field] *= proportions[control] / 100
    face_params["nose_projection_mm"] += proportions["nose_offset_mm"]
    face_geometry = {name: value for name, value in face_params.items() if isinstance(value, (int, float))}
    mats = build_selene_outfit_materials(
        atlas_dir, prefix=job["atlas_prefix"], skin_hex=str(face_params["skin_base_hex"]),
    )

    body_obj, topo = build_base_body_mesh(name="SeleneBody", subdiv_levels=2)
    canonical = [v.co.copy() for v in body_obj.data.vertices]
    joints = apply_body_parameters(body_obj, canonical, body_params)

    apply_high_heel_rest_posture(body_obj, joints, heel_lift_m=0.034)
    taper_body_above(
        body_obj, joints["neck"][2] + 0.055, transition_m=0.045, cap_height_m=0.018,
        radial_scale=0.20, back_shift_m=0.022,
    )
    body_obj.data.materials.append(mats["skin"])
    rig_obj, rig_stats = build_rig_for_body(body_obj, joints, rig_name="SeleneRig")

    # Build Anime Head + Eyes + Ears/Earrings and parent to Rig head bone
    target_cz = joints["neck"][2] + 0.142
    head_origin = Vector((0.0, -0.003, target_cz - CANONICAL_HEAD_CENTER_Z))
    neck_center = Vector((0.0, 0.006, joints["neck"][2] + 0.022))
    neck_base = sample_neck_section(body_obj, neck_center, head_origin)
    head_frame = create_head_frame(rig_obj, "head", head_origin)
    head_obj, metrics = build_anime_head_mesh(
        face_geometry, name="SeleneHead", neck_base=neck_base,
        materials=(build_anime_face_material(face_params, key_light_obj=key_obj, head_frame=head_frame),
                   make_cel_flat_material("MouthInterior", "#A85E6B", emission_mix=0.14)),
    )
    profile_heights_mm = [(metrics.center_z + metrics.head_rz * z) * 1000
                          for z in (-0.19, -0.25, -0.39, -0.47, -0.54, -0.64, -0.80)]
    profile_section = [
        {"local_z_mm": round(z, 2), "local_y_mm": y}
        for z, y in zip(profile_heights_mm, measure_midline_section(head_obj, profile_heights_mm), strict=True)
    ]
    profile_eline = evaluate_face_profile_eline(head_obj, metrics.center_z, metrics.head_rz)
    features = build_anime_face_features(head_obj, metrics, face_params)
    ears, ear_swings = build_ears_and_earrings(
        head_obj, metrics, face_params, ear=components["ears"], earring=components["earrings"],
    )

    head_obj.location = head_origin
    bpy.context.view_layer.update()

    # Build Fitted Foundation Shells (Stockings, Gloves, Continuous-Shoulder White Upper, Collar, Bodice, Boots, Sleeves)
    stockings = build_fitted_stockings(body_obj, mats, top_offset_m=components["stockings"]["top_offset_mm"] / 1000)
    gloves = build_fitted_gloves(body_obj, joints, mats, settings=components["gloves"])
    collar_parts, collar_obj, white_upper_obj = build_fitted_collar_and_shirt(
        body_obj, joints, mats, settings=components["collar"],
    )
    bodice_parts, bodice_obj = build_fitted_corset_bodice(body_obj, joints, mats, settings=components["bodice"])
    boots = build_high_heel_boots(body_obj, joints, mats, cuff_height_m=components["boots"]["cuff_height_mm"] / 1000)
    sleeves, sleeve_flexes = build_draped_puff_sleeves(
        body_obj, joints, mats, rig_obj, sleeve=components["sleeves"], lace_settings=components["sleeve_lace"],
    )

    taper_horizontal_section(body_obj, neck_center, transition_m=.028, radial_scale=.58)

    # Bind ALL fitted shells to SeleneRig BEFORE adding COLLISION so COLLISION evaluates posed meshes!
    fitted_bone_parents: dict[str, str] = {}
    for g in gloves:
        if g.name == "Glove_Star_L":
            fitted_bone_parents[g.name] = "hand.L"
        elif g.name == "Glove_Star_R":
            fitted_bone_parents[g.name] = "hand.R"
    sleeve_trim = [obj for obj in sleeves if obj.parent is None]
    for obj in sleeve_trim:
        side = obj.name[-1]
        bone = "forearm" if obj.name.startswith("Sleeve_LowerGold_") else "upper_arm"
        fitted_bone_parents[obj.name] = f"{bone}.{side}"
    fitted_all = [*stockings, *gloves, *collar_parts, *bodice_parts, *boots, *sleeve_trim]
    bind_outfit_to_rig(rig_obj, body_obj, fitted_all, fitted_bone_parents, smooth_prefixes=_SMOOTH_WEIGHT_PREFIXES)

    # Attach COLLISION AFTER ARMATURE on Layer 0 + fitted foundation shells
    sleeve_puffs = [o for o in sleeves if o.name.startswith("Sleeve_Puff")]
    boot_colliders = [o for o in boots if o.name in {"Boot_L", "Boot_R"}]
    for col_obj in (body_obj, white_upper_obj, bodice_obj, collar_obj, *boot_colliders, *sleeve_puffs):
        add_collider(col_obj, outer=0.0075, inner=0.0030)

    # Create permanent, render-invisible, rigged arm-free torso+legs collider for skirt layers
    # (prevents A-pose forearms/hands from snagging or projecting onto skirt panels during Walk)
    torso_legs_ref = copy_mesh_region(
        body_obj, "_TorsoLegsCollider", keep_face=lambda p: abs(p.x) <= .165 or p.z <= .72,
    )
    bind_outfit_to_rig(rig_obj, body_obj, [torso_legs_ref], {})
    add_collider(torso_legs_ref, outer=0.0075, inner=0.0030)
    torso_legs_ref.hide_render = True
    torso_legs_ref.visible_camera = False
    torso_legs_ref.visible_diffuse = False
    torso_legs_ref.visible_glossy = False
    torso_legs_ref.visible_shadow = False

    # Build Declarative Live-Cloth Stack (Layer 1 White Dress -> Layer 2/3 Purple Overdress -> Layer 4 White Tie -> Layer 5 Capelet)
    cloth_layers = build_selene_hierarchical_cloth_stack(
        torso_legs_ref=torso_legs_ref,
        white_upper_obj=white_upper_obj,
        bodice_obj=bodice_obj,
        collar_obj=collar_obj,
        boot_objs=boots,
        sleeves=sleeve_puffs,
        rig_obj=rig_obj,
        joints=joints,
        mats=mats,
        settings=components,
        skirt_hem_z=job["skirt_hem_z"],
        layer_overrides=job.get("layer_overrides"),
    )

    # Settle the fitted skirt before using it to locate the accessory mounts.
    motions = job.get("bake_motions", [])
    clips = keyframe_selene(
        rig_obj, boots, motions, job["arm_offset_cm"] + components["body"]["arm_spacing_cm"], settings=components,
    )
    frame_end = bpy.context.scene.frame_end
    bake_hierarchical_cloth_layers(cloth_layers, frame_end=12)
    bpy.context.scene.frame_end = frame_end
    bake_selene_cravat(cloth_layers[4][0], rig_obj, job.get("layer_overrides"))

    # Move to settled Rest Frame (Frame 12) -> Build Layer 5 Fine Accessories & Layer 6 Hair!
    bpy.context.scene.frame_set(12)
    bpy.context.view_layer.update()

    waist_surfaces = [bodice_obj, *cloth_layers[1], *cloth_layers[2], *cloth_layers[3]]
    acc_parts, acc_bone_parents, waist_swings, waist_links = build_accessories_and_staff(
        waist_surfaces, collar_obj, joints, mats, rig_obj, body_obj, bodice_obj,
        settings=components, grip_height_m=STAFF_GRIP_HEIGHT_M,
    )
    bind_outfit_to_rig(
        rig_obj, body_obj, [obj for obj in acc_parts if not obj.name.startswith("Staff_")], acc_bone_parents,
        smooth_prefixes=_SMOOTH_WEIGHT_PREFIXES,
    )

    staff_objs = [o for o in acc_parts if o.name.startswith("Staff_")]
    if "breathe" in clips:
        keyframe_blink_cycle(
            [head_obj, *features],
            clips["breathe"],
            blink_frames=BREATHE_PROFILE.blink_frames,
            blink_duration=BREATHE_PROFILE.blink_duration,
        )
    if "attack" in clips:
        keyframe_attack_mantle(cloth_layers[5][0], clips["attack"])
        shaft = next(obj for obj in staff_objs if obj.name == "Staff_Shaft")
        shaft_center = sum((shaft.matrix_world @ v.co for v in shaft.data.vertices), Vector()) / len(shaft.data.vertices)
        display_grip = Vector((shaft_center.x, shaft_center.y, STAFF_GRIP_HEIGHT_M))
        animate_handheld_prop(staff_objs, display_grip, rig_obj, "R", clips["attack"], STAFF_GRIP,
                              skin=body_obj, handle=shaft)

    # Build Hair with BVH Draping against settled Head + Body + Covered Shoulders + Capelet!
    hair_colliders = [head_obj, body_obj, collar_obj, white_upper_obj, bodice_obj, *cloth_layers[5], *sleeve_puffs]
    hair_objs = build_selene_hair(head_obj, metrics, settings=components["hair"], collider_objs=hair_colliders)

    bind_head_and_neck(head_obj, rig_obj, head_frame, neck_bone="neck")
    bpy.context.view_layer.update()

    hair_chains = bind_hanging_hair(rig_obj, hair_objs, joints["neck"][2])
    bake_attachments([*ear_swings, *waist_swings], [*sleeve_flexes, mantle_flex(cloth_layers[5][0], rig_obj)])
    waist_colliders = [
        add_moving_cloth_collider(
            f"{swing.mount.name}_ClothCollider", swing.mount, list(swing.meshes), gap_m=.003, snapshot_animation=True,
        )
        for swing in waist_swings
    ]
    skirts = [*cloth_layers[1], *cloth_layers[2], *cloth_layers[3]]
    add_cloth_collision_targets(skirts, waist_colliders)
    bake_hierarchical_cloth_layers(cloth_layers, frame_end=frame_end)
    stabilize_baked_cloth_panels([*cloth_layers[2], *cloth_layers[3]], frame_start=1, frame_end=frame_end)
    bake_swing_contacts_against(waist_swings, skirts)
    bake_flexible_tethers(waist_links)
    sleeve_l = tuple(o for o in sleeve_puffs if o.name.endswith("_L"))
    sleeve_r = tuple(o for o in sleeve_puffs if o.name.endswith("_R"))
    bake_hair_spring_chains(
        rig_obj,
        hair_chains,
        torso_colliders=[body_obj, white_upper_obj, bodice_obj, collar_obj],
        deforming_torso_colliders=cloth_layers[5],
        bone_colliders=(
            HairBoneColliderSpec("head", (head_obj,), 0.008),
            HairBoneColliderSpec("upper_arm.L", sleeve_l, 0.026),
            HairBoneColliderSpec("upper_arm.R", sleeve_r, 0.026),
        ),
    )
    breathe_hair = settle_breathe_hair(rig_obj, clips["breathe"], cloth_layers[5][0]) if "breathe" in clips else {}
    bpy.context.scene.frame_set(12)

    lace = [flex.panel for flex in sleeve_flexes if flex.panel.name.startswith("Sleeve_Lace_")]
    earring_pendants = [part for swing in ear_swings for part in swing.meshes if part.name.startswith("Earring_Gem_")]
    waist_pendants = [part for swing in waist_swings for part in swing.meshes]

    register_selene_checks(
        rig_obj, cloth_layers, body=body_obj, lower_body=torso_legs_ref, boots=boots,
        upper=white_upper_obj, bodice=bodice_obj, collar=collar_obj, sleeves=sleeve_puffs, gloves=gloves, hair=hair_objs,
        head=head_obj, prop=staff_objs, lace=lace, ears=ears,
        earring_pendants=earring_pendants, waist_pendants=waist_pendants, waist_links=[link.mesh for link in waist_links],
    )

    for side in ("L", "R"):
        twist = rig_obj.pose.bones[f"forearm_twist.{side}"]
        twist.lock_ik_x = twist.lock_ik_y = twist.lock_ik_z = True
        add_limb_handle(rig_obj, twist.name, f"IK_Wrist.{side}", chain_count=3)

    # Audit settled Rest-Frame (Frame 12) layer clearances
    qa_audit = audit_layer_penetrations(
        body_obj=body_obj,
        stockings=[o for o in stockings if o.name in ("Stocking_L", "Stocking_R")],
        sleeves=sleeve_puffs,
        skirts_and_tails=[*cloth_layers[1], *cloth_layers[2], *cloth_layers[3]],
        capelets=cloth_layers[5],
        hair_objs=hair_objs,
        bodice_obj=bodice_obj,
    )

    # Render 7 Static Multi-Angle Inspection Views at Frame 12 (settled Rest A-pose)
    head_world_z = target_cz
    renders: dict[str, str] = {}
    def render_view(vname: str, loc: tuple[float, float, float], tgt: tuple[float, float, float], lens: float, rx_px: int, ry_px: int) -> None:
        bpy.context.scene.render.resolution_x = rx_px
        bpy.context.scene.render.resolution_y = ry_px
        aim_camera(cam, loc, tgt, lens)
        rel = f"renders/{vname}.png"
        fpath = out_dir / rel
        fpath.parent.mkdir(parents=True, exist_ok=True)
        bpy.context.scene.render.filepath = str(fpath)
        bpy.ops.render.render(write_still=True)
        renders[vname] = rel

    if job.get("render_stills", True):
        for o in staff_objs:
            o.hide_render = True
        render_view("bust_front", (0.0, -1.08, head_world_z - 0.04), (0.0, 0.0, head_world_z - 0.05), 85.0, 800, 800)
        render_view("bust_three_quarter", (-0.64, -0.90, head_world_z - 0.03), (0.0, 0.0, head_world_z - 0.05), 85.0, 800, 800)
        render_view("bust_profile", (-1.08, -0.02, head_world_z - 0.03), (0.0, 0.0, head_world_z - 0.04), 85.0, 800, 800)
        render_view("full_side", (-3.55, -0.02, 0.90), (0.0, 0.0, 0.86), 66.0, 768, 1024)

        for o in staff_objs:
            o.hide_render = False
        render_view("full_front", (0.0, -3.65, 0.94), (0.0, 0.0, 0.92), 62.0, 768, 1024)
        render_view("full_three_quarter", (-2.00, -3.20, 0.99), (0.0, 0.0, 0.92), 62.0, 768, 1024)
        render_view("full_back", (0.0, 3.65, 0.94), (0.0, 0.0, 0.92), 62.0, 768, 1024)

        if job["render_detail_views"]:
            for obj in staff_objs:
                obj.hide_render = True
            waist = waist_swings[0].mount.matrix_world.translation + Vector((.008, -.02, -.057))
            cuff = next(obj for obj in lace if obj.name == "Sleeve_Lace_R")
            cuff_center = sum((cuff.matrix_world @ Vector(corner) for corner in cuff.bound_box), Vector()) / 8
            render_view("waist_detail", tuple(waist + Vector((.25, -.58, .02))), tuple(waist), 80, 640, 640)
            render_view("lace_detail", tuple(cuff_center + Vector((-.20, -.37, .075))), tuple(cuff_center), 85, 640, 640)
            book = waist_swings[1].mount.matrix_world.translation + Vector((-.012, -.020, -.065))
            render_view("belts_left", tuple(book + Vector((-.25, -.58, .02))), tuple(book), 80, 640, 640)
            for obj in staff_objs:
                obj.hide_render = False

    return AssemblyScene(
        cloth_layers=cloth_layers,
        review_frame=12,
        animation_name=rig_obj.animation_data.action.name,
        renders=renders,
        render_only_objects=(bpy.data.objects["StudioFloor"],),
        report={
            "breathe_hair_motion": breathe_hair,
            "head_midline_section": profile_section,
            "head_profile_eline_mm": profile_eline,
            "topology": topo.to_dict(),
            "rig": rig_stats,
            "clips": clips,
            "penetration_audit_frame12": qa_audit,
        },
    )
