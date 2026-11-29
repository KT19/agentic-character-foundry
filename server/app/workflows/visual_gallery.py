"""Reusable interactive Visual Candidate Gallery workflow (batch render, reference crop, contact sheet, apply)."""
from __future__ import annotations

import json
import math
from copy import deepcopy
from pathlib import Path
from typing import Any

import anyio
from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.catalog import assembly_recipe, character_source
from app.config import BLENDER_WORKERS, REPO_ROOT, app_config
from app.models.character_assembly import HierarchicalAssemblySpec
from app.models.visual_gallery import (
    ApplyCandidateResult,
    ReferenceCropSpec,
    VisualGalleryRequest,
    VisualGalleryResult,
)
from app.workflows.artifact_storage import staged_export, validate_artifact_id
from app.workflows.blender_runner import blender_command, run_local_command
from app.workflows.character_assembly_service import _bake_atlas

_GALLERY_SCRIPT = BLENDER_WORKERS / "render_gallery.py"


def gallery_directory(gallery_id: str) -> Path:
    return app_config.exports_dir / "modeling" / "galleries" / validate_artifact_id(gallery_id)


def _resolve_reference_path(character_id: str, image_path: str) -> Path:
    recipe_dir = character_source("assemblies", character_id).parent
    candidates = [
        recipe_dir / "references" / image_path,
        Path(image_path),
        REPO_ROOT / image_path,
    ]
    for path in candidates:
        resolved = path.resolve()
        if resolved.is_file():
            return resolved
    raise FileNotFoundError(f"Reference image not found for {character_id!r}: {image_path}")


def _crop_reference_image(character_id: str, spec: ReferenceCropSpec, out_path: Path) -> Path:
    src = _resolve_reference_path(character_id, spec.image_path)
    with Image.open(src) as img:
        rgb = img.convert("RGB")
        if spec.crop_box is not None:
            x, y, w, h = spec.crop_box
            iw, ih = rgb.size
            left = max(0, min(iw - 1, round(x * iw)))
            top = max(0, min(ih - 1, round(y * ih)))
            right = max(left + 1, min(iw, round((x + w) * iw)))
            bottom = max(top + 1, min(ih, round((y + h) * ih)))
            rgb = rgb.crop((left, top, right, bottom))
        rgb.save(out_path)
    return out_path


def _compose_contact_sheet(
    title: str,
    character_id: str,
    views: list[str],
    tiles: list[tuple[str, str | None, list[Path]]],
    out_path: Path,
    tile_size: int = 384,
) -> None:
    """Compose a dark-slate labeled comparison sheet (grid for 1 view, matrix for multi-view)."""
    margin = 20
    gap = 14
    header_h = 64
    caption_h = 34
    bg = "#1c1e2b"
    card_bg = "#282b3d"
    badge_bg = "#3e4666"
    ref_badge_bg = "#5f437d"

    title_font = ImageFont.load_default(size=22)
    badge_font = ImageFont.load_default(size=15)
    sub_font = ImageFont.load_default(size=13)

    if len(views) == 1:
        cols = min(4, max(2, math.ceil(math.sqrt(len(tiles))))) if len(tiles) > 1 else 1
        rows = math.ceil(len(tiles) / cols)
        width = 2 * margin + cols * tile_size + (cols - 1) * gap
        height = header_h + rows * (tile_size + caption_h + gap) + margin
        sheet = Image.new("RGB", (width, height), bg)
        draw = ImageDraw.Draw(sheet)
        draw.text((margin, 16), f"{title}  ({character_id} · {views[0]})", font=title_font, fill="#f4f1ff")

        for idx, (cid, subtitle, paths) in enumerate(tiles):
            r, c = divmod(idx, cols)
            x = margin + c * (tile_size + gap)
            y = header_h + r * (tile_size + caption_h + gap)
            draw.rectangle((x, y, x + tile_size - 1, y + tile_size + caption_h - 1), fill=card_bg)
            with Image.open(paths[0]) as im:
                fitted = ImageOps.contain(im.convert("RGB"), (tile_size, tile_size), Image.Resampling.LANCZOS)
            sheet.paste(fitted, (x + (tile_size - fitted.width) // 2, y + (tile_size - fitted.height) // 2))

            is_ref = cid.startswith("[")
            pill_fill = ref_badge_bg if is_ref else badge_bg
            draw.rounded_rectangle((x + 8, y + 8, x + 8 + max(64, len(cid) * 10 + 18), y + 34), radius=6, fill=pill_fill)
            draw.text((x + 16, y + 12), cid, font=badge_font, fill="#ffffff")
            caption = subtitle or cid
            draw.text((x + 10, y + tile_size + 8), caption[:46], font=sub_font, fill="#d9d5ec")
    else:
        cols = len(views)
        rows = len(tiles)
        label_col_w = 156
        col_hdr_h = 28
        width = 2 * margin + label_col_w + cols * tile_size + (cols - 1) * gap
        height = header_h + col_hdr_h + rows * (tile_size + gap) + margin
        sheet = Image.new("RGB", (width, height), bg)
        draw = ImageDraw.Draw(sheet)
        draw.text((margin, 16), f"{title}  ({character_id})", font=title_font, fill="#f4f1ff")

        for c, vname in enumerate(views):
            x = margin + label_col_w + c * (tile_size + gap)
            draw.text((x + 6, header_h + 2), vname, font=badge_font, fill="#c9c2e8")

        for r, (cid, subtitle, paths) in enumerate(tiles):
            y = header_h + col_hdr_h + r * (tile_size + gap)
            is_ref = cid.startswith("[")
            draw.rounded_rectangle((margin, y + 12, margin + label_col_w - 14, y + 42), radius=6, fill=ref_badge_bg if is_ref else badge_bg)
            draw.text((margin + 10, y + 18), cid, font=badge_font, fill="#ffffff")
            if subtitle:
                draw.text((margin + 4, y + 52), subtitle[:20], font=sub_font, fill="#d9d5ec")
            for c, img_path in enumerate(paths):
                x = margin + label_col_w + c * (tile_size + gap)
                draw.rectangle((x, y, x + tile_size - 1, y + tile_size - 1), fill=card_bg)
                if img_path is not None and img_path.is_file():
                    with Image.open(img_path) as im:
                        fitted = ImageOps.contain(im.convert("RGB"), (tile_size, tile_size), Image.Resampling.LANCZOS)
                    sheet.paste(fitted, (x + (tile_size - fitted.width) // 2, y + (tile_size - fitted.height) // 2))

    sheet.save(out_path)


def _merge_component_settings(
    base: dict[str, dict[str, float]], overrides: dict[str, dict[str, float]],
) -> dict[str, dict[str, float]]:
    merged = deepcopy(base)
    for comp, params in overrides.items():
        merged.setdefault(comp, {}).update(params)
    return merged


async def render_visual_gallery(request: VisualGalleryRequest) -> VisualGalleryResult:
    """Batch-render labeled parameter candidates and compose a side-by-side comparison sheet."""
    seen: set[str] = set()
    for cand in request.candidates:
        if cand.id in seen:
            raise ValueError(f"Duplicate candidate id in gallery request: {cand.id!r}")
        seen.add(cand.id)

    recipe = assembly_recipe(request.character_id)
    base_spec = HierarchicalAssemblySpec(preset=request.character_id)
    out_dir = gallery_directory(request.gallery_id)

    with staged_export("galleries", request.gallery_id) as (stage, _):
        ref_crop_path: Path | None = None
        if request.reference is not None:
            ref_crop_path = _crop_reference_image(request.character_id, request.reference, stage / "reference_crop.png")

        atlas_cache: dict[str, Path] = {}
        worker_candidates: list[dict[str, Any]] = []
        manifest_candidates: dict[str, dict[str, Any]] = {}

        for cand in request.candidates:
            merged_face = {**base_spec.face_parameters.model_dump(), **cand.face_parameters}
            merged_body = {**base_spec.body_parameters.model_dump(), **cand.body_parameters}
            merged_comp = _merge_component_settings(base_spec.component_settings, cand.component_settings)
            validated = HierarchicalAssemblySpec.model_validate({
                "preset": request.character_id,
                "body_parameters": merged_body,
                "face_parameters": merged_face,
                "skirt_hem_z": base_spec.skirt_hem_z,
                "arm_offset_cm": base_spec.arm_offset_cm,
                "layer_overrides": {k: v.model_dump(exclude_none=True) for k, v in base_spec.layer_overrides.items()},
                "component_settings": merged_comp,
            })

            skin_hex = str(validated.face_parameters.skin_base_hex)
            cache_key = skin_hex
            if cache_key not in atlas_cache:
                atlas_dir = stage / f"atlas_{len(atlas_cache)}"
                await anyio.to_thread.run_sync(
                    _bake_atlas, request.character_id, atlas_dir, skin_hex, recipe["atlas"],
                )
                atlas_cache[cache_key] = atlas_dir

            assembly_job = {
                "preset": request.character_id,
                "body_parameters": validated.body_parameters.model_dump(),
                "face_parameters": validated.face_parameters.model_dump(),
                "skirt_hem_z": validated.skirt_hem_z,
                "arm_offset_cm": validated.arm_offset_cm,
                "layer_overrides": {k: v.model_dump(exclude_none=True) for k, v in validated.layer_overrides.items()},
                "component_settings": validated.component_settings,
                "samples": request.samples,
                "render_engine": request.render_engine,
                "render_stills": False,
                "render_detail_views": False,
                "bake_motions": [],
                "export_glb": False,
                "atlas_dir": str(atlas_cache[cache_key]),
                "atlas_prefix": recipe["atlas"]["prefix"],
            }
            worker_candidates.append({
                "id": cand.id,
                "expression": cand.expression,
                "expression_weight": cand.expression_weight,
                "assembly_job": assembly_job,
            })
            manifest_candidates[cand.id] = {
                "id": cand.id,
                "label": cand.label,
                "expression": cand.expression,
                "expression_weight": cand.expression_weight,
                "face_parameters": cand.face_parameters,
                "body_parameters": cand.body_parameters,
                "component_settings": cand.component_settings,
            }

        job_path = stage / "gallery_job.json"
        job_path.write_text(json.dumps({
            "character_id": request.character_id,
            "output_dir": str(stage),
            "views": list(request.views),
            "resolution": request.resolution,
            "prop_prefixes": recipe.get("prop_prefixes", []),
            "candidates": worker_candidates,
        }, indent=2) + "\n", encoding="utf-8")

        await run_local_command(blender_command("-P", str(_GALLERY_SCRIPT), "--", "--job", str(job_path)))
        worker_renders: dict[str, dict[str, str]] = json.loads((stage / "worker_renders.json").read_text(encoding="utf-8"))

        tiles: list[tuple[str, str | None, list[Path]]] = []
        if ref_crop_path is not None and request.reference is not None:
            ref_badge = f"[{request.reference.label}]"
            tiles.append((ref_badge, request.reference.image_path, [ref_crop_path] * len(request.views)))
        for cand in request.candidates:
            view_paths = [stage / worker_renders[cand.id][v] for v in request.views]
            tiles.append((cand.id, cand.label, view_paths))

        sheet_path = stage / "sheet.png"
        _compose_contact_sheet(
            title=request.title,
            character_id=request.character_id,
            views=list(request.views),
            tiles=tiles,
            out_path=sheet_path,
            tile_size=min(448, max(320, request.resolution)),
        )

        manifest = {
            "gallery_id": request.gallery_id,
            "character_id": request.character_id,
            "title": request.title,
            "views": list(request.views),
            "reference_crop": "reference_crop.png" if ref_crop_path is not None else None,
            "sheet": "sheet.png",
            "candidates": manifest_candidates,
            "renders": worker_renders,
        }
        (stage / "gallery.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return VisualGalleryResult(
        gallery_id=request.gallery_id,
        character_id=request.character_id,
        directory=str(out_dir),
        sheet_path=str(out_dir / "sheet.png"),
        reference_crop_path=str(out_dir / "reference_crop.png") if request.reference is not None else None,
        candidate_renders={
            cid: {view: str(out_dir / rel) for view, rel in views.items()}
            for cid, views in worker_renders.items()
        },
        manifest_path=str(out_dir / "gallery.json"),
    )


def apply_visual_candidate(
    character_id: str,
    gallery_id: str,
    candidate_id: str,
) -> ApplyCandidateResult:
    """Persist a user-selected gallery candidate's parameter overrides into the character's recipe.json."""
    folder = gallery_directory(gallery_id)
    manifest_path = folder / "gallery.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Visual gallery not found: {gallery_id!r}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("character_id") != character_id:
        raise ValueError(
            f"Gallery {gallery_id!r} belongs to {manifest.get('character_id')!r}, not {character_id!r}."
        )
    candidate = manifest.get("candidates", {}).get(candidate_id)
    if candidate is None:
        available = ", ".join(sorted(manifest.get("candidates", {})))
        raise KeyError(f"Candidate {candidate_id!r} not found in gallery {gallery_id!r}. Available: {available}")

    recipe_path = character_source("assemblies", character_id)
    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))
    updated = deepcopy(recipe)

    face_overrides: dict[str, float | str] = dict(candidate.get("face_parameters", {}))
    body_overrides: dict[str, float] = dict(candidate.get("body_parameters", {}))
    comp_overrides: dict[str, dict[str, float]] = dict(candidate.get("component_settings", {}))

    if face_overrides:
        updated["profile"]["face_parameters"].update(face_overrides)
    if body_overrides:
        updated["profile"]["body_parameters"].update(body_overrides)
    if comp_overrides:
        for comp, params in comp_overrides.items():
            for key, value in params.items():
                updated["components"][comp]["parameters"][key]["value"] = value

    # Validate merged recipe before saving atomically
    HierarchicalAssemblySpec.model_validate({
        **updated["profile"],
        "component_settings": {
            comp: {k: field["value"] for k, field in cdef.get("parameters", {}).items()}
            for comp, cdef in updated.get("components", {}).items()
        },
    })

    tmp = recipe_path.with_name(f".{recipe_path.name}.tmp")
    tmp.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(recipe_path)

    return ApplyCandidateResult(
        character_id=character_id,
        gallery_id=gallery_id,
        candidate_id=candidate_id,
        recipe_path=str(recipe_path),
        applied_face_parameters=face_overrides,
        applied_body_parameters=body_overrides,
        applied_component_settings=comp_overrides,
    )
