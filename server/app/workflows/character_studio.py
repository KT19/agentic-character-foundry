"""Build a candidate, compare it to the saved character, and apply its exact settings."""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import quote
from uuid import uuid4

from app.catalog import catalog_names, character_source
from app.config import MOTIONS_DIR, SERVER_DIR, app_config
from app.models.character_assembly import HierarchicalAssemblyOptions, HierarchicalAssemblySpec
from app.models.character_components import ComponentSettings, component_definitions, resolve_component_settings
from app.models.character_studio import (
    StudioCharacter, StudioCheckIssue, StudioClipReview, StudioDeliverRequest, StudioDeliveryResult,
    StudioMedia, StudioMotion, StudioPreview, StudioPreviewRequest, StudioProfile, StudioReferenceImage,
)
from app.models.motion import MotionInspectionOptions
from app.workflows.artifact_storage import validate_artifact_id
from app.workflows.character_assembly_service import (
    assembly_directory, assembly_video_path, build_hierarchical_character, render_assembly_frame, render_assembly_motion,
)
from app.workflows.delivery_service import save_assembly_delivery, save_delivery_files
from app.workflows.motion_inspection import inspect_blender_motion


class StudioConflict(ValueError):
    """The character's source changed since the reviewed build."""


def _assembly_code_digest(character_dir: Path) -> bytes:
    """Fingerprint source inputs that can change a saved comparison."""
    app_dir = SERVER_DIR / "app"
    digest = sha256()
    for directory in (character_dir, app_dir / "engine"):
        for source in sorted(directory.rglob("*.py")):
            digest.update(source.relative_to(directory).as_posix().encode() + b"\0")
            digest.update(sha256(source.read_bytes()).digest())
    for name in (
        "workers/assemble_character.py", "workers/inspect_motion.py", "workers/render_assembly_motion.py",
        "workflows/character_assembly_service.py",
        "models/character_assembly.py", "models/character_components.py", "models/body.py", "models/face.py", "models/motion.py", "models/motion_index.py",
    ):
        digest.update(sha256((app_dir / name).read_bytes()).digest())
    motion_index = MOTIONS_DIR / "index.json"
    if motion_index.is_file():
        digest.update(sha256(motion_index.read_bytes()).digest())
    return digest.digest()


@dataclass(frozen=True)
class _Recipe:
    path: Path
    content: bytes
    data: dict[str, Any]
    code_digest: bytes

    @classmethod
    def read(cls, character_id: str) -> _Recipe:
        try:
            path = character_source("assemblies", character_id)
        except ValueError as exc:
            raise FileNotFoundError(str(exc)) from exc
        content = path.read_bytes()
        return cls(path, content, json.loads(content), _assembly_code_digest(path.parent))

    @property
    def revision(self) -> str:
        return self.revision_for(self.content)

    def revision_for(self, content: bytes) -> str:
        return sha256(content + self.code_digest).hexdigest()

    def with_settings(self, settings: ComponentSettings) -> bytes:
        updated = deepcopy(self.data)
        for component, values in settings.items():
            for key, value in values.items():
                field = updated["components"][component]["parameters"][key]
                if field["value"] != value:
                    field["value"] = value
        if updated == self.data:
            return self.content
        return (json.dumps(updated, ensure_ascii=False, indent=2) + "\n").encode()


def list_studio_characters() -> list[StudioCharacter]:
    characters = []
    for character_id in catalog_names("assemblies", available_only=True):
        data = _Recipe.read(character_id).data
        if data.get("components"):
            characters.append(StudioCharacter(id=character_id, name=data.get("studio_name", character_id)))
    return characters


MAX_RECENT_PREVIEWS = 12
REFERENCE_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def _list_reference_images(character_id: str, recipe_path: Path) -> list[StudioReferenceImage]:
    ref_dir = recipe_path.parent / "references"
    if not ref_dir.is_dir():
        return []
    images = []
    for path in sorted(ref_dir.iterdir()):
        if path.is_file() and path.suffix.lower() in REFERENCE_IMAGE_SUFFIXES:
            images.append(StudioReferenceImage(
                name=path.name,
                url=f"/api/v1/studio/characters/{quote(character_id, safe='')}/references/{quote(path.name, safe='')}",
            ))
    return images


def get_reference_image_path(character_id: str, filename: str) -> Path:
    recipe = _Recipe.read(character_id)
    ref_dir = (recipe.path.parent / "references").resolve()
    target = (ref_dir / filename).resolve()
    if target.parent != ref_dir or target.suffix.lower() not in REFERENCE_IMAGE_SUFFIXES or not target.is_file():
        raise FileNotFoundError(f"Reference image not found: {filename}")
    return target


def _list_existing_deliveries() -> list[str]:
    root = app_config.deliverables_dir
    if not root.is_dir():
        return []
    return sorted(entry.name for entry in root.iterdir() if entry.is_dir() and not entry.name.startswith("."))


def get_studio_profile(character_id: str) -> StudioProfile:
    recipe = _Recipe.read(character_id)
    manifests = assembly_directory("studio").parent.glob("studio-*/studio.json")
    saved: dict[StudioMotion, StudioPreview] = {}
    recent: list[StudioPreview] = []
    motions = list(recipe.data.get("motion_views", {}))
    for file in sorted(manifests, key=lambda item: item.stat().st_mtime_ns, reverse=True):
        data = json.loads(file.read_bytes())
        if data.get("character_id") != character_id:
            continue
        motion = data.get("motion")
        if motion not in motions:
            continue
        if data.get("result_revision") == recipe.revision:
            if motion not in saved:
                saved[motion] = StudioPreview.model_validate(data)
        elif data.get("source_revision") == recipe.revision and len(recent) < MAX_RECENT_PREVIEWS:
            recent.append(StudioPreview.model_validate(data))
        if len(saved) == len(motions) and len(recent) >= MAX_RECENT_PREVIEWS:
            break
    return StudioProfile(
        id=character_id, name=recipe.data.get("studio_name", character_id), revision=recipe.revision,
        components=component_definitions(recipe.data), motions=motions, saved_previews=saved,
        recent_previews=recent, reference_images=_list_reference_images(character_id, recipe.path),
        existing_deliveries=_list_existing_deliveries(),
    )


def _artifact_url(path: Path) -> str:
    return f"/static/exports/{path.relative_to(app_config.exports_dir).as_posix()}"


def _clip_review(report: dict, report_file: Path) -> StudioClipReview:
    first = report["preview_frame_range"][0]
    issues = [
        StudioCheckIssue(name=name, status=check["status"], frames=[frame - first + 1 for frame in check["intersection_frames"]])
        for name, check in report["contacts"].items() if check["status"] != "clear"
    ]
    issues.extend(
        StudioCheckIssue(name=name, status="self-intersection", frames=[frame - first + 1 for frame in panel["self_intersection_frames"]])
        for name, panel in report.get("surface_quality", {}).items() if panel["self_intersection_frames"]
    )
    issues.extend(
        StudioCheckIssue(name=name, status=grip["status"], frames=[frame - first + 1 for frame in grip.get("failed_frames", [])])
        for name, grip in report.get("grips", {}).items() if grip["status"] != "held"
    )
    issues.extend(
        StudioCheckIssue(name=f"arm/{name}", status=diag["status"], frames=[frame - first + 1 for frame in diag.get("frames", [])])
        for name, diag in report.get("arm_diagnostics", {}).items() if diag.get("status") != "clear"
    )
    return StudioClipReview(frames=len(report["frames_checked"]), fps=report["fps"],
                            issues=issues, report_url=_artifact_url(report_file))


async def build_studio_preview(character_id: str, request: StudioPreviewRequest) -> StudioPreview:
    recipe = _Recipe.read(character_id)
    if request.revision != recipe.revision:
        raise StudioConflict("The character source changed. Reload before building another preview.")
    if not component_definitions(recipe.data):
        raise ValueError("This character has no editable components.")
    motion = request.motion
    view = recipe.data.get("motion_views", {}).get(motion)
    if view is None:
        raise ValueError(f"No preview camera configured for {motion}.")
    spec = HierarchicalAssemblySpec.model_validate({"preset": character_id, "component_settings": request.component_settings})
    next_revision = recipe.revision_for(recipe.with_settings(spec.component_settings))
    build_id = f"studio-{uuid4().hex[:12]}"
    result = await build_hierarchical_character(
        spec, build_id, HierarchicalAssemblyOptions(
            samples=4, render_walk=False, bake_motions=() if motion == "idle" else (motion,),
            render_detail_views=True, render_engine=request.render_engine,
        ),
    )
    if result.glb_path is None:
        raise RuntimeError("The preview build did not export a GLB.")
    folder = Path(result.directory)
    qa = folder / "qa"
    qa.mkdir()
    reviews = {}
    jump_apex_cm = None
    jump_apex_frame = None
    for clip in dict.fromkeys(("idle", motion)):
        report = await inspect_blender_motion(result.blend_path, MotionInspectionOptions(motion=clip))
        report_file = qa / f"{clip}.json"
        report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        reviews[clip] = _clip_review(report, report_file)
        if clip == "jump":
            soles = [
                (min(frame["sole_clearance_m"].values()), frame["frame"])
                for frame in report["jump_trace"] if frame["sole_clearance_m"]
            ]
            if soles:
                height, frame = max(soles, key=lambda sample: sample[0])
                jump_apex_cm = round(height * 100, 2)
                jump_apex_frame = frame - report["preview_frame_range"][0] + 1
    frame = request.frame or jump_apex_frame or view.get("review_frame", 1)
    image = await render_assembly_frame(build_id, motion, frame, render_engine=request.render_engine)
    if _Recipe.read(character_id).revision != recipe.revision:
        raise StudioConflict("The character source changed during the build. Reload before previewing again.")
    preview = StudioPreview(
        build_id=build_id, character_id=character_id, source_revision=recipe.revision, result_revision=next_revision,
        created_at=datetime.now(timezone.utc).isoformat(), render_engine=request.render_engine,
        component_settings=spec.component_settings, model_url=_artifact_url(Path(result.glb_path)),
        motion=motion, frame=frame, frame_url=_artifact_url(image),
        stills={name: _artifact_url(Path(path)) for name, path in result.renders.items()},
        reviews=reviews, jump_apex_cm=jump_apex_cm, jump_apex_frame=jump_apex_frame,
    )
    temporary = folder / ".studio.json"
    temporary.write_text(preview.model_dump_json(indent=2) + "\n", encoding="utf-8")
    temporary.replace(folder / "studio.json")
    return preview


def _get_preview(character_id: str, build_id: str) -> StudioPreview:
    manifest = assembly_directory(build_id) / "studio.json"
    if not manifest.is_file():
        raise FileNotFoundError("Studio preview not found.")
    preview = StudioPreview.model_validate_json(manifest.read_bytes())
    if preview.character_id != character_id:
        raise FileNotFoundError("Studio preview not found for this character.")
    return preview


async def render_studio_media(character_id: str, build_id: str, frame: int | None = None) -> StudioMedia:
    """Load an existing Studio build and render a frame or its full motion on demand."""
    preview = _get_preview(character_id, build_id)
    if frame is not None:
        path = await render_assembly_frame(build_id, preview.motion, frame, render_engine=preview.render_engine)
    else:
        if preview.motion == "idle":
            raise ValueError("Choose a motion clip for video playback.")
        path = assembly_video_path(assembly_directory(build_id), preview.motion)
        if not path.is_file():
            path = await render_assembly_motion(build_id, preview.motion, samples=4, render_engine=preview.render_engine)
    return StudioMedia(url=_artifact_url(path))


def apply_studio_preview(character_id: str, build_id: str) -> StudioProfile:
    preview = _get_preview(character_id, build_id)
    recipe = _Recipe.read(character_id)
    if recipe.revision == preview.result_revision:
        return get_studio_profile(character_id)
    if recipe.revision != preview.source_revision:
        raise StudioConflict("The character source changed since this preview. Reload and build a new candidate.")
    settings = resolve_component_settings(component_definitions(recipe.data), preview.component_settings)
    updated = recipe.with_settings(settings)
    if recipe.revision_for(updated) != preview.result_revision:
        raise StudioConflict("The preview no longer matches the declared component settings.")
    with TemporaryDirectory(prefix=".studio-", dir=recipe.path.parent) as scratch:
        replacement = Path(scratch) / recipe.path.name
        replacement.write_bytes(updated)
        replacement.chmod(recipe.path.stat().st_mode & 0o777)
        if _Recipe.read(character_id).revision != recipe.revision:
            raise StudioConflict("The character source changed before saving.")
        replacement.replace(recipe.path)
    return get_studio_profile(character_id)


async def deliver_studio_character(character_id: str, request: StudioDeliverRequest) -> StudioDeliveryResult:
    """Publish the currently saved character settings into deliverables/<delivery_id>/."""
    delivery_id = validate_artifact_id(request.delivery_id)
    if (app_config.deliverables_dir / delivery_id).exists():
        raise StudioConflict(f"Delivery ID '{delivery_id}' already exists. Choose a different name.")
    profile = get_studio_profile(character_id)
    if not request.include_motions:
        existing = profile.saved_previews.get("idle") or next(iter(profile.saved_previews.values()), None)
        if existing is not None:
            folder = assembly_directory(existing.build_id)
            report_path = folder / "assembly_report.json"
            if report_path.is_file():
                report = json.loads(report_path.read_text(encoding="utf-8"))
                glb = (folder / report["glb"]).resolve()
                blend = (folder / report["blend"]).resolve()
                renders = {name: (folder / rel).resolve() for name, rel in report.get("renders", {}).items()}
                if glb.is_file() and blend.is_file() and renders:
                    delivery = save_delivery_files(request.delivery_id, glb, blend, renders, {})
                    return StudioDeliveryResult.model_validate(delivery)

        spec = HierarchicalAssemblySpec.model_validate({"preset": character_id})
        build_id = f"studio-deliver-{uuid4().hex[:8]}"
        result = await build_hierarchical_character(
            spec,
            build_id,
            HierarchicalAssemblyOptions(samples=8, render_walk=False, bake_motions=(), render_detail_views=True),
        )
        if result.glb_path is None:
            raise RuntimeError("The delivery build did not export a GLB.")
        delivery = save_delivery_files(
            request.delivery_id,
            Path(result.glb_path),
            Path(result.blend_path),
            {name: Path(path) for name, path in result.renders.items()},
            {},
        )
        return StudioDeliveryResult.model_validate(delivery)

    bake_motions = tuple(m for m in profile.motions if m != "idle")
    spec = HierarchicalAssemblySpec.model_validate({"preset": character_id})
    build_id = f"studio-deliver-{uuid4().hex[:8]}"
    result = await build_hierarchical_character(
        spec,
        build_id,
        HierarchicalAssemblyOptions(samples=8, render_walk=False, bake_motions=bake_motions, render_detail_views=True),
    )
    if result.glb_path is None:
        raise RuntimeError("The delivery build did not export a GLB.")
    for motion in bake_motions:
        await render_assembly_motion(build_id, motion, samples=8)
    delivery = await save_assembly_delivery(build_id, request.delivery_id)
    return StudioDeliveryResult.model_validate(delivery)
