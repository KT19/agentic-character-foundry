"""Resolve files declared in the character source catalog."""
from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

from app.config import CHARACTERS_DIR, SERVER_DIR


@cache
def _catalog() -> dict[str, Any]:
    return read_json(SERVER_DIR / "config" / "characters.json")


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def catalog_names(group: str, *, available_only: bool = False) -> tuple[str, ...]:
    entries = _catalog()[group]
    if available_only:
        return tuple(name for name, relative in entries.items() if (CHARACTERS_DIR / relative).is_file())
    return tuple(entries)


def character_source(group: str, name: str) -> Path:
    try:
        path = CHARACTERS_DIR / _catalog()[group][name]
    except KeyError:
        raise ValueError(f"Unknown {group} entry: {name}") from None
    if not path.is_file():
        raise ValueError(f"Character source for {name!r} is missing: {path}")
    return path


DEFAULT_ASSEMBLY_PRESET = _catalog()["default_assembly"]


def assembly_recipe(preset: str) -> dict[str, Any]:
    return read_json(character_source("assemblies", preset))
