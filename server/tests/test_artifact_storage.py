"""Artifact lookup and the delivery-to-sample publishing boundary."""
import json
from pathlib import Path

import pytest

from app.config import app_config
from app.engine.gltf_binary import write_glb
from app.workflows.artifact_storage import staged_export
from app.workflows.delivery_service import save_assembly_delivery, save_character_sample


def test_modeling_ids_are_unique_in_scratch(tmp_path, monkeypatch) -> None:
    exports = tmp_path / "scratch" / "exports"
    monkeypatch.setattr(app_config, "exports_dir", exports)

    with staged_export("assemblies", "new") as (stage, final):
        (stage / "spec.json").write_text("{}")
        assert not final.exists()
    assert final == exports / "modeling" / "assemblies" / "new"
    assert (final / "spec.json").read_text() == "{}"
    with pytest.raises(FileExistsError):
        with staged_export("assemblies", "new"):
            pytest.fail("An existing build ID must be rejected.")


@pytest.mark.asyncio
async def test_sample_copies_only_the_finished_package(tmp_path, monkeypatch) -> None:
    deliveries, samples = tmp_path / "deliverables", tmp_path / "samples"
    monkeypatch.setattr(app_config, "deliverables_dir", deliveries)
    monkeypatch.setattr(app_config, "samples_dir", samples)
    delivery = deliveries / "accepted"

    with pytest.raises(ValueError, match="needs at least one render"):
        await save_character_sample("accepted", "reference")
    assert not samples.exists()

    files = ("character.blend", "character.glb", "renders/front.png", "motions/walk.mp4")
    for filename in (*files, "notes.txt"):
        path = delivery / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(filename.encode())
    sample = await save_character_sample("accepted", "reference")
    assert sample == {"sample_id": "reference", "delivery_id": "accepted", "directory": str(samples / "reference")}
    root = Path(sample["directory"])
    assert {str(file.relative_to(root)) for file in root.rglob("*") if file.is_file()} == set(files)
    for filename in files:
        assert (root / filename).read_bytes() == (delivery / filename).read_bytes()
    with pytest.raises(FileExistsError):
        await save_character_sample("accepted", "reference")


async def test_assembly_delivery_follows_manifest_and_requires_all_baked_videos(tmp_path, monkeypatch) -> None:
    exports, deliveries = tmp_path / "exports", tmp_path / "deliverables"
    monkeypatch.setattr(app_config, "exports_dir", exports)
    monkeypatch.setattr(app_config, "deliverables_dir", deliveries)
    build = exports / "modeling" / "assemblies" / "working"
    report = {
        "blend": "scene/source.blend",
        "glb": "scene/source.glb",
        "renders": {"front": "preview/studio.png"},
        "clips": {name: {"start": 1, "end": 4} for name in ("idle", "walk", "jump", "run", "attack")},
    }
    assets = ("scene/source.blend", "preview/studio.png", *(f"motions/{name}_physics.mp4" for name in ("walk", "jump", "run")))
    for filename in assets:
        path = build / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(filename.encode())
    write_glb(build / report["glb"], {"asset": {"version": "2.0"}}, b"")
    (build / "assembly_report.json").write_text(json.dumps(report))

    with pytest.raises(FileNotFoundError, match="attack_physics.mp4"):
        await save_assembly_delivery("working", "accepted")
    assert not deliveries.exists()

    (build / "motions/attack_physics.mp4").write_bytes(b"baked attack")
    delivery = await save_assembly_delivery("working", "accepted")
    assert Path(delivery["blend_path"]).read_bytes() == b"scene/source.blend"
    assert Path(delivery["renders"]["front"]).read_bytes() == b"preview/studio.png"
    assert Path(delivery["motions"]["attack"]).read_bytes() == b"baked attack"
    assert set(delivery["motions"]) == {"walk", "jump", "run", "attack"}

    report["renders"]["front"] = "../other.png"
    (build / "assembly_report.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match="relative to its build directory"):
        await save_assembly_delivery("working", "escaped")
    assert not (deliveries / "escaped").exists()
