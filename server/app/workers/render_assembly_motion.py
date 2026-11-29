"""Render a previously baked assembly clip without changing its saved Blender file."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

SERVER_DIR = Path(__file__).resolve().parents[2]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.engine.blender.parametric_body.studio import aim_camera, configure_render_engine


def render_clip(request: dict) -> None:
    """Render a named range using the camera and framing supplied by the project."""
    scene = bpy.context.scene
    rig = next(obj for obj in scene.objects if obj.type == "ARMATURE" and obj.get("assembly_clips"))
    clip = json.loads(rig["assembly_clips"])[request["motion"]]
    output = Path(request["output_dir"])
    output.mkdir(parents=True, exist_ok=True)
    prefixes = tuple(request["prop_prefixes"])
    props = [obj for obj in scene.objects if obj.type == "MESH" and obj.name.startswith(prefixes)]
    view = request["view"]
    show_prop = view["show_prop"]
    for obj in props:
        obj.hide_render = not show_prop
    configure_render_engine(scene, request.get("render_engine", "eevee"), request["samples"])
    scene.render.resolution_x, scene.render.resolution_y = view["resolution"]
    lights = [(obj, obj.location.y) for obj in scene.objects if obj.type == "LIGHT"]
    location, target, lens = view["location"], view["target"], view["lens"]
    prop_framing = request["prop_framing"]
    scene.frame_set(clip["start"])
    start_y = (rig.matrix_world @ rig.pose.bones["pelvis"].head).y
    frames = range(clip["start"], clip["end"] + 1)
    offset = request.get("frame")
    samples = enumerate(frames, start=1) if offset is None else [(offset, frames[offset - 1])]
    # Track forward travel (-Y) smoothly without initial micro-reversals when the first step lifts
    min_travel_y = start_y
    for i, frame in samples:
        scene.frame_set(frame)
        travel = (rig.matrix_world @ rig.pose.bones["pelvis"].head).y
        min_travel_y = min(min_travel_y, travel)
        camera_y = min_travel_y if view.get("follow_travel", True) else start_y
        for light, initial_y in lights:
            light.location.y = initial_y + travel
        height = target[2]
        if show_prop and props and prop_framing and view.get("track_prop_height", True):
            tip = max((obj.matrix_world @ Vector(corner)).z for obj in props for corner in obj.bound_box)
            height += prop_framing["scale"] * max(0.0, tip - prop_framing["height"])
        aim_camera(scene.camera, (location[0], location[1] + camera_y, location[2]),
                   (target[0], target[1] + camera_y, height), lens=lens)
        scene.render.filepath = str(output / f"frame{i:04d}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    path = Path(sys.argv[sys.argv.index("--") + 1])
    render_clip(json.loads(path.read_text(encoding="utf-8")))
