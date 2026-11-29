"""Materials backed by Selene's costume atlas."""
from __future__ import annotations

from pathlib import Path

import bpy

from app.engine.blender.layered_outfit.atlas_materials import hex_lin


def build_selene_outfit_materials(
    atlas_dir: Path,
    *,
    prefix: str,
    skin_hex: str,
) -> dict[str, bpy.types.Material]:
    """Build 2K atlas-backed PBR + anime cel-tuned materials for garments, trim, leather, gems, and skin."""
    base_path = atlas_dir / f"{prefix}_base.png"
    mr_path = atlas_dir / f"{prefix}_mr.png"
    nrm_path = atlas_dir / f"{prefix}_normal.png"

    base_img = bpy.data.images.load(str(base_path), check_existing=True)
    base_img.colorspace_settings.name = "sRGB"

    mr_img = bpy.data.images.load(str(mr_path), check_existing=True)
    mr_img.colorspace_settings.name = "Non-Color"

    nrm_img = bpy.data.images.load(str(nrm_path), check_existing=True)
    nrm_img.colorspace_settings.name = "Non-Color"

    # 1. Atlas-backed fabric material (subtle self-illumination keeps shadows rich plum/ivory)
    fabric_mat = bpy.data.materials.new("SeleneAtlasFabricMat")
    nodes = fabric_mat.node_tree.nodes
    links = fabric_mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")

    tex_base = nodes.new("ShaderNodeTexImage")
    tex_base.image = base_img

    tex_mr = nodes.new("ShaderNodeTexImage")
    tex_mr.image = mr_img

    sep_mr = nodes.new("ShaderNodeSeparateColor")
    sep_mr.mode = "RGB"
    links.new(tex_mr.outputs["Color"], sep_mr.inputs["Color"])

    tex_nrm = nodes.new("ShaderNodeTexImage")
    tex_nrm.image = nrm_img

    nrm_map = nodes.new("ShaderNodeNormalMap")
    nrm_map.space = "TANGENT"
    nrm_map.inputs["Strength"].default_value = 0.45
    links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])

    if bsdf:
        links.new(tex_base.outputs["Color"], bsdf.inputs["Base Color"])
        links.new(sep_mr.outputs["Green"], bsdf.inputs["Roughness"])
        links.new(sep_mr.outputs["Blue"], bsdf.inputs["Metallic"])
        links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])
        links.new(tex_base.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.12
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.28

    # 2. Gold metallic trim material
    gold_mat = bpy.data.materials.new("SeleneGoldTrimMat")
    g_bsdf = gold_mat.node_tree.nodes.get("Principled BSDF")
    if g_bsdf:
        g_rgba = hex_lin("#E6C885")
        g_bsdf.inputs["Base Color"].default_value = g_rgba
        g_bsdf.inputs["Metallic"].default_value = 0.88
        g_bsdf.inputs["Roughness"].default_value = 0.24
        g_bsdf.inputs["Emission Color"].default_value = g_rgba
        g_bsdf.inputs["Emission Strength"].default_value = 0.08

    # 3. Deep plum boot & belt leather material
    leather_mat = bpy.data.materials.new("SeleneLeatherMat")
    l_bsdf = leather_mat.node_tree.nodes.get("Principled BSDF")
    if l_bsdf:
        l_rgba = hex_lin("#3A284C")
        l_bsdf.inputs["Base Color"].default_value = l_rgba
        l_bsdf.inputs["Roughness"].default_value = 0.36
        if "Specular IOR Level" in l_bsdf.inputs:
            l_bsdf.inputs["Specular IOR Level"].default_value = 0.45
        l_bsdf.inputs["Emission Color"].default_value = l_rgba
        l_bsdf.inputs["Emission Strength"].default_value = 0.06

    # 4. Matte deep plum glove material
    glove_mat = bpy.data.materials.new("SeleneGloveMat")
    gl_bsdf = glove_mat.node_tree.nodes.get("Principled BSDF")
    if gl_bsdf:
        gl_rgba = hex_lin("#432E56")
        gl_bsdf.inputs["Base Color"].default_value = gl_rgba
        gl_bsdf.inputs["Roughness"].default_value = 0.68
        gl_bsdf.inputs["Emission Color"].default_value = gl_rgba
        gl_bsdf.inputs["Emission Strength"].default_value = 0.08

    # 5. Luminous cyan crystal gem material
    crystal_mat = bpy.data.materials.new("SeleneCyanCrystalMat")
    c_bsdf = crystal_mat.node_tree.nodes.get("Principled BSDF")
    if c_bsdf:
        c_bsdf.inputs["Base Color"].default_value = hex_lin("#5EE4FF")
        c_bsdf.inputs["Roughness"].default_value = 0.10
        c_bsdf.inputs["Emission Color"].default_value = hex_lin("#64E8FF")
        c_bsdf.inputs["Emission Strength"].default_value = 0.95

    # 6. Anime body skin matched to face shading brightness (Emission Strength = 0.30)
    skin_mat = bpy.data.materials.new("SeleneBodySkinMat")
    s_bsdf = skin_mat.node_tree.nodes.get("Principled BSDF")
    if s_bsdf:
        s_rgba = hex_lin(skin_hex)
        s_bsdf.inputs["Base Color"].default_value = s_rgba
        s_bsdf.inputs["Emission Color"].default_value = s_rgba
        s_bsdf.inputs["Emission Strength"].default_value = 0.30
        s_bsdf.inputs["Roughness"].default_value = 0.54
        if "Specular IOR Level" in s_bsdf.inputs:
            s_bsdf.inputs["Specular IOR Level"].default_value = 0.22

    # 7. Dedicated inner-lining materials for post-CLOTH Solidify (material_offset=1)
    lining_lav = bpy.data.materials.new("SeleneLiningLavenderMat")
    ll_bsdf = lining_lav.node_tree.nodes.get("Principled BSDF")
    if ll_bsdf:
        rgba = hex_lin("#DDD3F2")
        ll_bsdf.inputs["Base Color"].default_value = rgba
        ll_bsdf.inputs["Emission Color"].default_value = rgba
        ll_bsdf.inputs["Emission Strength"].default_value = 0.12
        ll_bsdf.inputs["Roughness"].default_value = 0.72

    lining_plum = bpy.data.materials.new("SeleneLiningPlumMat")
    lp_bsdf = lining_plum.node_tree.nodes.get("Principled BSDF")
    if lp_bsdf:
        lp_bsdf.inputs["Base Color"].default_value = hex_lin("#514068")
        lp_bsdf.inputs["Roughness"].default_value = 0.68

    return {
        "fabric": fabric_mat,
        "gold": gold_mat,
        "leather": leather_mat,
        "glove": glove_mat,
        "crystal": crystal_mat,
        "skin": skin_mat,
        "lining_lavender": lining_lav,
        "lining_plum": lining_plum,
    }
