"""Unit tests for the reusable Motion Index catalog and ClothLayerOverride damping fields."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.catalog import assembly_recipe
from app.models.character_assembly import ClothLayerOverride
from app.models.motion_index import SaveMotionProfileRequest
from app.workflows.motion_library import (
    delete_motion_profile,
    get_motion_profile,
    list_motion_profiles,
    save_motion_profile,
)


def test_seeded_motion_index_covers_selene_recipe():
    summaries = list_motion_profiles()
    ids = {item.id for item in summaries}
    recipe_motions = assembly_recipe("selene_mage")["motions"]
    assert set(recipe_motions.values()).issubset(ids)

    walk_only = list_motion_profiles(tag="walk", generator="gait")
    assert any(item.id == "walk_graceful_5s" for item in walk_only)

    attack = get_motion_profile("attack_staff_swing_right")
    assert attack.generator == "swing_attack"
    assert attack.params["side"] == "R"
    assert attack.params["strike_frame"] == 20


def test_motion_index_inheritance_save_and_delete(tmp_path: Path):
    base = save_motion_profile(
        SaveMotionProfileRequest(
            motion_id="spin_base",
            generator="spin",
            description="Base spin",
            tags=("spin", "base"),
            params={"frames": 104, "pushoff_frame": 12, "stop_frame": 72, "turns": 2.0, "pivot_side": "L"},
        ),
        motions_dir=tmp_path,
    )
    assert base.lineage == ("spin_base",)

    # Derived variant inherits generator & base params, overriding only turns.
    derived = save_motion_profile(
        SaveMotionProfileRequest(
            motion_id="spin_triple",
            base="spin_base",
            description="3-turn spin variant",
            tags=("spin", "fast"),
            params={"turns": 3.0},
        ),
        motions_dir=tmp_path,
    )
    assert derived.generator == "spin"
    assert derived.lineage == ("spin_base", "spin_triple")
    assert derived.params["turns"] == 3.0
    assert derived.params["stop_frame"] == 72

    # Duplicate ID rejected unless overwrite=True.
    with pytest.raises(ValueError, match="already exists"):
        save_motion_profile(
            SaveMotionProfileRequest(motion_id="spin_triple", base="spin_base", params={"turns": 2.5}),
            motions_dir=tmp_path,
        )

    # Cannot delete a base while a child depends on it.
    with pytest.raises(ValueError, match="inherit from it"):
        delete_motion_profile("spin_base", motions_dir=tmp_path)

    # Unknown parameter key rejected.
    with pytest.raises(ValueError, match="Unknown parameters"):
        save_motion_profile(
            SaveMotionProfileRequest(motion_id="spin_bad", base="spin_base", params={"bogus_key": 1.0}),
            motions_dir=tmp_path,
        )

    delete_motion_profile("spin_triple", motions_dir=tmp_path)
    delete_motion_profile("spin_base", motions_dir=tmp_path)
    assert list_motion_profiles(motions_dir=tmp_path) == []


def test_cloth_layer_override_accepts_damping_fields():
    override = ClothLayerOverride(bending_stiffness=7.5, bending_damping=2.5, air_damping=1.8)
    assert override.bending_damping == 2.5
    assert override.air_damping == 1.8
