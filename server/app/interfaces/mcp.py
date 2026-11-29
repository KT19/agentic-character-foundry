"""Expose the Agentic Character Foundry hierarchical modeling workflow to coding agents over MCP."""
from __future__ import annotations

from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from app.catalog import DEFAULT_ASSEMBLY_PRESET
from app.models.artifact import ArtifactId
from app.models.body import (
    BodyBuildOptions,
    BodyBuildResult,
    BodyMotionClipName,
    BodyParameters,
    BodyPoseSpec,
    BodyPresetName,
    BodyVerificationResult,
)
from app.models.character_assembly import (
    AssemblyMotion,
    HierarchicalAssemblyOptions,
    HierarchicalAssemblyResult,
    HierarchicalAssemblySpec,
    RenderEngineMode,
)
from app.models.character_studio import StudioMedia, StudioPreview, StudioPreviewRequest, StudioProfile
from app.models.clearance import SurfaceClearanceRequest, SurfaceClearanceResult
from app.models.face_profile import FaceProfileRequest, FaceProfileResult
from app.models.motion import MotionInspectionOptions
from app.models.motion_quality import MotionQualityRequest, MotionQualityResult
from app.models.motion_index import (
    MotionGenerator,
    MotionId,
    MotionSummary,
    ResolvedMotionProfile,
    SaveMotionProfileRequest,
)
from app.models.visual_gallery import ApplyCandidateResult, VisualGalleryRequest, VisualGalleryResult
from app.workflows.character_assembly_service import (
    build_hierarchical_character as build_hierarchical_character_service,
    get_hierarchical_character_profile as get_hierarchical_character_profile_service,
    render_assembly_motion as render_assembly_motion_service,
)
from app.workflows.character_studio import (
    apply_studio_preview,
    build_studio_preview,
    get_studio_profile,
    render_studio_media,
)
from app.workflows.delivery_service import (
    Delivery,
    save_assembly_delivery,
    save_character_sample as save_approved_sample,
)
from app.workflows.face_profile import measure_face_profile as measure_face_profile_service
from app.workflows.motion_inspection import inspect_blender_motion
from app.workflows.motion_quality import measure_motion_quality as measure_motion_quality_service
from app.workflows.motion_library import (
    get_motion_profile as get_motion_profile_service,
    list_motion_profiles as list_motion_profiles_service,
    save_motion_profile as save_motion_profile_service,
)
from app.workflows.parametric_body_service import (
    build_parametric_body as build_parametric_body_service,
    get_parametric_body_profile as get_parametric_body_profile_service,
    verify_parametric_body_pose as verify_parametric_body_pose_service,
)
from app.workflows.runtime_mesh import build_runtime_variant
from app.workflows.surface_clearance import measure_surface_clearance as measure_surface_clearance_service
from app.workflows.visual_gallery import (
    apply_visual_candidate as apply_visual_candidate_service,
    render_visual_gallery as render_visual_gallery_service,
)

mcp = MCPServer(
    "character-factory",
    instructions=(
        "Use Agentic Character Foundry to build procedural 3D characters layer by layer "
        "(parametric base body + 53-bone rig -> semantic anime face/hair -> fitted foundation shells -> "
        "simulated cloth layers and secondary physics). "
        "Start with get_hierarchical_character_profile and build_hierarchical_character. "
        "When aesthetics cannot be easily verbalized (face proportions, colors, expressions, silhouette, hair), "
        "use render_visual_gallery to batch-render labeled parameter candidates alongside an optional cropped reference image "
        "into a side-by-side contact sheet, let the user pick a winner, and persist it with apply_visual_candidate. "
        "Bake and inspect all requested clips (Idle, Walk, Jump, Run, Attack, Spin) with inspect_character_motion, "
        "then render videos with render_assembly_motion (use render_engine='eevee' by default for fast motion/physics review, "
        "and 'cycles' when checking lighting/materials or building deliverables/). "
        "Quantitative-first rule: whenever visual floating, gaps, bulges, or clipping appear (hair-to-head, garment-to-body, "
        "accessories, etc.), measure exact signed distances in mm with measure_surface_clearance before guessing coordinate edits. "
        "Reusable motion profiles live in motions/index.json (list_motions / get_motion_profile / save_motion_profile). "
        "For component-level Studio previews, use get_character_studio_profile -> preview_character_components -> "
        "render_character_preview_media -> apply_character_preview. "
        "For rigid round handles, author a palm-local CylindricalGrip and solve the arm with reach_hand, then verify grips. "
        "For suspended accessories, separate rigid pendants and fixed-length flexible tethers, bake accessory motion first, "
        "and register moving cloth colliders where they push on skirts. "
        "Use save_character_delivery to publish a finished assembly, and save_character_sample only after explicit user approval. "
        "For standalone base-body iteration, use get_parametric_body_profile -> build_parametric_body -> verify_parametric_body_pose."
    ),
)


@mcp.tool()
def get_hierarchical_character_profile(
    preset: str = DEFAULT_ASSEMBLY_PRESET,
) -> HierarchicalAssemblySpec:
    """Get a build spec with the character's saved body, face, cloth, and component settings."""
    return get_hierarchical_character_profile_service(preset)


@mcp.tool()
async def build_hierarchical_character(
    spec: HierarchicalAssemblySpec,
    build_id: ArtifactId,
    options: HierarchicalAssemblyOptions | None = None,
) -> HierarchicalAssemblyResult:
    """Build a hierarchical character and save multi-angle stills, an editable Blend, and optionally GLB.

    Set render_walk=false and bake_motions=["walk", "jump", "run", "attack", "spin"] to inspect all clips before
    rendering their videos. A fresh build_id retains previous candidates.
    """
    return await build_hierarchical_character_service(spec, build_id, options)


@mcp.tool()
async def build_runtime_character(glb_path: str, variant_id: ArtifactId,
                                  triangle_ratio: Annotated[float, Field(gt=0, le=1)] = 0.25) -> dict:
    """Simplify an embedded GLB into a new scratch variant and report its instanced geometry budget."""
    return await build_runtime_variant(Path(glb_path), variant_id, triangle_ratio)


@mcp.tool()
async def inspect_character_motion(blend_path: str, options: MotionInspectionOptions | None = None) -> dict:
    """Inspect one action in a saved local Blend with Blender in the background.

    Reports `arm_diagnostics` and arm angles, `contacts` intersecting frames, `surface_quality`
    (self-intersections, contact displacement, and `moving_cloth_colliders`), `secondary_motion`
    (tether slack/length error, pendant swing, and fabric flex), `grips` (cylindrical handle contact
    and penetration), `jump_trace` landing checks, and `foot_trace` for Walk, Run, and Spin.
    """
    return await inspect_blender_motion(blend_path, options)


@mcp.tool()
async def measure_surface_clearance(request: SurfaceClearanceRequest) -> SurfaceClearanceResult:
    """Measure exact signed surface distance (mm) from source meshes to target meshes in a saved Blend.

    Use this quantitative tool whenever diagnosing floating gaps, bulges, or penetration (e.g., hair-to-head,
    garment-to-body, or accessory-to-collar clearances) instead of guessing offsets purely by eye.
    """
    return await measure_surface_clearance_service(request)


@mcp.tool()
async def measure_motion_quality(request: MotionQualityRequest) -> MotionQualityResult:
    """Audit topology regularity, surface waviness (dihedral angles), single-frame teleportation, chattering, and symmetry.

    Use this quantitative tool to diagnose crumpled/rippled cloth ('p95_dihedral_deg'), post-spin or collision chattering
    ('chatter_vertices'), sudden single-frame jumps ('max_step_mm'), crown spikes, and left-right silhouette bias.
    """
    return await measure_motion_quality_service(request)


@mcp.tool()
async def measure_face_profile(request: FaceProfileRequest) -> FaceProfileResult:
    """Measure sagittal face E-line landmarks (mm), ear front/back balance ratio, and front-view hair X-symmetry bands.

    Use this quantitative tool to verify side-profile aesthetics (nose-to-philtrum, lower-lip-ahead-of-chin),
    ear placement along the head depth, and left/right front hair silhouette balance in any saved Blend.
    Set section_heights_mm for forward silhouette samples and underside_depths_mm for chin-to-throat height samples.
    """
    return await measure_face_profile_service(request)


@mcp.tool()
async def render_assembly_motion(
    build_id: ArtifactId,
    motion: AssemblyMotion,
    samples: Annotated[int, Field(ge=4, le=64)] = 10,
    render_engine: RenderEngineMode = "eevee",
) -> dict[str, str]:
    """Render a named motion from the existing Blend cache ('eevee' default for fast motion/physics review, 'cycles' for lighting/material checks & deliverables)."""
    movie = await render_assembly_motion_service(build_id, motion, samples, render_engine=render_engine)
    return {"motion": motion, "path": str(movie), "render_engine": render_engine}


@mcp.tool()
async def render_visual_gallery(request: VisualGalleryRequest) -> VisualGalleryResult:
    """Batch-render labeled parameter candidates (face, body, components, or expressions) into a comparison contact sheet.

    Optionally include a cropped reference image (`request.reference`) as the first tile for side-by-side visual review.
    After the user chooses a candidate ID, call `apply_visual_candidate` to save its overrides into the character recipe.
    """
    return await render_visual_gallery_service(request)


@mcp.tool()
def apply_visual_candidate(
    character_id: str,
    gallery_id: ArtifactId,
    candidate_id: str,
) -> ApplyCandidateResult:
    """Save a user-selected candidate's overrides from a visual gallery back into the character's recipe.json."""
    return apply_visual_candidate_service(character_id, gallery_id, candidate_id)


@mcp.tool()
def get_character_studio_profile(character_id: str = DEFAULT_ASSEMBLY_PRESET) -> StudioProfile:
    """Read the same component definitions, saved values and revision as the Web Studio."""
    return get_studio_profile(character_id)


@mcp.tool()
async def preview_character_components(character_id: str, request: StudioPreviewRequest) -> StudioPreview:
    """Bake and inspect the selected clip, and render one frame to review the component changes."""
    return await build_studio_preview(character_id, request)


@mcp.tool()
async def render_character_preview_media(
    character_id: str, build_id: ArtifactId, frame: Annotated[int, Field(ge=1)] | None = None,
) -> StudioMedia:
    """Render another 1-based frame or, when frame is omitted, play back the entire baked clip."""
    return await render_studio_media(character_id, build_id, frame)


@mcp.tool()
def apply_character_preview(character_id: str, build_id: ArtifactId) -> StudioProfile:
    """Save the settings of a user-selected Studio candidate to the character recipe."""
    return apply_studio_preview(character_id, build_id)


@mcp.tool()
def list_motions(
    tag: str | None = None,
    generator: MotionGenerator | None = None,
) -> list[MotionSummary]:
    """List reusable motion profiles from motions/index.json, optionally filtered by tag or generator."""
    return list_motion_profiles_service(tag=tag, generator=generator)


@mcp.tool()
def get_motion_profile(
    motion_id: MotionId,
    resolved: bool = True,
) -> ResolvedMotionProfile:
    """Read a motion profile by ID from motions/index.json (with base inheritance merged by default)."""
    return get_motion_profile_service(motion_id, resolved=resolved)


@mcp.tool()
def save_motion_profile(request: SaveMotionProfileRequest) -> ResolvedMotionProfile:
    """Create a new reusable motion profile or derive an improved variant from an existing base in motions/index.json."""
    return save_motion_profile_service(request)


@mcp.tool()
async def save_character_delivery(
    build_id: ArtifactId,
    delivery_id: ArtifactId | None = None,
) -> Delivery:
    """Publish an accepted hierarchical assembly (Blend, GLB, stills, and rendered motions) to deliverables/."""
    return await save_assembly_delivery(build_id, delivery_id)


@mcp.tool()
async def save_character_sample(delivery_id: ArtifactId, sample_id: ArtifactId | None = None) -> dict[str, str]:
    """Copy a finished delivery to samples/ after the user explicitly approves it as a reference."""
    return await save_approved_sample(delivery_id, sample_id)


@mcp.tool()
def get_parametric_body_profile(preset: BodyPresetName = "anime_standard") -> BodyParameters:
    """Get an editable BodyParameters preset for build_parametric_body.

    Presets: anime_standard (1.65 m), petite_slender (1.52 m), curvy_tall (1.72 m), athletic_masc (1.80 m).
    """
    return get_parametric_body_profile_service(preset)


@mcp.tool()
async def build_parametric_body(
    parameters: BodyParameters,
    build_id: ArtifactId,
    options: BodyBuildOptions | None = None,
) -> BodyBuildResult:
    """Build a watertight, single-mesh all-quad parametric base body with automatic 53-bone rig.

    Saves GLB, optional Blend, multi-view studio renders, topology verification report, and
    regressed joint coordinates J(beta) under scratch/exports/modeling/bodies/<build_id>/.
    """
    return await build_parametric_body_service(parameters, build_id, options)


@mcp.tool()
async def verify_parametric_body_pose(
    parameters: BodyParameters,
    review_id: ArtifactId,
    pose: BodyPoseSpec | None = None,
    motion_clip: BodyMotionClipName | None = None,
    samples: int | None = None,
) -> BodyVerificationResult:
    """Render a declarative pose and/or continuous motion MP4 clip (upper_body, hand_closeup, walk) on the auto-rigged parametric body.

    Use this to inspect shoulder, elbow, wrist twist, 5-finger grip/open, and gait deformations.
    """
    return await verify_parametric_body_pose_service(parameters, review_id, pose, motion_clip, samples)


if __name__ == "__main__":
    mcp.run()
