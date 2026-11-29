"""Bake inertial flex into a fitted, bone-anchored fabric panel."""
from __future__ import annotations

import math
from dataclasses import dataclass

import bpy
from mathutils import Vector

from ...secondary_motion import spring_displacements
from ..secondary_attachments import bounded_travel, local_acceleration


@dataclass(frozen=True)
class HangingPanelSpec:
    """Effective stiffness (N/m), mass (kg), and travel limits (m) for the hem."""

    anchor_bone: str
    outward_axis: tuple[float, float, float]
    fixed_fraction: float
    mass: float
    stiffness: float
    damping_ratio: float
    inward_limit: float
    outward_limit: float
    sideways_limit: float

    def __post_init__(self) -> None:
        if not 0 <= self.fixed_fraction < 1:
            raise ValueError("A hanging panel needs a fixed fraction in [0, 1).")
        x, y, z = self.outward_axis
        if z or not all(map(math.isfinite, (x, y))) or not (x or y):
            raise ValueError("The outward axis must be a nonzero horizontal direction in panel space.")
        if not all(math.isfinite(limit) and limit >= 0 for limit in (
            self.inward_limit, self.outward_limit, self.sideways_limit,
        )):
            raise ValueError("Hanging panel travel limits must be finite and nonnegative.")


def bake_hanging_panel(panel: bpy.types.Object, rig: bpy.types.Object, spec: HangingPanelSpec) -> None:
    """Preserve the fitted folds and pin the seam while the hem responds to motion and gravity.

    The panel is fully weighted to one bone. Its rest mesh and flex axes are in
    panel coordinates. Travel limits bound movement within the fitted clearance.
    """
    scene = bpy.context.scene
    frames = range(scene.frame_start, scene.frame_end + 1)
    dt = scene.render.fps_base / scene.render.fps
    original_frame = scene.frame_current
    anchor = rig.pose.bones[spec.anchor_bone]
    rest_to_bone = (rig.matrix_world @ anchor.bone.matrix_local).inverted() @ panel.matrix_world
    points = [v.co.copy() for v in panel.data.vertices]
    if not points:
        raise ValueError(f"Hanging panel {panel.name!r} has no vertices.")
    hem_z = min(point.z for point in points)
    top_z = max(point.z for point in points)
    if top_z <= hem_z:
        raise ValueError(f"Hanging panel {panel.name!r} needs a vertical extent.")
    flex_z = top_z - spec.fixed_fraction * (top_z - hem_z)
    hem = Vector(((min(p.x for p in points) + max(p.x for p in points)) / 2,
                  (min(p.y for p in points) + max(p.y for p in points)) / 2, hem_z))
    outward = Vector(spec.outward_axis).normalized()
    sideways = Vector((0, 0, 1)).cross(outward).normalized()

    transforms = []
    for frame in frames:
        scene.frame_set(frame)
        transforms.append(rig.matrix_world @ anchor.matrix @ rest_to_bone)

    gravity = Vector(scene.gravity) if scene.use_gravity else Vector()
    accelerations = local_acceleration(transforms, hem, dt, gravity)

    spring = dict(mass=spec.mass, stiffness=spec.stiffness, damping_ratio=spec.damping_ratio)
    outward_trace = spring_displacements([value.dot(outward) for value in accelerations], dt, **spring)
    sideways_trace = spring_displacements([value.dot(sideways) for value in accelerations], dt, **spring)

    panel.shape_key_add(name="Basis")
    outward_key = panel.shape_key_add(name="Inertial flex")
    sideways_key = panel.shape_key_add(name="Lateral flex")
    for key, direction in ((outward_key, outward), (sideways_key, sideways)):
        key.slider_min = -1
        for point, rest in zip(key.data, points, strict=True):
            falloff = max(0, (flex_z - rest.z) / (flex_z - hem_z))
            point.co = rest + direction * falloff**2

    for frame, front, side in zip(frames, outward_trace, sideways_trace, strict=True):
        outward_key.value = bounded_travel(front, spec.inward_limit, spec.outward_limit)
        sideways_key.value = bounded_travel(side, spec.sideways_limit, spec.sideways_limit)
        for key in (outward_key, sideways_key):
            key.keyframe_insert(data_path="value", frame=frame)
    panel.data.shape_keys.animation_data.action.name = f"{panel.name} · Inertial flex"
    scene.frame_set(original_frame)
