"""Shared studio scene setup, camera framing, and continuous motion evaluators for Blender jobs."""
from __future__ import annotations

import math
from pathlib import Path

import bpy
from mathutils import Vector

from ...motion_timing import smoothstep
from .rig import reset_pose, set_arm_pose, set_bone_deg, set_hand_gesture, set_leg_pose


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def configure_render_engine(scene: bpy.types.Scene, engine_mode: str = "cycles", samples: int = 20) -> str:
    """Configure Blender's render engine for fast EEVEE previews or high-quality Cycles renders."""
    available = [item.identifier for item in scene.render.bl_rna.properties["engine"].enum_items]
    if engine_mode == "eevee":
        for candidate in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
            if candidate in available:
                scene.render.engine = candidate
                eevee = getattr(scene, "eevee", None)
                if eevee is not None:
                    if hasattr(eevee, "taa_render_samples"):
                        eevee.taa_render_samples = max(4, min(samples * 2, 16))
                    if hasattr(eevee, "use_raytracing"):
                        eevee.use_raytracing = True
                return candidate
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 3
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 1
    return "CYCLES"


def setup_studio_scene(res_x: int, res_y: int, samples: int, floor_width: float = 10.0) -> bpy.types.Object:
    """Reset Blender to a clean 3-point Cycles studio with matte floor and camera."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure_render_engine(scene, "cycles", samples)
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    try:
        scene.view_settings.view_transform = "AgX"
    except (TypeError, ValueError):
        pass

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.11, 0.12, 0.15, 1.0)
        bg.inputs["Strength"].default_value = 0.45

    bpy.ops.mesh.primitive_plane_add(size=floor_width, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"
    floor.data.materials.append(make_clay_material("FloorMat", (0.16, 0.17, 0.20, 1.0)))

    def add_area(name: str, loc: tuple[float, float, float], target: tuple[float, float, float], energy: float, size: float, color: tuple[float, float, float]) -> None:
        data = bpy.data.lights.new(name, type="AREA")
        data.energy = energy
        data.size = size
        data.color = color
        obj = bpy.data.objects.new(name, data)
        bpy.context.collection.objects.link(obj)
        obj.location = loc
        obj.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

    add_area("KeyLight", (2.6, -2.6, 2.8), (0.0, 0.0, 0.9), 320.0, 1.4, (1.0, 0.96, 0.91))
    add_area("FillLight", (-2.8, -2.2, 1.6), (0.0, 0.0, 0.9), 65.0, 2.4, (0.82, 0.90, 1.0))
    add_area("RimLight", (-0.8, 2.8, 2.4), (0.0, 0.0, 1.0), 190.0, 1.5, (0.94, 0.97, 1.0))

    cam_data = bpy.data.cameras.new("StudioCam")
    cam_data.lens = 65.0
    cam_obj = bpy.data.objects.new("StudioCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj
    return cam_obj


def setup_showroom_studio(
    res_x: int = 840,
    res_y: int = 1024,
    samples: int = 24,
    render_engine: str = "cycles",
    *,
    lens: float = 75.0,
    floor_size: float = 48.0,
) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Reset Blender to a high-contrast showroom studio with gradient backdrop, reflective slate floor, and dual rim + spot lighting."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure_render_engine(scene, render_engine, samples)
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    try:
        scene.view_settings.view_transform = "AgX"
    except (TypeError, ValueError):
        pass
    scene.view_settings.exposure = 0.0

    # Vertical gradient dark-studio backdrop so silhouettes, hair, and light fabrics stand out cleanly.
    world = bpy.data.worlds.new("ShowroomWorld")
    scene.world = world
    nodes = world.node_tree.nodes
    links = world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.72
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.44
    ramp.color_ramp.elements[0].color = (0.048, 0.055, 0.088, 1.0)
    mid = ramp.color_ramp.elements.new(0.55)
    mid.color = (0.088, 0.098, 0.148, 1.0)
    ramp.color_ramp.elements[-1].position = 0.88
    ramp.color_ramp.elements[-1].color = (0.022, 0.026, 0.044, 1.0)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tex = nodes.new("ShaderNodeTexCoord")
    links.new(tex.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Satin dark-slate showroom floor with soft clearcoat reflection.
    bpy.ops.mesh.primitive_plane_add(size=floor_size, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"
    fmat = bpy.data.materials.new("ShowroomFloorMat")
    bsdf = fmat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.082, 0.090, 0.125, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.28
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.55
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.28
            bsdf.inputs["Coat Roughness"].default_value = 0.20
    floor.data.materials.append(fmat)

    def add_area(
        name: str,
        loc: tuple[float, float, float],
        tgt: tuple[float, float, float],
        energy: float,
        size: float,
        color: tuple[float, float, float],
    ) -> bpy.types.Object:
        ldata = bpy.data.lights.new(name, type="AREA")
        ldata.energy = energy
        ldata.size = size
        ldata.color = color
        lobj = bpy.data.objects.new(name, ldata)
        bpy.context.collection.objects.link(lobj)
        lobj.location = loc
        lobj.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        return lobj

    key_obj = add_area("KeyLight", (1.25, -2.35, 2.35), (0.0, 0.0, 1.12), 145.0, 1.45, (1.0, 0.97, 0.94))
    add_area("FillLight", (-2.30, -1.75, 1.55), (0.0, 0.0, 1.05), 55.0, 2.40, (0.84, 0.90, 1.0))
    add_area("RimLight_L", (1.65, 2.15, 2.15), (0.0, 0.0, 1.15), 185.0, 1.25, (0.93, 0.91, 1.0))
    add_area("RimLight_R", (-1.65, 2.15, 2.05), (0.0, 0.0, 1.10), 170.0, 1.25, (0.86, 0.96, 1.0))

    # Overhead showroom spot that follows travel in motion renders, creating a floor spotlight pool and subtle crown sheen.
    spot_data = bpy.data.lights.new("ShowroomSpot", type="SPOT")
    spot_data.energy = 115.0
    spot_data.spot_size = math.radians(52.0)
    spot_data.spot_blend = 0.85
    spot_data.shadow_soft_size = 0.45
    spot_data.color = (0.95, 0.96, 1.0)
    spot_obj = bpy.data.objects.new("ShowroomSpot", spot_data)
    bpy.context.collection.objects.link(spot_obj)
    spot_obj.location = (0.0, -0.25, 3.90)
    spot_obj.rotation_euler = (Vector((0.0, 0.0, 0.0)) - Vector(spot_obj.location)).to_track_quat("-Z", "Y").to_euler()

    cam_data = bpy.data.cameras.new("StudioCam")
    cam_data.lens = lens
    cam_obj = bpy.data.objects.new("StudioCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj
    return cam_obj, key_obj


def make_clay_material(name: str, base_color: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = base_color
        bsdf.inputs["Roughness"].default_value = 0.46
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.35
    return mat


def aim_camera(cam: bpy.types.Object, loc: tuple[float, float, float], target: tuple[float, float, float], lens: float = 65.0) -> None:
    cam.location = loc
    cam.data.lens = lens
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


def render_still(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def standard_view_presets(height_m: float) -> dict[str, tuple[tuple[float, float, float], tuple[float, float, float], float]]:
    mid_z = height_m * 0.51
    dist = height_m * 1.95
    return {
        "front": ((0.0, -dist, mid_z + 0.05), (0.0, 0.0, mid_z), 65.0),
        "three_quarter": ((dist * 0.62, -dist * 0.78, mid_z + 0.08), (0.0, 0.0, mid_z), 65.0),
        "side": ((dist, 0.0, mid_z + 0.04), (0.0, 0.0, mid_z), 65.0),
        "back": ((0.0, dist, mid_z + 0.05), (0.0, 0.0, mid_z), 65.0),
        "upper_detail": ((0.35, -1.15, height_m * 0.72), (0.05, 0.0, height_m * 0.72), 75.0),
    }


def eval_motion_clip_frame(rig: bpy.types.Object, clip: str, frame: int) -> None:
    """Evaluate a built-in continuous verification motion at 1-based frame index."""
    if clip == "upper_body":
        _eval_upper_body(rig, frame)
    elif clip == "hand_closeup":
        _eval_hand_closeup(rig, frame)
    elif clip == "walk":
        _eval_walk(rig, frame, total=60)
    else:
        raise ValueError(f"Unsupported motion clip: {clip}")


def motion_clip_frame_count(clip: str) -> int:
    return {"upper_body": 120, "hand_closeup": 84, "walk": 60}[clip]


def _eval_upper_body(rig: bpy.types.Object, frame: int) -> None:
    reset_pose(rig)
    r_sh = l_sh = 0.0
    r_raise = l_raise = -26.0
    r_fwd = l_fwd = 4.0
    r_roll = l_roll = 0.0
    r_elbow = l_elbow = 8.0
    r_twist = l_twist = 0.0
    r_curl = l_curl = 0.15
    r_splay = l_splay = 0.0
    r_thumb = l_thumb = 0.15

    if frame <= 20:
        t = smoothstep((frame - 1) / 19.0)
        r_raise = l_raise = _lerp(0.0, -26.0, t)
        r_elbow = l_elbow = _lerp(0.0, 8.0, t)
        r_curl = l_curl = _lerp(0.0, 0.15, t)
    elif frame <= 44:
        shrug = math.sin(((frame - 20) / 24.0) * math.pi)
        r_sh = l_sh = 20.0 * shrug
        r_raise = l_raise = -26.0 - 16.0 * shrug
    elif frame <= 76:
        t = smoothstep((frame - 44) / 20.0) if frame <= 64 else 1.0 - smoothstep((frame - 64) / 12.0) * 0.35
        r_sh, r_raise, r_fwd, r_roll = 8.0 * t, _lerp(-26.0, 14.0, t), _lerp(4.0, 48.0, t), -18.0 * t
        r_elbow, r_curl, r_thumb = _lerp(8.0, 96.0, t), _lerp(0.15, 0.85, t), _lerp(0.15, 0.80, t)
        l_sh, l_raise, l_fwd, l_roll = 16.0 * t, _lerp(-26.0, 56.0, t), _lerp(4.0, 22.0, t), -24.0 * t
        l_elbow, l_curl, l_splay = _lerp(8.0, 68.0, t), _lerp(0.15, -0.10, t), 0.7 * t
    else:
        t3 = 0.65
        t_in = smoothstep((frame - 76) / 16.0)
        wave = math.sin((frame - 76) / 44.0 * 2.0 * math.pi) * t_in
        grip = 0.5 - 0.5 * math.cos((frame - 76) / 22.0 * 2.0 * math.pi)
        r_sh = _lerp(8.0 * t3, 4.0, t_in)
        r_raise = _lerp(_lerp(-26.0, 14.0, t3), -8.0, t_in)
        r_fwd = _lerp(_lerp(4.0, 48.0, t3), 56.0, t_in)
        r_roll = _lerp(-18.0 * t3, 0.0, t_in)
        r_elbow = _lerp(_lerp(8.0, 96.0, t3), 62.0, t_in)
        r_twist = 72.0 * wave
        r_curl = _lerp(_lerp(0.15, 0.85, t3), _lerp(-0.12, 0.95, grip), t_in)
        r_splay = _lerp(0.0, _lerp(0.85, 0.0, grip), t_in)
        r_thumb = _lerp(_lerp(0.15, 0.80, t3), _lerp(0.0, 0.88, grip), t_in)

        l_sh = _lerp(16.0 * t3, 4.0, t_in)
        l_raise = _lerp(_lerp(-26.0, 56.0, t3), -8.0, t_in)
        l_fwd = _lerp(_lerp(4.0, 22.0, t3), 56.0, t_in)
        l_roll = _lerp(-24.0 * t3, 0.0, t_in)
        l_elbow = _lerp(_lerp(8.0, 68.0, t3), 62.0, t_in)
        l_twist = -72.0 * wave
        l_curl = _lerp(_lerp(0.15, -0.10, t3), _lerp(0.95, -0.12, grip), t_in)
        l_splay = _lerp(0.7 * t3, _lerp(0.0, 0.85, grip), t_in)
        l_thumb = _lerp(0.15, _lerp(0.88, 0.0, grip), t_in)

    set_arm_pose(rig, "R", shoulder_raise_deg=r_sh, arm_raise_deg=r_raise, arm_forward_deg=r_fwd, arm_roll_deg=r_roll, elbow_bend_deg=r_elbow, wrist_twist_deg=r_twist)
    set_hand_gesture(rig, "R", curl=r_curl, splay=r_splay, thumb_oppose=r_thumb)
    set_arm_pose(rig, "L", shoulder_raise_deg=l_sh, arm_raise_deg=l_raise, arm_forward_deg=l_fwd, arm_roll_deg=l_roll, elbow_bend_deg=l_elbow, wrist_twist_deg=l_twist)
    set_hand_gesture(rig, "L", curl=l_curl, splay=l_splay, thumb_oppose=l_thumb)
    bpy.context.view_layer.update()


def _eval_hand_closeup(rig: bpy.types.Object, frame: int) -> None:
    reset_pose(rig)
    t = (frame - 1) / 83.0
    grip = 0.5 - 0.5 * math.cos(t * 4.0 * math.pi)
    set_arm_pose(
        rig, "R",
        shoulder_raise_deg=2.0,
        arm_raise_deg=-10.0,
        arm_forward_deg=55.0,
        elbow_bend_deg=60.0,
        wrist_twist_deg=80.0 * math.sin(t * 2.0 * math.pi),
        wrist_flex_deg=20.0 * math.sin(t * 2.0 * math.pi + 0.8),
    )
    set_hand_gesture(rig, "R", curl=_lerp(-0.15, 0.95, grip), splay=_lerp(0.90, 0.0, grip), thumb_oppose=_lerp(0.0, 0.88, grip))
    set_arm_pose(rig, "L", arm_raise_deg=-26.0, elbow_bend_deg=8.0)
    bpy.context.view_layer.update()


def _eval_walk(rig: bpy.types.Object, frame: int, total: int = 60) -> None:
    reset_pose(rig)
    phase = (frame - 1) / (total / 2.0) * 2.0 * math.pi

    def leg_angles(ph: float) -> tuple[float, float, float, float]:
        s = math.sin(ph)
        hip_fwd = 23.0 * s + 1.0
        swing_flex = 0.5 + 0.5 * math.cos(ph - 0.25)
        knee_bend = 44.0 * (swing_flex ** 2.4) + 5.0
        ankle_pt = -14.0 * s + 5.0 * math.cos(ph + 0.5) + 3.0
        toe_bend = 24.0 * ((0.5 - 0.5 * s) ** 2.5)
        return hip_fwd, knee_bend, ankle_pt, toe_bend

    r_hip, r_knee, r_ankle, r_toe = leg_angles(phase)
    l_hip, l_knee, l_ankle, l_toe = leg_angles(phase + math.pi)
    s = math.sin(phase)

    rig.pose.bones["pelvis"].location = (0.0, 0.0, -0.022 * abs(s))
    set_bone_deg(rig, "pelvis", ry=6.0 * s)
    set_bone_deg(rig, "spine_02", ry=-8.0 * s, rx=3.0)
    set_bone_deg(rig, "head", ry=2.0 * s)
    set_leg_pose(rig, "R", hip_forward_deg=r_hip, knee_bend_deg=r_knee, ankle_point_deg=r_ankle, toe_bend_deg=r_toe)
    set_leg_pose(rig, "L", hip_forward_deg=l_hip, knee_bend_deg=l_knee, ankle_point_deg=l_ankle, toe_bend_deg=l_toe)
    set_arm_pose(rig, "R", arm_raise_deg=-24.0, arm_forward_deg=-20.0 * s, elbow_bend_deg=12.0 + max(0.0, -16.0 * s))
    set_hand_gesture(rig, "R", curl=0.22, thumb_oppose=0.2)
    set_arm_pose(rig, "L", arm_raise_deg=-24.0, arm_forward_deg=20.0 * s, elbow_bend_deg=12.0 + max(0.0, 16.0 * s))
    set_hand_gesture(rig, "L", curl=0.22, thumb_oppose=0.2)
    bpy.context.view_layer.update()
