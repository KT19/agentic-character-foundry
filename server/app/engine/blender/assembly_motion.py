"""Keyframe a named pose sequence and keep the boot soles at the requested height."""
from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass

import bpy
from mathutils import Matrix, Quaternion, Vector

from ..motion_timing import ASSEMBLY_FPS, smoothstep
from .parametric_body.rig import reset_pose


@dataclass(frozen=True)
class MotionClip:
    """Sample lift, forward distance and lateral shift in meters at each 1-based frame.

    When placing feet explicitly, lift offsets the pelvis from rest and the
    placement callback receives the clip origin in rig space.
    """

    name: str
    frames: int
    sample: Callable[[bpy.types.Object, int], tuple[float, float, float]]
    touchdown_offset: int | None = None
    pose_with_shoulder_offset: bool = False
    place_feet: Callable[[bpy.types.Object, int, Vector], None] | None = None


@dataclass(frozen=True)
class FootStep:
    """Move a foot by a rig-space horizontal offset, then keep it at that target."""

    side: str
    start: int
    end: int
    offset_xy: tuple[float, float]
    lift_m: float


def place_footsteps(rig: bpy.types.Object, frame: int, origin: Vector, *, steps: tuple[FootStep, ...]) -> None:
    """Place ankle targets relative to the clip origin and solve their leg poses."""
    forward = Vector((0, -1, 0))
    for step in steps:
        phase = smoothstep((frame - step.start) / (step.end - step.start))
        x, y = step.offset_xy
        target = rig.pose.bones[f"foot.{step.side}"].bone.head_local + origin
        target += Vector((x * phase, y * phase, step.lift_m * math.sin(math.pi * phase)))
        reach_foot(rig, step.side, target, forward)


def _aim_bone(bone: bpy.types.PoseBone, axis: Vector, dorsal: Vector) -> None:
    """Orient a bone in rig space while preserving its animated parent translation."""
    y = axis.normalized()
    x = y.cross(dorsal).normalized()
    target = Matrix((x, y, x.cross(y))).transposed().to_quaternion()
    _orient_bone(bone, target)


def _orient_bone(bone: bpy.types.PoseBone, orientation: Quaternion) -> None:
    parent = bone.parent
    base = parent.matrix @ parent.bone.matrix_local.inverted() @ bone.bone.matrix_local
    bone.rotation_euler = (base.to_quaternion().inverted() @ orientation).to_euler("XYZ", bone.rotation_euler)


def reach_foot(
    rig: bpy.types.Object, side: str, ankle: Vector, forward: Vector, *,
    orientation: Quaternion | None = None,
) -> None:
    """Solve the leg toward an ankle target in rig space, with the foot in its rest orientation."""
    thigh, shin, foot = (rig.pose.bones[f"{name}.{side}"] for name in ("thigh", "shin", "foot"))
    hip = thigh.head.copy()
    delta = ankle - hip
    ray = delta.normalized()
    upper, lower = thigh.bone.length, shin.bone.length
    reach = min(upper + lower - .001, max(abs(upper - lower) + .001, delta.length))
    along = (upper**2 - lower**2 + reach**2) / (2 * reach)
    knee_dir = (forward - ray * ray.dot(forward)).normalized()
    knee = hip + ray * along + knee_dir * math.sqrt(max(0.0, upper**2 - along**2))
    _aim_bone(thigh, knee - hip, forward)
    bpy.context.view_layer.update()
    _aim_bone(shin, hip + ray * reach - knee, forward)
    bpy.context.view_layer.update()
    _orient_bone(foot, orientation if orientation is not None else foot.bone.matrix_local.to_quaternion())


def reach_hand(
    rig: bpy.types.Object,
    side: str,
    wrist: Vector,
    shaft: Vector,
    pole: Vector,
    *,
    hand_shaft_axis: Vector | None = None,
    soft_reach_m: float = 0.0,
    min_elbow_bend_deg: float = 0.0,
    forearm_twist_share: float = 0.60,
    stabilize_grip: bool = False,
    max_wrist_bend_deg: float | None = None,
) -> None:
    """Solve the wrist with fixed arm lengths, then align the hand's grip axis to the shaft."""
    if not 0 <= min_elbow_bend_deg < 180:
        raise ValueError("Minimum elbow bend must be in [0, 180) degrees.")
    if not 0.0 <= forearm_twist_share <= 1.0:
        raise ValueError("Forearm twist share must be in [0, 1].")
    shaft = shaft.normalized()
    local_shaft = hand_shaft_axis.normalized() if hand_shaft_axis is not None else Vector((1, 0, 0))
    palm_forward = Vector((0, 1, 0))
    local_forward = palm_forward - local_shaft * local_shaft.dot(palm_forward)
    if not shaft.length or not local_shaft.length or local_forward.length < 1e-5:
        raise ValueError("Provide a shaft direction and a hand-local axis across the palm.")
    bpy.context.view_layer.update()
    bones = rig.pose.bones
    arm, forearm, twist, hand = (bones[f"{name}.{side}"] for name in ("upper_arm", "forearm", "forearm_twist", "hand"))
    start = arm.head.copy()
    delta = wrist - start
    ray = delta.normalized()
    outward = pole - ray * pole.dot(ray)
    if not ray.length or outward.length < 1e-5:
        raise ValueError("The wrist target and elbow pole must define an arm bend plane.")
    upper, lower = arm.length, forearm.length + twist.length
    minimum, maximum = abs(upper - lower) + .006, upper + lower - .006
    bend_limit = math.sqrt(upper**2 + lower**2 + 2 * upper * lower * math.cos(math.radians(min_elbow_bend_deg)))
    maximum = max(minimum, min(maximum, bend_limit))
    distance = max(minimum, delta.length)
    soft_zone = min(soft_reach_m, maximum - minimum)
    if soft_zone > 0 and distance > maximum - soft_zone:
        # Match the incoming velocity at the start of the soft zone.
        distance = maximum - soft_zone * math.exp(-(distance - (maximum - soft_zone)) / soft_zone)
    distance = min(maximum, distance)
    reach = (upper**2 - lower**2 + distance**2) / (2 * distance)
    elbow = start + ray * reach + outward.normalized() * math.sqrt(max(0.0, upper**2 - reach**2))
    upper_axis, fore_axis = elbow - start, start + ray * distance - elbow
    if max_wrist_bend_deg is not None:
        if not 0 < max_wrist_bend_deg < 90:
            raise ValueError("Maximum wrist bend must be between 0 and 90 degrees.")
        # Align the shaft to the nearest direction the measured grip can
        # reach within the bend limit. The shaft stays fixed in the palm.
        fore = fore_axis.normalized()
        requested = fore.angle(shaft)
        neutral = local_shaft.angle(palm_forward)
        limit = math.radians(max_wrist_bend_deg)
        error = requested - neutral
        knee = min(math.radians(5), limit)
        blend = max(0.0, min(1.0, (abs(error) - (limit - knee)) / (2 * knee)))
        allowed = min(abs(error), limit - knee * (1 - blend) ** 2)
        if allowed < abs(error):
            radial = shaft - fore * shaft.dot(fore)
            if radial.length < 1e-5:
                radial = outward - fore * outward.dot(fore)
            theta = neutral + math.copysign(allowed, error)
            shaft = fore * math.cos(theta) + radial.normalized() * math.sin(theta)
    dorsal_sign = -1.0 if side == "R" else 1.0
    dorsal = (fore_axis.cross(upper_axis) * dorsal_sign).normalized()
    _aim_bone(arm, upper_axis, dorsal)
    bpy.context.view_layer.update()
    _aim_bone(forearm, fore_axis, dorsal)
    twist.rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    world_forward = fore_axis - shaft * fore_axis.dot(shaft)
    perp_len = world_forward.length / max(1e-6, fore_axis.length)
    fallback_fwd = shaft.cross(dorsal)
    if stabilize_grip and fallback_fwd.length > 1e-5:
        fallback_fwd.normalize()
        if world_forward.length > 1e-5 and world_forward.dot(fallback_fwd) < 0.0:
            fallback_fwd = -fallback_fwd
        if perp_len < 0.35:
            blend_fb = max(0.0, min(1.0, (0.35 - perp_len) / 0.25))
            base_fwd = world_forward.normalized() if world_forward.length > 1e-5 else fallback_fwd
            world_forward = base_fwd.lerp(fallback_fwd, blend_fb)
    if world_forward.length < 1e-5:
        world_forward = shaft.cross(dorsal)
    local_forward.normalize()
    world_forward.normalize()
    local_frame = Matrix((local_shaft, local_forward, local_shaft.cross(local_forward))).transposed()
    world_frame = Matrix((shaft, world_forward, shaft.cross(world_forward))).transposed()
    target_hand_q = (world_frame @ local_frame.transposed()).to_quaternion()
    if forearm_twist_share > 0.0:
        base_hand = twist.matrix @ twist.bone.matrix_local.inverted() @ hand.bone.matrix_local
        rel_q = base_hand.to_quaternion().inverted() @ target_hand_q
        twist_norm = math.hypot(rel_q.w, rel_q.y)
        if twist_norm > 1e-6:
            angle = 2.0 * math.atan2(rel_q.y / twist_norm, rel_q.w / twist_norm)
            if angle > math.pi:
                angle -= math.tau
            elif angle < -math.pi:
                angle += math.tau
            if stabilize_grip:
                angle = max(-math.radians(95.0), min(math.radians(95.0), angle))
            twist.rotation_euler = (0.0, angle * forearm_twist_share, 0.0)
            bpy.context.view_layer.update()
    _orient_bone(hand, target_hand_q)


def keyframe_assembly(
    rig: bpy.types.Object,
    soles: dict[str, list[bpy.types.Object]],
    motions: list[MotionClip],
    *,
    relaxed_pose: Callable[[bpy.types.Object], None],
    arm_offset_cm: float,
    action_name: str,
) -> dict[str, dict[str, int]]:
    """Key the cloth timeline with sole meshes grouped by side for ground measurements."""
    scene = bpy.context.scene
    pelvis = rig.pose.bones["pelvis"]
    to_pelvis = (rig.matrix_world @ pelvis.bone.matrix_local).to_3x3().inverted()
    world_up = to_pelvis @ Vector((0, 0, 1))
    sole_meshes = [mesh for side in soles.values() for mesh in side]
    if not sole_meshes or any(mesh.type != "MESH" or not mesh.data.vertices for mesh in sole_meshes):
        raise ValueError("Assembly motion requires at least one nonempty sole mesh for ground alignment.")
    clavicle_offsets = {}
    for side, sign in (("L", 1), ("R", -1)):
        bone = rig.pose.bones[f"clavicle.{side}"]
        shift = Vector((sign * arm_offset_cm / 100, 0, 0))
        clavicle_offsets[bone] = bone.bone.matrix_local.to_3x3().inverted() @ shift

    def sole_height() -> float:
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        evaluated = [shoe.evaluated_get(graph) for shoe in sole_meshes]
        return min((shoe.matrix_world @ vertex.co).z for shoe in evaluated for vertex in shoe.data.vertices)

    def place(lift: float = 0, forward: float = 0, lateral: float = 0) -> None:
        pelvis.location = world_up * (ground + lift - sole_height()) + to_pelvis @ Vector((lateral, -forward, 0))

    def insert(frame: int) -> None:
        # Evaluating a frame here would restore its old curves over the pose just written.
        for bone in rig.pose.bones:
            bone.keyframe_insert(data_path="rotation_euler", frame=frame)
        pelvis.keyframe_insert(data_path="location", frame=frame)
        for bone, shift in clavicle_offsets.items():
            bone.location = shift
            bone.keyframe_insert(data_path="location", frame=frame)

    reset_pose(rig)
    ground = sole_height()
    scene.frame_start = 1
    scene.render.fps = ASSEMBLY_FPS
    scene.render.fps_base = 1.0
    for frame in (1, 12):
        insert(frame)
    relaxed_pose(rig)
    for frame in (22, 34):
        insert(frame)
    clips = {"idle": {"start": 22, "end": 34}}
    travel = 0.0

    def begin() -> int:
        last = max(clip["end"] for clip in clips.values())
        reset_pose(rig)
        relaxed_pose(rig)
        place(forward=travel)
        insert(last + 10)
        return last + 20

    for motion in motions:
        start = begin()
        span = {"start": start, "end": start + motion.frames - 1}
        if motion.touchdown_offset is not None:
            span["touchdown"] = start + motion.touchdown_offset
        distance = 0.0
        for offset in range(motion.frames):
            reset_pose(rig)
            if motion.pose_with_shoulder_offset:
                for bone, shift in clavicle_offsets.items():
                    bone.location = shift
            lift, distance, lateral = motion.sample(rig, offset + 1)
            if motion.place_feet is None:
                place(lift, travel + distance, lateral)
            else:
                pelvis.location = to_pelvis @ Vector((lateral, -(travel + distance), lift))
                bpy.context.view_layer.update()
                origin = rig.matrix_world.to_3x3().inverted() @ Vector((0, -travel, 0))
                motion.place_feet(rig, offset + 1, origin)
            insert(start + offset)
        clips[motion.name] = span
        travel += distance

    action = rig.animation_data.action
    action.name = action_name
    for motion, span in clips.items():
        scene.timeline_markers.new(motion.title(), frame=span["start"])
    scene.frame_end = max(clip["end"] for clip in clips.values())
    rig["assembly_clips"] = json.dumps(clips)
    rig["assembly_ground_z"] = ground
    rig["assembly_soles"] = json.dumps({side: [mesh.name for mesh in meshes] for side, meshes in soles.items()})
    scene.frame_set(1)
    return clips
