"""Read, resolve, and persist reusable motion profiles in motions/index.json."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import MOTIONS_DIR
from app.models.motion_index import (
    GENERATOR_PARAM_KEYS,
    MotionGenerator,
    MotionProfileEntry,
    MotionSummary,
    ResolvedMotionProfile,
    SaveMotionProfileRequest,
)


def motion_index_path(motions_dir: Path | None = None) -> Path:
    """Return the path to the motion catalog index JSON file."""
    return (motions_dir or MOTIONS_DIR) / "index.json"


def load_motion_index(motions_dir: Path | None = None) -> dict[str, MotionProfileEntry]:
    """Load and validate all entries from motions/index.json."""
    path = motion_index_path(motions_dir)
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Motion index must be a JSON object: {path}")
    entries: dict[str, MotionProfileEntry] = {}
    for key, value in raw.items():
        if not isinstance(value, dict):
            raise ValueError(f"Motion entry {key!r} must be a JSON object.")
        entry = MotionProfileEntry.model_validate({"id": key, **value})
        if entry.id != key:
            raise ValueError(f"Motion entry key {key!r} does not match id {entry.id!r}.")
        _validate_param_keys(entry.generator, entry.params)
        entries[key] = entry
    return entries


def _validate_param_keys(generator: MotionGenerator, params: dict[str, Any]) -> None:
    allowed = GENERATOR_PARAM_KEYS[generator]
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise ValueError(
            f"Unknown parameters for generator {generator!r}: {', '.join(unknown)}. "
            f"Allowed: {', '.join(sorted(allowed))}"
        )


def _resolve_entry(
    motion_id: str,
    entries: dict[str, MotionProfileEntry],
) -> ResolvedMotionProfile:
    if motion_id not in entries:
        available = ", ".join(sorted(entries)) or "(empty)"
        raise ValueError(f"Unknown motion_id {motion_id!r}. Available: {available}")

    chain: list[MotionProfileEntry] = []
    seen: set[str] = set()
    cursor: str | None = motion_id
    while cursor is not None:
        if cursor in seen:
            raise ValueError(f"Cyclic base inheritance detected for motion {motion_id!r}.")
        seen.add(cursor)
        if cursor not in entries:
            raise ValueError(f"Motion {motion_id!r} references missing base {cursor!r}.")
        entry = entries[cursor]
        chain.append(entry)
        cursor = entry.base

    chain.reverse()
    root_generator = chain[0].generator
    merged_params: dict[str, Any] = {}
    for item in chain:
        if item.generator != root_generator:
            raise ValueError(
                f"Motion {item.id!r} uses generator {item.generator!r}, which differs from base {root_generator!r}."
            )
        merged_params.update(item.params)

    leaf = chain[-1]
    return ResolvedMotionProfile(
        id=leaf.id,
        generator=leaf.generator,
        base=leaf.base,
        lineage=tuple(item.id for item in chain),
        description=leaf.description,
        tags=leaf.tags,
        params=merged_params,
    )


def list_motion_profiles(
    *,
    tag: str | None = None,
    generator: MotionGenerator | None = None,
    motions_dir: Path | None = None,
) -> list[MotionSummary]:
    """List reusable motion profiles, optionally filtered by tag and/or generator."""
    entries = load_motion_index(motions_dir)
    results: list[MotionSummary] = []
    for key in sorted(entries):
        entry = entries[key]
        if generator is not None and entry.generator != generator:
            continue
        if tag is not None and tag not in entry.tags:
            continue
        results.append(MotionSummary(
            id=entry.id,
            generator=entry.generator,
            base=entry.base,
            description=entry.description,
            tags=entry.tags,
        ))
    return results


def get_motion_profile(
    motion_id: str,
    *,
    resolved: bool = True,
    motions_dir: Path | None = None,
) -> ResolvedMotionProfile:
    """Return a motion profile, either with inherited base params merged or raw."""
    entries = load_motion_index(motions_dir)
    if resolved:
        return _resolve_entry(motion_id, entries)
    if motion_id not in entries:
        available = ", ".join(sorted(entries)) or "(empty)"
        raise ValueError(f"Unknown motion_id {motion_id!r}. Available: {available}")
    entry = entries[motion_id]
    return ResolvedMotionProfile(
        id=entry.id,
        generator=entry.generator,
        base=entry.base,
        lineage=(entry.id,),
        description=entry.description,
        tags=entry.tags,
        params=dict(entry.params),
    )


def save_motion_profile(
    request: SaveMotionProfileRequest,
    *,
    motions_dir: Path | None = None,
) -> ResolvedMotionProfile:
    """Save a new motion profile or derived variant into motions/index.json."""
    entries = load_motion_index(motions_dir)
    if request.motion_id in entries and not request.overwrite:
        raise ValueError(
            f"Motion {request.motion_id!r} already exists. Use a fresh motion_id or pass overwrite=true."
        )

    generator = request.generator
    if request.base is not None:
        if request.base not in entries:
            raise ValueError(f"Base motion {request.base!r} does not exist.")
        base_entry = entries[request.base]
        if generator is None:
            generator = base_entry.generator
        elif generator != base_entry.generator:
            raise ValueError(
                f"Generator {generator!r} does not match base {request.base!r} ({base_entry.generator!r})."
            )
    if generator is None:
        raise ValueError("Specify generator when creating a motion without a base.")

    _validate_param_keys(generator, request.params)
    candidate = MotionProfileEntry(
        id=request.motion_id,
        generator=generator,
        base=request.base,
        description=request.description,
        tags=request.tags,
        params=dict(request.params),
    )
    updated = {**entries, candidate.id: candidate}
    resolved = _resolve_entry(candidate.id, updated)

    path = motion_index_path(motions_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = {
        key: updated[key].model_dump(mode="json", exclude={"id"})
        for key in sorted(updated)
    }
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(serialized, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)
    return resolved


def delete_motion_profile(motion_id: str, *, motions_dir: Path | None = None) -> None:
    """Delete an unreferenced motion profile from motions/index.json."""
    entries = load_motion_index(motions_dir)
    if motion_id not in entries:
        raise ValueError(f"Unknown motion_id {motion_id!r}.")
    dependents = sorted(item.id for item in entries.values() if item.base == motion_id)
    if dependents:
        raise ValueError(
            f"Cannot delete motion {motion_id!r} because other motions inherit from it: {', '.join(dependents)}"
        )
    del entries[motion_id]
    path = motion_index_path(motions_dir)
    serialized = {
        key: entries[key].model_dump(mode="json", exclude={"id"})
        for key in sorted(entries)
    }
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(serialized, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)
