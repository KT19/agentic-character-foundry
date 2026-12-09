"""Small scenes for integration checks executed by Blender's Python interpreter."""

import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.engine.blender.anime_face.head_mesh import build_anime_head_mesh
from app.engine.blender.surface_profile import measure_underside_section, sample_surface_profile
from app.engine.blender.assembly_export import export_assembly_glb
from app.engine.blender.assembly_inspection import AssemblySurfaceTrace, SecondaryMotionTrace, register_physics_checks
from app.engine.blender.flexible_tether import bake_flexible_tethers, make_flexible_tether
from app.engine.blender.handheld_prop import CylindricalGrip, FINGERS, animate_handheld_prop
from app.engine.blender.layered_outfit.hierarchical_cloth import (
    add_cloth_collision_targets, add_moving_cloth_collider, bake_hierarchical_cloth_layers, collision_collection,
)
from app.engine.blender.layered_outfit.hanging_panel import HangingPanelSpec, bake_hanging_panel
from app.engine.blender.motion_curves import sample_vector_curve
from app.engine.blender.secondary_attachments import (
    FlexAttachment, SwingContact, bake_attachments, bake_swing_contacts_against, make_swing_attachment,
)
from app.workers.inspect_motion import inspect_motion


def make_rig() -> bpy.types.Object:
    data = bpy.data.armatures.new("Rig")
    rig = bpy.data.objects.new("Rig", data)
    bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    bone = data.edit_bones.new("Anchor")
    bone.head = (0, 0, 0)
    bone.tail = (0, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    return rig


def make_panel(name: str, *, rig: bpy.types.Object | None = None) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(-.1, 0, 0), (.1, 0, 0), (.1, 0, .24), (-.1, 0, .24)], [], [(0, 1, 2, 3)])
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if rig is not None:
        obj.parent = rig
        group = obj.vertex_groups.new(name="Anchor")
        group.add([0, 1, 2, 3], 1.0, "REPLACE")
        armature = obj.modifiers.new("Armature", "ARMATURE")
        armature.object = rig
        armature.use_deform_preserve_volume = True
    return obj


def world_points(obj: bpy.types.Object) -> list[Vector]:
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return [evaluated.matrix_world @ vertex.co for vertex in evaluated.data.vertices]


def planted_gait(directory: Path) -> None:
    from app.engine.blender.locomotion import GaitProfile, place_gait_feet, sample_gait
    from app.engine.blender.parametric_body.deform import apply_body_parameters
    from app.engine.blender.parametric_body.rig import build_rig_for_body, reset_pose
    from app.engine.blender.parametric_body.template_mesh import build_base_body_mesh

    body, _ = build_base_body_mesh(name="Body", subdiv_levels=0)
    joints = apply_body_parameters(body, [v.co.copy() for v in body.data.vertices], {})
    rig, _ = build_rig_for_body(body, joints)
    gait = GaitProfile(frames=33, cycle_frames=16, speed=0.018, sway_m=0.015,
                       hip_swing_deg=22, knee_lift_deg=35, lower_spine_pitch_deg=3,
                       chest_pitch_deg=4, head_pitch_deg=-2, arm_lift_deg=8, arm_ramp_deg=3,
                       arm_swing_deg=15, elbow_flex_deg=15, finger_curl=0.4, bounce_m=0)
    origin = Vector((0, -0.3, 0))
    pelvis = rig.pose.bones["pelvis"]
    for frame in range(1, gait.frames + 1):
        reset_pose(rig)
        lift, travel, lateral = sample_gait(rig, frame, profile=gait, arm_rest_deg=-14)
        pelvis.location = pelvis.bone.matrix_local.to_3x3().inverted() @ (origin + Vector((lateral, -travel, lift)))
        bpy.context.view_layer.update()
        place_gait_feet(rig, frame, origin, profile=gait, step_height_m=0.08)
        bpy.context.view_layer.update()
        feet = {side: rig.pose.bones[f"foot.{side}"] for side in ("L", "R")}
        if frame <= 9:
            stance = feet["L"]
            assert (stance.head - stance.bone.head_local - origin).length < 0.0001
        if frame == 5:
            assert abs(feet["R"].head.z - feet["R"].bone.head_local.z - 0.042) < 0.0001
        if frame == gait.frames:
            for foot in feet.values():
                target = foot.bone.head_local + origin + Vector((0, -travel, 0))
                assert (foot.head - target).length < 0.0001


def export_round_trip(directory: Path) -> None:
    rig = make_rig()
    rig.location.x = .2
    panel = make_panel("Panel", rig=rig)
    panel.location.z = .1
    panel.shape_key_add(name="Basis")
    folds = panel.shape_key_add(name="Hem fold")
    folds.data[0].co.y = -.065
    folds.value = 1
    render_backdrop = make_panel("RenderBackdrop")
    render_backdrop.select_set(True)
    pose = rig.pose.bones["Anchor"]
    pose.rotation_mode = "XYZ"
    pose.location.x = .15
    pose.rotation_euler.y = .24
    for channel in ("location", "rotation_euler"):
        pose.keyframe_insert(data_path=channel, frame=1)
    bpy.context.scene.frame_set(1)
    expected = world_points(panel)
    names = set(bpy.data.objects.keys())
    meshes = set(bpy.data.meshes.keys())

    blend = directory / "source.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    glb = directory / "export.glb"
    export_assembly_glb(glb, [panel], animation_name="Timeline", render_only_objects=(render_backdrop,))
    assert panel.name == "Panel" and set(bpy.data.objects.keys()) == names
    assert set(bpy.data.meshes.keys()) == meshes
    assert bpy.context.selected_objects == [render_backdrop]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(glb))
    bpy.context.scene.frame_set(1)
    assert "RenderBackdrop" not in bpy.data.objects
    imported = world_points(bpy.data.objects["Panel"])
    assert len(imported) == len(expected)
    assert all(min((actual - target).length for actual in imported) < 2e-5 for target in expected)

    bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
    assert "Panel" in bpy.data.objects


def hanging_panel(directory: Path) -> None:
    rig = make_rig()
    panel = make_panel("HangingPanel", rig=rig)
    pose = rig.pose.bones["Anchor"]
    scene = bpy.context.scene
    scene.frame_end = 72
    for frame, x in ((1, 0), (10, 0), (12, .11), (22, .17), (30, .17), (72, .17)):
        pose.location.x = x
        pose.keyframe_insert(data_path="location", frame=frame)
    scene.frame_set(5)
    bake_hanging_panel(panel, rig, HangingPanelSpec("Anchor", (0, -1, 0), .20, .06, 8, .55, .001, .028, .012))
    assert scene.frame_current == 5
    blend = directory / "hanging.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
    scene = bpy.context.scene
    rig, panel = bpy.data.objects["Rig"], bpy.data.objects["HangingPanel"]
    anchor = rig.pose.bones["Anchor"]
    rest = [vertex.co.copy() for vertex in panel.data.vertices]
    hem = []
    for frame in range(1, scene.frame_end + 1):
        scene.frame_set(frame)
        inverse = anchor.bone.matrix_local @ anchor.matrix.inverted() @ rig.matrix_world.inverted()
        offsets = [inverse @ point - original for point, original in zip(world_points(panel), rest, strict=True)]
        assert offsets[2].length < 1e-6 and offsets[3].length < 1e-6
        assert -1e-6 - .012 <= offsets[0].x <= .012 + 1e-6
        hem.append(offsets[0].length)
    assert max(hem) > .005 and hem[-1] < 1e-5


def attachments(directory: Path) -> None:
    scene = bpy.context.scene
    scene.frame_end = 72
    anchor = bpy.data.objects.new("Anchor", None)
    bpy.context.collection.objects.link(anchor)
    for frame, x in ((1, 0), (10, 0), (12, .11), (22, .17), (30, .17), (72, .17)):
        anchor.location.x = x
        anchor.keyframe_insert(data_path="location", frame=frame)
    scene.frame_set(5)
    ornament = make_panel("Pendant")
    ornament.location.z = -.1
    swing = make_swing_attachment("Hinge", (ornament,), anchor, Vector(), length_m=.1, damping_ratio=.55, limit_deg=16)
    trim = make_panel("Trim")
    flex = FlexAttachment(trim, lambda: anchor.matrix_world.copy(), Vector(), (1, 1, 0, 0),
                          (Vector((1, 0, 0)),), .007, 4, .55)
    bake_attachments([swing], [flex])
    assert scene.frame_current == 5
    path = directory / "attachments.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
    scene = bpy.context.scene
    hinge, trim = bpy.data.objects["Hinge"], bpy.data.objects["Trim"]
    angles, flex_values = [], []
    for frame in range(1, scene.frame_end + 1):
        scene.frame_set(frame)
        angles.append(hinge.rotation_quaternion.angle)
        points = world_points(trim)
        flex_values.append(abs(points[0].x + .1))
        assert abs(points[2].x - .1) < 1e-6 and abs(points[3].x + .1) < 1e-6
        assert hinge.location.length < 1e-6
    assert .08 < max(angles) < .28
    assert .004 < max(flex_values) <= .007001
    assert angles[-1] < .005 and flex_values[-1] < 1e-5


def attachment_contact(_: Path) -> None:
    scene = bpy.context.scene
    scene.frame_end = 3
    anchor = bpy.data.objects.new("Anchor", None)
    bpy.context.collection.objects.link(anchor)
    pendant = make_panel("Pendant")
    pendant.location.z = -.35
    blocker = make_panel("Blocker")
    blocker.data.vertices[0].co = (-.12, -.015, -.22)
    blocker.data.vertices[1].co = (.12, -.015, -.22)
    blocker.data.vertices[2].co = (.12, .015, -.22)
    blocker.data.vertices[3].co = (-.12, .015, -.22)
    contact = SwingContact((pendant,), (), Vector((0, -1, 0)), 20)
    swing = make_swing_attachment("Hinge", (pendant,), anchor, Vector(), length_m=.24, damping_ratio=.55,
                                  limit_deg=16, contact=contact)
    bake_attachments([swing], [])
    assert swing.mount.rotation_quaternion.angle < 1e-6
    bake_swing_contacts_against([swing], [blocker])
    assert swing.mount.location.length < 1e-6
    assert .05 < swing.mount.rotation_quaternion.angle < .20
    points = world_points(pendant)
    assert min(point.y for point in points) < -.015


def flexible_tether(directory: Path) -> None:
    scene = bpy.context.scene
    scene.frame_end = 60
    anchor = bpy.data.objects.new("Belt", None)
    bpy.context.collection.objects.link(anchor)
    for frame, z in ((1, 0), (8, 0), (15, .14), (22, .19), (28, .14), (35, 0), (60, 0)):
        anchor.location.z = z
        anchor.keyframe_insert(data_path="location", frame=frame)
    scene.frame_set(1)
    ornament = make_panel("Pendant")
    ornament.location = (.030, 0, -.13)
    swing = make_swing_attachment(
        "Hinge", (ornament,), anchor, Vector(), length_m=.10, damping_ratio=.6, limit_deg=15,
        center_of_mass=Vector((.030, 0, -.09)), slack_travel_m=.010,
    )
    tether = make_flexible_tether("Cord", swing.mount, Vector((.030, 0, -.05)), Vector((0, -1, 0)),
                                  slack_m=.005, radius=.0015, material=bpy.data.materials.new("Cord"), uv_rect=(0, 0, 1, 1))
    bake_attachments([swing], [])
    bake_flexible_tethers([tether])
    file = directory / "tether.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(file))
    bpy.ops.wm.open_mainfile(filepath=str(file), use_scripts=False)
    scene = bpy.context.scene
    anchor, hinge, cord = (bpy.data.objects[name] for name in ("Belt", "Hinge", "Cord"))
    trace = SecondaryMotionTrace({hinge, cord})
    for frame in range(1, scene.frame_end + 1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        trace.record(frame, graph)
        points = world_points(cord)
        start = sum(points[:8], Vector()) / 8
        end = sum(points[-8:], Vector()) / 8
        assert (start - anchor.matrix_world.translation).length < 2e-6
        assert (end - hinge.matrix_world @ Vector((.030, 0, -.05))).length < 2e-6
    report = trace.to_dict()
    assert report["swings"]["Hinge"]["max_swing_deg"]["value"] > 2
    slack = report["tethers"]["Cord"]
    assert slack["max_length_error_m"]["value"] < 1e-5
    assert slack["max_slack_m"]["value"] - slack["min_slack_m"]["value"] > .001


def moving_cloth_collider(_: Path) -> None:
    scene = bpy.context.scene
    scene.use_gravity = False
    count = 17
    points = [((x - 8) * .02, (y - 8) * .02, 0) for y in range(count) for x in range(count)]
    faces = [(i, i + 1, i + 1 + count, i + count) for i in range(count * (count - 1)) if i % count != count - 1]
    mesh = bpy.data.meshes.new("Cloth")
    mesh.from_pydata(points, [], faces)
    panel = bpy.data.objects.new("Cloth", mesh)
    bpy.context.collection.objects.link(panel)
    seams = [i for i in range(len(points)) if i // count in (0, count - 1) or i % count in (0, count - 1)]
    pin = panel.vertex_groups.new(name="Seams")
    pin.add(seams, 1.0, "REPLACE")
    cloth = panel.modifiers.new("Cloth", "CLOTH")
    cloth.settings.vertex_group_mass = pin.name
    cloth.settings.quality = 12
    cloth.collision_settings.collision_quality = 6
    cloth.collision_settings.distance_min = .003
    cloth.collision_settings.collection = collision_collection("Cloth blockers", [])

    mount = bpy.data.objects.new("Mount", None)
    bpy.context.collection.objects.link(mount)
    bpy.ops.mesh.primitive_cube_add(size=.055)
    payload = bpy.context.object
    payload.parent = mount
    for frame, z in ((1, .095), (12, .047), (28, -.014), (38, -.014)):
        mount.location.z = z
        mount.keyframe_insert(data_path="location", frame=frame)
    scene.frame_set(1)
    proxy = add_moving_cloth_collider("Pendant collider", mount, [payload], gap_m=.002, snapshot_animation=True)
    layers = {1: [panel]}
    bake_hierarchical_cloth_layers(layers, frame_end=38)
    scene.frame_set(38)
    assert abs(world_points(panel)[len(points) // 2].z) < 1e-5

    add_cloth_collision_targets([panel], [proxy])
    assert AssemblySurfaceTrace([panel]).results[panel.name]["moving_cloth_colliders"] == [proxy.name]
    scene.frame_set(1)
    bake_hierarchical_cloth_layers(layers, frame_end=38)
    scene.frame_set(38)
    deformed = world_points(panel)
    assert deformed[len(points) // 2].z < -.025
    assert max(abs(deformed[index].z) for index in seams) < 1e-5
    cloth_tree = BVHTree.FromPolygons(deformed, faces)
    payload_tree = BVHTree.FromPolygons(world_points(payload), [tuple(face.vertices) for face in payload.data.polygons])
    assert not cloth_tree.overlap(payload_tree)
    before = world_points(proxy)
    mount.location.z += .1
    mount.keyframe_insert(data_path="location", frame=38)
    scene.frame_set(38)
    assert abs(mount.location.z - .086) < 1e-6
    assert all((a - b).length < 1e-6 for a, b in zip(before, world_points(proxy), strict=True))


def inspection(directory: Path) -> None:
    rig = make_rig()
    panel = make_panel("FreeHanging", rig=rig)
    blocker = make_panel("FarBlocker")
    missing = make_panel("OtherBlocker")
    blocker.location.y = -2
    missing.location.y = -3
    pose = rig.pose.bones["Anchor"]
    for frame in (1, 4):
        pose.keyframe_insert(data_path="location", frame=frame)
    rig["assembly_clips"] = json.dumps({"jump": {"start": 1, "end": 4, "touchdown": 3}})
    rig["assembly_soles"] = json.dumps({"R": [panel.name]})
    register_physics_checks(rig, {"panel": ([panel], [blocker, missing])}, [panel, missing])
    blend = directory / "contact-checks.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
    options = {"motion": "jump", "rig_name": None, "action_name": None, "frame_step": 2, "contacts": []}
    complete = inspect_motion(options)
    assert complete["contacts"]["physics/panel"]["status"] == "clear"
    assert complete["frames_checked"] == [1, 3, 4]
    assert complete["touchdown_frame"] == 3
    assert complete["jump_trace"][0]["sole_clearance_m"] == {"R": 0.0}

    bpy.data.objects.remove(bpy.data.objects["OtherBlocker"], do_unlink=True)
    report = inspect_motion(options)
    contact = report["contacts"]["physics/panel"]
    assert contact["pair_count"] == 1 and contact["status"] == "unavailable"
    assert contact["missing_meshes"] == report["missing_surfaces"] == ["OtherBlocker"]

    keys = ((1, (0, 0, 0)), (5, (1, 1, 0)), (9, (3, 0, 0)))
    center = sample_vector_curve(keys, 5)
    assert tuple(center) == (1, 1, 0)
    left_slope = (center - sample_vector_curve(keys, 4.99)) * 100
    right_slope = (sample_vector_curve(keys, 5.01) - center) * 100
    assert (left_slope - right_slope).length < .01


def grip_inspection(directory: Path) -> None:
    scene = bpy.context.scene
    rig = make_rig()
    hand = rig.pose.bones["Anchor"]
    hand.name = "hand.R"
    grip = CylindricalGrip((0, .1, -.02), (1, .2, 0), .015, .04,
                           {finger: ((0, 0, 0),) * 3 for finger in FINGERS})
    rest_grip = hand.matrix @ grip.hand_matrix()
    groups = ("hand.R", *(f"{finger}_01.R" for finger in FINGERS))
    patch = (.0158, 0, 0), (.016, .003, 0), (.016, 0, .002)
    points, one_sided_points, faces = [], [], []
    for index, angle in enumerate((0, 180, 90, 120, 140, 160)):
        axial_offset = Vector((0, 0, index - 2.5)) * .012
        rotation = Matrix.Rotation(math.radians(angle), 3, "Z")
        points.extend(rest_grip @ (axial_offset + rotation @ Vector(point)) for point in patch)
        one_sided_points.extend(rest_grip @ (axial_offset + Vector(point)) for point in patch)
        faces.append((index * 3, index * 3 + 1, index * 3 + 2))
    skin_data = bpy.data.meshes.new("Skin")
    skin_data.from_pydata(points, [], faces)
    skin = bpy.data.objects.new("Skin", skin_data)
    bpy.context.collection.objects.link(skin)
    for name, face in zip(groups, faces):
        skin.vertex_groups.new(name=name).add(list(face), 1, "REPLACE")
    skin.parent = rig
    skin.parent_type = "BONE"
    skin.parent_bone = hand.name
    bpy.context.view_layer.update()
    skin.matrix_world = Matrix.Identity(4)
    skin.shape_key_add(name="Basis")
    one_sided = skin.shape_key_add(name="One-sided contact")
    for vertex, point in zip(one_sided.data, one_sided_points):
        vertex.co = point
    for frame, value in ((3, 0), (4, 1), (5, 0)):
        one_sided.value = value
        one_sided.keyframe_insert(data_path="value", frame=frame)

    for frame, position in ((1, 0), (2, 0), (3, .08), (4, .14), (5, .2), (6, .25)):
        hand.location.x = position
        hand.keyframe_insert(data_path="location", frame=frame)
    scene.frame_set(1)
    bpy.ops.mesh.primitive_cylinder_add(radius=grip.radius_m, depth=.4)
    shaft = bpy.context.object
    shaft.name = "Prop_Shaft"
    shaft.location.x = 1
    bpy.ops.mesh.primitive_cube_add(size=.0035, location=(1, 0, .14))
    fitting = bpy.context.object
    fitting.name = "Prop_Fitting"
    bpy.context.view_layer.update()
    clip = {"start": 2, "end": 6}
    rig["assembly_clips"] = json.dumps({"attack": clip})
    mount = animate_handheld_prop([shaft, fitting], shaft.location.copy(), rig, "R", clip, grip,
                                  skin=skin, handle=shaft)
    scene.frame_set(3)
    expected = hand.matrix @ grip.hand_matrix()
    assert (mount.matrix_world.translation - expected.translation).length < 1e-6
    assert (mount.matrix_world.col[2] - expected.col[2]).length < 1e-6
    scene.frame_set(5)
    mount.location.x += .1
    mount.keyframe_insert(data_path="location", frame=5)
    fitting.keyframe_insert(data_path="location", frame=5)
    fitting.location = (.0168, 0, -.03)
    fitting.keyframe_insert(data_path="location", frame=6)
    file = directory / "grip.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(file))
    bpy.ops.wm.open_mainfile(filepath=str(file), use_scripts=False)
    options = {"motion": "attack", "rig_name": None, "action_name": None, "frame_step": 1, "contacts": []}
    report = inspect_motion(options)["grips"]["Prop_Mount"]
    assert report["failed_frames"] == [4, 5, 6], report
    assert all(row["contact_regions"] == sorted(("palm", *FINGERS)) for row in report["frames"][:2]), report
    assert report["frames"][2]["largest_open_arc_deg"] > 200, report
    assert report["frames"][3]["contact_regions"] == [], report
    assert report["frames"][4]["outside_grip_intersections"] == ["Prop_Fitting"], report


def quiet_fringe(_: Path) -> None:
    from app.engine.blender.anime_hair.drape import _clearance_target
    from app.engine.blender.anime_hair.physics import _BoneLocalBVHCollider
    from app.engine.blender.anime_hair.quiet_motion import smooth_baked_rotations
    from app.engine.blender.motion_quality import measure_relative_steps

    rig = make_rig()
    bpy.ops.object.mode_set(mode="EDIT")
    strand = rig.data.edit_bones.new("Strand")
    strand.parent = rig.data.edit_bones["Anchor"]
    strand.head = (0, 0, 1)
    strand.tail = (0, 0, 1.2)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj = make_panel("Fringe")
    obj.parent = rig
    obj.parent_type = "BONE"
    obj.parent_bone = "Strand"
    bone = rig.pose.bones["Strand"]
    # A small one-frame reversal passes the displacement limit but has a visible change in velocity.
    for frame in range(8, 25):
        rig.location.x = frame * .01
        rig.keyframe_insert(data_path="location", frame=frame)
        rotation = Quaternion((0, 1, 0), 0.005 if frame == 16 else 0)
        bone.rotation_quaternion = -rotation if frame == 15 else rotation
        bone.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    before = measure_relative_steps(rig, "Anchor", [obj], 8, 24)["Fringe"]
    assert before["max_step_mm"] < 2
    assert before["max_acceleration_mm_per_frame2"] > 0.8
    assert before["acceleration_frame"] == 16
    smooth_baked_rotations(rig, ["Strand"], 8, 24, sigma_frames=2)
    after = measure_relative_steps(rig, "Anchor", [obj], 8, 24)["Fringe"]
    assert after["max_acceleration_mm_per_frame2"] < 0.2

    # A spike at the last displayed frame must be filtered using the
    # surrounding simulation rather than restored as a boundary pose.
    bpy.context.scene.frame_end = 40
    for frame in range(8, 30):
        bone.rotation_quaternion = Quaternion((0, 1, 0), 0.005 if frame == 24 else 0)
        bone.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    before = measure_relative_steps(rig, "Anchor", [obj], 20, 24)["Fringe"]
    smooth_baked_rotations(rig, ["Strand"], 8, 24, sigma_frames=2)
    after = measure_relative_steps(rig, "Anchor", [obj], 20, 24)["Fringe"]
    assert after["max_acceleration_mm_per_frame2"] < before["max_acceleration_mm_per_frame2"] * 0.2

    # An open surface only produces a correction within the contact shell,
    # and the correction vanishes continuously as a strand leaves it.
    panel = make_panel("Open contact panel")
    graph = bpy.context.evaluated_depsgraph_get()
    collider = _BoneLocalBVHCollider(panel.matrix_world.inverted(), [panel], graph)
    assert collider.contact_offset(Vector((0, 0.001, .12)), .010).y < -.010
    assert collider.contact_offset(Vector((0, 0.0319, .12)), .010).length < .00001
    assert collider.contact_offset(Vector((0, 0.033, .12)), .010).length == 0
    outward = Vector((0, -1, 0))
    assert _clearance_target(collider.bvh, Vector((0, -.021, .12)), .010, outward) is None
    target = _clearance_target(collider.bvh, Vector((0, .020, .12)), .010, outward)
    assert target is not None and abs(target.y + .0106) < 1e-6

    from app.engine.blender.mesh_utils import EXTERIOR_MATERIAL_INDEX

    points = [vertex.co.copy() for vertex in panel.data.vertices]
    panel.data.clear_geometry()
    panel.data.from_pydata([*points, *(p + Vector((0, .06, 0)) for p in points)], [],
                           [(0, 1, 2, 3), (4, 5, 6, 7)])
    panel.data.materials.append(bpy.data.materials.new("First material"))
    panel.data.materials.append(bpy.data.materials.new("Second material"))
    panel.data.polygons[1].material_index = 1
    point = Vector((0, .055, .12))
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    untagged = _BoneLocalBVHCollider(Matrix.Identity(4), [panel], graph)
    assert abs(untagged.signed_clearance(point)[0] - .005) < 1e-6
    panel[EXTERIOR_MATERIAL_INDEX] = 0
    tagged = _BoneLocalBVHCollider(Matrix.Identity(4), [panel], graph)
    assert abs(tagged.signed_clearance(point)[0] + .055) < 1e-6


def head_profile(directory: Path) -> None:
    from app.engine.blender.anime_face.ear_mesh import EarShape, build_auricle
    from app.engine.blender.anime_face.neck import bind_head_and_neck, create_head_frame

    params = dict(head_width_scale=0.96, head_height_scale=1.0, jaw_width_scale=0.86,
                  chin_length_scale=0.9, cheek_fullness=0.26, nose_height_offset_mm=-1.2,
                  nose_projection_mm=9.4, eye_spacing_scale=1.06, eye_width_scale=1.08,
                  eye_height_scale=0.88, eye_outer_lift=0.24, mouth_width_scale=1.06)
    for with_neck in (False, True):
        angles = [math.tau * i / 64 for i in range(64)]
        neck = [Vector((0.038 * math.cos(a), 0.012 + 0.036 * math.sin(a), 1.425)) for a in angles]
        head, _ = build_anime_head_mesh(params, neck_base=neck if with_neck else None)
        bm = bmesh.new()
        bm.from_mesh(head.data)
        assert all(e.is_manifold or e.is_boundary for e in bm.edges)
        assert all(f.calc_area() > 1e-14 for f in bm.faces)
        # A single welded mouth cavity. Open loops belong to eyes or neck.
        assert all(abs(v.co.x) > 0.008 or v.co.z < 1.43
                   for e in bm.edges if e.is_boundary for v in e.verts)
        bm.free()
        nose, lip, chin, miss = sample_surface_profile(head, [
            Vector((0, -0.3, z)) for z in (1.518, 1.496, 1.465, 1.8)
        ], Vector((0, 1, 0)))
        assert miss is None
        assert nose.y < lip.y < chin.y
        assert chin.y - nose.y < 0.025
        assert all(poly.loop_total == 4 for poly in head.data.polygons)
        assert not head.modifiers
        keys = head.data.shape_keys.key_blocks
        assert max((v.co - base.co).length for v, base in zip(keys["blink"].data, keys[0].data)) > 0.008
        if with_neck:
            throat, under_chin = sample_surface_profile(
                head, [Vector((0, -0.3, z)) for z in (1.438, 1.462)], Vector((0, 1, 0)),
            )
            assert throat.y - under_chin.y > 0.015
            chin_z, crest_z, throat_z = measure_underside_section(head, (-60, -46, -32))
            assert crest_z > chin_z + 0.4
            assert crest_z > throat_z + 3.0
            skin = bpy.data.materials.new("Ear skin")
            ear, stud = build_auricle(head, skin, side="L", center_y=-.008, center_z=1.523,
                                      shape=EarShape(.0148, .0245, .0115))
            assert ear.data.uv_layers.active is not None and stud.x > 0
            bm = bmesh.new()
            bm.from_mesh(ear.data)
            assert all(edge.is_manifold for edge in bm.edges)
            assert all(3 <= len(face.verts) <= 4 and face.calc_area() > 1e-14 for face in bm.faces)
            bm.free()

            rig = make_rig()
            bpy.ops.object.mode_set(mode="EDIT")
            skull = rig.data.edit_bones.new("Skull")
            skull.head = (0, 0, 1.46)
            skull.tail = (0, 0, 1.62)
            skull.parent = rig.data.edit_bones["Anchor"]
            bpy.ops.object.mode_set(mode="OBJECT")
            frame = create_head_frame(rig, "Skull", Vector())
            bind_head_and_neck(head, rig, frame, neck_bone="Anchor")
            before = world_points(head)
            ear_local = frame.matrix_world.inverted() @ ear.matrix_world.translation
            rig.pose.bones["Skull"].rotation_mode = "XYZ"
            rig.pose.bones["Skull"].rotation_euler.z = .4
            bpy.context.view_layer.update()
            after = world_points(head)
            foot = min(range(len(before)), key=lambda i: before[i].z)
            nose_index = min(range(len(before)), key=lambda i: before[i].y)
            assert (after[foot] - before[foot]).length < .0001
            assert (after[nose_index] - before[nose_index]).length > .01
            assert (frame.matrix_world @ ear_local - ear.matrix_world.translation).length < .0001

            # An animated, skinned face and a rigid bone attachment must export together.
            skull_pose = rig.pose.bones["Skull"]
            skull_pose.keyframe_insert(data_path="rotation_euler", frame=1)
            skull_pose.rotation_euler.z = 0
            skull_pose.keyframe_insert(data_path="rotation_euler", frame=2)
            blink = head.data.shape_keys.key_blocks["blink"]
            blink.keyframe_insert(data_path="value", frame=1)
            blink.value = 1
            blink.keyframe_insert(data_path="value", frame=2)
            from app.engine.gltf_binary import read_glb

            path = directory / "portrait.glb"
            export_assembly_glb(path, [], animation_name=rig.animation_data.action.name)
            gltf = read_glb(path).gltf
            nodes = gltf["nodes"]
            head_node = next(index for index, node in enumerate(nodes) if node.get("name") == head.name)
            assert "skin" in nodes[head_node]
            assert {c["target"]["path"] for action in gltf["animations"] for c in action["channels"]
                    if c["target"].get("node") == head_node} == {"weights"}


if __name__ == "__main__":
    case, temporary = sys.argv[-2:]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    cases = {"planted_gait": planted_gait, "export_round_trip": export_round_trip, "bake_hanging_panel": hanging_panel,
             "attachments": attachments, "attachment_contact": attachment_contact,
             "flexible_tether": flexible_tether, "moving_cloth_collider": moving_cloth_collider, "inspection": inspection,
             "grip_inspection": grip_inspection, "head_profile": head_profile, "quiet_fringe": quiet_fringe}
    cases[case](Path(temporary))
