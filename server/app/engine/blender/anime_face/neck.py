"""Sample a body section and join it to an authored head opening."""
import math
from collections.abc import Sequence

import bmesh
import bpy
from mathutils import Matrix, Vector

_NECK_WEIGHT = "NeckBlend"


def sample_neck_section(body, center: Vector, head_origin: Vector, *, inset_m: float = 0.0005) -> list[Vector]:
    """Return an angularly sampled section in the head's coordinates."""
    inverse = body.matrix_world.inverted()
    points = []
    for index in range(64):
        angle = math.tau * index / 64
        radial = Vector((math.cos(angle), math.sin(angle), 0))
        hit, point, _, _ = body.ray_cast(inverse @ (center + radial * 0.12), inverse.to_3x3() @ -radial)
        if not hit:
            raise ValueError("The body neck section must enclose the section center.")
        points.append(body.matrix_world @ point - radial * inset_m - head_origin)
    return points


def loft_neck(bm, rim_edges, section: Sequence[Vector], *, jaw_recess: float, jaw_throat_rise_deg: float):
    """Sweep an existing quad boundary into the upper trunk with a vertical collar tangent."""
    if not rim_edges or any(len(edge.link_faces) != 1 for edge in rim_edges):
        raise ValueError("The head needs an open neck rim.")
    center = sum(section, Vector()) / len(section)
    jaw_slope = math.tan(math.radians(jaw_throat_rise_deg))
    weights = bm.verts.layers.float.new(_NECK_WEIGHT)
    boundary = set(rim_edges)
    columns = {}
    for vertex in {vertex for edge in rim_edges for vertex in edge.verts}:
        upper = vertex.co
        delta = upper - center
        phase = (math.atan2(delta.y, delta.x) % math.tau) * len(section) / math.tau
        index = int(phase) % len(section)
        lower = section[index].lerp(section[(index + 1) % len(section)], phase % 1.0)
        span = upper - lower
        rim_neighbors = [edge.other_vert(vertex).co for edge in vertex.link_edges if edge in boundary]
        inward_edges = [edge.other_vert(vertex).co for edge in vertex.link_edges if edge not in boundary]
        if len(rim_neighbors) != 2 or not inward_edges:
            raise ValueError("The neck rim must form one continuous section on the skull.")
        along = (rim_neighbors[1] - rim_neighbors[0]).normalized()
        tangent = upper - sum(inward_edges, Vector()) / len(inward_edges)
        tangent -= along * tangent.dot(along)
        if tangent.dot(span) >= 0:
            tangent = -span
        below_jaw = upper + tangent.normalized() * min(0.020, 0.37 * span.length)
        for axis in range(3):
            below_jaw[axis] = min(max(upper[axis], lower[axis]), max(min(upper[axis], lower[axis]), below_jaw[axis]))
        # The submental surface turns back under the chin before descending
        # into the throat. Blend that tangent into the ordinary lateral loft.
        front = max(0.0, -delta.xy.normalized().y) ** 4
        above_collar = lower + Vector((0, 0, 0.32 * span.z))
        jaw_rise = max(0.0, -span.y) * jaw_slope
        column = [vertex]
        for t in (0.08, 0.16, 0.27, 0.40, 0.55, 0.72, 0.87, 1.0):
            u = 1 - t
            point = upper * (u ** 3) + below_jaw * (3 * u * u * t)
            point += above_collar * (3 * u * t * t) + lower * (t ** 3)
            throat = min(1.0, t / 0.68)
            throat_depth = throat * (2.0 - throat)
            recessed_depth = upper.y - span.y * throat_depth
            # The underside rises behind the chin. The throat then bends
            # downward to the collar while slowing its posterior movement.
            descent = max(0.0, (t - 0.24) / 0.76)
            recessed_height = upper.z + jaw_rise * throat_depth - (span.z + jaw_rise) * descent**1.35
            blend = jaw_recess * front
            point.y += blend * (recessed_depth - point.y)
            point.z += blend * (recessed_height - point.z)
            ring_vertex = bm.verts.new(point)
            ring_vertex[weights] = t * t * (3 - 2 * t)
            column.append(ring_vertex)
        columns[vertex] = column
    for edge in rim_edges:
        a, b = (columns[vertex] for vertex in edge.verts)
        for i in range(len(a) - 1):
            bm.faces.new([a[i], b[i], b[i + 1], a[i + 1]])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)


def create_head_frame(rig, head_bone: str, origin: Vector):
    """Create a rigid head-space frame for attachments and directional shading."""
    if head_bone not in rig.data.bones:
        raise ValueError(f"Missing bone {head_bone!r} for the head frame.")
    frame = bpy.data.objects.new("HeadFrame", None)
    frame["assembly_attachment"] = True
    bpy.context.collection.objects.link(frame)
    frame.empty_display_size = 0.03
    frame.parent = rig
    frame.parent_type = "BONE"
    frame.parent_bone = head_bone
    bpy.context.view_layer.update()
    frame.matrix_world = Matrix.Translation(origin)
    return frame


def bind_head_and_neck(head, rig, frame, *, neck_bone: str) -> None:
    """Keep facial attachments rigid while skinning the neck transition."""
    weights = head.data.attributes.get(_NECK_WEIGHT)
    if weights is None:
        raise ValueError("The head must carry a fitted neck transition.")
    head_bone = frame.parent_bone
    for name in (head_bone, neck_bone):
        if name not in rig.data.bones:
            raise ValueError(f"Missing bone {name!r} for the head transition.")

    world = head.matrix_world.copy()
    attachments = [(child, child.matrix_world.copy()) for child in head.children]
    head.parent = rig
    head.matrix_parent_inverse = Matrix.Identity(4)
    for child, _ in attachments:
        child.parent = frame
        child.parent_type = "OBJECT"
        child.matrix_parent_inverse = Matrix.Identity(4)
    bpy.context.view_layer.update()
    head.matrix_world = world
    for child, matrix in attachments:
        child.matrix_world = matrix

    neck = head.vertex_groups.new(name=neck_bone)
    skull = head.vertex_groups.new(name=head_bone)
    for index, datum in enumerate(weights.data):
        value = min(1.0, max(0.0, datum.value))
        if value > 0:
            neck.add([index], value, "REPLACE")
        if value < 1:
            skull.add([index], 1 - value, "REPLACE")
    head.data.attributes.remove(weights)
    modifier = head.modifiers.new("Head and neck skin", "ARMATURE")
    modifier.object = rig
    modifier.use_deform_preserve_volume = True
