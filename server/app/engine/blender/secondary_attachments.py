"""Bake attached rigid ornaments and flexible trim from the same inertial input."""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import bpy
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

from ..secondary_motion import spring_displacements


def local_acceleration(transforms: Sequence[Matrix], point: Vector, dt: float, gravity: Vector) -> list[Vector]:
    """Return the change in effective gravity at a point in moving attachment space."""
    positions = [transform @ point for transform in transforms]
    baseline = transforms[0].to_3x3().inverted() @ gravity
    result = []
    for i, transform in enumerate(transforms):
        acceleration = Vector()
        if 0 < i < len(positions) - 1:
            acceleration = (positions[i + 1] - 2 * positions[i] + positions[i - 1]) / dt**2
        result.append(transform.to_3x3().inverted() @ (gravity - acceleration) - baseline)
    return result


def bounded_travel(value: float, negative: float, positive: float) -> float:
    limit = negative if value < 0 else positive
    return limit * math.tanh(value / limit) if limit > 0 else 0.0


@dataclass(frozen=True)
class SwingContact:
    """Rigid collision pieces, evaluated blockers, and a local direction of release."""

    pieces: tuple[bpy.types.Object, ...]
    blockers: tuple[bpy.types.Object, ...]
    outward: Vector
    limit_deg: float


@dataclass(frozen=True)
class SwingAttachment:
    """A rigid group driven by a pendulum with bounded angular travel per axis."""

    mount: bpy.types.Object
    meshes: tuple[bpy.types.Object, ...]
    length_m: float
    lever: Vector
    damping_ratio: float
    limit_deg: float
    slack_travel_m: float
    contact: SwingContact | None


def make_swing_attachment(
    name: str, pieces: Sequence[bpy.types.Object], parent: bpy.types.Object, pivot: Vector,
    *, length_m: float, damping_ratio: float, limit_deg: float, bone: str | None = None,
    contact: SwingContact | None = None,
    center_of_mass: Vector | None = None,
    slack_travel_m: float = 0.0,
) -> SwingAttachment:
    """Connect rigid pieces to an attachment-local pivot, preserving their fitted pose."""
    if not pieces or length_m <= 0:
        raise ValueError("A swinging attachment needs meshes and a positive length.")
    bpy.context.view_layer.update()
    worlds = [piece.matrix_world.copy() for piece in pieces]
    mount = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(mount)
    mount["assembly_attachment"] = True
    mount.rotation_mode = "QUATERNION"
    mount.parent = parent
    if bone is not None:
        mount.parent_type = "BONE"
        mount.parent_bone = bone
    bpy.context.view_layer.update()
    mount.matrix_world = Matrix.Translation(pivot)
    bpy.context.view_layer.update()
    for piece, world in zip(pieces, worlds, strict=True):
        piece.parent = mount
        piece.matrix_parent_inverse = Matrix.Identity(4)
        piece.matrix_world = world
    lever = mount.matrix_world.inverted() @ center_of_mass if center_of_mass is not None else Vector((0, 0, -length_m))
    if lever.length < 1e-6 or slack_travel_m < 0:
        raise ValueError("A swinging attachment needs a nonzero lever and nonnegative slack travel.")
    return SwingAttachment(mount, tuple(pieces), length_m, lever, damping_ratio, limit_deg, slack_travel_m, contact)


@dataclass(frozen=True)
class FlexAttachment:
    """A spring response in mesh-local directions, weighted from seam to free edge."""

    panel: bpy.types.Object
    transform: Callable[[], Matrix]
    probe: Vector
    weights: tuple[float, ...]
    directions: tuple[Vector, ...]
    limit_m: float
    frequency_hz: float
    damping_ratio: float
    negative_limit_m: float | None = None

    def __post_init__(self) -> None:
        if len(self.weights) != len(self.panel.data.vertices) or not self.directions:
            raise ValueError(f"{self.panel.name} needs vertex weights and at least one flex direction.")
        if self.limit_m <= 0 or self.frequency_hz <= 0:
            raise ValueError("Flex travel and frequency must be positive.")
        if self.negative_limit_m is not None and not 0 <= self.negative_limit_m <= self.limit_m:
            raise ValueError("Negative flex travel must be between zero and the flex limit.")


def _attachment_shell(contact: SwingContact) -> tuple[list[Vector], list[tuple[int, ...]]]:
    vertices, faces = [], []
    for part in contact.pieces:
        offset = len(vertices)
        vertices.extend(part.matrix_local @ v.co for v in part.data.vertices)
        faces.extend(tuple(offset + i for i in p.vertices) for p in part.data.polygons)
    return vertices, faces


def _bake_swing_contacts(
    swings: Sequence[SwingAttachment], frames: range, extra_blockers: tuple[bpy.types.Object, ...] = (),
) -> None:
    contacts = [(swing.mount, swing.contact) for swing in swings if swing.contact is not None]
    if not contacts:
        return
    shells = [_attachment_shell(contact) for _, contact in contacts]
    directions = [Vector((0, 0, -1)).cross(contact.outward).normalized() for _, contact in contacts]
    blockers = {obj for _, contact in contacts for obj in (*contact.blockers, *extra_blockers)}
    for frame in frames:
        bpy.context.scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        trees = {obj: BVHTree.FromObject(obj, graph) for obj in blockers}
        to_blocker = {obj: obj.evaluated_get(graph).matrix_world.inverted() for obj in blockers}
        for (mount, contact), (vertices, faces), direction in zip(contacts, shells, directions, strict=True):
            original = mount.matrix_world.copy()
            targets = [(to_blocker[obj] @ original, trees[obj]) for obj in (*contact.blockers, *extra_blockers)]

            def intersects(rotation: Quaternion) -> bool:
                change = rotation.to_matrix().to_4x4()
                for transform, tree in targets:
                    matrix = transform @ change
                    shell = BVHTree.FromPolygons([matrix @ vertex for vertex in vertices], faces)
                    if shell.overlap(tree):
                        return True
                return False

            if not intersects(Quaternion()):
                continue
            low = 0.0
            for step in range(1, 5):
                high = math.radians(contact.limit_deg) * step / 4
                if not intersects(Quaternion(direction, high)):
                    break
                low = high
            else:
                continue
            for _ in range(5):
                mid = (low + high) / 2
                if intersects(Quaternion(direction, mid)):
                    low = mid
                else:
                    high = mid
            mount.rotation_quaternion = mount.rotation_quaternion @ Quaternion(direction, high)
            mount.keyframe_insert(data_path="rotation_quaternion", frame=frame)


def bake_swing_contacts_against(swings: Sequence[SwingAttachment], surfaces: Sequence[bpy.types.Object]) -> None:
    """Release residual overlap against already baked surfaces before connecting tethers."""
    scene = bpy.context.scene
    current = scene.frame_current
    try:
        _bake_swing_contacts(swings, range(scene.frame_start, scene.frame_end + 1), tuple(surfaces))
    finally:
        scene.frame_set(current)


def bake_attachments(swings: Sequence[SwingAttachment], flexes: Sequence[FlexAttachment]) -> None:
    """Sample all animated anchors in one pass, then bake their bounded spring response."""
    if not swings and not flexes:
        return
    scene = bpy.context.scene
    frames = range(scene.frame_start, scene.frame_end + 1)
    current = scene.frame_current
    dt = scene.render.fps_base / scene.render.fps
    gravity = Vector(scene.gravity) if scene.use_gravity else Vector()
    transforms = [[] for _ in range(len(swings) + len(flexes))]
    try:
        for frame in frames:
            scene.frame_set(frame)
            matrices = [item.mount.matrix_world.copy() for item in swings] + [item.transform() for item in flexes]
            for samples, matrix in zip(transforms, matrices, strict=True):
                samples.append(matrix)

        for swing, poses in zip(swings, transforms[:len(swings)], strict=True):
            accelerations = local_acceleration(poses, swing.lever, dt, gravity)
            rate_squared = (gravity.length or 9.81) / swing.length_m
            angular = [swing.lever.cross(acceleration) / swing.lever.length_squared for acceleration in accelerations]
            spring = dict(mass=1, stiffness=rate_squared, damping_ratio=swing.damping_ratio)
            pitch_trace, roll_trace = (spring_displacements([sample[i] for sample in angular], dt, **spring) for i in (0, 1))
            along = swing.lever.normalized()
            slide_trace = spring_displacements([sample.dot(along) for sample in accelerations], dt,
                mass=1, stiffness=(math.tau * 4.2)**2, damping_ratio=.70) if swing.slack_travel_m else [0.0] * len(frames)
            limit = math.radians(swing.limit_deg)
            neutral = swing.mount.rotation_quaternion.copy()
            swing.mount["assembly_neutral_rotation"] = list(neutral)
            origin = swing.mount.location.copy()
            for frame, pitch, roll, slide in zip(frames, pitch_trace, roll_trace, slide_trace, strict=True):
                pitch = bounded_travel(pitch, limit, limit)
                roll = bounded_travel(roll, limit, limit)
                swing.mount.rotation_quaternion = neutral @ Quaternion((1, 0, 0), pitch) @ Quaternion((0, 1, 0), roll)
                swing.mount.keyframe_insert(data_path="rotation_quaternion", frame=frame)
                if swing.slack_travel_m:
                    swing.mount.location = origin + neutral @ (along * bounded_travel(slide, swing.slack_travel_m, 0.0))
                    swing.mount.keyframe_insert(data_path="location", frame=frame)

        for flex, poses in zip(flexes, transforms[len(swings):], strict=True):
            accelerations = local_acceleration(poses, flex.probe, dt, gravity)
            negative_limit = flex.limit_m if flex.negative_limit_m is None else flex.negative_limit_m
            if flex.panel.data.shape_keys is None:
                flex.panel.shape_key_add(name="Basis")
            flex.panel["assembly_flex_vertex"] = max(range(len(flex.weights)), key=flex.weights.__getitem__)
            for i, axis in enumerate(flex.directions, 1):
                key = flex.panel.shape_key_add(name=f"Inertial flex {i}")
                key.slider_min = -negative_limit / flex.limit_m
                for point, vertex, weight in zip(key.data, flex.panel.data.vertices, flex.weights, strict=True):
                    point.co = vertex.co + axis * weight * flex.limit_m
                trace = spring_displacements([axis.dot(sample) for sample in accelerations], dt, mass=1,
                    stiffness=(math.tau * flex.frequency_hz)**2, damping_ratio=flex.damping_ratio)
                for frame, displacement in zip(frames, trace, strict=True):
                    key.value = bounded_travel(displacement, negative_limit, flex.limit_m) / flex.limit_m
                    key.keyframe_insert(data_path="value", frame=frame)
        _bake_swing_contacts(swings, frames)
    finally:
        scene.frame_set(current)
