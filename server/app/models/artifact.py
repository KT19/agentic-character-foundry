"""Shared artifact identifier contract."""
from __future__ import annotations

from typing import Annotated

from pydantic import Field

ArtifactId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
