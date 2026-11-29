"""Service layer for hierarchical parametric-body + anime face/hair + live-cloth character assembly."""
from __future__ import annotations

import json
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import anyio

from app.catalog import DEFAULT_ASSEMBLY_PRESET, assembly_recipe, character_source
from app.config import BLENDER_WORKERS, app_config
from app.engine.motion_timing import ASSEMBLY_FPS
from app.workflows.artifact_storage import staged_export, validate_artifact_id
from app.workflows.runtime_mesh import simplify_runtime_glb
from app.workflows.blender_runner import blender_command, encode_motion, ffmpeg_executable, run_local_command
from app.models.character_assembly import (
    AssemblyMotion,
    HierarchicalAssemblyOptions,
    HierarchicalAssemblyResult,
    HierarchicalAssemblySpec,
    RenderEngineMode,
)
from app.models.character_components import component_definitions, resolve_component_settings

_ASSEMBLE_SCRIPT = BLENDER_WORKERS / "assemble_character.py"
_RENDER_SCRIPT = BLENDER_WORKERS / "render_assembly_motion.py"


def assembly_directory(build_id: str) -> Path:
    """Locate an assembly in the workspace."""
    return app_config.exports_dir / "modeling" / "assemblies" / validate_artifact_id(build_id)


def assembly_video_path(folder: Path, motion: AssemblyMotion) -> Path:
    return folder / "motions" / f"{motion}_physics.mp4"


def get_hierarchical_character_profile(
    preset: str = DEFAULT_ASSEMBLY_PRESET,
) -> HierarchicalAssemblySpec:
    """Return an editable hierarchical assembly specification for build_hierarchical_character."""
    return HierarchicalAssemblySpec(preset=preset)


def _bake_atlas(preset: str, atlas_dir: Path, skin_hex: str, settings: dict[str, Any]) -> None:
    """Invoke the project's atlas builder outside Blender."""
    atlas_dir.mkdir(parents=True, exist_ok=True)
    project = character_source("assemblies", preset).parent
    atlas = import_module(f"characters.{project.name}.atlas")
    atlas.bake_atlas(atlas_dir, skin_hex, settings)


async def _render_frames(
    folder: Path, motion: str, samples: int, rendering: dict[str, Any], work: Path,
    frame: int | None = None, render_engine: RenderEngineMode = "eevee",
) -> Path:
    view = rendering["motion_views"].get(motion)
    if view is None:
        raise ValueError(f"No preview camera configured for {motion}.")
    frames = work / "frames"
    request = work / "render.json"
    request.write_text(json.dumps({
        "motion": motion, "frame": frame, "output_dir": str(frames), "samples": samples, "view": view,
        "render_engine": render_engine,
        "prop_prefixes": rendering["prop_prefixes"], "prop_framing": rendering["prop_framing"],
    }), encoding="utf-8")
    await run_local_command(blender_command(
        "--disable-autoexec", str(folder / "character.blend"), "-P", str(_RENDER_SCRIPT),
        "--", str(request),
    ))
    return frames


async def _render_motion(
    folder: Path, motion: AssemblyMotion, samples: int, rendering: dict[str, Any],
    render_engine: RenderEngineMode = "eevee",
) -> Path:
    """Render a saved clip and atomically publish its MP4 inside the assembly."""
    output = assembly_video_path(folder, motion)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".render-", dir=output.parent) as scratch:
        work = Path(scratch)
        frames = await _render_frames(folder, motion, samples, rendering, work, render_engine=render_engine)
        temp_video = work / output.name
        await encode_motion(frames, temp_video, fps=ASSEMBLY_FPS)
        temp_video.replace(output)
    return output


def _saved_clip(folder: Path, motion: str) -> tuple[dict[str, int], dict[str, Any]]:
    report = json.loads((folder / "assembly_report.json").read_text(encoding="utf-8"))
    clip = report.get("clips", {}).get(motion)
    if clip is None:
        raise ValueError(f"{motion} was not baked for assembly {folder.name!r}.")
    rendering = report.get("rendering")
    if rendering is None:
        raise ValueError(f"Assembly {folder.name!r} has no saved camera setup. Rebuild it to render its clips.")
    return clip, rendering


async def render_assembly_frame(
    build_id: str, motion: str, frame: int, render_engine: RenderEngineMode = "eevee",
) -> Path:
    """Render one 1-based frame of a saved clip using the movie camera."""
    folder = assembly_directory(build_id)
    clip, rendering = _saved_clip(folder, motion)
    if not 1 <= frame <= clip["end"] - clip["start"] + 1:
        raise ValueError(f"Frame {frame} is outside the {motion} clip.")
    output = folder / "motion_frames" / f"{motion}_{frame:04d}.png"
    if not output.is_file():
        output.parent.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix=".render-", dir=output.parent) as scratch:
            frames = await _render_frames(folder, motion, 4, rendering, Path(scratch), frame=frame, render_engine=render_engine)
            (frames / f"frame{frame:04d}.png").replace(output)
    return output


async def render_assembly_motion(
    build_id: str, motion: AssemblyMotion, samples: int = 10, render_engine: RenderEngineMode = "eevee",
) -> Path:
    """Render a named clip from the saved cloth cache."""
    if not 4 <= samples <= 64:
        raise ValueError("samples must be between 4 and 64.")
    folder = assembly_directory(build_id)
    _, rendering = _saved_clip(folder, motion)
    ffmpeg_executable()
    return await _render_motion(folder, motion, samples, rendering, render_engine=render_engine)


async def build_hierarchical_character(
    spec: HierarchicalAssemblySpec,
    build_id: str,
    options: HierarchicalAssemblyOptions | None = None,
) -> HierarchicalAssemblyResult:
    """Fit the hierarchical outfit and bake its motion timeline in Blender."""
    opts = options or HierarchicalAssemblyOptions()
    if opts.runtime_triangle_ratio is not None and not opts.export_glb:
        raise ValueError("Runtime simplification requires GLB export.")
    motions = set(opts.bake_motions)
    if opts.render_walk:
        ffmpeg_executable()
        motions.add("walk")

    layer_overrides = {name: override.model_dump(exclude_none=True) for name, override in spec.layer_overrides.items()}
    recipe = assembly_recipe(spec.preset)
    atlas = recipe["atlas"]
    rendering = {
        "motion_views": recipe.get("motion_views", {}),
        "prop_prefixes": recipe.get("prop_prefixes", []),
        "prop_framing": recipe.get("prop_framing"),
    }
    component_settings = resolve_component_settings(component_definitions(recipe), spec.component_settings)
    unused_overrides = {
        name: sorted(set(layer_overrides[name]).difference(fields))
        for name, fields in recipe["fitted_layer_fields"].items() if name in layer_overrides
    }

    with staged_export("assemblies", build_id) as (stage, final):
        spec_path = stage / "spec.json"
        resolved_spec = spec.model_copy(update={"component_settings": component_settings})
        spec_path.write_text(resolved_spec.model_dump_json(indent=2) + "\n", encoding="utf-8")
        atlas_dir = stage / "textures"
        await anyio.to_thread.run_sync(_bake_atlas, spec.preset, atlas_dir, spec.face_parameters.skin_base_hex, atlas)

        job_path = stage.parent / "job.json"
        result_path = stage / "assembly_report.json"
        job = {
            "preset": spec.preset,
            "output_dir": str(stage),
            "atlas_dir": str(atlas_dir),
            "atlas_prefix": atlas["prefix"],
            "result_path": str(result_path),
            "body_parameters": spec.body_parameters.model_dump(mode="json"),
            "face_parameters": spec.face_parameters.model_dump(mode="json"),
            "skirt_hem_z": spec.skirt_hem_z,
            "layer_overrides": layer_overrides,
            "component_settings": component_settings,
            "arm_offset_cm": spec.arm_offset_cm,
            "samples": opts.samples,
            "render_engine": opts.render_engine,
            "bake_motions": sorted(motions),
            "export_glb": opts.export_glb,
            "render_detail_views": opts.render_detail_views,
            "rendering": rendering,
        }
        job_path.write_text(json.dumps(job, indent=2), encoding="utf-8")
        await run_local_command(blender_command("-P", str(_ASSEMBLE_SCRIPT), "--", "--job", str(job_path)))
        raw = json.loads(result_path.read_text(encoding="utf-8"))

        if opts.runtime_triangle_ratio is not None:
            glb = stage / raw["glb"]
            optimized = stage / "runtime.glb"
            raw["runtime_geometry"] = await simplify_runtime_glb(glb, optimized, opts.runtime_triangle_ratio)
            optimized.replace(glb)
            result_path.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
        if opts.render_walk:
            await _render_motion(stage, "walk", opts.walk_samples, rendering, render_engine=opts.render_engine)

    return HierarchicalAssemblyResult(
        build_id=build_id,
        directory=str(final),
        blend_path=str(final / raw["blend"]),
        glb_path=str(final / raw["glb"]) if raw.get("glb") else None,
        spec_path=str(final / "spec.json"),
        report_path=str(final / "assembly_report.json"),
        renders={name: str(final / path) for name, path in raw["renders"].items()},
        walk_video=str(assembly_video_path(final, "walk")) if opts.render_walk else None,
        cloth_layers=raw["cloth_layers"],
        rig=raw["rig"],
        clips=raw["clips"],
        unused_overrides={name: fields for name, fields in unused_overrides.items() if fields},
        penetration_audit_frame12=raw["penetration_audit_frame12"],
    )
