"""Exercise the Studio iteration boundary with isolated recipe and artifact files."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import catalog
from app.interfaces.mcp import get_character_studio_profile
from app.main import app
from app.models.character_assembly import HierarchicalAssemblySpec
from app.workflows import character_studio as studio


def test_components_merge_with_the_recipe_and_validate_values():
    spec = HierarchicalAssemblySpec.model_validate({
        "component_settings": {"waist_charm": {"drop_mm": 46}},
    })
    assert spec.component_settings["waist_charm"] == {"drop_mm": 46, "size_pct": 100, "angle_deg": 33}
    assert spec.component_settings["sleeve_lace"]["mid_flare_mm"] == 2.3
    assert spec.component_settings["jump"]["height_cm"] == 20
    for changes in (
        {"missing": {"value": 1}}, {"jump": {"speed": 1}}, {"jump": {"height_cm": 100}}, {"jump": {"height_cm": float("nan")}},
    ):
        with pytest.raises(ValidationError):
            HierarchicalAssemblySpec(component_settings=changes)


def test_preview_apply_and_reload(tmp_path, monkeypatch):
    source = tmp_path / "characters" / "selene" / "recipe.json"
    source.parent.mkdir(parents=True)
    original = catalog.character_source("assemblies", "selene_mage").read_bytes()
    source.write_bytes(original)
    monkeypatch.setattr(catalog, "CHARACTERS_DIR", source.parents[1])
    monkeypatch.setattr(studio.app_config, "exports_dir", tmp_path / "exports")
    builds = {}
    movies = []
    frames = []

    async def build(spec, build_id, options):
        assert options.bake_motions in ((), ("jump",))
        assert not options.render_walk
        assert options.render_detail_views
        builds[build_id] = spec
        folder = studio.assembly_directory(build_id)
        folder.mkdir(parents=True)
        return SimpleNamespace(
            directory=str(folder), blend_path=str(folder / "character.blend"), glb_path=str(folder / "character.glb"),
            renders={"full_front": str(folder / "front.png")},
        )

    async def render_movie(build_id, motion, samples, render_engine="cycles"):
        assert motion == "jump"
        movies.append(build_id)
        path = studio.assembly_directory(build_id) / "motions" / "jump_physics.mp4"
        path.parent.mkdir()
        path.touch()
        return path

    async def render_frame(build_id, motion, frame, render_engine="cycles"):
        frames.append((build_id, motion, frame))
        return studio.assembly_directory(build_id) / f"{motion}-{frame}.png"

    async def inspect(blend, options):
        height = builds[Path(blend).parent.name].component_settings["jump"]["height_cm"]
        return {
            "preview_frame_range": [10, 11], "frames_checked": [10, 11], "fps": 24.0,
            "contacts": {"physics/example": {"status": "intersection", "intersection_frames": [11]}},
            "jump_trace": [{"frame": 11, "sole_clearance_m": {"R": height / 100}}],
        }

    monkeypatch.setattr(studio, "build_hierarchical_character", build)
    monkeypatch.setattr(studio, "render_assembly_frame", render_frame)
    monkeypatch.setattr(studio, "render_assembly_motion", render_movie)
    monkeypatch.setattr(studio, "inspect_blender_motion", inspect)
    client = TestClient(app)
    uri = "/api/v1/studio/characters/selene_mage"
    assert client.get("/api/v1/studio/characters").json() == [{"id": "selene_mage", "name": "Selene"}]
    profile = client.get(uri).json()
    assert profile["saved_previews"] == {}
    assert set(profile["motions"]) == {"idle", "breathe", "walk", "jump", "run", "attack", "spin"}
    assert get_character_studio_profile().revision == profile["revision"]

    def preview(changes, status=200, motion="jump", **options):
        response = client.post(f"{uri}/preview", json={
            "revision": profile["revision"], "component_settings": changes, "motion": motion, **options,
        })
        assert response.status_code == status, response.text
        return response.json()

    idle = preview({}, motion="idle")
    saved = preview({})
    preview({"jump": {"height_cm": 500}}, status=422)
    candidate = preview({"jump": {"height_cm": 21}, "waist_charm": {"drop_mm": 46}}, frame=1)
    reloaded = client.get(uri).json()
    assert reloaded["saved_previews"] == {"idle": idle, "jump": saved}
    assert reloaded["recent_previews"] == [candidate]
    assert candidate["created_at"] is not None
    assert candidate["jump_apex_cm"] == 21
    assert candidate["jump_apex_frame"] == 2
    assert candidate["reviews"]["jump"]["issues"] == [
        {"name": "physics/example", "status": "intersection", "frames": [2]},
    ]
    assert candidate["frame"] == 1
    assert frames == [(idle["build_id"], "idle", 1), (saved["build_id"], "jump", 2), (candidate["build_id"], "jump", 1)]
    assert movies == []
    media = f"{uri}/previews/{candidate['build_id']}/media"
    assert client.post(media, params={"frame": 2}).json()["url"].endswith("/jump-2.png")
    assert frames[-1] == (candidate["build_id"], "jump", 2)
    assert client.post(media).json()["url"].endswith("/motions/jump_physics.mp4")
    assert client.post(media).status_code == 200
    assert movies == [candidate["build_id"]]
    assert client.post(f"{uri}/previews/{idle['build_id']}/media").status_code == 422
    assert source.read_bytes() == original

    def apply(build_id):
        return client.post(f"{uri}/apply", json={"build_id": build_id})

    assert apply("unknown").status_code == 404
    applied = apply(candidate["build_id"])
    assert applied.status_code == 200
    assert applied.json()["saved_previews"] == {"jump": candidate}
    assert client.get(uri).json() == applied.json()
    assert apply(candidate["build_id"]).json() == applied.json()
    assert HierarchicalAssemblySpec().component_settings == candidate["component_settings"]
    assert apply(saved["build_id"]).status_code == 409
    preview({}, status=409)

    expected = json.loads(original)
    expected["components"]["jump"]["parameters"]["height_cm"]["value"] = 21
    expected["components"]["waist_charm"]["parameters"]["drop_mm"]["value"] = 46
    assert json.loads(source.read_bytes()) == expected

    (source.parent / "motions.py").write_text("# New motion source\n")
    next_profile = client.get(uri).json()
    assert next_profile["revision"] != applied.json()["revision"]
    assert next_profile["saved_previews"] == {}
    assert apply(candidate["build_id"]).status_code == 409
    assert json.loads(source.read_bytes()) == expected


def test_studio_reference_images_and_fast_delivery(tmp_path, monkeypatch):
    source = tmp_path / "characters" / "selene" / "recipe.json"
    ref_dir = source.parent / "references"
    ref_dir.mkdir(parents=True)
    source.write_bytes(catalog.character_source("assemblies", "selene_mage").read_bytes())
    (ref_dir / "concept.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    monkeypatch.setattr(catalog, "CHARACTERS_DIR", source.parents[1])
    monkeypatch.setattr(studio.app_config, "exports_dir", tmp_path / "exports")
    monkeypatch.setattr(studio.app_config, "deliverables_dir", tmp_path / "deliverables")

    def fake_save_delivery_files(delivery_id, glb, blend, renders, motions):
        out = tmp_path / "deliverables" / delivery_id
        out.mkdir(parents=True, exist_ok=True)
        return {
            "delivery_id": delivery_id,
            "directory": str(out),
            "glb_path": str(out / "character.glb"),
            "blend_path": str(out / "character.blend"),
            "renders": {k: str(out / "renders" / f"{k}.png") for k in renders},
            "motions": {},
        }

    async def fake_build(spec, build_id, options):
        folder = studio.assembly_directory(build_id)
        folder.mkdir(parents=True)
        glb = folder / "character.glb"
        blend = folder / "character.blend"
        front = folder / "front.png"
        glb.write_bytes(b"glb")
        blend.write_bytes(b"blend")
        front.write_bytes(b"png")
        return SimpleNamespace(
            directory=str(folder), blend_path=str(blend), glb_path=str(glb),
            renders={"full_front": str(front)},
        )

    monkeypatch.setattr(studio, "save_delivery_files", fake_save_delivery_files)
    monkeypatch.setattr(studio, "build_hierarchical_character", fake_build)

    client = TestClient(app)
    uri = "/api/v1/studio/characters/selene_mage"
    profile = client.get(uri).json()
    assert profile["reference_images"] == [
        {"name": "concept.png", "url": "/api/v1/studio/characters/selene_mage/references/concept.png"},
    ]
    assert client.get(profile["reference_images"][0]["url"]).status_code == 200
    assert client.get(f"{uri}/references/missing.png").status_code == 404

    delivered = client.post(f"{uri}/deliver", json={"delivery_id": "selene-v1", "include_motions": False})
    assert delivered.status_code == 200, delivered.text
    payload = delivered.json()
    assert payload["delivery_id"] == "selene-v1"
    assert payload["renders"] == {"full_front": str(tmp_path / "deliverables" / "selene-v1" / "renders" / "full_front.png")}
    assert "selene-v1" in client.get(uri).json()["existing_deliveries"]
    duplicate = client.post(f"{uri}/deliver", json={"delivery_id": "selene-v1", "include_motions": False})
    assert duplicate.status_code == 409
