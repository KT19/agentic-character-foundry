"""Single headless Blender entry point for parametric body build, pose check, and motion frames.

Invoked by server/app/services/parametric_body_service.py:
  blender -b --factory-startup --python-exit-code 1 -P run_job.py -- /path/to/job.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import bpy

SERVER_DIR = Path(__file__).resolve().parents[2]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.engine.blender.parametric_body.deform import apply_body_parameters, bake_preset_shape_keys
from app.engine.blender.parametric_body.rig import apply_pose_spec, build_rig_for_body
from app.engine.blender.parametric_body.studio import (
    aim_camera,
    eval_motion_clip_frame,
    make_clay_material,
    motion_clip_frame_count,
    render_still,
    setup_studio_scene,
    standard_view_presets,
)
from app.engine.blender.parametric_body.template_mesh import build_base_body_mesh


def _run_build(job: dict[str, Any]) -> dict[str, Any]:
    out_dir = Path(job["output_dir"])
    params = job["parameters"]
    options = job["options"]

    cam = setup_studio_scene(options["resolution_x"], options["resolution_y"], options["samples"])
    body_obj, topo = build_base_body_mesh(name="ParametricBody", subdiv_levels=options["subdiv_levels"])
    canonical = [v.co.copy() for v in body_obj.data.vertices]
    joints = apply_body_parameters(body_obj, canonical, params)
    body_obj.data.materials.append(make_clay_material("AnimeClaySkin", (0.76, 0.60, 0.52, 1.0)))

    rig_obj = None
    rig_report = None
    if options["include_rig"]:
        rig_obj, rig_report = build_rig_for_body(body_obj, joints, rig_name="ParametricRig")
    elif options.get("bake_preset_shape_keys") and job.get("presets"):
        bake_preset_shape_keys(body_obj, canonical, job["presets"], params)

    presets = standard_view_presets(float(params["height_m"]))
    renders: dict[str, str] = {}
    for view in options["views"]:
        loc, tgt, lens = presets[view]
        aim_camera(cam, loc, tgt, lens)
        rel = f"renders/{view}.png"
        render_still(out_dir / rel)
        renders[view] = rel

    glb_rel = "body.glb"
    bpy.ops.object.select_all(action="DESELECT")
    body_obj.select_set(True)
    if rig_obj is not None:
        rig_obj.select_set(True)
    bpy.context.view_layer.objects.active = rig_obj or body_obj
    bpy.ops.export_scene.gltf(filepath=str(out_dir / glb_rel), use_selection=True, export_format="GLB")

    blend_rel = None
    if options["save_blend"]:
        blend_rel = "body.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(out_dir / blend_rel))

    return {
        "glb": glb_rel,
        "blend": blend_rel,
        "topology": topo.to_dict(),
        "rig": rig_report,
        "joints": joints,
        "renders": renders,
    }


def _run_verify(job: dict[str, Any]) -> dict[str, Any]:
    out_dir = Path(job["output_dir"])
    params = job["parameters"]
    h = float(params["height_m"])
    pose = job.get("pose")
    motion_clip = job.get("motion_clip")
    frames_dir = Path(job["frames_dir"]) if job.get("frames_dir") else None

    res_x = int(job.get("resolution_x", 540 if motion_clip else 768))
    res_y = int(job.get("resolution_y", 640 if motion_clip else 1024))
    samples = int(job.get("samples", 8 if motion_clip else 18))

    cam = setup_studio_scene(res_x, res_y, samples)
    body_obj, topo = build_base_body_mesh(name="ParametricBody", subdiv_levels=2)
    canonical = [v.co.copy() for v in body_obj.data.vertices]
    joints = apply_body_parameters(body_obj, canonical, params)
    body_obj.data.materials.append(make_clay_material("AnimeClaySkin", (0.76, 0.60, 0.52, 1.0)))
    rig_obj, rig_report = build_rig_for_body(body_obj, joints, rig_name="ParametricRig")

    renders: dict[str, str] = {}
    if pose is not None:
        apply_pose_spec(rig_obj, pose)
        for vname, (loc, tgt, lens) in (
            ("front", ((0.0, -h * 1.9, h * 0.54), (0.0, 0.0, h * 0.52), 62.0)),
            ("three_quarter", ((h * 0.95, -h * 1.65, h * 0.56), (0.0, 0.0, h * 0.52), 62.0)),
        ):
            aim_camera(cam, loc, tgt, lens)
            rel = f"renders/pose_{vname}.png"
            render_still(out_dir / rel)
            renders[f"pose_{vname}"] = rel

    if motion_clip and frames_dir is not None:
        frames_dir.mkdir(parents=True, exist_ok=True)
        total = motion_clip_frame_count(motion_clip)
        # Lock hand closeup camera around hand rest-forward pose
        if motion_clip == "hand_closeup":
            eval_motion_clip_frame(rig_obj, motion_clip, 1)
            pb_h = rig_obj.pose.bones["hand.R"]
            hc = rig_obj.matrix_world @ ((pb_h.head + pb_h.tail) * 0.5)
            aim_camera(cam, (hc.x - 0.12, hc.y - 0.45, hc.z + 0.12), (hc.x, hc.y, hc.z), 80.0)
        elif motion_clip == "upper_body":
            aim_camera(cam, (0.35, -2.55, h * 0.68), (0.0, 0.0, h * 0.64), 60.0)
        else:
            aim_camera(cam, (1.55, -2.85, h * 0.54), (0.0, 0.0, h * 0.50), 58.0)

        mid_frame = total // 2
        for f in range(1, total + 1):
            eval_motion_clip_frame(rig_obj, motion_clip, f)
            fpath = frames_dir / f"frame{f:04d}.png"
            render_still(fpath)
            if f == mid_frame:
                rel = f"renders/{motion_clip}_mid.png"
                (out_dir / rel).parent.mkdir(parents=True, exist_ok=True)
                (out_dir / rel).write_bytes(fpath.read_bytes())
                renders[f"{motion_clip}_mid"] = rel

    blend_rel = "verified_body.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(out_dir / blend_rel))
    return {
        "blend": blend_rel,
        "topology": topo.to_dict(),
        "rig": rig_report,
        "renders": renders,
    }


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:]
    job_path = Path(argv[0])
    job = json.loads(job_path.read_text(encoding="utf-8"))
    mode = job["mode"]
    result = _run_build(job) if mode == "build" else _run_verify(job)
    Path(job["result_path"]).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
