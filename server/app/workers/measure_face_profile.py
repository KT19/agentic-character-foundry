"""Blender worker that measures sagittal face E-line, ear front/back balance, and front-view hair X-symmetry."""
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

from app.engine.blender.surface_profile import measure_midline_section, measure_portrait_balance, measure_underside_section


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
        raise SystemExit("Usage: measure_face_profile.py <request.json> <output.json>")
    req: dict[str, Any] = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    out_path = Path(argv[1])

    scene = bpy.context.scene
    frame = int(req["frame"]) if req.get("frame") is not None else int(scene.frame_current)
    scene.frame_set(frame)

    head_objs, missing_head = _select_by_prefixes([str(req["head_prefix"])])
    if not head_objs:
        raise SystemExit(f"Head mesh not found for prefix: {req['head_prefix']}")
    head_obj = head_objs[0]

    hair_objs, missing_hair = _select_by_prefixes(list(req.get("hair_prefixes") or []))
    ear_objs, missing_ears = _select_by_prefixes(list(req.get("ear_prefixes") or []))

    report = measure_portrait_balance(head_obj, hair_objs=hair_objs, ear_objs=ear_objs)
    payload = {
        "blend_path": req["blend_path"],
        "frame": frame,
        "head_object": head_obj.name,
        "missing_prefixes": [*missing_head, *missing_hair, *missing_ears],
        "eline_mm": report["eline_mm"],
        "ear_balance": report["ear_balance"],
        "hair_symmetry": report["hair_symmetry"],
        "section_y_mm": measure_midline_section(head_obj, req.get("section_heights_mm", [])),
        "underside_z_mm": measure_underside_section(head_obj, req.get("underside_depths_mm", [])),
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
