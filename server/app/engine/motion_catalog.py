"""Stdlib-only Motion Index reader for Blender workers and character modules (no Pydantic dependency)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_INDEX = _REPO_ROOT / "motions" / "index.json"


def resolve_motion_params(motion_id: str, index_path: Path | None = None) -> dict[str, Any]:
    """Return merged parameters for a motion ID by resolving its base inheritance chain."""
    path = index_path or _DEFAULT_INDEX
    raw = json.loads(path.read_text(encoding="utf-8"))
    if motion_id not in raw:
        raise ValueError(f"Unknown motion_id {motion_id!r} in {path}")
    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    cursor: str | None = motion_id
    while cursor is not None:
        if cursor in seen:
            raise ValueError(f"Cyclic base inheritance for motion {motion_id!r}.")
        seen.add(cursor)
        if cursor not in raw:
            raise ValueError(f"Motion {motion_id!r} references missing base {cursor!r}.")
        entry = raw[cursor]
        chain.append(entry)
        cursor = entry.get("base")
    chain.reverse()
    merged: dict[str, Any] = {}
    for entry in chain:
        merged.update(entry.get("params", {}))
    return merged
