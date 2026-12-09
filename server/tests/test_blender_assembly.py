"""Opt-in integration tests using Blender's real geometry and glTF exporter."""

import os
import subprocess
from pathlib import Path

import pytest

from app.workflows.blender_runner import blender_command


@pytest.mark.skipif(os.getenv("CHARACTER_FACTORY_TEST_BLENDER") != "1", reason="opt in to headless Blender tests")
@pytest.mark.parametrize("case", ["planted_gait", "export_round_trip", "bake_hanging_panel", "attachments", "attachment_contact",
                                 "moving_cloth_collider", "flexible_tether", "inspection", "grip_inspection", "head_profile", "quiet_fringe"])
def test_blender_assembly(case: str, tmp_path: Path) -> None:
    script = Path(__file__).with_name("blender_assembly_cases.py")
    result = subprocess.run(
        blender_command("--disable-autoexec", "-P", str(script), "--", case, str(tmp_path)),
        capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
