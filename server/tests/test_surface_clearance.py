"""Tests for the general quantitative surface clearance measurement tool and MCP exposure."""
from __future__ import annotations

import pytest

from app.interfaces import mcp as mcp_server
from app.models.clearance import SurfaceClearanceRequest
from app.workflows.surface_clearance import measure_surface_clearance


def test_clearance_request_validation_and_mcp_exposure() -> None:
    req = SurfaceClearanceRequest(
        blend_path="/tmp/character.blend",
        source_prefixes=["Bang_", "SeleneHair_Crown"],
        target_prefixes=["SeleneHead"],
        frame=12,
    )
    assert req.source_prefixes == ["Bang_", "SeleneHair_Crown"]
    assert hasattr(mcp_server, "measure_surface_clearance")


@pytest.mark.asyncio
async def test_measure_surface_clearance_rejects_missing_blend() -> None:
    with pytest.raises(FileNotFoundError):
        await measure_surface_clearance(
            SurfaceClearanceRequest(
                blend_path="/nonexistent/missing.blend",
                source_prefixes=["Bang_"],
                target_prefixes=["SeleneHead"],
            )
        )
