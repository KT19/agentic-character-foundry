"""Inspect saved Blender actions without rendering a new review."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.config import BLENDER_WORKERS
from app.workflows.blender_runner import blender_command, run_local_command
from app.models.motion import MotionInspectionOptions

_INSPECT_SCRIPT = BLENDER_WORKERS / "inspect_motion.py"


async def inspect_blender_motion(blend_path: str, options: MotionInspectionOptions | None = None) -> dict:
    path = Path(blend_path).expanduser().resolve(strict=True)
    if path.suffix.lower() != ".blend" or not path.is_file():
        raise ValueError(f"Expected a local .blend file: {path}")
    options = options or MotionInspectionOptions()
    with TemporaryDirectory(prefix="character-motion-inspection-") as scratch:
        request = Path(scratch) / "request.json"
        output = Path(scratch) / "result.json"
        request.write_text(options.model_dump_json(), encoding="utf-8")
        await run_local_command(blender_command(
            "--disable-autoexec", str(path), "-P", str(_INSPECT_SCRIPT), "--", str(request), str(output),
        ))
        return json.loads(output.read_text(encoding="utf-8"))
