"""Author portable relative shape keys and linear playback curves for simulated panels."""
from bpy_extras.anim_utils import action_get_channelbag_for_slot
from mathutils import Vector

from app.engine.cloth_modes import fit_cloth_modes
from app.engine.motion_timing import smoothstep


def keyframe_fabric_corrective(
    panel, name, start, end, *, axis, onset_m, falloff_m, offset_m, open_frames, close_frames,
):
    """Apply an authored fabric correction with spatial and temporal falloff."""
    if panel.data.shape_keys is None:
        panel.shape_key_add(name="Basis")
    key = panel.shape_key_add(name=name, from_mix=False)
    direction = Vector(axis).normalized()
    displacement = Vector(offset_m)
    for point, vertex in zip(key.data, panel.data.vertices, strict=True):
        point.co += displacement * smoothstep((vertex.co.dot(direction) - onset_m) / falloff_m)
    key.value = 0.0
    key.keyframe_insert(data_path="value", frame=1)
    open_at, fully_open = open_frames
    close_at, fully_closed = close_frames
    for offset, frame in enumerate(range(start, end + 1), 1):
        opening = smoothstep((offset - open_at) / (fully_open - open_at))
        closing = smoothstep((offset - close_at) / (fully_closed - close_at))
        key.value = opening * (1 - closing)
        key.keyframe_insert(data_path="value", frame=frame)
    key.value = 0.0


def write_cloth_modes(panel, frames, samples, tolerance_m=0.0005):
    mean, modes, curves, error = fit_cloth_modes(samples, tolerance_m)
    if panel.data.shape_keys is not None:
        panel.shape_key_clear()
    basis = panel.shape_key_add(name="Basis", from_mix=False)
    basis.data.foreach_set("co", mean.ravel())
    for index, (mode, curve) in enumerate(zip(modes, curves), 1):
        key = panel.shape_key_add(name=f"Cloth mode {index:02d}", from_mix=False)
        key.data.foreach_set("co", (mean + mode).ravel())
        key.slider_min = -1.0
        for frame, value in zip(frames, curve):
            key.value = float(value)
            key.keyframe_insert(data_path="value", frame=frame)
    keys = panel.data.shape_keys
    if modes:
        animation = keys.animation_data
        bag = action_get_channelbag_for_slot(animation.action, animation.action_slot)
        for curve in bag.fcurves:
            for point in curve.keyframe_points:
                point.interpolation = "LINEAR"
    panel["cloth_mode_max_error_mm"] = error * 1000
    panel["cloth_mode_count"] = len(modes)
