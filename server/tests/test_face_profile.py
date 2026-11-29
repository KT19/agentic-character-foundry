"""Unit tests for the quantitative face profile & hair symmetry measurement contract and MCP/CLI exposure."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.interfaces.mcp import measure_face_profile as mcp_measure_face_profile
from app.models.face_profile import (
    EarBalanceMetrics,
    FaceProfileRequest,
    FaceProfileResult,
    HairSymmetryBand,
)


def test_face_profile_request_defaults_and_validation() -> None:
    req = FaceProfileRequest(
        blend_path="/tmp/example.blend",
        head_prefix="CharacterHead",
        hair_prefixes=["Bang_", "Hair_Crown"],
        ear_prefixes=["AnimeEar_"],
    )
    assert req.head_prefix == "CharacterHead"
    assert req.frame is None
    assert req.hair_prefixes == ["Bang_", "Hair_Crown"]

    with pytest.raises(ValidationError):
        FaceProfileRequest(blend_path="/tmp/example.blend", head_prefix="Head", unexpected_key=1)  # type: ignore[call-arg]

    with pytest.raises(ValidationError):
        FaceProfileRequest(blend_path="/tmp/example.blend", head_prefix="Head", frame=0)


def test_face_profile_result_roundtrip() -> None:
    res = FaceProfileResult(
        blend_path="/tmp/example.blend",
        frame=12,
        head_object="CharacterHead",
        missing_prefixes=[],
        eline_mm={
            "glabella": -81.0,
            "nose_tip": -94.2,
            "philtrum": -86.5,
            "upper_lip": -88.0,
            "lower_lip": -87.4,
            "mentolabial": -82.1,
            "chin_tip": -84.2,
            "nose_ahead_of_philtrum_mm": 7.7,
            "lower_lip_ahead_of_chin_mm": 3.2,
        },
        ear_balance=EarBalanceMetrics(
            ear_y_mm=-2.4,
            ear_z_rel_mm=-22.0,
            head_front_y_mm=-94.2,
            head_back_y_mm=99.0,
            ear_front_ratio=0.475,
        ),
        hair_symmetry={
            "upper_crown": HairSymmetryBand(min_x_mm=-91.0, max_x_mm=91.5, width_bias_mm=0.5, mean_x_mm=0.2),
            "mid_face": HairSymmetryBand(min_x_mm=-94.0, max_x_mm=94.2, width_bias_mm=0.2, mean_x_mm=0.1),
        },
        section_y_mm=[-34.0, -66.0, None],
        underside_z_mm=[1459.0, 1461.0, 1448.0],
    )
    restored = FaceProfileResult.model_validate_json(res.model_dump_json())
    assert restored == res
    assert callable(mcp_measure_face_profile)
