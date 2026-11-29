"""Optional limb IK handles for editing an animated deformation rig."""
import bpy


def add_limb_handle(rig, end_bone: str, handle_name: str, *, chain_count: int = 2) -> None:
    """Place an independent translation handle at the chain endpoint in bind space."""
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        end = rig.data.edit_bones[end_bone]
        handle = rig.data.edit_bones.new(handle_name)
        handle.head = end.tail
        handle.tail = end.tail + (end.tail - end.head) * 0.28
        handle.roll = end.roll
        handle.use_deform = False
        controls = rig.data.collections.get("IK Handles") or rig.data.collections.new("IK Handles")
        controls.assign(handle)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    bone = rig.data.bones[handle_name]
    bone.color.palette = "THEME04"
    constraint = rig.pose.bones[end_bone].constraints.new("IK")
    constraint.name = handle_name
    constraint.target = rig
    constraint.subtarget = handle_name
    constraint.chain_count = chain_count
    constraint.use_stretch = False
    constraint.influence = 0.0
