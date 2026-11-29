"""Inspect cylindrical grips on a saved, evaluated animation."""
from __future__ import annotations

import json
import math

import bpy
from mathutils.bvhtree import BVHTree

from .handheld_prop import FINGERS
from .mesh_utils import surface_tree, world_vertices

_CONTACT_GAP_M = .0025
_MAX_PENETRATION_M = .002
_REQUIRED_FINGERS = 3
_MAX_OPEN_ARC_DEG = 200.0


def _largest_open_arc(angles: list[float]) -> float:
    if not angles:
        return 360.0
    angles.sort()
    return math.degrees(max(b - a for a, b in zip(angles, angles[1:] + [angles[0] + math.tau])))


def _grip_vertex_regions(skin: bpy.types.Object, side: str) -> dict[int, str]:
    groups = {f"hand.{side}": "palm"}
    groups.update({f"{finger}_{joint:02}.{side}": finger for finger in FINGERS for joint in range(1, 4)})
    regions = {group.index: groups[group.name] for group in skin.vertex_groups if group.name in groups}
    return {
        vertex.index: regions[dominant.group]
        for vertex in skin.data.vertices
        if vertex.groups and (dominant := max(vertex.groups, key=lambda group: group.weight)).group in regions
    }


class _GripTrace:
    def __init__(self, mount: bpy.types.Object, skin: bpy.types.Object, props: list[bpy.types.Object], spec: dict) -> None:
        self.mount = mount
        self.skin = skin
        self.props = props
        self.spec = spec
        self.regions = _grip_vertex_regions(skin, spec["side"])
        self.frames = []

    def record(self, frame: int, graph: bpy.types.Depsgraph) -> None:
        if not self.spec["start"] <= frame <= self.spec["end"]:
            return
        current_skin = self.skin.evaluated_get(graph)
        if len(current_skin.data.vertices) != len(self.skin.data.vertices):
            raise ValueError(f"Grip inspection requires stable vertex indices on {self.skin.name!r}.")
        points = world_vertices(current_skin)
        to_handle = self.mount.evaluated_get(graph).matrix_world.inverted()
        gaps = {}
        grip_vertices = set()
        contact_angles = []
        for index, region in self.regions.items():
            local = to_handle @ points[index]
            if abs(local.z) <= self.spec["half_span_m"]:
                gap = local.xy.length - self.spec["radius_m"]
                gaps[region] = min(gaps.get(region, gap), gap)
                grip_vertices.add(index)
                if -_MAX_PENETRATION_M <= gap <= _CONTACT_GAP_M:
                    contact_angles.append(math.atan2(local.y, local.x))

        # Only the shaft can touch the grasp patch. Fittings and the rest of the skin use full mesh checks.
        skin_tree = surface_tree([(current_skin.data, points)])
        other_faces = [
            polygon.vertices[:] for polygon in current_skin.data.polygons
            if not grip_vertices.issuperset(polygon.vertices)
        ]
        outside_tree = BVHTree.FromPolygons(points, other_faces) if other_faces else None
        intersections = []
        for prop in self.props:
            posed = prop.evaluated_get(graph)
            prop_tree = surface_tree([(posed.data, world_vertices(posed))])
            comparison = outside_tree if prop.name == self.spec["handle"] else skin_tree
            if comparison is not None and prop_tree is not None and comparison.overlap(prop_tree):
                intersections.append(prop.name)
        contacts = [region for region, gap in gaps.items() if -_MAX_PENETRATION_M <= gap <= _CONTACT_GAP_M]
        fingers = sum(finger in contacts for finger in FINGERS if finger != "thumb")
        penetration = max(0.0, -min(gaps.values(), default=0.0))
        open_arc = _largest_open_arc(contact_angles)
        held = (
            "palm" in contacts and "thumb" in contacts and fingers >= _REQUIRED_FINGERS
            and open_arc <= _MAX_OPEN_ARC_DEG and penetration <= _MAX_PENETRATION_M and not intersections
        )
        self.frames.append({
            "frame": frame,
            "contact_regions": sorted(contacts),
            "signed_gaps_m": {region: round(value, 6) for region, value in gaps.items()},
            "largest_open_arc_deg": round(open_arc, 3),
            "max_penetration_m": round(penetration, 6),
            "outside_grip_intersections": intersections,
            "status": "held" if held else "failed",
        })

    def to_dict(self) -> dict:
        failed = [row["frame"] for row in self.frames if row["status"] == "failed"]
        return {
            "status": "failed" if failed else "held",
            "hand": f"hand.{self.spec['side']}",
            "skin": self.skin.name,
            "handle": self.spec["handle"],
            "radius_m": self.spec["radius_m"],
            "half_span_m": self.spec["half_span_m"],
            "contact_gap_tolerance_m": _CONTACT_GAP_M,
            "penetration_tolerance_m": _MAX_PENETRATION_M,
            "max_open_arc_deg": _MAX_OPEN_ARC_DEG,
            "failed_frames": failed,
            "frames": self.frames,
        }


class GripInspection:
    """Track declared grips while their holding clips are in range."""

    def __init__(self, rig: bpy.types.Object, first: int, last: int) -> None:
        self.traces = {}
        self.unavailable = {}
        for name, spec in json.loads(rig.get("assembly_grips", "{}")).items():
            if spec["end"] < first or spec["start"] > last:
                continue
            missing = [item for item in (name, spec["skin"], *spec["props"]) if item not in bpy.context.scene.objects]
            if missing:
                self.unavailable[name] = {"status": "unavailable", "missing_objects": missing}
                continue
            scene_objects = bpy.context.scene.objects
            self.traces[name] = _GripTrace(
                scene_objects[name], scene_objects[spec["skin"]], [scene_objects[prop] for prop in spec["props"]], spec,
            )

    def record(self, frame: int, graph: bpy.types.Depsgraph) -> None:
        for trace in self.traces.values():
            trace.record(frame, graph)

    def to_dict(self) -> dict:
        return {**self.unavailable, **{name: trace.to_dict() for name, trace in self.traces.items() if trace.frames}}
