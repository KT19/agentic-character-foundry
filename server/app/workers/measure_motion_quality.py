"""Blender worker that measures mesh waviness (dihedral angles), chattering, teleportation, and symmetry."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import bpy

SERVER_DIR = Path(__file__).resolve().parents[2]
for directory in (SERVER_DIR.parent, SERVER_DIR):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from app.engine.blender.motion_quality import measure_motion_and_surface_quality, measure_relative_steps


def _select_by_prefixes(prefixes: list[str]) -> tuple[list[bpy.types.Object], list[str]]:
    selected: list[bpy.types.Object] = []
    seen: set[str] = set()
    missing: list[str] = []
    mesh_objs = [obj for obj in bpy.data.objects if obj.type == "MESH" and not obj.hide_render]
    for prefix in prefixes:
        matches = [obj for obj in mesh_objs if prefix == "*" or obj.name.startswith(prefix)]
        if not matches:
            missing.append(prefix)
            continue
        for obj in matches:
            if obj.name not in seen:
                seen.add(obj.name)
                selected.append(obj)
    return selected, missing


def _resolve_frame_range(req: dict[str, Any]) -> tuple[int, int]:
    scene = bpy.context.scene
    f_start = req.get("frame_start")
    f_end = req.get("frame_end")
    motion = req.get("motion")
    if motion:
        for obj in scene.objects:
            if obj.type == "ARMATURE" and obj.get("assembly_clips"):
                clips = json.loads(obj["assembly_clips"])
                if motion in clips:
                    clip = clips[motion]
                    if f_start is None:
                        f_start = int(clip["start"])
                    if f_end is None:
                        f_end = int(clip["end"])
                    break
    if f_start is None:
        f_start = int(scene.frame_current)
    if f_end is None:
        f_end = int(f_start)
    return int(f_start), max(int(f_start), int(f_end))


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) < 2:
        raise SystemExit("Usage: measure_motion_quality.py <request.json> <output.json>")
    req: dict[str, Any] = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    out_path = Path(argv[1])

    f_start, f_end = _resolve_frame_range(req)
    meshes, missing = _select_by_prefixes(list(req["mesh_prefixes"]))
    crown_prefix = req.get("crown_reference_prefix")
    crown_objs, _ = _select_by_prefixes([crown_prefix]) if crown_prefix else ([], [])

    metrics, symmetry = measure_motion_and_surface_quality(
        meshes,
        f_start,
        f_end,
        chatter_step_threshold_mm=float(req.get("chatter_step_threshold_mm", 1.8)),
        crown_ref_objs=crown_objs,
    )
    if bone := req.get("reference_bone"):
        rigs = [o for o in bpy.context.scene.objects if o.type == "ARMATURE" and bone in o.pose.bones]
        if len(rigs) != 1:
            raise ValueError(f"Expected one armature with reference bone {bone!r}, found {len(rigs)}")
        peaks = measure_relative_steps(rigs[0], bone, meshes, f_start, f_end)
        for name, peak in peaks.items():
            metrics[name].update(
                relative_max_step_mm=peak["max_step_mm"],
                relative_max_step_frame=peak["frame"],
                relative_max_acceleration_mm_per_frame2=peak["max_acceleration_mm_per_frame2"],
                relative_max_acceleration_frame=peak["acceleration_frame"],
            )
    payload = {
        "blend_path": req["blend_path"],
        "frame_range": [f_start, f_end],
        "missing_prefixes": missing,
        "x_symmetry": symmetry,
        "meshes": metrics,
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
