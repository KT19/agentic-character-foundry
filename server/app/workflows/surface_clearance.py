"""Service layer for general quantitative mesh-to-mesh surface clearance measurement."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.config import BLENDER_WORKERS
from app.models.clearance import SurfaceClearanceRequest, SurfaceClearanceResult
from app.workflows.blender_runner import blender_command, run_local_command

_CLEARANCE_SCRIPT = BLENDER_WORKERS / "measure_clearance.py"


async def measure_surface_clearance(request: SurfaceClearanceRequest) -> SurfaceClearanceResult:
    """Measure exact signed surface clearance (mm) between source and target meshes in a saved .blend file."""
    blend = Path(request.blend_path).expanduser().resolve()
    if blend.suffix.lower() != ".blend" or not blend.is_file():
        raise FileNotFoundError(f"Blend file not found: {request.blend_path}")

    with TemporaryDirectory(prefix="surface-clearance-") as scratch:
        work = Path(scratch)
        req_path = work / "request.json"
        out_path = work / "result.json"
        req_path.write_text(
            json.dumps({**request.model_dump(mode="json"), "blend_path": str(blend)}, indent=2) + "\n",
            encoding="utf-8",
        )
        await run_local_command(blender_command(
            "--disable-autoexec", str(blend), "-P", str(_CLEARANCE_SCRIPT),
            "--", str(req_path), str(out_path),
        ))
        return SurfaceClearanceResult.model_validate_json(out_path.read_text(encoding="utf-8"))
