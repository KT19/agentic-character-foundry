"""Save finished character packages separately from working builds."""
from __future__ import annotations

import json
from pathlib import Path
from shutil import copy2
from typing import TypedDict

import anyio

from app.config import app_config
from app.engine.gltf_binary import read_glb
from app.workflows.artifact_storage import staged_directory, validate_artifact_id
from app.workflows.character_assembly_service import assembly_directory, assembly_video_path


class Delivery(TypedDict):
    delivery_id: str
    directory: str
    glb_path: str
    blend_path: str
    renders: dict[str, str]
    motions: dict[str, str]


def _delivery_paths(delivery_id: str, renders: dict, motions: dict) -> Delivery:
    root = app_config.deliverables_dir / delivery_id
    return {
        "delivery_id": delivery_id,
        "directory": str(root),
        "glb_path": str(root / "character.glb"),
        "blend_path": str(root / "character.blend"),
        "renders": {name: str(root / "renders" / f"{validate_artifact_id(name)}.png") for name in renders},
        "motions": {name: str(root / "motions" / f"{validate_artifact_id(name)}.mp4") for name in motions},
    }


def _existing_file(path: Path, suffix: str) -> Path:
    if path.suffix.lower() != suffix or not path.is_file():
        raise FileNotFoundError(f"Expected a {suffix} file at {path}")
    return path


def _publish_files(parent: Path, identifier: str, sources: dict[Path, Path]) -> Path:
    with staged_directory(parent, identifier) as (stage, final):
        for relative, source in sources.items():
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            copy2(source, target)
    return final


def save_delivery_files(
    delivery_id: str,
    glb: Path,
    blend: Path,
    renders: dict[str, Path],
    motions: dict[str, Path],
) -> Delivery:
    """Publish exactly the selected files. Keep their inputs available to the caller."""
    delivery_id = validate_artifact_id(delivery_id)
    if not renders:
        raise ValueError("Render at least one candidate view before saving the delivery.")
    gltf = read_glb(_existing_file(glb, ".glb")).gltf
    for item in (*gltf.get("buffers", []), *gltf.get("images", [])):
        uri = item.get("uri")
        if uri and not uri.startswith("data:"):
            raise ValueError("Deliveries require a GLB with embedded buffers and textures.")
    delivery = _delivery_paths(delivery_id, renders, motions)
    sources = {
        Path(delivery["glb_path"]): glb,
        Path(delivery["blend_path"]): _existing_file(blend, ".blend"),
    }
    for name, source in renders.items():
        sources[Path(delivery["renders"][name])] = _existing_file(source, ".png")
    for name, source in motions.items():
        sources[Path(delivery["motions"][name])] = _existing_file(source, ".mp4")
    root = Path(delivery["directory"])
    _publish_files(app_config.deliverables_dir, delivery_id, {
        path.relative_to(root): source for path, source in sources.items()
    })
    return delivery


def _save_assembly_delivery(build_id: str, delivery_id: str | None) -> Delivery:
    folder = assembly_directory(build_id).resolve(strict=True)
    report = json.loads((folder / "assembly_report.json").read_text(encoding="utf-8"))
    if not report.get("glb") or not {"walk", "jump"}.issubset(report.get("clips", {})):
        raise ValueError("An assembly delivery requires a GLB and baked Walk and Jump clips.")

    def artifact(relative: str) -> Path:
        path = (folder / relative).resolve()
        if Path(relative).is_absolute() or not path.is_relative_to(folder):
            raise ValueError(f"Assembly artifact must be relative to its build directory: {relative}")
        return path

    motions = [motion for motion in report["clips"] if motion != "idle"]
    return save_delivery_files(
        delivery_id or build_id,
        artifact(report["glb"]),
        artifact(report["blend"]),
        {name: artifact(path) for name, path in report["renders"].items()},
        {motion: assembly_video_path(folder, motion) for motion in motions},
    )


async def save_assembly_delivery(build_id: str, delivery_id: str | None = None) -> Delivery:
    """Save the accepted assembly and its rendered clips as a finished package."""
    return await anyio.to_thread.run_sync(_save_assembly_delivery, build_id, delivery_id)


def _save_sample(delivery_id: str, sample_id: str | None) -> dict[str, str]:
    delivery_id = validate_artifact_id(delivery_id)
    sample_id = validate_artifact_id(sample_id or delivery_id)
    source = app_config.deliverables_dir / delivery_id
    renders = sorted((source / "renders").glob("*.png"))
    if not renders:
        raise ValueError(f"Delivery {delivery_id!r} needs at least one render to save a sample.")
    files = [
        _existing_file(source / "character.glb", ".glb"),
        _existing_file(source / "character.blend", ".blend"),
        *renders,
        *sorted((source / "motions").glob("*.mp4")),
    ]
    root = source.resolve()
    if root.parent != app_config.deliverables_dir.resolve() or any(
        not file.is_file() or not file.resolve().is_relative_to(root) for file in files
    ):
        raise ValueError("Sample files must belong to the selected delivery.")
    directory = _publish_files(app_config.samples_dir, sample_id, {
        file.relative_to(source): file for file in files
    })
    return {"sample_id": sample_id, "delivery_id": delivery_id, "directory": str(directory)}


async def save_character_sample(delivery_id: str, sample_id: str | None = None) -> dict[str, str]:
    """Publish an approved delivery as a reusable reference sample."""
    return await anyio.to_thread.run_sync(_save_sample, delivery_id, sample_id)
