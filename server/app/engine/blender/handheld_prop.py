"""Pose a cylindrical grip and bake a rigid prop from the same hand transform."""
from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass

import bpy
from mathutils import Matrix, Quaternion, Vector

from .parametric_body.rig import set_bone_deg

FINGERS = ("thumb", "index", "middle", "ring", "pinky")


@dataclass(frozen=True)
class CylindricalGrip:
    """A measured handle and finger pose in the parametric hand's coordinate system."""

    center_m: tuple[float, float, float]
    shaft_axis: tuple[float, float, float]
    radius_m: float
    half_span_m: float
    finger_rotations_deg: Mapping[str, tuple[tuple[float, float, float], ...]]
    roll_deg: float = 0.0

    def __post_init__(self) -> None:
        axis = Vector(self.shaft_axis)
        if not self.radius_m > 0 or not self.half_span_m > 0:
            raise ValueError("A grip requires a positive handle radius and half span.")
        if axis.cross(Vector((0, 1, 0))).length < 1e-5:
            raise ValueError("The grip shaft needs a component across the palm.")
        if self.finger_rotations_deg.keys() != set(FINGERS) or any(
            len(joints) != 3 for joints in self.finger_rotations_deg.values()
        ):
            raise ValueError("Provide three joint rotations for each of the five fingers.")

    def pose_fingers(self, rig: bpy.types.Object, side: str) -> None:
        for finger, joints in self.finger_rotations_deg.items():
            for joint, rotation in enumerate(joints, 1):
                set_bone_deg(rig, f"{finger}_{joint:02}.{side}", *rotation)

    def hand_matrix(self) -> Matrix:
        """Place the prop's +Z on the shaft axis at the center of the grasp, rolled by roll_deg."""
        quat = Vector(self.shaft_axis).to_track_quat("Z", "X")
        if self.roll_deg:
            quat = quat @ Quaternion((0.0, 0.0, 1.0), math.radians(self.roll_deg))
        matrix = quat.to_matrix().to_4x4()
        matrix.translation = Vector(self.center_m)
        return matrix


def animate_handheld_prop(
    meshes: list[bpy.types.Object],
    display_grip: Vector,
    rig: bpy.types.Object,
    side: str,
    clip: dict[str, int],
    grip: CylindricalGrip,
    *,
    skin: bpy.types.Object,
    handle: bpy.types.Object,
) -> bpy.types.Object:
    """Bake the grip on the hand; the display prop is built with its shaft along +Z."""
    if handle not in meshes:
        raise ValueError("The handle must be one of the mounted prop meshes.")
    scene = bpy.context.scene
    previous_frame = scene.frame_current
    hand = rig.pose.bones[f"hand.{side}"]
    mount = bpy.data.objects.new(f"{meshes[0].name.partition('_')[0]}_Mount", None)
    mount["handheld_prop"] = True
    mount["grip_bone"] = hand.name
    mount.rotation_mode = "QUATERNION"
    mount.location = display_grip
    bpy.context.collection.objects.link(mount)
    bpy.context.view_layer.update()
    for mesh in meshes:
        world = mesh.matrix_world.copy()
        mesh.parent = mount
        mesh.matrix_world = world

    def key(frame: int) -> None:
        mount.keyframe_insert(data_path="location", frame=frame)
        mount.keyframe_insert(data_path="rotation_quaternion", frame=frame)

    if clip["start"] > scene.frame_start:
        key(scene.frame_start)
        key(clip["start"] - 1)
    hand_grip = grip.hand_matrix()
    rotation = Quaternion()
    for frame in range(clip["start"], clip["end"] + 1):
        scene.frame_set(frame)
        transform = rig.matrix_world @ hand.matrix @ hand_grip
        mount.location = transform.translation
        next_rotation = transform.to_quaternion()
        next_rotation.make_compatible(rotation)
        mount.rotation_quaternion = rotation = next_rotation
        key(frame)
    if clip["end"] < scene.frame_end:
        mount.location = display_grip
        mount.rotation_quaternion = Quaternion()
        key(clip["end"] + 1)
    scene.frame_set(previous_frame)

    grips = json.loads(rig.get("assembly_grips", "{}"))
    grips[mount.name] = {
        "side": side,
        "skin": skin.name,
        "handle": handle.name,
        "props": [mesh.name for mesh in meshes],
        "start": clip["start"],
        "end": clip["end"],
        "radius_m": grip.radius_m,
        "half_span_m": grip.half_span_m,
    }
    rig["assembly_grips"] = json.dumps(grips)
    return mount
