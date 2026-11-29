"""Tests for the reusable Visual Candidate Gallery workflow, contact sheet composer, and recipe applier."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from app.models.visual_gallery import GalleryCandidateSpec, ReferenceCropSpec, VisualGalleryRequest
from app.workflows import visual_gallery as vg


def test_gallery_request_validates_defaults_and_rejects_bad_ids() -> None:
    req = VisualGalleryRequest(
        character_id="selene_mage",
        gallery_id="test-gallery-1",
        candidates=[
            GalleryCandidateSpec(id="R1-1", label="wider eyes", face_parameters={"eye_width_scale": 1.12}),
            GalleryCandidateSpec(id="R1-2", expression="blink", expression_weight=1.0),
        ],
        views=["face_front", "face_3q"],
        reference=ReferenceCropSpec(image_path="mage.png", crop_box=(0.35, 0.05, 0.28, 0.28)),
    )
    assert req.character_id == "selene_mage"
    assert len(req.candidates) == 2
    assert req.candidates[1].expression == "blink"


def test_crop_reference_and_compose_sheets(tmp_path: Path) -> None:
    img_path = tmp_path / "ref.png"
    Image.new("RGB", (200, 100), (120, 140, 200)).save(img_path)

    cropped = vg._crop_reference_image(
        "selene_mage",
        ReferenceCropSpec(image_path=str(img_path), crop_box=(0.25, 0.10, 0.50, 0.60)),
        tmp_path / "ref_crop.png",
    )
    with Image.open(cropped) as im:
        assert im.size == (100, 60)

    c1 = tmp_path / "c1.png"
    c2 = tmp_path / "c2.png"
    Image.new("RGB", (128, 128), (220, 180, 170)).save(c1)
    Image.new("RGB", (128, 128), (180, 210, 240)).save(c2)

    single_sheet = tmp_path / "sheet_single.png"
    vg._compose_contact_sheet(
        "Face Round 1", "selene_mage", ["face_front"],
        [("[REF]", "ref.png", [cropped]), ("R1-1", "wider", [c1]), ("R1-2", "softer", [c2])],
        single_sheet, tile_size=256,
    )
    assert single_sheet.is_file()

    multi_sheet = tmp_path / "sheet_multi.png"
    vg._compose_contact_sheet(
        "Blink Check", "selene_mage", ["face_front", "face_3q"],
        [("open", "neutral", [c1, c2]), ("closed", "blink=1.0", [c2, c1])],
        multi_sheet, tile_size=256,
    )
    assert multi_sheet.is_file()


def test_apply_visual_candidate_updates_recipe_atomically(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_recipe_path = tmp_path / "recipe.json"
    real_recipe = json.loads(vg.character_source("assemblies", "selene_mage").read_text(encoding="utf-8"))
    fake_recipe_path.write_text(json.dumps(real_recipe, indent=2), encoding="utf-8")

    gal_dir = tmp_path / "gal-1"
    gal_dir.mkdir()
    (gal_dir / "gallery.json").write_text(json.dumps({
        "gallery_id": "gal-1",
        "character_id": "selene_mage",
        "candidates": {
            "R1-2": {
                "id": "R1-2",
                "face_parameters": {"eye_width_scale": 1.11, "mouth_smile": 0.22},
                "body_parameters": {},
                "component_settings": {"waist_charm": {"drop_mm": 55}},
            }
        },
    }), encoding="utf-8")

    monkeypatch.setattr(vg, "gallery_directory", lambda gid: gal_dir)
    monkeypatch.setattr(vg, "character_source", lambda kind, cid: fake_recipe_path)

    res = vg.apply_visual_candidate("selene_mage", "gal-1", "R1-2")
    assert res.applied_face_parameters == {"eye_width_scale": 1.11, "mouth_smile": 0.22}
    saved = json.loads(fake_recipe_path.read_text(encoding="utf-8"))
    assert saved["profile"]["face_parameters"]["eye_width_scale"] == 1.11
    assert saved["profile"]["face_parameters"]["mouth_smile"] == 0.22
    assert saved["components"]["waist_charm"]["parameters"]["drop_mm"]["value"] == 55

    with pytest.raises(KeyError):
        vg.apply_visual_candidate("selene_mage", "gal-1", "R1-99")
