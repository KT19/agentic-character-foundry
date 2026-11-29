"""Construct fitted auricles with a continuous rim, concha and lobe."""
import math
from dataclasses import dataclass

import bmesh
import bpy
from mathutils import Vector


@dataclass(frozen=True)
class EarShape:
    width_m: float
    height_m: float
    projection_m: float
    tilt: float = 0.22


def build_auricle(head, material, *, side: str, center_y: float, center_z: float, shape: EarShape):
    """Return a closed ear and a lobe attachment point in head-local space."""
    sign = {"L": 1.0, "R": -1.0}[side]
    hit, root, _, _ = head.ray_cast(Vector((0.3 * sign, center_y, center_z)), Vector((-sign, 0, 0)))
    if not hit:
        raise ValueError("The ear attachment lies outside the side of the head.")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    width, height, depth = shape.width_m, shape.height_m, shape.projection_m
    count = 24
    rings = []
    coordinates = {}

    def vertex(u, v, projection):
        # The lobe turns back toward the skull below the cartilage.
        lobe = min(1.0, max(0.0, (-v - .23) / .55))
        projection *= 1 - .86 * lobe * lobe * (3 - 2 * lobe)
        point = root + Vector((sign * (depth * projection + width * u * shape.tilt), width * u, height * v))
        vert = bm.verts.new(point)
        coordinates[vert] = (u, v)
        return vert

    # The outer helix curls over the dish, then the back rolls into the embedded root.
    profiles = ((0.20, .17), (.40, .28), (.60, .60), (.77, .93), (.91, .81),
                (1.0, .53), (.94, .25), (.73, -.12), (.44, -.22))
    for radius, projection in profiles:
        ring = []
        for index in range(count):
            angle = math.tau * index / count
            horizontal, vertical = math.cos(angle), math.sin(angle)
            u = radius * (horizontal * (1 + .16 * vertical) + .30 * vertical)
            v = radius * vertical
            # The antihelix rises inside the rear rim. The lower front rounds into a lobe.
            ridge = .11 * math.exp(-((radius - .60) / .14) ** 2) * max(0.0, horizontal)
            lobe = .14 * max(0.0, -vertical) ** 3 if projection > 0 else 0.0
            ring.append(vertex(u, v, projection + ridge + lobe))
        rings.append(ring)

    def face(vertices, back=False):
        polygon = bm.faces.new(vertices)
        for loop in polygon.loops:
            u, v = coordinates[loop.vert]
            loop[uv].uv = ((.75 if back else .25) + .21 * u, .5 + .46 * v)
        polygon.smooth = True

    for band, (inner, outer) in enumerate(zip(rings, rings[1:])):
        for i in range(count):
            j = (i + 1) % count
            face([inner[i], inner[j], outer[j], outer[i]], back=band >= 5)
    for ring, point, back in ((rings[0], vertex(-.10, -.08, .15), False),
                              (rings[-1], vertex(0, 0, -.24), True)):
        for i in range(count):
            face([point, ring[i], ring[(i + 1) % count]], back=back)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"AnimeEar_{side}")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(f"AnimeEar_{side}", mesh)
    bpy.context.collection.objects.link(obj)
    obj.parent = head
    mesh.materials.append(material)
    bpy.context.view_layer.update()
    lobe_probe = root + Vector((sign * depth * 2, -.25 * width, -.78 * height))
    hit, lobe, normal, _ = obj.ray_cast(lobe_probe, Vector((-sign, 0, 0)))
    if not hit:
        raise ValueError("The earring attachment lies outside the lobe.")
    return obj, lobe + normal * 0.0006
