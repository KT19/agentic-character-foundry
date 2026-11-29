"""Geometry helpers shared by the Blender workers."""

import bmesh
import bpy
from mathutils.bvhtree import BVHTree


EXTERIOR_MATERIAL_INDEX = "assembly_exterior_material_index"


def copy_mesh_region(source, name, *, keep_face):
    """Copy the selected surface region in the source's coordinate frame."""
    bm = bmesh.new()
    try:
        bm.from_mesh(source.data)
        excluded = [face for face in bm.faces if not keep_face(face.calc_center_median())]
        if excluded:
            bmesh.ops.delete(bm, geom=excluded, context="FACES")
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
    finally:
        bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.matrix_world = source.matrix_world
    return obj


def _mesh_name(obj):
    name, dot, serial = obj.name.rpartition(".")
    return name if dot and serial.isdecimal() else obj.name


def world_vertices(obj):
    return [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]


def surface_tree(surfaces):
    vertices, faces = [], []
    for mesh, points in surfaces:
        start = len(vertices)
        vertices.extend(points)
        faces.extend(tuple(start + i for i in polygon.vertices) for polygon in mesh.polygons)
    return BVHTree.FromPolygons(vertices, faces) if faces else None


def limit_skin_influences(obj, rig, maximum=4):
    """Keep the strongest deform weights, preserving unrelated simulation groups."""
    deform = {g.index for g in obj.vertex_groups
              if (bone := rig.data.bones.get(g.name)) is not None and bone.use_deform}
    for vertex in obj.data.vertices:
        weights = [(g.weight, g.group) for g in vertex.groups if g.group in deform and g.weight > 0]
        if len(weights) <= maximum:
            continue
        weights.sort(key=lambda item: (-item[0], item[1]))
        keep = weights[:maximum]
        total = sum(weight for weight, _ in keep)
        for _, group in weights[maximum:]:
            obj.vertex_groups[group].remove([vertex.index])
        for weight, group in keep:
            obj.vertex_groups[group].add([vertex.index], weight / total, "REPLACE")
