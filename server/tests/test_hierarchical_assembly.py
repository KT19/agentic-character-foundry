"""Unit tests for the hierarchical character assembly contracts, MCP tools, and CLI wiring."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.interfaces import mcp as mcp_server
from app.models.character_assembly import (
    ClothLayerOverride,
    HierarchicalAssemblyOptions,
    HierarchicalAssemblySpec,
)
from app.models.motion import MotionInspectionOptions
from app.workflows.character_assembly_service import get_hierarchical_character_profile
from app.workflows import character_assembly_service as assembly


def test_hierarchical_profile_schema_and_overrides() -> None:
    spec = get_hierarchical_character_profile("selene_mage")
    assert spec.preset == "selene_mage"
    assert spec.skirt_hem_z == 0.38
    assert spec.body_parameters.height_m == 1.62
    assert spec.face_parameters.nose_projection_mm == 9.4

    updated = HierarchicalAssemblySpec.model_validate(
        {
            **spec.model_dump(),
            "skirt_hem_z": 0.22,
            "layer_overrides": {
                "Capelet_Mantle": ClothLayerOverride(bending_stiffness=7.0, flare_r=0.13).model_dump(),
            },
        }
    )
    assert updated.skirt_hem_z == 0.22
    assert updated.layer_overrides["Capelet_Mantle"].bending_stiffness == 7.0

    opts = HierarchicalAssemblyOptions(samples=12, render_walk=False, export_glb=True)
    assert opts.render_walk is False
    assert opts.export_glb is True
    assert ClothLayerOverride(contact_gap_m=.007).contact_gap_m == .007
    with pytest.raises(ValidationError):
        ClothLayerOverride.model_validate({"shrinkwrap_offset": .007})


def test_partial_assembly_spec_uses_the_recipe_defaults() -> None:
    spec = HierarchicalAssemblySpec.model_validate({
        "body_parameters": {"height_m": 1.64},
        "face_parameters": {"nose_projection_mm": 9},
    })
    profile = get_hierarchical_character_profile()
    assert spec.body_parameters == profile.body_parameters.model_copy(update={"height_m": 1.64})
    assert spec.face_parameters == profile.face_parameters.model_copy(update={"nose_projection_mm": 9})
    assert spec.arm_offset_cm == profile.arm_offset_cm


def test_mcp_exposes_hierarchical_tools() -> None:
    assert hasattr(mcp_server, "get_hierarchical_character_profile")
    assert hasattr(mcp_server, "build_hierarchical_character")
    assert hasattr(mcp_server, "render_assembly_motion")
    assert "secondary_motion" in (mcp_server.inspect_character_motion.__doc__ or "")

    profile = mcp_server.get_hierarchical_character_profile("selene_mage")
    assert isinstance(profile, HierarchicalAssemblySpec)
    assert profile.preset == "selene_mage"


def test_cli_assembly_profile_outputs_valid_spec_json() -> None:
    server_dir = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        [sys.executable, "-m", "app.interfaces.modeling", "assembly-profile", "selene_mage"],
        cwd=str(server_dir),
        capture_output=True,
        text=True,
        check=True,
    )
    parsed = HierarchicalAssemblySpec.model_validate(json.loads(proc.stdout))
    assert parsed.preset == "selene_mage"
    assert parsed.skirt_hem_z == 0.38


def test_missing_character_sources_do_not_prevent_startup(tmp_path: Path) -> None:
    server_dir = Path(__file__).resolve().parents[1]

    subprocess.run(
        [sys.executable, "-c", """
import sys
from pathlib import Path
from fastapi.testclient import TestClient

from app import catalog

catalog.CHARACTERS_DIR = Path(sys.argv[1])

from app.interfaces import mcp, modeling
from app.main import app

assert mcp.get_parametric_body_profile().height_m > 0
assert catalog.catalog_names("assemblies", available_only=True) == ()
assert TestClient(app).get("/api/v1/studio/characters").json() == []
sys.argv = ["modeling", "body-profile"]
modeling.main()
try:
    mcp.get_hierarchical_character_profile("selene_mage")
except ValueError as exc:
    assert "selene/recipe.json" in str(exc)
else:
    raise AssertionError("A missing character must fail when explicitly selected")
""", str(tmp_path)],
        cwd=server_dir,
        capture_output=True,
        text=True,
        check=True,
    )


@pytest.mark.asyncio
async def test_assembly_bakes_requested_clips_without_rendering_video(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(assembly.app_config, "exports_dir", tmp_path)
    monkeypatch.setattr(assembly, "_bake_atlas", lambda *args: None)
    monkeypatch.setattr(assembly, "blender_command", lambda *args: list(args))

    def unexpected_encode():
        pytest.fail("Baking for inspection should not require FFmpeg")

    monkeypatch.setattr(assembly, "ffmpeg_executable", unexpected_encode)

    async def run_worker(command):
        assert Path(command[1]).name == "assemble_character.py"
        job = json.loads(Path(command[-1]).read_text())
        assert job["preset"] == "selene_mage"
        assert job["bake_motions"] == ["attack", "jump", "run", "walk"]
        assert job["arm_offset_cm"] == 1.2
        assert job["layer_overrides"]["WhiteDress_Skirt"] == {"contact_gap_m": .007}
        assert job["layer_overrides"]["WhiteTie_Cravat"] == {"bending_stiffness": 4.0}
        assert job["rendering"]["motion_views"]["attack"]["show_prop"]
        Path(job["result_path"]).write_text(json.dumps({
            "blend": "character.blend",
            "renders": {},
            "cloth_layers": {},
            "rig": {},
            "clips": {"idle": {"start": 1, "end": 12}, "walk": {"start": 21, "end": 80},
                      "jump": {"start": 105, "end": 136}, "run": {"start": 156, "end": 209},
                      "attack": {"start": 229, "end": 276}},
            "penetration_audit_frame12": {},
        }))

    monkeypatch.setattr(assembly, "run_local_command", run_worker)
    spec = get_hierarchical_character_profile()
    spec.arm_offset_cm = 1.2
    spec.layer_overrides["WhiteDress_Skirt"] = ClothLayerOverride(contact_gap_m=.007)
    spec.layer_overrides["WhiteTie_Cravat"] = ClothLayerOverride(bending_stiffness=4)
    spec.layer_overrides["Capelet_Mantle"] = ClothLayerOverride(bending_stiffness=4)
    result = await assembly.build_hierarchical_character(
        spec, "bake-only", HierarchicalAssemblyOptions(render_walk=False, bake_motions=("walk", "jump", "run", "attack")),
    )
    assert result.walk_video is None
    assert set(result.clips) == {"idle", "walk", "jump", "run", "attack"}
    assert result.clips["jump"]["start"] == 105
    assert result.unused_overrides == {"Capelet_Mantle": ["bending_stiffness"]}
    assert Path(result.spec_path).is_file()
    assert MotionInspectionOptions(motion="attack").motion == "attack"
    assert MotionInspectionOptions(motion="custom_cast").motion == "custom_cast"
    with pytest.raises(ValidationError):
        MotionInspectionOptions.model_validate({"motion": "../bad"})


async def test_rerender_preserves_previous_video_until_encoding_succeeds(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(assembly.app_config, "exports_dir", tmp_path)
    monkeypatch.setattr(assembly, "blender_command", lambda *args: list(args))
    monkeypatch.setattr(assembly, "ffmpeg_executable", lambda: "ffmpeg")
    build = assembly.assembly_directory("baked")
    original = assembly.assembly_video_path(build, "attack")
    original.parent.mkdir(parents=True)
    original.write_bytes(b"previous video")
    (build / "character.blend").touch()
    (build / "assembly_report.json").write_text(json.dumps({
        "clips": {"attack": {"start": 1, "end": 48}},
        "rendering": {
            "motion_views": {"attack": {"lens": 39, "show_prop": True}},
            "prop_prefixes": ["Staff_"], "prop_framing": None,
        },
    }))

    async def render(command):
        assert str(build / "character.blend") in command
        request = json.loads(Path(command[-1]).read_text())
        assert request["motion"] == "attack" and request["samples"] == 9
        assert request["view"]["show_prop"]
        assert request["view"]["lens"] == 39
        assert request["prop_prefixes"] == ["Staff_"]
        Path(request["output_dir"]).mkdir()

    encoding_fails = True

    async def encode(frames, output, fps):
        assert frames.is_dir() and fps == 24
        assert original.read_bytes() == b"previous video"
        output.write_bytes(b"new video")
        if encoding_fails:
            raise RuntimeError("encode failed")

    monkeypatch.setattr(assembly, "run_local_command", render)
    monkeypatch.setattr(assembly, "encode_motion", encode)
    with pytest.raises(ValueError, match="not baked"):
        await assembly.render_assembly_motion("baked", "run")
    with pytest.raises(RuntimeError, match="encode failed"):
        await assembly.render_assembly_motion("baked", "attack", 9)
    assert original.read_bytes() == b"previous video"
    assert sorted(original.parent.iterdir()) == [original]

    encoding_fails = False
    assert await assembly.render_assembly_motion("baked", "attack", 9) == original
    assert original.read_bytes() == b"new video"
    assert sorted(original.parent.iterdir()) == [original]


async def test_render_assembly_frame_is_bounded_and_cached(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(assembly.app_config, "exports_dir", tmp_path)
    monkeypatch.setattr(assembly, "blender_command", lambda *args: list(args))
    build = assembly.assembly_directory("sample-frames")
    build.mkdir(parents=True)
    (build / "assembly_report.json").write_text(json.dumps({
        "clips": {"run": {"start": 42, "end": 46}},
        "rendering": {
            "motion_views": {"run": {"lens": 70}}, "prop_prefixes": [], "prop_framing": None,
        },
    }))
    calls = []

    async def render(command):
        request = json.loads(Path(command[-1]).read_text())
        calls.append((request["motion"], request["frame"]))
        assert request["view"]["lens"] == 70
        output = Path(request["output_dir"])
        output.mkdir()
        (output / "frame0004.png").write_bytes(b"pose")

    monkeypatch.setattr(assembly, "run_local_command", render)
    with pytest.raises(ValueError, match="outside the run clip"):
        await assembly.render_assembly_frame("sample-frames", "run", 6)
    result = await assembly.render_assembly_frame("sample-frames", "run", 4)
    assert result.read_bytes() == b"pose"
    assert await assembly.render_assembly_frame("sample-frames", "run", 4) == result
    assert calls == [("run", 4)]
