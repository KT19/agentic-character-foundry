"""Read an editable action and measure pose angles and evaluated mesh intersections."""
import json
import math
import sys
from pathlib import Path
from typing import Any

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.engine.blender.assembly_inspection import AssemblySurfaceTrace, FootTrace, SecondaryMotionTrace
from app.engine.blender.grip_inspection import GripInspection
from app.engine.blender.mesh_utils import _mesh_name, surface_tree, world_vertices


def select_rig(scene, name):
    rigs = [obj for obj in scene.objects if obj.type == "ARMATURE"]
    if name:
        rig = next((obj for obj in rigs if obj.name == name), None)
        if rig is None:
            raise ValueError(f"No armature named {name!r}")
        return rig
    if len(rigs) != 1:
        raise ValueError(f"Select rig_name from {[obj.name for obj in rigs]}")
    return rigs[0]


def select_action(rig, options):
    if options["action_name"]:
        action = bpy.data.actions.get(options["action_name"])
        if action is None:
            raise ValueError(f"No action named {options['action_name']!r}")
        return action
    if rig.get("assembly_clips") and rig.animation_data and rig.animation_data.action:
        return rig.animation_data.action
    suffix = options["motion"].title()
    preferred = bpy.data.actions.get(f"{rig.name.removesuffix('_Rig')}_{suffix}")
    if preferred is not None:
        return preferred
    matches = [a for a in bpy.data.actions if a.name == suffix or a.name.endswith("_" + suffix)]
    if len(matches) != 1:
        raise ValueError(f"Select action_name from {[a.name for a in bpy.data.actions]}")
    return matches[0]


def named_contact_checks(meshes, checks):
    for check in checks:
        yield {
            "name": check["name"],
            "first_meshes": [obj.name for obj in meshes if _mesh_name(obj).startswith(tuple(check["first_prefixes"]))],
            "second_meshes": [obj.name for obj in meshes if _mesh_name(obj).startswith(tuple(check["second_prefixes"]))],
            "first_material_region": check.get("first_material_region"),
        }


def _signed_y_twist_deg(bone) -> float:
    q = bone.rotation_quaternion if bone.rotation_mode == "QUATERNION" else bone.rotation_euler.to_quaternion()
    w, y = q.w, q.y
    norm = math.hypot(w, y)
    if norm < 1e-6:
        return 0.0
    angle = 2.0 * math.atan2(y / norm, w / norm)
    if angle > math.pi:
        angle -= math.tau
    elif angle < -math.pi:
        angle += math.tau
    return math.degrees(angle)


def arm_measurements(rig, side, sign):
    bones = rig.pose.bones
    upper = bones.get(f"UpperArm_{side}") or bones.get(f"upper_arm.{side}")
    forearm = bones.get(f"Forearm_{side}") or bones.get(f"forearm.{side}")
    twist = bones.get(f"forearm_twist.{side}")
    hand = bones.get(f"Hand_{side}") or bones.get(f"hand.{side}")
    measurements = {}
    for bone, label in ((upper, "upper_arm_open_deg"), (forearm, "forearm_open_deg")):
        if bone is not None:
            axis = bone.tail - bone.head
            measurements[label] = math.degrees(math.atan2(sign * axis.x, -axis.z))
    if upper is not None:
        axis = upper.tail - upper.head
        # Rig forward is -Y; positive means pulled backward behind the shoulder.
        measurements["upper_arm_backward_deg"] = math.degrees(math.atan2(axis.y, -axis.z))
    if upper is not None and forearm is not None:
        angle = (upper.tail - upper.head).angle(forearm.tail - forearm.head, 0.0)
        measurements["elbow_joint_deg"] = math.degrees(angle)
    if twist is not None:
        measurements["forearm_twist_deg"] = _signed_y_twist_deg(twist)
    if hand is not None:
        dorsal = (hand.matrix.to_3x3() @ Vector((0, 0, 1))).normalized()
        measurements["hand_back_outward_dot"] = sign * dorsal.x
        measurements["wrist_local_twist_deg"] = _signed_y_twist_deg(hand)
        euler = hand.rotation_quaternion.to_euler("XYZ") if hand.rotation_mode == "QUATERNION" else hand.rotation_euler
        measurements["wrist_flex_deg"] = math.degrees(euler.x)
        measurements["wrist_deviation_deg"] = math.degrees(euler.z)
        if upper is not None:
            # Positive means wrist is in front of shoulder (-Y direction).
            measurements["wrist_forward_from_shoulder_m"] = float(upper.head.y - hand.head.y)
        if forearm is not None:
            forearm_axis = hand.head - forearm.head
            measurements["wrist_joint_deg"] = math.degrees(forearm_axis.angle(hand.tail - hand.head, 0.0))
    return measurements


def inspect_motion(options):
    scene = bpy.context.scene
    rig = select_rig(scene, options["rig_name"])
    action = select_action(rig, options)
    rig.animation_data_create()
    rig.animation_data.action = action
    if action.slots and rig.animation_data.action_slot is None:
        raise ValueError(f"No compatible slot in {action.name!r} for {rig.name!r}")
    start, end = action.frame_range
    first, last = math.ceil(start), math.floor(end)
    preview_count = action.get("preview_frame_count")
    clips = json.loads(rig.get("assembly_clips", "{}"))
    clip = clips.get(options["motion"]) if not options["action_name"] else None
    if clips and not options["action_name"]:
        if clip is None:
            raise ValueError(f"{options['motion']} was not baked. Available clips: {', '.join(clips)}")
        first, last = clip["start"], clip["end"]
    elif preview_count == last - first:
        last -= 1
    if last < first:
        raise ValueError(f"No integer frames in {action.name!r}")
    frames = list(range(first, last + 1, options["frame_step"]))
    if frames[-1] != last:
        frames.append(last)

    collections = set(rig.users_collection)
    descendants = set(rig.children_recursive)
    meshes = [
        obj for obj in scene.objects if obj.type == "MESH" and obj.data.polygons and (
            obj in descendants
            or any(mod.type == "ARMATURE" and mod.object == rig for mod in obj.modifiers)
            or collections.intersection(obj.users_collection)
        )
    ]
    mesh_lookup = {mesh.name: mesh for mesh in meshes}
    checks = []
    check_names = set()
    assembly_ids = json.loads(rig.get("assembly_surfaces", "[]"))
    missing_surfaces = sorted(set(assembly_ids) - mesh_lookup.keys())
    surface_trace = AssemblySurfaceTrace([mesh_lookup[name] for name in assembly_ids if name in mesh_lookup])
    secondary = SecondaryMotionTrace(descendants | set(meshes) | {rig})
    grips = GripInspection(rig, first, last)
    region_sources = {}
    custom = named_contact_checks(meshes, options["contacts"])
    for check in [*custom, *json.loads(rig.get("physics_contact_checks", "[]"))]:
        name = check["name"]
        if name in check_names:
            raise ValueError(f"Contact check {name!r} is already registered.")
        check_names.add(name)
        part_meshes = [name for name in check["first_meshes"] if name in mesh_lookup]
        blocker_meshes = [name for name in check["second_meshes"] if name in mesh_lookup]
        region = check.get("first_material_region")
        missing_region = []
        if region:
            source = mesh_lookup.get(region["mesh"])
            label = f"{region['mesh']}[{region['material']}]"
            if source is not None and source.data.materials.get(region["material"]):
                region_sources[label] = (source.name, region["material"])
                part_meshes.append(label)
            else:
                missing_region.append(label)
        pairs = sorted({tuple(sorted((a, b))) for a in part_meshes for b in blocker_meshes
                        if a != b and (a not in region_sources or region_sources[a][0] != b)})
        summary: dict[str, Any] = {"first_meshes": part_meshes, "second_meshes": blocker_meshes, "pair_count": len(pairs)}
        missing = sorted((set(check["first_meshes"]) | set(check["second_meshes"])) - mesh_lookup.keys())
        missing.extend(missing_region)
        if missing:
            summary["missing_meshes"] = missing
        checks.append((name, summary, pairs))
    pairs = sorted({pair for _, _, group in checks for pair in group})
    inspected = {name for pair in pairs for name in pair}
    inspected.difference_update(region_sources)
    inspected.update(source for source, _ in region_sources.values())
    intersections = {pair: [] for pair in pairs}
    limits = {"L": {}, "R": {}}
    arm_diag_frames: dict[str, list[int]] = {
        "L/wrist_twist_excess": [], "R/wrist_twist_excess": [],
        "L/wrist_bend_excess": [], "R/wrist_bend_excess": [],
        "L/wrist_deviation_excess": [], "R/wrist_deviation_excess": [],
    }
    feet = FootTrace(rig, mesh_lookup) if options["motion"] in {"jump", "walk", "run", "spin"} else None
    for frame in frames:
        scene.frame_set(frame)
        for side, sign in (("L", 1), ("R", -1)):
            measured = arm_measurements(rig, side, sign)
            for metric, value in measured.items():
                point = {"value": value, "frame": frame}
                extent = limits[side].setdefault(metric, {"min": point, "max": point})
                if value < extent["min"]["value"]:
                    extent["min"] = point
                if value > extent["max"]["value"]:
                    extent["max"] = point
            if abs(measured.get("wrist_local_twist_deg", 0.0)) > 55.0:
                arm_diag_frames[f"{side}/wrist_twist_excess"].append(frame)
            if measured.get("wrist_joint_deg", 0.0) > 75.0:
                arm_diag_frames[f"{side}/wrist_bend_excess"].append(frame)
            if abs(measured.get("wrist_deviation_deg", 0.0)) > 35.0:
                arm_diag_frames[f"{side}/wrist_deviation_excess"].append(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        if feet is not None:
            feet.record(frame, graph)
        surface_trace.record(frame, graph)
        secondary.record(frame, graph)
        grips.record(frame, graph)
        evaluated = {name: mesh_lookup[name].evaluated_get(graph) for name in inspected}
        points = {name: world_vertices(obj) for name, obj in evaluated.items()}
        trees = {name: surface_tree([(obj.data, points[name])]) for name, obj in evaluated.items()}
        for label, (source, material) in region_sources.items():
            mesh = evaluated[source].data
            slot = mesh.materials.find(material)
            faces = [tuple(poly.vertices) for poly in mesh.polygons if poly.material_index == slot]
            if not faces:
                raise ValueError(f"No evaluated faces for contact region {label}")
            trees[label] = BVHTree.FromPolygons(points[source], faces)
        for a, b in pairs:
            first_tree, second_tree = trees[a], trees[b]
            if first_tree is not None and second_tree is not None and first_tree.overlap(second_tree):
                intersections[a, b].append(frame)
    for _, summary, group in checks:
        summary["intersection_frames"] = sorted({f for pair in group for f in intersections[pair]})
        summary["intersections"] = [
            {"meshes": list(pair), "frames": intersections[pair]} for pair in group if intersections[pair]
        ]
        if summary["intersection_frames"]:
            summary["status"] = "intersection"
        elif not group or summary.get("missing_meshes"):
            summary["status"] = "unavailable"
        else:
            summary["status"] = "clear"

    fps = scene.render.fps / scene.render.fps_base
    secondary_report = secondary.to_dict()
    grip_report = grips.to_dict()
    arm_diagnostics = {
        name: {"status": "flagged" if bad_frames else "clear", "frames": bad_frames}
        for name, bad_frames in arm_diag_frames.items()
    }
    return {
        "rig": rig.name,
        "action": action.name,
        "action_frame_range": [start, end],
        "preview_frame_range": [first, last],
        "fps": fps,
        "duration_sec": round((last - first + 1) / fps, 6),
        "frames_checked": frames,
        "arm_angles": limits,
        "arm_diagnostics": arm_diagnostics,
        **({"surface_quality": surface_trace.results} if assembly_ids else {}),
        **({"missing_surfaces": missing_surfaces} if missing_surfaces else {}),
        **({"secondary_motion": secondary_report} if secondary_report else {}),
        **({"grips": grip_report} if grip_report else {}),
        **({"jump_trace": feet.frames, "touchdown_frame": (clip or {}).get("touchdown", action.get("touchdown_frame"))}
           if feet is not None and options["motion"] == "jump" else {}),
        **({"foot_trace": feet.frames} if feet is not None and options["motion"] != "jump" else {}),
        **({"grounded_ankle_step_mm": feet.grounded_ankle_steps} if feet is not None else {}),
        "contacts": {name: summary for name, summary, _ in checks},
    }


if __name__ == "__main__":
    request, result = map(Path, sys.argv[sys.argv.index("--") + 1:])
    report = inspect_motion(json.loads(request.read_text(encoding="utf-8")))
    result.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
