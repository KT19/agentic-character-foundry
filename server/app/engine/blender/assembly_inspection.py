"""Collision checks and evaluated surface metrics for layered character assemblies."""
from __future__ import annotations

import json
import math
from typing import NotRequired, TypedDict

import bpy
from mathutils import Quaternion, Vector
from mathutils.bvhtree import BVHTree

from .layer_contact import OFFSET_ATTRIBUTE
from .mesh_utils import EXTERIOR_MATERIAL_INDEX, world_vertices


def _record_extreme(report: dict, field: str, frame: int, value: float, *, highest: bool = True) -> None:
    prior = report.get(field)
    if prior is None or (value > prior["value"] if highest else value < prior["value"]):
        report[field] = {"frame": frame, "value": round(value, 6)}


class FootTrace:
    """Measure the feet and posture from the same evaluated action as contacts."""

    def __init__(self, rig, mesh_lookup):
        self.rig = rig
        if "assembly_soles" in rig:
            soles = json.loads(rig["assembly_soles"])
            missing = sorted({name for names in soles.values() for name in names} - mesh_lookup.keys())
            if missing:
                raise ValueError(f"Registered sole meshes are missing: {', '.join(missing)}")
            self.soles = {side: [mesh_lookup[name] for name in names] for side, names in soles.items()}
        else:
            self.soles = {}
        self.reference = float(rig.get("assembly_ground_z", rig.matrix_world.translation.z))
        self.frames = []
        self.grounded_ankle_steps = {}

    def record(self, frame, graph):
        bones = self.rig.pose.bones
        hips = bones.get("Hips") or bones.get("pelvis")
        chest = bones.get("Chest") or bones.get("spine_02")
        row = {"frame": frame}
        if hips:
            row["hips_z_m"] = round((self.rig.matrix_world @ hips.head).z, 6)
        if chest:
            direction = self.rig.matrix_world.to_3x3() @ (chest.tail - chest.head)
            row["chest_forward_deg"] = round(math.degrees(math.atan2(-direction.y, direction.z)), 4)
        row["sole_clearance_m"] = {
            side: round(min(point.z for mesh in shoes
                            for point in world_vertices(mesh.evaluated_get(graph))) - self.reference, 6)
            for side, shoes in self.soles.items() if shoes
        }
        row["ankle_xy_m"] = {
            side: [round(float(axis), 6) for axis in (self.rig.matrix_world @ ankle.head).xy]
            for side in self.soles if (ankle := bones.get(f"foot.{side}")) is not None
        }
        if self.frames and self.frames[-1]["frame"] == frame - 1:
            previous = self.frames[-1]
            for side, position in row["ankle_xy_m"].items():
                clearance = row["sole_clearance_m"].get(side)
                last_clearance = previous["sole_clearance_m"].get(side)
                if clearance is not None and last_clearance is not None and max(abs(clearance), abs(last_clearance)) <= 0.002:
                    distance_mm = 1000 * math.dist(position, previous["ankle_xy_m"][side])
                    _record_extreme(self.grounded_ankle_steps, side, frame, distance_mm)
        self.frames.append(row)


class SecondaryMotionTrace:
    """Measure baked local movement and remaining slack on evaluated attachments."""

    def __init__(self, objects: set[bpy.types.Object]) -> None:
        self.tethers = {}
        self.swings = {}
        self.flexes = {}
        self.hair_chains: dict[tuple[bpy.types.Object, str], tuple[list[str], dict]] = {}
        for obj in sorted(objects, key=lambda item: item.name):
            if "assembly_tether_length_m" in obj:
                self.tethers[obj] = {"length_m": obj["assembly_tether_length_m"]}
            if "assembly_neutral_rotation" in obj:
                self.swings[obj] = {}
            if "assembly_flex_vertex" in obj:
                self.flexes[obj] = {}
            if obj.type == "ARMATURE" and "assembly_hair_chains" in obj:
                for cname, bnames in sorted(json.loads(obj["assembly_hair_chains"]).items()):
                    self.hair_chains[(obj, cname)] = (list(bnames), {})

    def record(self, frame: int, graph: bpy.types.Depsgraph) -> None:
        for obj, report in self.tethers.items():
            evaluated = obj.evaluated_get(graph)
            verts = evaluated.data.vertices
            ring = int(obj["assembly_tether_ring_vertices"])
            centers = [sum((verts[index + j].co for j in range(ring)), Vector()) / ring
                       for index in range(0, len(verts), ring)]
            length = sum((b - a).length for a, b in zip(centers, centers[1:]))
            slack = length - (centers[-1] - centers[0]).length
            _record_extreme(report, "min_slack_m", frame, slack, highest=False)
            _record_extreme(report, "max_slack_m", frame, slack)
            _record_extreme(report, "max_length_error_m", frame, abs(length - report["length_m"]))
        for obj, report in self.swings.items():
            angle = Quaternion(obj["assembly_neutral_rotation"]).rotation_difference(obj.rotation_quaternion).angle
            _record_extreme(report, "max_swing_deg", frame, math.degrees(min(angle, math.tau - angle)))
        for obj, report in self.flexes.items():
            sample = int(obj["assembly_flex_vertex"])
            keys = obj.data.shape_keys.key_blocks
            basis = keys[0].data[sample].co
            offset = sum(((key.data[sample].co - basis) * key.value
                          for key in keys if key.name.startswith("Inertial flex ")), Vector())
            _record_extreme(report, "max_flex_m", frame, offset.length)
        for (rig_obj, _cname), (bnames, report) in self.hair_chains.items():
            ev_rig = rig_obj.evaluated_get(graph)
            total_deg = 0.0
            for bname in bnames:
                pb = ev_rig.pose.bones.get(bname)
                if pb is not None:
                    ang = Quaternion((1.0, 0.0, 0.0, 0.0)).rotation_difference(pb.rotation_quaternion).angle
                    total_deg += math.degrees(min(ang, math.tau - ang))
            _record_extreme(report, "max_chain_bend_deg", frame, total_deg)

    def to_dict(self) -> dict:
        out = {
            name: {obj.name: report for obj, report in group.items()}
            for name, group in (("tethers", self.tethers), ("swings", self.swings), ("flex", self.flexes)) if group
        }
        if self.hair_chains:
            out["hair_chains"] = {cname: report for (_, cname), (_, report) in self.hair_chains.items()}
        return out


class IntersectionPeak(TypedDict):
    frame: int
    face_pairs: int


class ContactPeak(TypedDict):
    frame: int
    distance_m: float


class SurfaceReport(TypedDict):
    self_intersection_frames: list[int]
    pre_contact_self_intersection_frames: list[int]
    max_self_intersection: IntersectionPeak | None
    max_contact_offset: ContactPeak | None
    moving_cloth_colliders: NotRequired[list[str]]


def register_physics_checks(
    rig: bpy.types.Object,
    checks: dict[str, tuple[list[bpy.types.Object], list[bpy.types.Object]]],
    surfaces: list[bpy.types.Object],
    *,
    material_regions: dict[str, tuple[bpy.types.Object, bpy.types.Material]] | None = None,
) -> None:
    """Serialize the recipe's contact pairs and audited surfaces on the rig."""
    entries = [
        {"name": f"physics/{name}", "first_meshes": [obj.name for obj in first],
         "second_meshes": [obj.name for obj in second]}
        for name, (first, second) in checks.items() if first and second
    ]
    for entry in entries:
        region = (material_regions or {}).get(entry["name"].removeprefix("physics/"))
        if region is not None:
            mesh, material = region
            entry["first_material_region"] = {"mesh": mesh.name, "material": material.name}
    rig["physics_contact_checks"] = json.dumps(entries)
    rig["assembly_surfaces"] = json.dumps([obj.name for obj in surfaces])


def _self_intersection_count(mesh: bpy.types.Mesh, points: list | None = None, *, material_index: int | None = None) -> int:
    """Count intersecting non-adjacent exterior face pairs on a cloth surface."""
    mesh.calc_loop_triangles()
    triangles = [tri for tri in mesh.loop_triangles if material_index is None or mesh.polygons[tri.polygon_index].material_index == material_index]
    faces = [tuple(tri.vertices) for tri in triangles]
    if not faces:
        return 0
    tree = BVHTree.FromPolygons(
        points if points is not None else [vertex.co for vertex in mesh.vertices], faces, all_triangles=True,
    )
    owners = [tri.polygon_index for tri in triangles]
    corners = {index: set(mesh.polygons[index].vertices) for index in set(owners)}
    return len({
        tuple(sorted((a, b)))
        for i, j in tree.overlap(tree)
        if i < j and (a := owners[i]) != (b := owners[j]) and not corners[a].intersection(corners[b])
    })


class AssemblySurfaceTrace:
    """Collect intersections and maximum post-Cloth projection by part and frame."""

    def __init__(self, meshes: list[bpy.types.Object]) -> None:
        self.meshes = meshes
        self.results: dict[str, SurfaceReport] = {
            mesh.name: {
                "self_intersection_frames": [],
                "pre_contact_self_intersection_frames": [],
                "max_self_intersection": None,
                "max_contact_offset": None,
            }
            for mesh in meshes
        }
        for mesh in meshes:
            cloth = next((modifier for modifier in mesh.modifiers if modifier.type == "CLOTH"), None)
            collection = cloth.collision_settings.collection if cloth is not None else None
            moving = (sorted(obj.name for obj in collection.objects if obj.get("moving_cloth_collider"))
                      if collection is not None else json.loads(mesh.get("baked_moving_colliders", "[]")))
            if moving:
                self.results[mesh.name]["moving_cloth_colliders"] = moving

    def record(self, frame: int, graph: bpy.types.Depsgraph) -> None:
        for obj in self.meshes:
            surface = obj.evaluated_get(graph).data
            result = self.results[obj.name]
            exterior = obj.get(EXTERIOR_MATERIAL_INDEX)
            count = _self_intersection_count(surface, material_index=exterior)
            if count:
                result["self_intersection_frames"].append(frame)
                if result["max_self_intersection"] is None or count > result["max_self_intersection"]["face_pairs"]:
                    result["max_self_intersection"] = {"frame": frame, "face_pairs": count}
            offset = surface.attributes.get(OFFSET_ATTRIBUTE)
            if offset is not None:
                peak = round(max((value.vector.length for value in offset.data), default=0.0), 6)
                if result["max_contact_offset"] is None or peak > result["max_contact_offset"]["distance_m"]:
                    result["max_contact_offset"] = {"frame": frame, "distance_m": peak}
                before_contact = count
                if peak:
                    points = [vertex.co - step.vector for vertex, step in zip(surface.vertices, offset.data)]
                    before_contact = _self_intersection_count(surface, points, material_index=exterior)
                if before_contact:
                    result["pre_contact_self_intersection_frames"].append(frame)
