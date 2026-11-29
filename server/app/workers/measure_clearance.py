"""Blender worker that measures signed mesh-to-mesh surface clearance (mm) in a saved .blend file."""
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

from app.engine.blender.surface_clearance import measure_mesh_clearance


def _select_by_prefixes(prefixes: list[str]) -> tuple[list[bpy.types.Object], list[str]]:
    selected: list[bpy.types.Object] = []
    seen: set[str] = set()
    missing: list[str] = []
    mesh_objs = [obj for obj in bpy.data.objects if obj.type == "MESH" and not obj.hide_render]
    for prefix in prefixes:
        matches = [obj for obj in mesh_objs if obj.name.startswith(prefix)]
        if not matches:
            missing.append(prefix)
            continue
        for obj in matches:
            if obj.name not in seen:
                seen.add(obj.name)
                selected.append(obj)
    return selected, missing


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) < 2:
        raise SystemExit("Usage: measure_clearance.py <request.json> <output.json>")
    req: dict[str, Any] = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    out_path = Path(argv[1])

    scene = bpy.context.scene
    frame = req.get("frame")
    if frame is not None:
        scene.frame_set(int(frame))
    bpy.context.view_layer.update()

    sources, missing_sources = _select_by_prefixes(list(req["source_prefixes"]))
    targets, missing_targets = _select_by_prefixes(list(req["target_prefixes"]))
    metrics = measure_mesh_clearance(sources, targets, evaluated=True)

    payload = {
        "blend_path": req["blend_path"],
        "frame_evaluated": int(scene.frame_current),
        "target_meshes": [obj.name for obj in targets],
        "missing_sources": missing_sources,
        "missing_targets": missing_targets,
        "meshes": metrics,
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
