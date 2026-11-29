"""Bake a fixed-length flexible connector between a mounted anchor and a moving part."""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import bpy
from mathutils import Vector

from ..secondary_motion import tether_bow_height
from .layered_outfit.body_shells import sweep_tube_mesh

_SEGMENTS = 12
_RING_VERTICES = 8
_FRACTIONS = tuple(i / _SEGMENTS for i in range(_SEGMENTS + 1))
_PROFILE = (0., *(math.sin(math.pi * t) for t in _FRACTIONS[1:-1]), 0.)


def _bow(chord: Vector, outward: Vector, length: float) -> Vector:
    direction = chord.normalized()
    normal = outward - direction * direction.dot(outward)
    if normal.length_squared < 1e-8:
        normal = direction.orthogonal()
    return normal.normalized() * tether_bow_height(chord.length, length, _PROFILE)


@dataclass(frozen=True)
class FlexibleTether:
    mesh: bpy.types.Object
    mount: bpy.types.Object
    neutral_end: Vector
    neutral_bow: Vector
    outward: Vector
    length: float


def make_flexible_tether(
    name: str, mount: bpy.types.Object, end_world: Vector, outward_world: Vector, *,
    slack_m: float, radius: float, material: bpy.types.Material, uv_rect: tuple[float, float, float, float],
) -> FlexibleTether:
    """Build the connector in the unanimated mount's parent space at the fitted pose."""
    if slack_m <= 0 or radius <= 0:
        raise ValueError("Tether slack and radius must be positive.")
    bpy.context.view_layer.update()
    inverse = mount.matrix_world.inverted()
    end = inverse @ end_world
    outward = (inverse.to_3x3() @ outward_world).normalized()
    length = end.length + slack_m
    bow = _bow(end, outward, length)
    path = [end * t + bow * sag for t, sag in zip(_FRACTIONS, _PROFILE, strict=True)]
    mesh = sweep_tube_mesh(name, path, radius, material, uv_rect, ring_segs=_RING_VERTICES)
    mesh.parent = mount.parent
    mesh.parent_type = mount.parent_type
    mesh.parent_bone = mount.parent_bone
    mesh.matrix_parent_inverse = mount.matrix_parent_inverse.copy()
    mesh.matrix_basis = mount.matrix_basis.copy()
    mesh["assembly_tether_length_m"] = length
    mesh["assembly_tether_ring_vertices"] = _RING_VERTICES
    return FlexibleTether(mesh, mount, end, bow, outward, length)


def bake_flexible_tethers(tethers: Sequence[FlexibleTether]) -> None:
    """Key both endpoints and the bow after the pendants' contact response."""
    if not tethers:
        return
    scene = bpy.context.scene
    current = scene.frame_current
    keyed = []
    for tether in tethers:
        obj = tether.mesh
        obj.shape_key_add(name="Basis")
        keys = []
        for label, profile in (("End", _FRACTIONS), ("Bow", _PROFILE)):
            for component in range(3):
                key = obj.shape_key_add(name=f"{label} {'XYZ'[component]}")
                key.slider_min, key.slider_max = -2, 2
                for index, (point, vertex) in enumerate(zip(key.data, obj.data.vertices, strict=True)):
                    point.co = vertex.co.copy()
                    point.co[component] += tether.length * profile[index // _RING_VERTICES]
                keys.append(key)
        keyed.append(keys)
    try:
        for frame in range(scene.frame_start, scene.frame_end + 1):
            scene.frame_set(frame)
            for tether, keys in zip(tethers, keyed, strict=True):
                end = tether.mesh.matrix_world.inverted() @ (tether.mount.matrix_world @ tether.neutral_end)
                if end.length > tether.length + 1e-5:
                    raise ValueError(f"{tether.mesh.name} endpoints exceed its length at frame {frame}.")
                bow = _bow(end, tether.outward, tether.length)
                offsets = (*((end - tether.neutral_end) / tether.length), *((bow - tether.neutral_bow) / tether.length))
                for key, offset in zip(keys, offsets, strict=True):
                    key.value = offset
                    key.keyframe_insert(data_path="value", frame=frame)
    finally:
        scene.frame_set(current)
