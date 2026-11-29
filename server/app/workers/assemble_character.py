"""Run a registered character assembly and save its Blender and glTF artifacts."""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

import bpy

# Blender executes this script by filename. Make the server and character packages importable.
SERVER_DIR = Path(__file__).resolve().parents[2]
for directory in (SERVER_DIR.parent, SERVER_DIR):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from app.engine.blender.assembly_export import AssemblyScene, export_assembly_glb
from app.engine.blender.mesh_uv import unwrap_missing_uvs
from app.catalog import character_source


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path, help="Job JSON from the assembly service")
    args = parser.parse_args(argv)

    job = json.loads(args.job.read_text(encoding="utf-8"))
    out_dir = Path(job["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    result_path = Path(job.get("result_path", out_dir / "assembly_report.json"))

    project = character_source("assemblies", job["preset"]).parent
    assembler = importlib.import_module(f"characters.{project.name}.assembly")
    scene: AssemblyScene = assembler.assemble(job, out_dir)
    bpy.context.scene.frame_set(scene.review_frame)
    bpy.context.view_layer.update()

    unwrap_missing_uvs(list(bpy.context.scene.objects))
    blend_rel = "character.blend"
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(out_dir / blend_rel))

    glb_rel = "character.glb" if job.get("export_glb", False) else None
    runtime_cloth = {}
    if glb_rel is not None:
        panels = [obj for layer in scene.cloth_layers.values() for obj in layer]
        runtime_cloth = export_assembly_glb(
            out_dir / glb_rel, panels, animation_name=scene.animation_name,
            render_only_objects=scene.render_only_objects,
        )

    report = {
        **scene.report,
        "cloth_layers": {str(index): [obj.name for obj in layer] for index, layer in scene.cloth_layers.items()},
        "renders": scene.renders,
        "rendering": job["rendering"],
        "blend": blend_rel,
        "glb": glb_rel,
        "runtime_cloth": runtime_cloth,
    }
    result_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("ASSEMBLY_DONE:", json.dumps({"rig": report["rig"], "audit": report["penetration_audit_frame12"]}))


if __name__ == "__main__":
    main()
