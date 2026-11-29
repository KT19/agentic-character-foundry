"""Service layer for building and verifying the watertight parametric base body via Blender."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.config import BLENDER_WORKERS
from app.workflows.artifact_storage import staged_export
from app.workflows.blender_runner import blender_command, encode_motion, ffmpeg_executable, run_local_command
from app.models.body import (
    BODY_PRESETS,
    BodyBuildOptions,
    BodyBuildResult,
    BodyMotionClipName,
    BodyParameters,
    BodyPoseSpec,
    BodyPresetName,
    BodyRigReport,
    BodyTopologyReport,
    BodyVerificationResult,
    get_body_preset,
)

_JOB_SCRIPT = BLENDER_WORKERS / "build_body.py"


def get_parametric_body_profile(preset: BodyPresetName = "anime_standard") -> BodyParameters:
    """Return an editable parametric body preset as a starting point for character design."""
    return get_body_preset(preset)


async def build_parametric_body(
    parameters: BodyParameters,
    build_id: str,
    options: BodyBuildOptions | None = None,
) -> BodyBuildResult:
    """Build a watertight single-mesh parametric body with optional 53-bone rig and preview renders."""
    opts = options or BodyBuildOptions()
    with staged_export("bodies", build_id) as (stage, final):
        params_path = stage / "parameters.json"
        params_path.write_text(parameters.model_dump_json(indent=2) + "\n", encoding="utf-8")

        job_path = stage.parent / "job.json"
        result_path = stage.parent / "result.json"
        job = {
            "mode": "build",
            "output_dir": str(stage),
            "result_path": str(result_path),
            "parameters": parameters.model_dump(mode="json"),
            "options": opts.model_dump(mode="json"),
            "presets": {k: v.model_dump(mode="json") for k, v in BODY_PRESETS.items()} if opts.bake_preset_shape_keys else None,
        }
        job_path.write_text(json.dumps(job, indent=2), encoding="utf-8")
        await run_local_command(blender_command("-P", str(_JOB_SCRIPT), "--", str(job_path)))
        raw = json.loads(result_path.read_text(encoding="utf-8"))

        report = {
            "build_id": build_id,
            "parameters": parameters.model_dump(mode="json"),
            "topology": raw["topology"],
            "rig": raw["rig"],
            "joints": raw["joints"],
            "renders": raw["renders"],
        }
        (stage / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    return BodyBuildResult(
        build_id=build_id,
        directory=str(final),
        glb_path=str(final / raw["glb"]),
        blend_path=str(final / raw["blend"]) if raw["blend"] else None,
        parameters_path=str(final / "parameters.json"),
        topology=BodyTopologyReport.model_validate(raw["topology"]),
        rig=BodyRigReport.model_validate(raw["rig"]) if raw["rig"] else None,
        joints=raw["joints"],
        renders={k: str(final / v) for k, v in raw["renders"].items()},
    )


async def verify_parametric_body_pose(
    parameters: BodyParameters,
    review_id: str,
    pose: BodyPoseSpec | None = None,
    motion_clip: BodyMotionClipName | None = None,
    samples: int | None = None,
) -> BodyVerificationResult:
    """Verify rig deformation for a custom declarative pose and/or a continuous motion MP4 clip."""
    if pose is None and motion_clip is None:
        pose = BodyPoseSpec()
    if motion_clip is not None:
        ffmpeg_executable()

    with staged_export("body_reviews", review_id) as (stage, final):
        (stage / "parameters.json").write_text(parameters.model_dump_json(indent=2) + "\n", encoding="utf-8")
        if pose is not None:
            (stage / "pose.json").write_text(pose.model_dump_json(indent=2) + "\n", encoding="utf-8")

        job_path = stage.parent / "job.json"
        result_path = stage.parent / "result.json"
        video_rel: str | None = None

        with TemporaryDirectory(prefix="body-motion-frames-") as frames_tmp:
            job: dict = {
                "mode": "verify",
                "output_dir": str(stage),
                "result_path": str(result_path),
                "parameters": parameters.model_dump(mode="json"),
                "pose": pose.model_dump(mode="json") if pose is not None else None,
                "motion_clip": motion_clip,
                "frames_dir": frames_tmp if motion_clip is not None else None,
            }
            if samples is not None:
                job["samples"] = samples
            job_path.write_text(json.dumps(job, indent=2), encoding="utf-8")
            await run_local_command(blender_command("-P", str(_JOB_SCRIPT), "--", str(job_path)))
            raw = json.loads(result_path.read_text(encoding="utf-8"))

            if motion_clip is not None:
                video_rel = f"motions/{motion_clip}.mp4"
                await encode_motion(Path(frames_tmp), stage / video_rel, fps=24)

    return BodyVerificationResult(
        review_id=review_id,
        directory=str(final),
        blend_path=str(final / raw["blend"]) if raw["blend"] else None,
        topology=BodyTopologyReport.model_validate(raw["topology"]),
        rig=BodyRigReport.model_validate(raw["rig"]),
        renders={k: str(final / v) for k, v in raw["renders"].items()},
        motion_video=str(final / video_rel) if video_rel else None,
    )
