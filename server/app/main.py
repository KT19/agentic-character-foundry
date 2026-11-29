"""FastAPI entry point for Agentic Character Foundry."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1.studio import router as studio_router
from app.config import app_config

app = FastAPI(
    title="Agentic Character Foundry",
    version="2.0.0",
    description="Hierarchical character assembly, interactive visual galleries, Blender inspection, and Web Studio.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(studio_router, prefix="/api/v1")

app_config.ensure_generated_storage()
app.mount("/static/exports", StaticFiles(directory=app_config.exports_dir), name="exports")


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}
