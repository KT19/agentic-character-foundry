"""Blender worker that batch-renders visual candidate variants across requested camera presets."""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path
from typing import Any

import bpy
from mathutils import Vector

SERVER_DIR = Path(__file__).resolve().parents[2]
for directory in (SERVER_DIR.parent, SERVER_DIR):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from app.catalog import character_source
from app.engine.blender.parametric_body.studio import aim_camera


def _scene_anchors() -> tuple[Vector, float]:
    """Locate head center and full-body midpoint dynamically for any assembled character."""
    head_obj = next(
        (obj for obj in bpy.data.objects if obj.type == "MESH" and "Head" in obj.name and not obj.hide_render),
        None,
    )
    if head_obj is not None:
        bb = [head_obj.matrix_world @ Vector(corner) for corner in head_obj.bound_box]
        head_center = sum(bb, Vector((0.0, 0.0, 0.0))) / 8.0
    else:
        head_center = Vector((0.0, 0.0, 1.54))

    body_zs = [
        (obj.matrix_world @ Vector(corner)).z
        for obj in bpy.data.objects
        if obj.type == "MESH" and not obj.hide_render and obj.name != "StudioFloor"
        for corner in obj.bound_box
    ]
    if body_zs:
        mid_z = 0.5 * (min(body_zs) + max(body_zs)) + 0.06
    else:
        mid_z = 0.92
    return head_center, mid_z


def _camera_for_preset(
    preset: str, head: Vector, mid_z: float,
) -> tuple[tuple[float, float, float], tuple[float, float, float], float, bool]:
    """Return (location, target, lens_mm, hide_props) for a named camera preset."""
    hz = head.z
    presets: dict[str, tuple[tuple[float, float, float], tuple[float, float, float], float, bool]] = {
        "face_front": ((0.0, -0.56, hz - 0.015), (0.0, 0.0, hz - 0.015), 85.0, True),
        "face_3q": ((-0.34, -0.46, hz - 0.010), (0.0, 0.0, hz - 0.015), 85.0, True),
        "face_profile": ((-0.56, -0.02, hz - 0.010), (0.0, 0.0, hz - 0.015), 85.0, True),
        "bust_front": ((0.0, -1.08, hz - 0.040), (0.0, 0.0, hz - 0.050), 85.0, True),
        "bust_3q": ((-0.64, -0.90, hz - 0.030), (0.0, 0.0, hz - 0.050), 85.0, True),
        "full_front": ((0.0, -3.65, mid_z), (0.0, 0.0, mid_z - 0.02), 62.0, False),
        "full_3q": ((-2.00, -3.20, mid_z + 0.05), (0.0, 0.0, mid_z - 0.02), 62.0, False),
        "full_back": ((0.0, 3.65, mid_z), (0.0, 0.0, mid_z - 0.02), 62.0, False),
    }
    if preset not in presets:
        raise ValueError(f"Unsupported gallery camera preset: {preset}")
    return presets[preset]


def _apply_expression(expression: str, weight: float) -> None:
    for obj in bpy.data.objects:
        if obj.type != "MESH" or not obj.data or not getattr(obj.data, "shape_keys", None):
            continue
        kbs = obj.data.shape_keys.key_blocks
        for kb in kbs:
            if kb.name != "Basis":
                kb.value = 0.0
        if expression != "neutral" and expression in kbs:
            kbs[expression].value = weight
    bpy.context.view_layer.update()


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    args = parser.parse_args(argv)

    job: dict[str, Any] = json.loads(args.job.read_text(encoding="utf-8"))
    out_dir = Path(job["output_dir"])
    views: list[str] = list(job["views"])
    resolution: int = int(job["resolution"])
    prop_prefixes: tuple[str, ...] = tuple(job.get("prop_prefixes", ()))

    project = character_source("assemblies", job["character_id"]).parent
    assembler = importlib.import_module(f"characters.{project.name}.assembly")

    rendered: dict[str, dict[str, str]] = {}
    for cand in job["candidates"]:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        cand_id = cand["id"]
        cand_dir = out_dir / "candidates" / cand_id
        cand_dir.mkdir(parents=True, exist_ok=True)

        asm_scene = assembler.assemble(cand["assembly_job"], cand_dir)
        bpy.context.scene.frame_set(asm_scene.review_frame)
        bpy.context.view_layer.update()

        _apply_expression(cand.get("expression", "neutral"), float(cand.get("expression_weight", 1.0)))
        head_center, mid_z = _scene_anchors()

        scene = bpy.context.scene
        cam = scene.camera
        scene.render.resolution_x = resolution
        scene.render.resolution_y = resolution

        prop_objs = [
            obj for obj in bpy.data.objects
            if prop_prefixes and any(obj.name.startswith(prefix) for prefix in prop_prefixes)
        ]

        cand_views: dict[str, str] = {}
        for view in views:
            loc, tgt, lens, hide_props = _camera_for_preset(view, head_center, mid_z)
            for p_obj in prop_objs:
                p_obj.hide_render = hide_props
            aim_camera(cam, loc, tgt, lens)
            rel = f"candidates/{cand_id}/{view}.png"
            fpath = out_dir / rel
            scene.render.filepath = str(fpath)
            bpy.ops.render.render(write_still=True)
            cand_views[view] = rel
        rendered[cand_id] = cand_views

    (out_dir / "worker_renders.json").write_text(json.dumps(rendered, indent=2) + "\n", encoding="utf-8")
    print("GALLERY_DONE:", json.dumps({"candidates": list(rendered.keys()), "views": views}))


if __name__ == "__main__":
    main()
