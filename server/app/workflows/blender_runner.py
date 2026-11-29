"""Run local Blender and FFmpeg commands without blocking the API or MCP loop."""
from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile


def blender_executable() -> str:
    configured = os.environ.get("CHARACTER_FACTORY_BLENDER")
    if configured:
        path = shutil.which(configured)
        if path:
            return path
        raise FileNotFoundError(f"Blender executable unavailable: {configured}")
    path = shutil.which("blender")
    if path:
        return path
    mac_app = Path("/Applications/Blender.app/Contents/MacOS/Blender")
    if mac_app.is_file() and os.access(mac_app, os.X_OK):
        return str(mac_app)
    raise FileNotFoundError("Install Blender on PATH or set CHARACTER_FACTORY_BLENDER")


def blender_command(*args: str) -> list[str]:
    return [blender_executable(), "-b", "--factory-startup", "--python-exit-code", "1", *args]


async def run_local_command(command: list[str]) -> None:
    with TemporaryFile() as log:
        process = await asyncio.create_subprocess_exec(
            *command, stdout=log, stderr=asyncio.subprocess.STDOUT,
        )
        try:
            code = await process.wait()
        except BaseException:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.wait()
            raise
        if code:
            length = log.seek(0, os.SEEK_END)
            log.seek(max(0, length - 6000))
            raise RuntimeError(f"{Path(command[0]).name} exited with {code}\n{log.read().decode(errors='replace')}")


def ffmpeg_executable() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise FileNotFoundError("Install ffmpeg on PATH to encode motion previews")
    return path


async def encode_motion(frames: Path, output: Path, fps: int = 24) -> None:
    await run_local_command([
        ffmpeg_executable(), "-loglevel", "error", "-y", "-framerate", str(fps),
        "-start_number", "1", "-i", str(frames / "frame%04d.png"),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output),
    ])


async def render_and_encode_actions(output: Path, *blender_args: str) -> None:
    """Append a scratch frame directory to a Blender delivery command."""
    ffmpeg_executable()
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="character-motion-") as scratch:
        await run_local_command(blender_command(*blender_args, scratch))
        for motion in ("walk", "jump"):
            await encode_motion(Path(scratch) / motion, output / f"{motion}.mp4")
