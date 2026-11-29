"""Unit tests for MotionQualityRequest/Result contracts and MCP exposure."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.interfaces.mcp import mcp
from app.models.motion_quality import MotionQualityRequest, MotionQualityResult


def test_motion_quality_request_validates_prefixes() -> None:
    req = MotionQualityRequest(
        blend_path="scratch/test.blend",
        mesh_prefixes=["WhiteDress_", "PurpleDress_"],
        motion="spin",
        chatter_step_threshold_mm=2.0,
    )
    assert req.motion == "spin"
    assert req.mesh_prefixes == ["WhiteDress_", "PurpleDress_"]

    with pytest.raises(ValidationError):
        MotionQualityRequest(blend_path="scratch/test.blend", mesh_prefixes=[])


def test_measure_motion_quality_registered_on_mcp() -> None:
    tool_names = {tool.name for tool in mcp._tool_manager.list_tools()}
    assert "measure_motion_quality" in tool_names


def test_motion_quality_result_roundtrip() -> None:
    res = MotionQualityResult(
        blend_path="/tmp/test.blend",
        frame_range=(455, 558),
        missing_prefixes=[],
        x_symmetry={"min_x_mm": -160.0, "max_x_mm": 160.0, "sum_bias_mm": 0.0, "mean_x_mm": 0.0},
        meshes={
            "WhiteDress_Skirt": {
                "authoring": {"faces": 240, "ngons": 0, "zero_area_faces": 0, "valence_six_or_more": 2,
                              "vertices_over_four_influences": 0, "uv_sets": 1, "shape_keys_excluding_basis": 3},
                "vertex_count": 1024,
                "face_count": 960,
                "quad_ratio": 1.0,
                "edge_length_cv": 0.12,
                "mean_dihedral_deg": 4.2,
                "p95_dihedral_deg": 9.8,
                "max_step_mm": 42.5,
                "max_step_frame": 480,
                "chatter_vertices": 0,
                "chatter_ratio": 0.0,
                "crown_protrusion_mm": None,
            }
        },
    )
    assert res.meshes["WhiteDress_Skirt"].chatter_vertices == 0
