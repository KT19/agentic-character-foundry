"""Assemble and frame Thorgrim Ironhart (Forge Warden) using shared Blender tools."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import bpy
from mathutils import Vector

from app.engine.blender.anime_face.eye_parts import build_anime_face_features, keyframe_blink_cycle
from app.engine.blender.anime_face.head_mesh import CANONICAL_HEAD_CENTER_Z, build_anime_head_mesh
from app.engine.blender.anime_face.neck import bind_head_and_neck, create_head_frame, sample_neck_section
from app.engine.blender.anime_face.shading import build_anime_face_material, make_cel_flat_material
from app.engine.blender.anime_hair import (
    HairBoneColliderSpec,
    HairChainSpec,
    bake_hair_spring_chains,
    setup_hair_spring_chains,
)
from app.engine.blender.assembly_export import AssemblyScene
from app.engine.blender.handheld_prop import animate_handheld_prop
from app.engine.blender.layered_outfit.draped_garments import add_collider
from app.engine.blender.layered_outfit.rig_and_qa import bind_outfit_to_rig
from app.engine.blender.mesh_utils import copy_mesh_region
from app.engine.blender.parametric_body.deform import (
    apply_body_parameters,
    taper_body_above,
    taper_horizontal_section,
)
from app.engine.blender.parametric_body.rig import build_rig_for_body
from app.engine.blender.parametric_body.studio import aim_camera, setup_showroom_studio
from app.engine.blender.parametric_body.template_mesh import build_base_body_mesh
from app.engine.blender.rigid_armor import RigidArmorHinge, bake_rigid_armor_hinges, make_rigid_armor_hinge
from app.engine.blender.secondary_attachments import (
    bake_attachments,
    bake_swing_contacts_against,
)

from .accessories import build_belt_accessories, build_warhammer
from .armor import (
    build_armored_gauntlets,
    build_heavy_boots,
    build_heavy_breastplate_and_belt,
    build_pauldrons_and_fur_mantle,
    build_under_garments,
)
from .body_sculpt import sculpt_dwarven_body
from .hair_beard import (
    BEARD_CHAIN_NAMES,
    bind_thorgrim_hair_and_beard_chains,
    build_thorgrim_hair_and_beard,
    hold_quiet_groom,
)
from .inspection import audit_thorgrim_penetrations, register_thorgrim_checks
from .materials import build_thorgrim_materials
from .motions import HAMMER_GRIP, keyframe_thorgrim
from .outfit import build_hip_tassets, build_thorgrim_cloth_stack


def assemble(job: dict[str, Any], out_dir: Path) -> AssemblyScene:
    """Build Thorgrim Ironhart, bake heavy stomp motions & beard/cloth/lantern physics, and render stills."""
    atlas_dir = Path(job["atlas_dir"])
    cam, key_obj = setup_showroom_studio(
        res_x=840,
        res_y=1024,
        samples=job["samples"],
        render_engine=job.get("render_engine", "eevee"),
        lens=70.0,
    )

    components = job["component_settings"]
    body_params = job["body_parameters"].copy()
    body_params["height_m"] += components["body"]["height_offset_cm"] / 100.0
    body_params["shoulder_width"] += components["body"]["shoulder_offset"]

    face_params = job["face_parameters"].copy()
    face_geometry = {k: v for k, v in face_params.items() if isinstance(v, (int, float))}
    mats = build_thorgrim_materials(
        atlas_dir, prefix=job["atlas_prefix"], skin_hex=str(face_params["skin_base_hex"]),
    )

    # 1. Stocky muscular dwarven base body, heroic dwarven sculpt & rig
    body_obj, topo = build_base_body_mesh(name="ThorgrimBody", subdiv_levels=2)
    canonical = [v.co.copy() for v in body_obj.data.vertices]
    joints = apply_body_parameters(body_obj, canonical, body_params)
    joints = sculpt_dwarven_body(body_obj, joints)

    taper_body_above(
        body_obj,
        joints["neck"][2] + 0.048,
        transition_m=0.040,
        cap_height_m=0.015,
        radial_scale=0.22,
        back_shift_m=0.018,
    )
    body_obj.data.materials.append(mats["skin"])
    rig_obj, rig_stats = build_rig_for_body(body_obj, joints, rig_name="ThorgrimRig")

    # 2. Rugged dwarven head & face
    target_cz = joints["neck"][2] + 0.145
    head_origin = Vector((0.0, -0.004, target_cz - CANONICAL_HEAD_CENTER_Z))
    neck_center = Vector((0.0, 0.005, joints["neck"][2] + 0.018))
    neck_base = sample_neck_section(body_obj, neck_center, head_origin)
    head_frame = create_head_frame(rig_obj, "head", head_origin)
    head_obj, metrics = build_anime_head_mesh(
        face_geometry,
        name="ThorgrimHead",
        neck_base=neck_base,
        materials=(
            build_anime_face_material(face_params, key_light_obj=key_obj, head_frame=head_frame),
            make_cel_flat_material("MouthInterior", "#6E3538", emission_mix=0.10),
        ),
    )
    features = build_anime_face_features(head_obj, metrics, face_params)
    head_obj.location = head_origin
    bpy.context.view_layer.update()

    # 3. Fitted under-garments, heavy breastplate, pauldrons, bracers, belt, boots, tassets
    under_parts, tunic_obj, trousers_obj = build_under_garments(body_obj, joints, mats)
    plate_parts, breastplate_obj, belt_rx, belt_ry_f = build_heavy_breastplate_and_belt(body_obj, joints, mats)
    belt_obj = next((o for o in plate_parts if o.name == "Thorgrim_Belt"), None)
    pauldron_parts, pauldron_parents, pauldron_shells = build_pauldrons_and_fur_mantle(
        body_obj,
        joints,
        mats,
        pauldron_scale=components["armor"]["pauldron_scale_pct"] / 100.0,
        fur_volume=components["armor"]["fur_volume_pct"] / 100.0,
    )
    boot_parts, boot_parents = build_heavy_boots(body_obj, joints, mats)
    gauntlet_parts, gauntlet_parents = build_armored_gauntlets(body_obj, joints, mats)
    tasset_parts, tasset_parents = build_hip_tassets(trousers_obj, joints, mats)

    taper_horizontal_section(body_obj, neck_center, transition_m=0.025, radial_scale=0.62)

    # Hip tassets are rigid metal lamellar plates mounted as RigidArmorHinge (BVH contact release against thighs);
    # Pauldrons are rigidly strapped directly to upper_arm.L/R so they move 1:1 with the arms over the shoulder gorget!
    hinged_names = {o.name for o in tasset_parts}

    fitted_bone_parents: dict[str, str] = {
        **{k: v for k, v in pauldron_parents.items() if k not in hinged_names},
        **boot_parents,
        **gauntlet_parents,
    }
    for obj in plate_parts:
        if obj.name.startswith("Thorgrim_Belt"):
            fitted_bone_parents[obj.name] = "pelvis"
        elif obj.name.startswith("Thorgrim_Plate_"):
            fitted_bone_parents[obj.name] = "spine_02"

    for obj in under_parts:
        if obj.name.startswith("Thorgrim_SleeveFurCuff_"):
            fitted_bone_parents[obj.name] = f"forearm.{obj.name[-1]}"
    fitted_all = [
        o for o in (*under_parts, *plate_parts, *pauldron_parts, *boot_parts, *gauntlet_parts)
        if o.name not in hinged_names
    ]
    bind_outfit_to_rig(rig_obj, body_obj, fitted_all, fitted_bone_parents)
    gauntlet_r_obj = next(o for o in gauntlet_parts if o.name == "Thorgrim_Gauntlet_R")

    # 4. Colliders on posed inner armor & body (inside-out hierarchical order)
    boot_colliders = [o for o in boot_parts if o.name.startswith("Thorgrim_Boot_")]
    inner_colliders = [
        body_obj, tunic_obj, trousers_obj, breastplate_obj, *boot_colliders, *pauldron_shells,
    ]
    if belt_obj is not None:
        inner_colliders.append(belt_obj)
    for col_obj in inner_colliders:
        add_collider(col_obj, outer=0.008, inner=0.003)

    torso_max_x = abs(joints["shoulder_R"][0]) * 0.90
    torso_legs_ref = copy_mesh_region(
        body_obj, "_ThorgrimTorsoLegsCollider", keep_face=lambda p: abs(p.x) <= torso_max_x,
    )
    bind_outfit_to_rig(rig_obj, body_obj, [torso_legs_ref], {})
    add_collider(torso_legs_ref, outer=0.008, inner=0.003)
    torso_legs_ref.hide_render = True
    torso_legs_ref.visible_camera = False
    torso_legs_ref.visible_diffuse = False
    torso_legs_ref.visible_glossy = False
    torso_legs_ref.visible_shadow = False

    # 5. Hierarchical soft Cloth stack: Front_Tabard (Layer 1) + ONE unified soft Fur_Cloak (Layer 2)
    cloth_layers, _cloth_trims = build_thorgrim_cloth_stack(
        torso_legs_ref=torso_legs_ref,
        breastplate_obj=breastplate_obj,
        trousers_obj=trousers_obj,
        boot_objs=boot_parts,
        pauldron_objs=pauldron_shells,
        rig_obj=rig_obj,
        joints=joints,
        mats=mats,
        settings=components,
        skirt_hem_z=job["skirt_hem_z"],
        layer_overrides=job.get("layer_overrides"),
    )
    front_tabard = cloth_layers[1][0]
    fur_cloak = cloth_layers[2][0]

    # 6. Keyframe heavy stomp walk, jump, idle, and attack motions
    motions = job.get("bake_motions", [])
    clips, breathe_profile = keyframe_thorgrim(
        rig_obj,
        boot_parts,
        motions,
        job["arm_offset_cm"] + components["body"]["arm_spacing_cm"],
        settings=components,
    )
    frame_end = bpy.context.scene.frame_end

    # Move to Rest Frame (Frame 12) for warhammer, belt lantern, hair, and beard placement
    bpy.context.scene.frame_set(12)
    bpy.context.view_layer.update()

    # 7. Warhammer built upright along +Z, bound strictly to attack clip via animate_handheld_prop (hidden in walk/idle!)
    hammer_objs, display_grip = build_warhammer(joints, mats)
    if "attack" in clips:
        shaft = next(o for o in hammer_objs if o.name == "Hammer_Shaft")
        animate_handheld_prop(
            hammer_objs, display_grip, rig_obj, "R", clips["attack"], HAMMER_GRIP,
            skin=gauntlet_r_obj, handle=shaft,
        )

    acc_parts, acc_parents, belt_swings, tasset_mounted = build_belt_accessories(
        rig_obj,
        [body_obj, trousers_obj, *cloth_layers[1], *tasset_parts],
        tasset_parts,
        joints,
        mats,
        belt_rx=belt_rx,
        belt_ry_f=belt_ry_f,
    )
    static_acc = [o for o in acc_parts if o.name in acc_parents]
    bind_outfit_to_rig(rig_obj, body_obj, static_acc, acc_parents)

    # Mount Hip Tassets (+ tasset-mounted pouches & blacksmith tools) and Front_Tabard on RigidArmorHinge
    armor_hinges: list[RigidArmorHinge] = []
    tasset_hinge_z = 0.5 * (joints["spine_waist"][2] + joints["pelvis"][2]) - 0.055
    for side, sign in (("L", 1.0), ("R", -1.0)):
        t_group = [o for o in tasset_parts if o.name.endswith(f"_{side}")] + tasset_mounted[side]
        thigh_blockers = [o for o in boot_parts if o.name == f"Thorgrim_ThighArmor_{side}"]
        if t_group:
            armor_hinges.append(make_rigid_armor_hinge(
                f"Thorgrim_TassetHinge_{side}",
                t_group,
                rig_obj,
                Vector((sign * (belt_rx + 0.010), 0.0, tasset_hinge_z)),
                parent_bone="pelvis",
                driver_bone=None,
                follow_ratio=0.0,
                driver_limit_deg=0.0,
                release_axis_world=Vector((0.0, -sign, 0.0)),
                max_release_deg=36.0,
                release_speed_deg_s=90.0,
                inertia_length_m=0.18,
                damping_ratio=0.65,
                blockers=[trousers_obj, *thigh_blockers],
            ))

    belt_hinge_z = 0.5 * (joints["spine_waist"][2] + joints["pelvis"][2]) - 0.010
    armor_hinges.append(make_rigid_armor_hinge(
        "Thorgrim_FrontTabardHinge",
        [front_tabard],
        rig_obj,
        Vector((0.0, -(belt_ry_f + 0.020), belt_hinge_z)),
        parent_bone="pelvis",
        driver_bone=None,
        follow_ratio=0.0,
        driver_limit_deg=0.0,
        release_axis_world=Vector((-1.0, 0.0, 0.0)),
        max_release_deg=55.0,
        release_speed_deg_s=46.0,
        inertia_length_m=0.28,
        damping_ratio=0.78,
        blockers=[torso_legs_ref, trousers_obj, *boot_parts],
    ))

    if "breathe" in clips:
        keyframe_blink_cycle(
            [head_obj, *features],
            clips["breathe"],
            blink_frames=breathe_profile.blink_frames,
            blink_duration=breathe_profile.blink_duration,
        )

    # 8. Wild swept-back copper hair + 3-braid articulated beard with runic cuffs
    spine02_armor = [
        breastplate_obj,
        *[o for o in plate_parts if fitted_bone_parents.get(o.name) == "spine_02" and o is not breastplate_obj],
        *[o for o in pauldron_parts if fitted_bone_parents.get(o.name) == "spine_02"],
    ]
    _, chain_groups = build_thorgrim_hair_and_beard(
        head_obj,
        metrics,
        spine02_armor,
        mats,
        beard_settings=components["beard"],
        back_blockers=[*spine02_armor, *cloth_layers[2], *pauldron_shells],
    )
    bind_head_and_neck(head_obj, rig_obj, head_frame, neck_bone="neck")
    bpy.context.view_layer.update()

    hair_beard_chains = bind_thorgrim_hair_and_beard_chains(
        rig_obj,
        chain_groups,
        stiffness_hz=components["beard"]["stiffness_hz"],
    )

    # Set up Fur_Cloak 4-segment spring chain AFTER keyframe_thorgrim so its pose bones keep QUATERNION mode!
    cloak_chains = setup_hair_spring_chains(
        rig_obj,
        [
            HairChainSpec(
                name="Fur_Cloak_Chain",
                meshes=(fur_cloak,),
                segments=4,
                parent_bone="spine_02",
                torso_bone="spine_02",
                root_z_m=None,
                stiffness_hz=2.3,
                max_joint_speed_deg_s=65.0,
                damping_ratio=0.82,
                air_drag=1.0,
                gravity_scale=0.65,
                limit_deg=22.0,
                outward_dir=(0.0, 1.0, 0.0),
                collider_clearance_m=0.045,
                torso_follow=0.0,
                axial_bounce=0.0,
            ),
        ],
    )

    # 9. Inside-out Physics Bake:
    #    (a) Rigid hip tassets & Front_Tabard arc hinge -> (b) Belt lantern pendulum against Front_Tabard
    #    -> (c) Unified 4-segment soft Fur_Cloak spring chain against torso/armor
    #    -> (d) Hair/beard spring chains against deforming Fur_Cloak & full chest/collar/gorget armor!
    bake_rigid_armor_hinges(rig_obj, armor_hinges, rest_frame=12, smooth_passes=1)
    bake_attachments(belt_swings, [])
    tasset_and_mounted = [*tasset_parts, *tasset_mounted["L"], *tasset_mounted["R"]]
    bake_swing_contacts_against(belt_swings, [*cloth_layers[1], *tasset_and_mounted, *boot_parts])

    cloak_torso_colliders = [body_obj, tunic_obj, breastplate_obj]
    if belt_obj is not None:
        cloak_torso_colliders.append(belt_obj)
    bake_hair_spring_chains(
        rig_obj,
        cloak_chains,
        torso_colliders=cloak_torso_colliders,
        deforming_torso_colliders=[trousers_obj],
        torso_margin_m=0.056,
    )

    pauldron_l = tuple(o for o in pauldron_shells if o.name.endswith("_L"))
    pauldron_r = tuple(o for o in pauldron_shells if o.name.endswith("_R"))
    bake_hair_spring_chains(
        rig_obj,
        hair_beard_chains,
        torso_colliders=[body_obj, tunic_obj],
        deforming_torso_colliders=[*spine02_armor, *cloth_layers[2]],
        bone_colliders=(
            HairBoneColliderSpec("head", (head_obj,), 0.012),
            HairBoneColliderSpec("upper_arm.L", pauldron_l, 0.026),
            HairBoneColliderSpec("upper_arm.R", pauldron_r, 0.026),
        ),
        torso_margin_m=0.038,
    )

    quiet_ranges = [(bpy.context.scene.frame_start, clips["idle"]["end"])]
    if breathe := clips.get("breathe"):
        quiet_ranges.append((breathe["start"], breathe["end"]))
    hold_quiet_groom(rig_obj, hair_beard_chains, quiet_ranges)

    bpy.context.scene.frame_set(12)
    bpy.context.view_layer.update()

    beard_groups = {name: chain_groups[name] for name in BEARD_CHAIN_NAMES}
    back_hair_meshes = [
        o for key in ("Hair_Back_0", "Hair_Back_1", "Hair_Back_2", "Hair_Back_3", "Hair_Back_4")
        for o in chain_groups.get(key, [])
    ]
    lantern_meshes = [m for swing in belt_swings for m in swing.meshes]
    belt_acc_meshes = [o for o in acc_parts if o not in lantern_meshes]

    register_thorgrim_checks(
        rig_obj,
        cloth_layers,
        body=body_obj,
        lower_body=torso_legs_ref,
        trousers=trousers_obj,
        breastplate=breastplate_obj,
        tassets=tasset_parts,
        pauldrons=pauldron_shells,
        boots=boot_parts,
        beard_groups=beard_groups,
        beard_undercoat=chain_groups["Beard_Undercoat"],
        hair_meshes=back_hair_meshes,
        head=head_obj,
        lantern_meshes=lantern_meshes,
        belt_accessories=belt_acc_meshes,
        chest_all=spine02_armor,
        hammer_meshes=hammer_objs,
    )

    qa_audit = audit_thorgrim_penetrations(
        body_obj=body_obj,
        trousers_obj=trousers_obj,
        breastplate_obj=breastplate_obj,
        tabards=cloth_layers[1],
        fur_cloak=cloth_layers[2],
        beard_meshes=[mesh for group in beard_groups.values() for mesh in group],
    )

    # 10. Render multi-angle inspection stills at Frame 12
    head_world_z = target_cz
    renders: dict[str, str] = {}

    def render_view(
        vname: str,
        loc: tuple[float, float, float],
        tgt: tuple[float, float, float],
        lens: float,
        rx_px: int,
        ry_px: int,
    ) -> None:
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
        for o in hammer_objs:
            o.hide_render = True
        render_view("bust_front", (0.0, -1.05, head_world_z - 0.08), (0.0, 0.0, head_world_z - 0.10), 75.0, 800, 800)
        render_view("bust_three_quarter", (-0.62, -0.88, head_world_z - 0.06), (0.0, 0.0, head_world_z - 0.10), 75.0, 800, 800)
        render_view("full_front", (0.0, -3.15, 0.78), (0.0, 0.0, 0.72), 58.0, 768, 1024)
        render_view("full_three_quarter", (-1.75, -2.75, 0.84), (0.0, 0.0, 0.72), 58.0, 768, 1024)
        render_view("full_side", (-3.10, -0.02, 0.76), (0.0, 0.0, 0.72), 62.0, 768, 1024)
        render_view("full_back", (0.0, 3.15, 0.78), (0.0, 0.0, 0.72), 58.0, 768, 1024)
        for o in hammer_objs:
            o.hide_render = False

    return AssemblyScene(
        cloth_layers={},
        review_frame=12,
        animation_name=rig_obj.animation_data.action.name,
        renders=renders,
        render_only_objects=(bpy.data.objects["StudioFloor"],),
        report={
            "topology": topo.to_dict(),
            "rig": rig_stats,
            "clips": clips,
            "penetration_audit_frame12": qa_audit,
        },
    )
