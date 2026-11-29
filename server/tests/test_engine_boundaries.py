"""Regression tests verifying shared engine agnosticism, helper deduplication, and render engine defaults."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.models.character_assembly import HierarchicalAssemblyOptions, HierarchicalAssemblySpec
from app.models.visual_gallery import GalleryCandidateSpec, VisualGalleryRequest
from app.workflows import character_assembly_service as cas

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_APP_DIR = REPO_ROOT / "server" / "app"
FORBIDDEN_CHARACTER_TOKENS = ("selene", "whitedress", "purpledress", "capelet", "astrolabe", "grimoire")


def test_shared_server_app_has_no_character_specific_identifiers() -> None:
    leaks: list[str] = []
    for py_path in sorted(SERVER_APP_DIR.rglob("*.py")):
        rel = py_path.relative_to(SERVER_APP_DIR)
        text = py_path.read_text(encoding="utf-8").lower()
        for token in FORBIDDEN_CHARACTER_TOKENS:
            if token in text:
                leaks.append(f"{rel}: {token}")
    assert leaks == []


def test_iterative_render_engine_defaults_use_eevee() -> None:
    assert HierarchicalAssemblyOptions().render_engine == "eevee"
    req = VisualGalleryRequest(
        character_id="selene_mage",
        gallery_id="audit-gallery-1",
        candidates=[GalleryCandidateSpec(id="A")],
    )
    assert req.render_engine == "eevee"


def test_build_hierarchical_character_forwards_render_engine_to_walk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cas.app_config, "exports_dir", tmp_path / "exports")
    monkeypatch.setattr(cas, "ffmpeg_executable", lambda: "/usr/bin/ffmpeg")
    monkeypatch.setattr(cas, "_bake_atlas", lambda *args, **kwargs: None)

    captured_engines: list[str] = []

    async def fake_run_local_command(cmd: list[str]) -> str:
        job_path = Path(cmd[-1])
        job = json.loads(job_path.read_text(encoding="utf-8"))
        stage = Path(job["output_dir"])
        (stage / "character.blend").write_text("stub", encoding="utf-8")
        (stage / "character.glb").write_text("stub", encoding="utf-8")
        (stage / "renders").mkdir(exist_ok=True)
        (stage / "renders" / "full_front.png").write_text("stub", encoding="utf-8")
        Path(job["result_path"]).write_text(
            json.dumps({
                "blend": "character.blend",
                "glb": "character.glb",
                "renders": {"full_front": "renders/full_front.png"},
                "cloth_layers": {"1": ["Skirt_1"]},
                "rig": {"bones": 53},
                "clips": {"idle": {"start": 1, "end": 12}, "walk": {"start": 13, "end": 132}},
                "penetration_audit_frame12": {},
            }),
            encoding="utf-8",
        )
        return ""

    async def fake_render_motion(folder: Path, motion: str, samples: int, rendering: dict, render_engine: str = "eevee") -> Path:
        captured_engines.append(render_engine)
        out = folder / "motions" / f"{motion}_physics.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp4")
        return out

    monkeypatch.setattr(cas, "run_local_command", fake_run_local_command)
    monkeypatch.setattr(cas, "_render_motion", fake_render_motion)

    result = asyncio.run(cas.build_hierarchical_character(
        HierarchicalAssemblySpec(),
        "audit-walk-engine",
        HierarchicalAssemblyOptions(render_walk=True, render_engine="cycles"),
    ))
    assert isinstance(SimpleNamespace(path=result.walk_video).path, str)
    assert captured_engines == ["cycles"]


def test_selene_hair_reuses_shared_bezier_ribbon_helper() -> None:
    hair_src = (REPO_ROOT / "characters" / "selene" / "hair.py").read_text(encoding="utf-8")
    assert "sample_bezier_hair_ribbon" in hair_src
    assert "def _sample_bang_ribbon" not in hair_src
