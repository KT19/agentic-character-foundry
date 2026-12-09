"""PBR materials for Thorgrim Ironhart (forged iron, runic bronze, glowing runes, fur, crimson tabard, red hair/beard)."""
from __future__ import annotations

from pathlib import Path

import bpy

from app.engine.blender.layered_outfit.atlas_materials import hex_lin


def _make_pbr_mat(
    name: str,
    color_hex: str,
    *,
    metallic: float = 0.0,
    roughness: float = 0.55,
    specular: float = 0.45,
    emission_hex: str | None = None,
    emission_strength: float = 0.0,
    noise_scale: float = 0.0,
    bump_strength: float = 0.0,
    color_var_hex: str | None = None,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    if bsdf is None:
        return mat

    base_rgba = hex_lin(color_hex)
    bsdf.inputs["Base Color"].default_value = base_rgba
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular

    if emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = hex_lin(emission_hex or color_hex)
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    if noise_scale > 0.0:
        tex_coord = nodes.new("ShaderNodeTexCoord")
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = noise_scale
        noise.inputs["Detail"].default_value = 6.0
        noise.inputs["Roughness"].default_value = 0.62
        links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

        if color_var_hex is not None:
            mix = nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.inputs["A"].default_value = base_rgba
            mix.inputs["B"].default_value = hex_lin(color_var_hex)
            links.new(noise.outputs["Fac"], mix.inputs["Factor"])
            links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

        if metallic > 0.5:
            # Hammered forged-metal roughness modulation so flat armor plates catch authentic specular breakup
            mramp = nodes.new("ShaderNodeMapRange")
            mramp.inputs["From Min"].default_value = 0.25
            mramp.inputs["From Max"].default_value = 0.75
            mramp.inputs["To Min"].default_value = max(0.12, roughness - 0.14)
            mramp.inputs["To Max"].default_value = min(0.85, roughness + 0.16)
            links.new(noise.outputs["Fac"], mramp.inputs["Value"])
            links.new(mramp.outputs["Result"], bsdf.inputs["Roughness"])

        if bump_strength > 0.0:
            bump = nodes.new("ShaderNodeBump")
            bump.inputs["Strength"].default_value = bump_strength
            bump.inputs["Distance"].default_value = 0.005
            links.new(noise.outputs["Fac"], bump.inputs["Height"])
            links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def build_thorgrim_materials(
    atlas_dir: Path,
    *,
    prefix: str,
    skin_hex: str,
) -> dict[str, bpy.types.Material]:
    """Build procedural hammered-iron, runic bronze, crimson cloth, fur, leather, and fiery hair materials."""
    # Load atlas-backed cloth material for compatibility with shared cloth panel builders
    base_path = atlas_dir / f"{prefix}_base.png"
    mr_path = atlas_dir / f"{prefix}_mr.png"
    nrm_path = atlas_dir / f"{prefix}_normal.png"

    # Load custom high-detail dwarven runic tabard PBR maps if baked
    tabard_base_path = atlas_dir / f"{prefix}_tabard_base.png"
    tabard_mr_path = atlas_dir / f"{prefix}_tabard_mr.png"
    if tabard_base_path.is_file() and tabard_mr_path.is_file():
        fabric_mat = bpy.data.materials.new("ThorgrimCrimsonTabardMat")
        fabric_mat.use_nodes = True
        nodes = fabric_mat.node_tree.nodes
        links = fabric_mat.node_tree.links
        bsdf = nodes.get("Principled BSDF")
        tb_img = bpy.data.images.load(str(tabard_base_path), check_existing=True)
        tb_img.colorspace_settings.name = "sRGB"
        tmr_img = bpy.data.images.load(str(tabard_mr_path), check_existing=True)
        tmr_img.colorspace_settings.name = "Non-Color"
        tex_b = nodes.new("ShaderNodeTexImage")
        tex_b.image = tb_img
        tex_mr = nodes.new("ShaderNodeTexImage")
        tex_mr.image = tmr_img
        sep_mr = nodes.new("ShaderNodeSeparateColor")
        sep_mr.mode = "RGB"
        links.new(tex_mr.outputs["Color"], sep_mr.inputs["Color"])
        if bsdf:
            links.new(tex_b.outputs["Color"], bsdf.inputs["Base Color"])
            links.new(sep_mr.outputs["Green"], bsdf.inputs["Roughness"])
            links.new(sep_mr.outputs["Blue"], bsdf.inputs["Metallic"])
            links.new(tex_b.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = 0.06
            if "Specular IOR Level" in bsdf.inputs:
                bsdf.inputs["Specular IOR Level"].default_value = 0.35
    else:
        fabric_mat = _make_pbr_mat(
            "ThorgrimCrimsonTabardMat",
            "#7D2322",
            metallic=0.04,
            roughness=0.72,
            specular=0.25,
            emission_strength=0.05,
            noise_scale=28.0,
            bump_strength=0.14,
            color_var_hex="#5A1516",
        )
    # Keep atlas images loaded if present
    if base_path.is_file() and mr_path.is_file() and nrm_path.is_file():
        bpy.data.images.load(str(base_path), check_existing=True)

    return {
        "fabric": fabric_mat,
        "tabard_crimson": fabric_mat,
        "tabard_lining": _make_pbr_mat(
            "ThorgrimTabardLiningMat", "#4D1716", roughness=0.80, emission_strength=0.04,
        ),
        "iron_dark": _make_pbr_mat(
            "ThorgrimForgedIronMat",
            "#474149",
            metallic=0.88,
            roughness=0.38,
            specular=0.58,
            noise_scale=26.0,
            bump_strength=0.34,
            color_var_hex="#231F26",
        ),
        "bronze_rune": _make_pbr_mat(
            "ThorgrimRunicBronzeMat",
            "#D09842",
            metallic=0.90,
            roughness=0.28,
            specular=0.62,
            emission_strength=0.05,
            noise_scale=32.0,
            bump_strength=0.16,
            color_var_hex="#8A5C20",
        ),
        "rune_glow": _make_pbr_mat(
            "ThorgrimForgeGlowMat",
            "#FF9C2A",
            metallic=0.0,
            roughness=0.18,
            emission_hex="#FF7A14",
            emission_strength=6.5,
        ),
        "leather_dark": _make_pbr_mat(
            "ThorgrimDarkLeatherMat",
            "#4A2C1D",
            roughness=0.56,
            specular=0.35,
            noise_scale=22.0,
            bump_strength=0.24,
            color_var_hex="#2B170E",
        ),
        "leather_warm": _make_pbr_mat(
            "ThorgrimWarmLeatherMat",
            "#784428",
            roughness=0.50,
            specular=0.38,
            noise_scale=24.0,
            bump_strength=0.22,
            color_var_hex="#4C2815",
        ),
        "trousers": _make_pbr_mat(
            "ThorgrimTrousersMat",
            "#4C2A22",
            roughness=0.78,
            specular=0.22,
            noise_scale=24.0,
            bump_strength=0.18,
            color_var_hex="#321A14",
        ),
        "fur_mantle": _make_pbr_mat(
            "ThorgrimFurMantleMat",
            "#D8C8B0",
            roughness=0.90,
            specular=0.15,
            emission_strength=0.04,
            noise_scale=48.0,
            bump_strength=0.52,
            color_var_hex="#7A654F",
        ),
        "fur_lining": _make_pbr_mat(
            "ThorgrimFurLiningMat",
            "#6E5A46",
            roughness=0.92,
            specular=0.10,
        ),
        "hair_copper": _make_pbr_mat(
            "ThorgrimCopperHairMat",
            "#C84A18",
            metallic=0.06,
            roughness=0.40,
            specular=0.48,
            emission_strength=0.06,
            noise_scale=42.0,
            bump_strength=0.28,
            color_var_hex="#6E2009",
        ),
        "skin": _make_pbr_mat(
            "ThorgrimSkinMat",
            skin_hex,
            roughness=0.58,
            specular=0.32,
            emission_strength=0.04,
        ),
    }
