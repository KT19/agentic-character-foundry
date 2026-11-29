"""Service layer for quantitative sagittal E-line, ear placement, and front-view hair symmetry diagnostics."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.config import BLENDER_WORKERS
from app.models.face_profile import FaceProfileRequest, FaceProfileResult
from app.workflows.blender_runner import blender_command, run_local_command

_PROFILE_SCRIPT = BLENDER_WORKERS / "measure_face_profile.py"


async def measure_face_profile(request: FaceProfileRequest) -> FaceProfileResult:
    """Measure sagittal E-line, ear front/back ratio, and front-view hair symmetry in a saved .blend file."""
    blend = Path(request.blend_path).expanduser().resolve()
    if blend.suffix.lower() != ".blend" or not blend.is_file():
        raise FileNotFoundError(f"Blend file not found: {request.blend_path}")

    with TemporaryDirectory(prefix="face-profile-") as scratch:
        work = Path(scratch)
        req_path = work / "request.json"
        out_path = work / "result.json"
        req_path.write_text(
            json.dumps({**request.model_dump(mode="json"), "blend_path": str(blend)}, indent=2) + "\n",
            encoding="utf-8",
        )
        await run_local_command(blender_command(
            "--disable-autoexec", str(blend), "-P", str(_PROFILE_SCRIPT),
            "--", str(req_path), str(out_path),
        ))
        return FaceProfileResult.model_validate_json(out_path.read_text(encoding="utf-8"))
