"""Automatic 53-bone humanoid + 5-finger rig builder and declarative pose controller."""
from __future__ import annotations

import math
from typing import Any, Mapping

import bpy
from mathutils import Euler, Vector

from ..mesh_utils import limit_skin_influences

FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")


def _v(joints: Mapping[str, list[float]], key: str) -> Vector:
    return Vector(joints[key])


def _add_bone(
    edit_bones: bpy.types.ArmatureEditBones,
    name: str,
    head: Vector,
    tail: Vector,
    parent: bpy.types.EditBone | None = None,
    roll_z: Vector | None = None,
    use_connect: bool = False,
) -> bpy.types.EditBone:
    bone = edit_bones.new(name)
    bone.head = head
    if (tail - head).length < 1e-4:
        tail = head + Vector((0.0, 0.0, 0.01))
    bone.tail = tail
    if parent is not None:
        bone.parent = parent
        bone.use_connect = use_connect
    if roll_z is not None:
        bone.align_roll(roll_z)
    return bone


def build_rig_for_body(
    body_obj: bpy.types.Object,
    joints: Mapping[str, list[float]],
    rig_name: str = "ParametricRig",
) -> tuple[bpy.types.Object, dict[str, Any]]:
    """Build a 53-bone armature from regressed joints and bind with Bone Heat + Preserve Volume."""
    arm_data = bpy.data.armatures.new(rig_name)
    arm_data.display_type = "STICK"
    rig_obj = bpy.data.objects.new(rig_name, arm_data)
    bpy.context.collection.objects.link(rig_obj)

    bpy.ops.object.select_all(action="DESELECT")
    rig_obj.select_set(True)
    bpy.context.view_layer.objects.active = rig_obj
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    fwd = Vector((0.0, -1.0, 0.0))
    up_z = Vector((0.0, 0.0, 1.0))

    pelvis = _add_bone(eb, "pelvis", _v(joints, "pelvis"), _v(joints, "spine_waist"), None, roll_z=fwd)
    spine_01 = _add_bone(eb, "spine_01", _v(joints, "spine_waist"), _v(joints, "spine_chest"), pelvis, roll_z=fwd, use_connect=True)
    spine_02 = _add_bone(eb, "spine_02", _v(joints, "spine_chest"), _v(joints, "neck"), spine_01, roll_z=fwd, use_connect=True)
    neck = _add_bone(eb, "neck", _v(joints, "neck"), _v(joints, "head"), spine_02, roll_z=fwd, use_connect=True)
    _add_bone(eb, "head", _v(joints, "head"), _v(joints, "head_top"), neck, roll_z=fwd, use_connect=True)

    for side in ("R", "L"):
        sx = -1.0 if side == "R" else 1.0
        sh = _v(joints, f"shoulder_{side}")
        el = _v(joints, f"elbow_{side}")
        wr = _v(joints, f"wrist_{side}")
        palm = _v(joints, f"palm_{side}")

        arm_vec = (wr - sh).normalized()
        dorsal = arm_vec.cross(fwd).normalized()
        if dorsal.z < 0:
            dorsal = -dorsal
        if dorsal.x * sx < 0:
            dorsal = -dorsal

        clav = _add_bone(eb, f"clavicle.{side}", _v(joints, f"clavicle_{side}"), sh, spine_02, roll_z=up_z)
        u_arm = _add_bone(eb, f"upper_arm.{side}", sh, el, clav, roll_z=dorsal, use_connect=True)
        fa_mid = el.lerp(wr, 0.52)
        f_arm = _add_bone(eb, f"forearm.{side}", el, fa_mid, u_arm, roll_z=dorsal, use_connect=True)
        f_twist = _add_bone(eb, f"forearm_twist.{side}", fa_mid, wr, f_arm, roll_z=dorsal, use_connect=True)
        hand = _add_bone(eb, f"hand.{side}", wr, palm, f_twist, roll_z=dorsal, use_connect=True)

        for fname in FINGER_NAMES:
            pts = [_v(joints, f"{fname}_{side}_{k}") for k in range(4)]
            f_roll = (
                (dorsal * 0.65 + fwd * 0.55 + Vector((sx * 0.5, 0.0, 0.0))).normalized()
                if fname == "thumb"
                else dorsal
            )
            parent_b = hand
            for seg in range(3):
                parent_b = _add_bone(
                    eb, f"{fname}_0{seg + 1}.{side}", pts[seg], pts[seg + 1],
                    parent=parent_b, roll_z=f_roll, use_connect=(seg > 0),
                )

    for side in ("R", "L"):
        thigh = _add_bone(eb, f"thigh.{side}", _v(joints, f"hip_{side}"), _v(joints, f"knee_{side}"), pelvis, roll_z=fwd)
        shin = _add_bone(eb, f"shin.{side}", _v(joints, f"knee_{side}"), _v(joints, f"ankle_{side}"), thigh, roll_z=fwd, use_connect=True)
        foot = _add_bone(eb, f"foot.{side}", _v(joints, f"ankle_{side}"), _v(joints, f"ball_{side}"), shin, roll_z=up_z, use_connect=True)
        _add_bone(eb, f"toe.{side}", _v(joints, f"ball_{side}"), _v(joints, f"toe_{side}"), foot, roll_z=up_z, use_connect=True)

    bpy.ops.object.mode_set(mode="OBJECT")

    bpy.ops.object.select_all(action="DESELECT")
    body_obj.select_set(True)
    rig_obj.select_set(True)
    bpy.context.view_layer.objects.active = rig_obj
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")

    for mod in body_obj.modifiers:
        if mod.type == "ARMATURE":
            mod.use_deform_preserve_volume = True

    limit_skin_influences(body_obj, rig_obj)
    unweighted = sum(
        1 for v in body_obj.data.vertices
        if not v.groups or sum(g.weight for g in v.groups) < 1e-4
    )
    for pb in rig_obj.pose.bones:
        pb.rotation_mode = "XYZ"

    return rig_obj, {
        "bone_count": len(arm_data.bones),
        "unweighted_vertices": unweighted,
        "preserve_volume": True,
    }


def reset_pose(rig_obj: bpy.types.Object) -> None:
    for pb in rig_obj.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
        pb.scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()


def set_bone_deg(rig_obj: bpy.types.Object, bone_name: str, rx: float = 0.0, ry: float = 0.0, rz: float = 0.0) -> None:
    pb = rig_obj.pose.bones[bone_name]
    pb.rotation_mode = "XYZ"
    pb.rotation_euler = Euler((math.radians(rx), math.radians(ry), math.radians(rz)), "XYZ")


def set_arm_pose(
    rig_obj: bpy.types.Object,
    side: str,
    *,
    shoulder_raise_deg: float = 0.0,
    shoulder_forward_deg: float = 0.0,
    arm_raise_deg: float = 0.0,
    arm_forward_deg: float = 0.0,
    arm_roll_deg: float = 0.0,
    elbow_bend_deg: float = 0.0,
    wrist_twist_deg: float = 0.0,
    wrist_flex_deg: float = 0.0,
    wrist_side_deg: float = 0.0,
) -> None:
    s = -1.0 if side == "R" else 1.0
    set_bone_deg(rig_obj, f"clavicle.{side}", rx=shoulder_raise_deg, rz=-s * shoulder_forward_deg)
    set_bone_deg(rig_obj, f"upper_arm.{side}", rx=arm_raise_deg, ry=s * arm_roll_deg, rz=-s * arm_forward_deg)
    set_bone_deg(rig_obj, f"forearm.{side}", rz=-s * elbow_bend_deg)
    set_bone_deg(rig_obj, f"forearm_twist.{side}", ry=s * wrist_twist_deg * 0.55)
    set_bone_deg(
        rig_obj, f"hand.{side}",
        rx=-wrist_flex_deg,
        ry=s * wrist_twist_deg * 0.45,
        rz=-s * wrist_side_deg,
    )


def set_hand_gesture(
    rig_obj: bpy.types.Object,
    side: str,
    *,
    curl: float = 0.0,
    splay: float = 0.0,
    thumb_oppose: float = 0.0,
) -> None:
    s = -1.0 if side == "R" else 1.0
    splay_weights = {"index": 1.0, "middle": 0.2, "ring": -0.5, "pinky": -1.2}
    for fname in ("index", "middle", "ring", "pinky"):
        set_bone_deg(rig_obj, f"{fname}_01.{side}", rx=-curl * 78.0, rz=-s * splay * 14.0 * splay_weights[fname])
        set_bone_deg(rig_obj, f"{fname}_02.{side}", rx=-curl * 88.0)
        set_bone_deg(rig_obj, f"{fname}_03.{side}", rx=-curl * 62.0)

    set_bone_deg(
        rig_obj, f"thumb_01.{side}",
        rx=-thumb_oppose * 42.0 - curl * 18.0,
        ry=s * thumb_oppose * 25.0,
        rz=s * (thumb_oppose * 24.0 - splay * 16.0),
    )
    set_bone_deg(rig_obj, f"thumb_02.{side}", rx=-thumb_oppose * 36.0 - curl * 28.0)
    set_bone_deg(rig_obj, f"thumb_03.{side}", rx=-thumb_oppose * 30.0 - curl * 35.0)


def set_leg_pose(
    rig_obj: bpy.types.Object,
    side: str,
    *,
    hip_forward_deg: float = 0.0,
    hip_out_deg: float = 0.0,
    knee_bend_deg: float = 0.0,
    ankle_point_deg: float = 0.0,
    toe_bend_deg: float = 0.0,
) -> None:
    s = -1.0 if side == "R" else 1.0
    set_bone_deg(rig_obj, f"thigh.{side}", rx=hip_forward_deg, rz=s * hip_out_deg)
    set_bone_deg(rig_obj, f"shin.{side}", rx=-knee_bend_deg)
    set_bone_deg(rig_obj, f"foot.{side}", rx=-ankle_point_deg)
    set_bone_deg(rig_obj, f"toe.{side}", rx=toe_bend_deg)


def apply_pose_spec(rig_obj: bpy.types.Object, pose: Mapping[str, Any]) -> None:
    """Apply a serialized BodyPoseSpec dict to the rig."""
    reset_pose(rig_obj)
    set_bone_deg(rig_obj, "pelvis", ry=pose.get("pelvis_yaw_deg", 0.0))
    set_bone_deg(rig_obj, "spine_02", rx=pose.get("spine_pitch_deg", 0.0), ry=pose.get("spine_yaw_deg", 0.0))
    set_bone_deg(rig_obj, "head", rx=pose.get("head_pitch_deg", 0.0), ry=pose.get("head_yaw_deg", 0.0))

    for side, key in (("R", "arm_r"), ("L", "arm_l")):
        if key in pose:
            set_arm_pose(rig_obj, side, **pose[key])
    for side, key in (("R", "hand_r"), ("L", "hand_l")):
        if key in pose:
            set_hand_gesture(rig_obj, side, **pose[key])
    for side, key in (("R", "leg_r"), ("L", "leg_l")):
        if key in pose:
            set_leg_pose(rig_obj, side, **pose[key])
    bpy.context.view_layer.update()
