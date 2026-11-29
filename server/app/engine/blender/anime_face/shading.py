"""Anime face base texture, facial SDF shadow threshold map, and key-light-driven cel shader.

Implements a directional SDF-assisted stylized 3D face shader:
- Clean skin base texture with soft anime cheek blush, subtle nose-tip warmth, and delicate lips.
- Dedicated 512x512 face SDF shadow map whose iso-contours trace stylized cheek + nose shadows.
- Blender shader node graph driven by the horizontal angle of KeyLight (auto-mirrored left/right)
  so face shadows stay sharp, warm, and illustration-clean from any camera or lighting angle.
"""
from __future__ import annotations

import math
from typing import Mapping

import bpy
import numpy as np


def hex_srgb(hex_str: str) -> np.ndarray:
    h = hex_str.lstrip("#")
    return np.array([int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], dtype=np.float32) / 255.0


def hex_linear_rgba(hex_str: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    c = hex_srgb(hex_str)
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return (float(lin[0]), float(lin[1]), float(lin[2]), alpha)


def make_cel_flat_material(
    name: str,
    hex_color: str,
    emission_mix: float = 0.72,
    roughness: float = 0.65,
    metallic: float = 0.0,
    specular: float = 0.08,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    rgba = hex_linear_rgba(hex_color)
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = specular
        bsdf.inputs["Emission Color"].default_value = rgba
        bsdf.inputs["Emission Strength"].default_value = emission_mix
    return mat


def generate_face_base_texture(params: Mapping[str, float | str], size: int = 1024) -> bpy.types.Image:
    """Paint clean anime skin base with soft blush, delicate lips, and subtle nose-tip tint."""
    img = bpy.data.images.new("AnimeFaceBaseTex", width=size, height=size, alpha=False)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    u = xx / (size - 1)  # 0 (-X, right) -> 1 (+X, left)
    v = yy / (size - 1)  # 0 bottom (chin) -> 1 top (forehead)

    skin = hex_srgb(str(params["skin_base_hex"]))
    shadow = hex_srgb(str(params["skin_shadow_hex"]))
    blush = hex_srgb(str(params["cheek_blush_hex"]))
    lip = hex_srgb(str(params["lip_hex"]))

    rgb = np.ones((size, size, 3), dtype=np.float32) * skin[None, None, :]

    # Soft bangs ambient shadow band across upper forehead (gives immediate anime depth)
    bangs_strength = float(params.get("bangs_shadow_strength", 0.28))
    if bangs_strength > 0.0:
        w_bangs = np.clip((v - 0.56) / 0.22, 0.0, 1.0) ** 1.4 * bangs_strength
        rgb = rgb * (1.0 - w_bangs[..., None]) + shadow * w_bangs[..., None]

    # Subtle rosy anime cheek blush below outer eyes (controllable via cheek_blush_strength)
    blush_strength = float(params.get("cheek_blush_strength", 0.16))
    if blush_strength > 0.0:
        du_cheek = np.abs(u - 0.5) - 0.22
        dv_cheek = v - 0.395
        w_cheek = np.exp(-((du_cheek / 0.135) ** 2) - ((dv_cheek / 0.056) ** 2)) * blush_strength
        rgb = rgb * (1.0 - w_cheek[..., None]) + blush * w_cheek[..., None]

    # Delicate anime nose definition: crisp subtle triangular shadow on one side + tiny tip highlight
    w_nose_sh = np.exp(-(((u - 0.484) / 0.012) ** 2) - (((v - 0.392) / 0.028) ** 2)) * 0.46
    rgb = rgb * (1.0 - w_nose_sh[..., None]) + shadow * w_nose_sh[..., None]
    w_nose_hl = np.exp(-(((u - 0.503) / 0.008) ** 2) - (((v - 0.388) / 0.015) ** 2)) * 0.24
    rgb = rgb * (1.0 - w_nose_hl[..., None]) + np.array([1.0, 0.98, 0.96], dtype=np.float32) * w_nose_hl[..., None]

    # Delicate anime closed/smiling mouth line around v ~ 0.256 (matches mz = -0.525)
    mouth_w = 0.056 * float(params.get("mouth_width_scale", 0.92))
    smile = float(params.get("mouth_smile", 0.18))
    du_lip = (u - 0.5) / mouth_w
    # Gentle parabolic smile curve (corners lift slightly when smile > 0)
    mouth_z = -0.525 * (1 + (float(params.get("chin_length_scale", 1.0)) - 1) * 0.525 ** 1.5)
    v_mouth_curve = 0.5 + mouth_z / 2.15 + 0.0085 * smile * np.clip(du_lip ** 2, 0.0, 1.4)

    # Soft translucent lower-lip rosy sheen (subtle, no heavy painted lipstick)
    dv_lower = (v - (v_mouth_curve - 0.008)) / 0.011
    w_lip = np.exp(-((du_lip / 0.84) ** 2) - (dv_lower ** 2)) * 0.53
    rgb = rgb * (1.0 - w_lip[..., None]) + lip * w_lip[..., None]

    # Crisp thin anime mouth line with gentle break/fade at center-bottom and tapered corners
    line_mask = np.exp(-((du_lip / 1.02) ** 6))
    dv_line = (v - v_mouth_curve) / 0.0024
    w_line = line_mask * np.exp(-(dv_line ** 2)) * 0.78
    lip_line_col = lip * 0.50
    rgb = rgb * (1.0 - w_line[..., None]) + lip_line_col * w_line[..., None]

    rgba = np.ones((size, size, 4), dtype=np.float32)
    rgba[..., :3] = np.clip(rgb, 0.0, 1.0)
    img.pixels.foreach_set(rgba.ravel())
    img.pack()
    return img


def generate_face_sdf_shadow_map(size: int = 512) -> bpy.types.Image:
    """Generate a directional face SDF shadow threshold map (for light on +X side).

    Pixel value T(u, v) in [0, 1] is the normalized light azimuth angle (0 = front, 1 = back)
    at which pixel (u, v) enters shadow when the key light is on the +X (anatomical left) side.
    For lights on -X (anatomical right), the shader mirrors u -> 1 - u automatically.
    """
    img = bpy.data.images.new("AnimeFaceSDFMap", width=size, height=size, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    u = xx / (size - 1)  # 0 = character right (-X), 1 = character left (+X)
    v = yy / (size - 1)  # 0 = chin, 1 = forehead

    # Base horizontal sweep across face: -X side (u < 0.5) enters shadow first as light moves to +X
    # At front light (angle ~ 0.05), almost everything has threshold > 0.12 -> cleanly lit.
    # At 45 deg side light (angle ~ 0.30), far cheek & temple enter shadow cleanly.
    # At 75 deg side light (angle ~ 0.50), shadow reaches nose bridge & lit cheekbone edge.
    t_base = 0.08 + 0.84 * np.clip((u - 0.12) / 0.76, 0.0, 1.0)

    # Stylized cheek curve: keeps lower-inner cheek brighter a bit longer (classic anime curve)
    cheek_curve = 0.11 * np.exp(-(((v - 0.42) / 0.22) ** 2)) * np.exp(-(((u - 0.38) / 0.20) ** 2))
    # Nose bridge shadow ridge: casts a crisp small triangular nose shadow on the far (-X) side of nose
    nose_shadow = -0.18 * np.exp(-(((u - 0.465) / 0.036) ** 2) - (((v - 0.435) / 0.075) ** 2))
    # Chin underside enters shadow slightly earlier for clean jaw definition
    chin_shadow = -0.10 * np.clip((0.18 - v) / 0.14, 0.0, 1.0)
    # Eye socket upper brow ridge keeps eyes bright & readable until steep side lighting
    eye_bright = 0.10 * np.exp(-(((np.abs(u - 0.5) - 0.165) / 0.085) ** 2) - (((v - 0.49) / 0.065) ** 2))

    sdf = np.clip(t_base + cheek_curve + nose_shadow + chin_shadow + eye_bright, 0.02, 0.98)

    rgba = np.ones((size, size, 4), dtype=np.float32)
    rgba[..., 0] = sdf
    rgba[..., 1] = sdf
    rgba[..., 2] = sdf
    img.pixels.foreach_set(rgba.ravel())
    img.pack()
    return img


def build_anime_face_material(
    params: Mapping[str, float | str],
    key_light_obj: bpy.types.Object | None = None,
    head_frame: bpy.types.Object | None = None,
) -> bpy.types.Material:
    """Create the anime skin shader driven by face base texture + key-light-tracked SDF shadow map."""
    mat = bpy.data.materials.new("AnimeFaceCelMat")
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")

    base_tex = nodes.new("ShaderNodeTexImage")
    base_tex.image = generate_face_base_texture(params)

    sdf_tex = nodes.new("ShaderNodeTexImage")
    sdf_tex.image = generate_face_sdf_shadow_map()
    sdf_tex.extension = "EXTEND"

    def scalar(op: str, a, b=None):
        n = nodes.new("ShaderNodeMath")
        n.operation = op
        if isinstance(a, bpy.types.NodeSocket):
            links.new(a, n.inputs[0])
        else:
            n.inputs[0].default_value = a
        if b is not None:
            if isinstance(b, bpy.types.NodeSocket):
                links.new(b, n.inputs[1])
            else:
                n.inputs[1].default_value = b
        return n.outputs[0]

    def vec_op(op: str, a, b=None):
        n = nodes.new("ShaderNodeVectorMath")
        n.operation = op
        if isinstance(a, bpy.types.NodeSocket):
            links.new(a, n.inputs[0])
        else:
            n.inputs[0].default_value = a
        if b is not None:
            if isinstance(b, bpy.types.NodeSocket):
                links.new(b, n.inputs[1])
            else:
                n.inputs[1].default_value = b
        return n.outputs["Value" if op == "DOT_PRODUCT" else "Vector"]

    # Track key light world position via Blender driver (fallback: front -Y)
    if key_light_obj is not None:
        key_pos = nodes.new("ShaderNodeCombineXYZ")
        key_pos.label = "KeyLightPos"
        for axis, sock in zip("XYZ", key_pos.inputs):
            drv = sock.driver_add("default_value").driver
            drv.type = "AVERAGE"
            var = drv.variables.new()
            var.type = "TRANSFORMS"
            var.targets[0].id = key_light_obj
            var.targets[0].transform_type = f"LOC_{axis}"
            var.targets[0].transform_space = "WORLD_SPACE"
        surf_pos = nodes.new("ShaderNodeNewGeometry").outputs["Position"]
        world_dir = vec_op("SUBTRACT", key_pos.outputs[0], surf_pos)
    else:
        world_dir = (0.0, -1.0, 0.0)

    # A skinned mesh keeps its object axes fixed, so use the rigid skull frame when available.
    if head_frame is None:
        local_dir = nodes.new("ShaderNodeVectorTransform")
        local_dir.vector_type = "VECTOR"
        local_dir.convert_from = "WORLD"
        local_dir.convert_to = "OBJECT"
    else:
        local_dir = nodes.new("ShaderNodeVectorRotate")
        local_dir.rotation_type = "EULER_XYZ"
        local_dir.invert = True
        for i, axis in enumerate("XYZ"):
            driver = local_dir.inputs["Rotation"].driver_add("default_value", i).driver
            driver.type = "AVERAGE"
            variable = driver.variables.new()
            variable.type = "TRANSFORMS"
            target = variable.targets[0]
            target.id = head_frame
            target.transform_space = "WORLD_SPACE"
            target.transform_type = f"ROT_{axis}"
            target.rotation_mode = "XYZ"
    if isinstance(world_dir, bpy.types.NodeSocket):
        links.new(world_dir, local_dir.inputs["Vector"])
    else:
        local_dir.inputs["Vector"].default_value = world_dir

    horiz = vec_op("MULTIPLY", local_dir.outputs[0], (1.0, 1.0, 0.0))
    horiz_n = vec_op("NORMALIZE", horiz)
    facing = vec_op("DOT_PRODUCT", horiz_n, (0.0, -1.0, 0.0))
    # Normalized angle: 0.0 at front (0 deg), 0.5 at side (90 deg), 1.0 at back (180 deg)
    angle_norm = scalar("MULTIPLY", scalar("ARCCOSINE", facing), 1.0 / math.pi)

    sep_h = nodes.new("ShaderNodeSeparateXYZ")
    links.new(horiz_n, sep_h.inputs["Vector"])
    is_left_light = scalar("LESS_THAN", sep_h.outputs["X"], 0.0)

    # Mirror UV.x when light is on -X side
    uv_node = nodes.new("ShaderNodeTexCoord")
    sep_uv = nodes.new("ShaderNodeSeparateXYZ")
    links.new(uv_node.outputs["UV"], sep_uv.inputs["Vector"])
    mirrored_u = scalar("SUBTRACT", 1.0, sep_uv.outputs["X"])

    # Mix u and mirrored_u by is_left_light
    u_sel = scalar("ADD", scalar("MULTIPLY", sep_uv.outputs["X"], scalar("SUBTRACT", 1.0, is_left_light)), scalar("MULTIPLY", mirrored_u, is_left_light))
    sdf_uv = nodes.new("ShaderNodeCombineXYZ")
    links.new(u_sel, sdf_uv.inputs["X"])
    links.new(sep_uv.outputs["Y"], sdf_uv.inputs["Y"])
    links.new(sdf_uv.outputs[0], sdf_tex.inputs["Vector"])

    # Compare light angle vs SDF threshold with smooth cel transition
    soft = max(0.005, float(params.get("sdf_shadow_softness", 0.045)))
    strength = float(params.get("sdf_shadow_strength", 0.82))
    diff = scalar("SUBTRACT", angle_norm, sdf_tex.outputs["Color"])

    ramp = nodes.new("ShaderNodeMapRange")
    ramp.clamp = True
    ramp.interpolation_type = "SMOOTHSTEP"
    links.new(diff, ramp.inputs["Value"])
    ramp.inputs["From Min"].default_value = -soft * 0.5
    ramp.inputs["From Max"].default_value = soft * 0.5
    ramp.inputs["To Min"].default_value = 0.0
    ramp.inputs["To Max"].default_value = strength

    # Blend lit skin texture cleanly toward warm cel shadow color.
    # Note: In Blender 4+/5+, ShaderNodeMix(data_type='RGBA') exposes Color sockets at inputs[6]/inputs[7] and outputs[2].
    mix_shadow = nodes.new("ShaderNodeMix")
    mix_shadow.data_type = "RGBA"
    mix_shadow.blend_type = "MIX"
    links.new(ramp.outputs["Result"], mix_shadow.inputs[0])
    links.new(base_tex.outputs["Color"], mix_shadow.inputs[6])
    mix_shadow.inputs[7].default_value = hex_linear_rgba(str(params["skin_shadow_hex"]))

    # Optional crisp grazing-angle anime silhouette contour via Layer Weight (zero Z-fighting or cavity bleed)
    final_color_socket = mix_shadow.outputs[2]
    outline_mm = float(params.get("face_outline_mm", 0.45))
    if outline_mm > 0.0:
        lw = nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.22
        edge_ramp = nodes.new("ShaderNodeMapRange")
        edge_ramp.clamp = True
        edge_ramp.interpolation_type = "SMOOTHSTEP"
        # Thin crisp warm-rose contour only at grazing silhouette angles (Facing ~ 0.84..0.94)
        edge_start = max(0.74, 0.90 - 0.10 * min(1.5, outline_mm))
        edge_ramp.inputs["From Min"].default_value = edge_start
        edge_ramp.inputs["From Max"].default_value = min(0.98, edge_start + 0.07)
        edge_ramp.inputs["To Min"].default_value = 0.0
        edge_ramp.inputs["To Max"].default_value = 0.62
        links.new(lw.outputs["Facing"], edge_ramp.inputs["Value"])

        mix_outline = nodes.new("ShaderNodeMix")
        mix_outline.data_type = "RGBA"
        mix_outline.blend_type = "MIX"
        links.new(edge_ramp.outputs["Result"], mix_outline.inputs[0])
        links.new(mix_shadow.outputs[2], mix_outline.inputs[6])
        mix_outline.inputs[7].default_value = hex_linear_rgba("#9E6862")
        final_color_socket = mix_outline.outputs[2]

    # Stylized 3D anime PBR + warm subsurface scattering:
    # Lets real soft shadows from bangs, nose, and eyelids sculpt the face while keeping skin warm & luminous.
    out_node = next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
    if bsdf and out_node:
        links.new(final_color_socket, bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.62
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.18
        if "Subsurface Weight" in bsdf.inputs:
            bsdf.inputs["Subsurface Weight"].default_value = 0.35
        if "Subsurface Scale" in bsdf.inputs:
            bsdf.inputs["Subsurface Scale"].default_value = 0.008
        if "Subsurface Radius" in bsdf.inputs:
            bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.38, 0.26)
        # Subtle warm ambient emission lift so shadow areas stay rosy-peach instead of dark grey
        links.new(final_color_socket, bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.18
        links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])
    return mat
