"""Repository locations and generated artifact paths."""
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVER_DIR.parent
CHARACTERS_DIR = REPO_ROOT / "characters"
MOTIONS_DIR = REPO_ROOT / "motions"
BLENDER_WORKERS = SERVER_DIR / "app" / "workers"


class AppConfig:
    def __init__(self) -> None:
        scratch_dir = REPO_ROOT / "scratch"
        self.exports_dir = scratch_dir / "exports"
        self.crops_dir = scratch_dir / "crops"
        self.uploads_dir = REPO_ROOT / "workspace" / "uploads"
        self.deliverables_dir = REPO_ROOT / "deliverables"
        self.samples_dir = REPO_ROOT / "samples"

    def ensure_generated_storage(self) -> None:
        for folder in (self.exports_dir, self.crops_dir):
            folder.mkdir(parents=True, exist_ok=True)


app_config = AppConfig()
