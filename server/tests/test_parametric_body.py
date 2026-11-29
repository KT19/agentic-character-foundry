"""Unit tests for the integrated parametric base body schemas, service, and MCP tools."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.config import app_config
from app.interfaces.mcp import (
    build_parametric_body as mcp_build_parametric_body,
    get_parametric_body_profile as mcp_get_parametric_body_profile,
    verify_parametric_body_pose as mcp_verify_parametric_body_pose,
)
from app.models.body import (
    BODY_PRESETS,
    BodyBuildOptions,
    BodyParameters,
    BodyPoseSpec,
    get_body_preset,
)
from app.workflows import parametric_body_service as svc


def test_body_presets_and_validation() -> None:
    for name in ("anime_standard", "petite_slender", "curvy_tall", "athletic_masc"):
        preset = get_body_preset(name)
        assert isinstance(preset, BodyParameters)
        assert 1.4 <= preset.height_m <= 2.0

    # Deep copy isolation
    p1 = mcp_get_parametric_body_profile("anime_standard")
    p1.height_m = 1.90
    assert BODY_PRESETS["anime_standard"].height_m == 1.65

    # Out-of-range and unknown fields rejected
    with pytest.raises(ValidationError):
        BodyParameters(height_m=5.0)
    with pytest.raises(ValidationError):
        BodyParameters(unknown_field=1.0)  # type: ignore[call-arg]


@pytest.mark.asyncio
async def test_build_parametric_body_service_job_contract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_config, "exports_dir", tmp_path / "exports")
    (tmp_path / "exports").mkdir()
    captured: dict[str, Any] = {}

    async def fake_run(cmd: list[str]) -> None:
        job_path = Path(cmd[-1])
        job = json.loads(job_path.read_text(encoding="utf-8"))
        captured["job"] = job
        out_dir = Path(job["output_dir"])
        (out_dir / "renders").mkdir(parents=True, exist_ok=True)
        (out_dir / "renders" / "front.png").write_bytes(b"png")
        (out_dir / "body.glb").write_bytes(b"glTF")
        (out_dir / "body.blend").write_bytes(b"BLENDER")
        Path(job["result_path"]).write_text(
            json.dumps({
                "glb": "body.glb",
                "blend": "body.blend",
                "topology": {
                    "vertex_count": 14946,
                    "face_count": 14944,
                    "quad_count": 14944,
                    "non_quad_count": 0,
                    "boundary_edges": 0,
                    "non_manifold_edges": 0,
                    "connected_components": 1,
                    "is_watertight_single_quad": True,
                },
                "rig": {
                    "bone_count": 53,
                    "unweighted_vertices": 0,
                    "preserve_volume": True,
                },
                "joints": {"pelvis": [0.0, 0.0, 0.89]},
                "renders": {"front": "renders/front.png"},
            }),
            encoding="utf-8",
        )

    monkeypatch.setattr(svc, "run_local_command", fake_run)
    monkeypatch.setattr(svc, "blender_command", lambda *args: ["blender", *args])

    params = get_body_preset("athletic_masc")
    opts = BodyBuildOptions(views=["front"], samples=8)
    result = await mcp_build_parametric_body(params, "test-body-01", opts)

    assert captured["job"]["mode"] == "build"
    assert captured["job"]["parameters"]["height_m"] == 1.80
    assert result.topology.is_watertight_single_quad is True
    assert result.rig is not None and result.rig.bone_count == 53
    assert Path(result.glb_path).exists()
    assert Path(result.parameters_path).exists()
    assert Path(result.renders["front"]).exists()


@pytest.mark.asyncio
async def test_verify_parametric_body_pose_service_contract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_config, "exports_dir", tmp_path / "exports")
    (tmp_path / "exports").mkdir()

    async def fake_run(cmd: list[str]) -> None:
        job = json.loads(Path(cmd[-1]).read_text(encoding="utf-8"))
        out_dir = Path(job["output_dir"])
        (out_dir / "renders").mkdir(parents=True, exist_ok=True)
        (out_dir / "renders" / "pose_front.png").write_bytes(b"png")
        (out_dir / "verified_body.blend").write_bytes(b"BLENDER")
        Path(job["result_path"]).write_text(
            json.dumps({
                "blend": "verified_body.blend",
                "topology": {
                    "vertex_count": 14946,
                    "face_count": 14944,
                    "quad_count": 14944,
                    "non_quad_count": 0,
                    "boundary_edges": 0,
                    "non_manifold_edges": 0,
                    "connected_components": 1,
                    "is_watertight_single_quad": True,
                },
                "rig": {"bone_count": 53, "unweighted_vertices": 0, "preserve_volume": True},
                "renders": {"pose_front": "renders/pose_front.png"},
            }),
            encoding="utf-8",
        )

    monkeypatch.setattr(svc, "run_local_command", fake_run)
    monkeypatch.setattr(svc, "blender_command", lambda *args: ["blender", *args])

    res = await mcp_verify_parametric_body_pose(
        get_body_preset("anime_standard"),
        "test-pose-01",
        pose=BodyPoseSpec(),
    )
    assert res.topology.is_watertight_single_quad is True
    assert res.rig.unweighted_vertices == 0
    assert Path(res.renders["pose_front"]).exists()
