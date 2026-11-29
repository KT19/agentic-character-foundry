"""Filter baked hair rotation in quiet clips."""
import math

import bpy
import numpy as np
from mathutils import Quaternion


def smooth_baked_rotations(rig, bones, start: int, end: int, *, sigma_frames: float) -> None:
    """Apply a centered Gaussian using the simulated poses before and after the clip."""
    if sigma_frames <= 0:
        raise ValueError("The filter width must be positive.")
    if end - start < 2 or not bones:
        return

    radius = math.ceil(3 * sigma_frames)
    offsets = np.arange(-radius, radius + 1)
    weights = np.exp(-0.5 * (offsets / sigma_frames) ** 2)
    weights /= weights.sum()
    scene = bpy.context.scene
    current = scene.frame_current
    pose_bones = [rig.pose.bones[name] for name in bones]
    first = max(scene.frame_start, start - radius)
    last = min(scene.frame_end, end + radius)
    try:
        poses = []
        for frame in range(first, last + 1):
            scene.frame_set(frame)
            poses.append([tuple(bone.rotation_quaternion) for bone in pose_bones])
        rotations = np.asarray(poses)

        for frame in range(start, end + 1):
            index = frame - first
            center = rotations[index]
            window = rotations[np.clip(index + offsets, 0, len(rotations) - 1)]
            # q and -q represent the same rotation. Align each sample before averaging.
            dots = np.einsum("kbi,bi->kb", window, center)
            signed_weights = np.where(dots < 0, -weights[:, None], weights[:, None])
            averaged = np.einsum("kb,kbi->bi", signed_weights, window)
            for bone, filtered in zip(pose_bones, averaged, strict=True):
                bone.rotation_quaternion = Quaternion(filtered).normalized()
                bone.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    finally:
        scene.frame_set(current)
