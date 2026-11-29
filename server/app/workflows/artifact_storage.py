"""Allocate and publish complete artifact directories."""
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import TypeAdapter

from app.config import app_config
from app.models.artifact import ArtifactId

_artifact_id = TypeAdapter(ArtifactId)


def validate_artifact_id(identifier: str) -> str:
    return _artifact_id.validate_python(identifier)


@contextmanager
def staged_directory(parent: Path, identifier: str) -> Generator[tuple[Path, Path], None, None]:
    identifier = validate_artifact_id(identifier)
    parent.mkdir(parents=True, exist_ok=True)
    final = parent / identifier
    if final.exists():
        raise FileExistsError(f"{final} already exists. Use a different ID.")
    with TemporaryDirectory(prefix="work-", dir=parent) as scratch:
        stage = Path(scratch) / "result"
        stage.mkdir()
        yield stage, final
        stage.rename(final)


def staged_export(group: str, identifier: str):
    """Stage a modeling artifact under the scratch export directory."""
    return staged_directory(app_config.exports_dir / "modeling" / group, identifier)
