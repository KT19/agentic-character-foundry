"""Build, inspect, compare, and deliver hierarchical 3D character models."""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import get_args

from app.catalog import DEFAULT_ASSEMBLY_PRESET, catalog_names
from app.models.body import (
    BodyBuildOptions,
    BodyMotionClipName,
    BodyParameters,
    BodyPoseSpec,
    BodyPresetName,
)
from app.models.character_assembly import (
    HierarchicalAssemblyOptions,
    HierarchicalAssemblySpec,
)
from app.models.clearance import SurfaceClearanceRequest
from app.models.face_profile import FaceProfileRequest
from app.models.motion import MotionInspectionOptions
from app.models.motion_quality import MotionQualityRequest
from app.models.visual_gallery import VisualGalleryRequest
from app.workflows.character_assembly_service import (
    build_hierarchical_character,
    get_hierarchical_character_profile,
    render_assembly_motion,
)
from app.workflows.delivery_service import save_assembly_delivery, save_character_sample
from app.workflows.face_profile import measure_face_profile
from app.workflows.motion_inspection import inspect_blender_motion
from app.workflows.motion_quality import measure_motion_quality
from app.workflows.parametric_body_service import (
    build_parametric_body,
    get_parametric_body_profile,
    verify_parametric_body_pose,
)
from app.workflows.runtime_mesh import build_runtime_variant
from app.workflows.surface_clearance import measure_surface_clearance
from app.workflows.visual_gallery import apply_visual_candidate, render_visual_gallery


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    assembly_presets = catalog_names("assemblies", available_only=True)
    asm_profile = subparsers.add_parser("assembly-profile", help="Print a HierarchicalAssemblySpec preset JSON")
    asm_profile.add_argument("preset", nargs="?", default=DEFAULT_ASSEMBLY_PRESET, choices=assembly_presets)

    build_asm = subparsers.add_parser("build-assembly", help="Build a hierarchical character and bake its cloth")
    build_asm.add_argument("--id", required=True)
    build_asm.add_argument("--preset", choices=assembly_presets, default=DEFAULT_ASSEMBLY_PRESET)
    build_asm.add_argument("--spec", type=Path, help="Optional HierarchicalAssemblySpec JSON file (overrides --preset)")
    build_asm.add_argument("--samples", type=int, default=20)
    build_asm.add_argument("--walk-samples", type=int, default=10)
    build_asm.add_argument("--no-walk", action="store_true", help="Do not render the Walk video as part of the build")
    build_asm.add_argument(
        "--bake-motions", nargs="+", default=(),
        help="Bake additional clips for inspection and later rendering",
    )
    build_asm.add_argument("--runtime-triangle-ratio", type=float, help="Target triangle ratio in the assembly GLB")
    build_asm.add_argument("--no-glb", action="store_true", help="Skip GLB export")
    build_asm.add_argument(
        "--engine", choices=("eevee", "cycles"), default="eevee",
        help="Render engine for preview stills ('eevee' fast review by default, 'cycles' for final lighting/materials & deliverables)",
    )

    render_asm = subparsers.add_parser("render-assembly-motion", help="Render a motion from an existing assembly cache")
    render_asm.add_argument("build_id")
    render_asm.add_argument("motion")
    render_asm.add_argument("--samples", type=int, default=10)
    render_asm.add_argument(
        "--engine", choices=("eevee", "cycles"), default="eevee",
        help="Render engine ('eevee' default for fast motion/physics review, 'cycles' for lighting/materials & deliverables)",
    )

    runtime = subparsers.add_parser("build-runtime", help="Simplify an embedded GLB for real-time playback")
    runtime.add_argument("glb_path", type=Path)
    runtime.add_argument("--id", required=True)
    runtime.add_argument("--triangle-ratio", type=float, default=0.25)

    inspect = subparsers.add_parser("inspect-motion", help="Check an action in a saved Blend without rendering")
    inspect.add_argument("blend_path")
    inspect.add_argument("--motion", help="Motion clip name to inspect (e.g. idle, walk, jump, run, attack, spin)")
    inspect.add_argument("--options", type=Path, help="Motion inspection options JSON")

    clearance = subparsers.add_parser("measure-clearance", help="Measure signed surface clearance (mm) between mesh prefixes")
    clearance.add_argument("blend_path")
    clearance.add_argument("--source", nargs="+", required=True, help="Source mesh name prefixes")
    clearance.add_argument("--target", nargs="+", required=True, help="Target reference mesh name prefixes")
    clearance.add_argument("--frame", type=int, help="Optional 1-based frame index to evaluate")

    mquality = subparsers.add_parser(
        "measure-motion-quality",
        help="Measure topology regularity, surface waviness, chattering, teleportation, and X-symmetry",
    )
    mquality.add_argument("blend_path")
    mquality.add_argument("--prefixes", nargs="+", required=True, help="Mesh name prefixes to audit")
    mquality.add_argument("--motion", help="Optional baked motion clip name")
    mquality.add_argument("--frame-start", type=int, help="Optional explicit start frame")
    mquality.add_argument("--frame-end", type=int, help="Optional explicit end frame")
    mquality.add_argument("--reference-bone", help="Pose bone for measuring relative vertex steps")
    mquality.add_argument("--crown-ref", help="Optional crown reference mesh prefix")

    fprofile = subparsers.add_parser(
        "measure-face-profile",
        help="Measure sagittal face E-line, ear front/back balance, and front-view hair X-symmetry",
    )
    fprofile.add_argument("blend_path")
    fprofile.add_argument("--head", required=True, help="Head mesh name prefix")
    fprofile.add_argument("--hair", nargs="+", default=[], help="Optional hair mesh name prefixes")
    fprofile.add_argument("--ears", nargs="+", default=[], help="Optional ear mesh name prefixes")
    fprofile.add_argument("--frame", type=int, help="Optional 1-based frame index to evaluate")
    fprofile.add_argument("--section-heights-mm", nargs="+", type=float, default=[],
                          help="Optional head-local Z heights for the midline profile")
    fprofile.add_argument("--underside-depths-mm", nargs="+", type=float, default=[],
                          help="Optional head-local Y depths for underside height measurements")

    gallery = subparsers.add_parser("visual-gallery", help="Batch-render labeled visual candidates into a contact sheet")
    gallery.add_argument("request", type=Path, help="VisualGalleryRequest JSON file")

    apply_cand = subparsers.add_parser("apply-candidate", help="Apply a selected visual gallery candidate to recipe.json")
    apply_cand.add_argument("character_id")
    apply_cand.add_argument("gallery_id")
    apply_cand.add_argument("candidate_id")

    deliver = subparsers.add_parser("deliver", help="Save an accepted hierarchical assembly in deliverables/")
    deliver.add_argument("build_id", help="ID of an existing hierarchical assembly build")
    deliver.add_argument("--id", help="Delivery ID (defaults to the build ID)")

    sample = subparsers.add_parser("sample", help="Save an approved delivery as a reusable reference sample")
    sample.add_argument("delivery_id")
    sample.add_argument("--id", help="Sample ID (defaults to the delivery ID)")

    body_profile = subparsers.add_parser("body-profile", help="Print a stock parametric BodyParameters preset JSON")
    body_profile.add_argument("preset", nargs="?", default="anime_standard", choices=get_args(BodyPresetName))

    build_body = subparsers.add_parser("build-body", help="Build a watertight parametric base body with auto-rig")
    build_body.add_argument("--id", required=True)
    build_body.add_argument("--preset", choices=get_args(BodyPresetName), default="anime_standard")
    build_body.add_argument("--params", type=Path, help="Optional BodyParameters JSON file (overrides --preset)")
    build_body.add_argument("--no-rig", action="store_true", help="Skip auto-rigging")
    build_body.add_argument("--samples", type=int, default=16)

    verify_body = subparsers.add_parser("verify-body", help="Verify parametric body rig with a pose and/or motion clip")
    verify_body.add_argument("--id", required=True)
    verify_body.add_argument("--preset", choices=get_args(BodyPresetName), default="anime_standard")
    verify_body.add_argument("--params", type=Path, help="Optional BodyParameters JSON file")
    verify_body.add_argument("--pose", type=Path, help="Optional BodyPoseSpec JSON file")
    verify_body.add_argument("--motion", choices=get_args(BodyMotionClipName), help="Optional continuous MP4 motion clip")
    verify_body.add_argument("--samples", type=int)

    args = parser.parse_args()
    if args.command == "assembly-profile":
        result = get_hierarchical_character_profile(args.preset).model_dump()
    elif args.command == "build-assembly":
        spec = (
            HierarchicalAssemblySpec.model_validate_json(args.spec.read_text(encoding="utf-8"))
            if args.spec
            else get_hierarchical_character_profile(args.preset)
        )
        opts = HierarchicalAssemblyOptions(
            samples=args.samples,
            render_walk=not args.no_walk,
            walk_samples=args.walk_samples,
            bake_motions=tuple(args.bake_motions),
            export_glb=not args.no_glb,
            runtime_triangle_ratio=args.runtime_triangle_ratio,
            render_engine=args.engine,
        )
        result = asyncio.run(build_hierarchical_character(spec, args.id, opts)).model_dump()
    elif args.command == "render-assembly-motion":
        movie = asyncio.run(render_assembly_motion(args.build_id, args.motion, args.samples, render_engine=args.engine))
        result = {"motion": args.motion, "path": str(movie), "render_engine": args.engine}
    elif args.command == "build-runtime":
        result = asyncio.run(build_runtime_variant(args.glb_path, args.id, args.triangle_ratio))
    elif args.command == "inspect-motion":
        options = json.loads(args.options.read_text(encoding="utf-8")) if args.options else {}
        if args.motion:
            options["motion"] = args.motion
        result = asyncio.run(inspect_blender_motion(args.blend_path, MotionInspectionOptions.model_validate(options)))
    elif args.command == "measure-clearance":
        req = SurfaceClearanceRequest(
            blend_path=args.blend_path,
            source_prefixes=list(args.source),
            target_prefixes=list(args.target),
            frame=args.frame,
        )
        result = asyncio.run(measure_surface_clearance(req)).model_dump()
    elif args.command == "measure-motion-quality":
        req = MotionQualityRequest(
            blend_path=args.blend_path,
            mesh_prefixes=list(args.prefixes),
            motion=args.motion,
            frame_start=args.frame_start,
            frame_end=args.frame_end,
            crown_reference_prefix=args.crown_ref,
            reference_bone=args.reference_bone,
        )
        result = asyncio.run(measure_motion_quality(req)).model_dump()
    elif args.command == "measure-face-profile":
        req = FaceProfileRequest(
            blend_path=args.blend_path,
            head_prefix=args.head,
            hair_prefixes=list(args.hair),
            ear_prefixes=list(args.ears),
            frame=args.frame,
            section_heights_mm=args.section_heights_mm,
            underside_depths_mm=args.underside_depths_mm,
        )
        result = asyncio.run(measure_face_profile(req)).model_dump()
    elif args.command == "visual-gallery":
        req = VisualGalleryRequest.model_validate_json(args.request.read_text(encoding="utf-8"))
        result = asyncio.run(render_visual_gallery(req)).model_dump()
    elif args.command == "apply-candidate":
        result = apply_visual_candidate(args.character_id, args.gallery_id, args.candidate_id).model_dump()
    elif args.command == "deliver":
        result = asyncio.run(save_assembly_delivery(args.build_id, args.id))
    elif args.command == "sample":
        result = asyncio.run(save_character_sample(args.delivery_id, args.id))
    elif args.command == "body-profile":
        result = get_parametric_body_profile(args.preset).model_dump()
    elif args.command == "build-body":
        params = (
            BodyParameters.model_validate_json(args.params.read_text(encoding="utf-8"))
            if args.params
            else get_parametric_body_profile(args.preset)
        )
        opts = BodyBuildOptions(include_rig=not args.no_rig, samples=args.samples)
        result = asyncio.run(build_parametric_body(params, args.id, opts)).model_dump()
    elif args.command == "verify-body":
        params = (
            BodyParameters.model_validate_json(args.params.read_text(encoding="utf-8"))
            if args.params
            else get_parametric_body_profile(args.preset)
        )
        pose = BodyPoseSpec.model_validate_json(args.pose.read_text(encoding="utf-8")) if args.pose else None
        result = asyncio.run(verify_parametric_body_pose(params, args.id, pose, args.motion, args.samples)).model_dump()
    else:
        raise AssertionError(f"Unhandled modeling command {args.command}")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
