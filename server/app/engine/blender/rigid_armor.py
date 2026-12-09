"""Character-agnostic rigid armor hinge solver with partial limb follow and BVH contact release.

Mounts rigid plate assemblies (pauldrons, hip tassets, etc.) onto a torso/pelvis hinge pivot,
blends in a bounded fraction of a driver limb bone's rotation, and pushes the rigid plate
outward along its hinge release axis whenever its evaluated shell overlaps underlying armor
or limb blockers. Results are baked as standard quaternion keyframes (fully GLB-compatible).
"""
from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass

import bpy
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

from .secondary_attachments import bounded_travel, local_acceleration


@dataclass(frozen=True)
class RigidArmorHinge:
    """Declarative hinge mount for a rigid armor plate group."""

    mount: bpy.types.Object
    meshes: tuple[bpy.types.Object, ...]
    parent_bone: str
    driver_bone: str | None
    follow_ratio: float
    driver_limit_deg: float
    release_axis_local: Vector
    max_release_deg: float
    blockers: tuple[bpy.types.Object, ...]
    release_speed_deg_s: float | None = None
    inertia_length_m: float | None = None
    damping_ratio: float = 0.58


def make_rigid_armor_hinge(
    name: str,
    pieces: Sequence[bpy.types.Object],
    rig: bpy.types.Object,
    pivot: Vector,
    *,
    parent_bone: str,
    release_axis_world: Vector,
    blockers: Sequence[bpy.types.Object],
    driver_bone: str | None = None,
    follow_ratio: float = 0.35,
    driver_limit_deg: float = 28.0,
    max_release_deg: float = 42.0,
    release_speed_deg_s: float | None = None,
    inertia_length_m: float | None = None,
    damping_ratio: float = 0.58,
) -> RigidArmorHinge:
    """Attach rigid armor meshes to a bone-parented hinge mount while preserving their rest pose."""
    if release_speed_deg_s is not None and (release_speed_deg_s <= 0 or driver_bone is not None):
        raise ValueError("A release speed requires a positive rate and a single-axis hinge.")
    if inertia_length_m is not None and inertia_length_m <= 0:
        raise ValueError("inertia_length_m must be positive when enabled.")
    if not pieces:
        raise ValueError(f"RigidArmorHinge '{name}' requires at least one mesh.")
    if release_axis_world.length < 1e-6:
        raise ValueError(f"RigidArmorHinge '{name}' requires a nonzero release axis.")
    if not 0.0 <= follow_ratio <= 1.0:
        raise ValueError("follow_ratio must be in [0, 1].")

    bpy.context.view_layer.update()
    worlds = [piece.matrix_world.copy() for piece in pieces]

    mount = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(mount)
    mount["assembly_attachment"] = True
    mount["rigid_armor_hinge"] = True
    mount.rotation_mode = "QUATERNION"
    mount.parent = rig
    mount.parent_type = "BONE"
    mount.parent_bone = parent_bone
    bpy.context.view_layer.update()
    mount.matrix_world = Matrix.Translation(pivot)
    bpy.context.view_layer.update()

    for piece, world in zip(pieces, worlds, strict=True):
        for mod in list(piece.modifiers):
            if mod.type in {"ARMATURE", "CLOTH"}:
                piece.modifiers.remove(mod)
        piece.vertex_groups.clear()
        piece.parent = mount
        piece.matrix_parent_inverse = Matrix.Identity(4)
        piece.matrix_world = world

    mount_rot_inv = mount.matrix_world.to_3x3().normalized().inverted()
    release_axis_local = (mount_rot_inv @ release_axis_world.normalized()).normalized()

    return RigidArmorHinge(
        mount=mount,
        meshes=tuple(pieces),
        parent_bone=parent_bone,
        driver_bone=driver_bone,
        follow_ratio=follow_ratio,
        driver_limit_deg=driver_limit_deg,
        release_axis_local=release_axis_local,
        max_release_deg=max_release_deg,
        blockers=tuple(blockers),
        release_speed_deg_s=release_speed_deg_s,
        inertia_length_m=inertia_length_m,
        damping_ratio=damping_ratio,
    )


def _hinge_shell(hinge: RigidArmorHinge) -> tuple[list[Vector], list[tuple[int, ...]]]:
    """Build mount-local triangle/polygon soup for fast BVH overlap queries."""
    verts: list[Vector] = []
    faces: list[tuple[int, ...]] = []
    graph = bpy.context.evaluated_depsgraph_get()
    to_mount = hinge.mount.matrix_world.inverted()
    for source in hinge.meshes:
        part = source.evaluated_get(graph)
        offset = len(verts)
        mat = to_mount @ part.matrix_world
        verts.extend(mat @ v.co for v in part.data.vertices)
        faces.extend(tuple(offset + i for i in p.vertices) for p in part.data.polygons)
    return verts, faces


def _clamped_relative_rotation(
    rest_rel: Quaternion,
    cur_rel: Quaternion,
    ratio: float,
    limit_deg: float,
) -> Quaternion:
    """Return a fraction of the driver bone's delta rotation, clamped to limit_deg."""
    delta = rest_rel.inverted() @ cur_rel
    if delta.w < 0.0:
        delta = -delta
    axis, angle = delta.to_axis_angle()
    if angle < 1e-6 or axis.length < 1e-6:
        return Quaternion((1.0, 0.0, 0.0, 0.0))
    scaled = min(math.radians(limit_deg), angle * ratio)
    return Quaternion(axis.normalized(), scaled)


def _contact_release(
    axis: Vector,
    vertices: list[Vector],
    faces: list[tuple[int, ...]],
    targets: list[tuple[Matrix, BVHTree]],
    limit_rad: float,
    *,
    samples: int,
    margin_rad: float,
) -> float:
    """Find the first sampled clearance along the hinge axis, bounded by available travel."""
    def overlaps(angle: float) -> bool:
        rotation = Quaternion(axis, angle).to_matrix().to_4x4()
        for transform, tree in targets:
            matrix = transform @ rotation
            if BVHTree.FromPolygons([matrix @ vertex for vertex in vertices], faces).overlap(tree):
                return True
        return False

    if limit_rad <= 0 or not overlaps(0):
        return 0.0
    low = 0.0
    for step in range(1, samples + 1):
        high = limit_rad * (step / samples)
        if not overlaps(high):
            break
        low = high
    else:
        return limit_rad
    for _ in range(5):
        middle = (low + high) / 2
        if overlaps(middle):
            low = middle
        else:
            high = middle
    return min(limit_rad, high + margin_rad)


def bake_rigid_armor_hinges(
    rig: bpy.types.Object,
    hinges: Sequence[RigidArmorHinge],
    *,
    rest_frame: int = 12,
    smooth_passes: int = 1,
) -> None:
    """Solve partial limb-following + BVH contact push-out across the timeline and keyframe mounts."""
    if not hinges:
        return

    scene = bpy.context.scene
    frames = range(scene.frame_start, scene.frame_end + 1)
    original_frame = scene.frame_current

    try:
        # Capture neutral rest orientations and driver-to-parent rest relations at rest_frame
        scene.frame_set(rest_frame)
        bpy.context.view_layer.update()

        neutrals: list[Quaternion] = [h.mount.rotation_quaternion.copy() for h in hinges]
        shells = [_hinge_shell(h) for h in hinges]
        rest_driver_rels: list[Quaternion | None] = []
        for h in hinges:
            h.mount["assembly_neutral_rotation"] = list(h.mount.rotation_quaternion)
            if h.driver_bone is not None and h.follow_ratio > 0.0:
                p_mat = rig.pose.bones[h.parent_bone].matrix.to_3x3().normalized()
                d_mat = rig.pose.bones[h.driver_bone].matrix.to_3x3().normalized()
                rest_driver_rels.append((p_mat.inverted() @ d_mat).to_quaternion())
            else:
                rest_driver_rels.append(None)

        all_blockers = {b for h in hinges for b in h.blockers}
        solved: list[list[Quaternion]] = [[] for _ in hinges]

        # Optional one-way outward damped pendulum inertia around release_axis_local
        dt = scene.render.fps_base / scene.render.fps
        gravity = Vector(scene.gravity) if scene.use_gravity else Vector((0.0, 0.0, -9.81))
        inertial_traces: list[list[float]] = [[0.0] * len(frames) for _ in hinges]
        if any(h.inertia_length_m is not None for h in hinges):
            levers: list[Vector | None] = []
            for h in hinges:
                if h.inertia_length_m is not None:
                    m_inv = h.mount.matrix_world.to_3x3().normalized().inverted()
                    levers.append(m_inv @ Vector((0.0, 0.0, -h.inertia_length_m)))
                else:
                    levers.append(None)
            pose_tracks: list[list[Matrix]] = [[] for _ in hinges]
            for frame in frames:
                scene.frame_set(frame)
                bpy.context.view_layer.update()
                for idx, h in enumerate(hinges):
                    if levers[idx] is not None:
                        pose_tracks[idx].append(h.mount.matrix_world.copy())
            for idx, (h, lever) in enumerate(zip(hinges, levers, strict=True)):
                if lever is None or h.inertia_length_m is None:
                    continue
                accs = local_acceleration(pose_tracks[idx], lever, dt, gravity)
                drives = [(lever.cross(a) / max(1e-6, lever.length_squared)).dot(h.release_axis_local) for a in accs]
                rate = math.sqrt((gravity.length or 9.81) / h.inertia_length_m)
                drag = 2.0 * h.damping_ratio * rate
                n_sub = max(4, math.ceil(dt * (rate + drag) / 0.18))
                sub_dt = dt / n_sub
                pos_ang = vel_ang = 0.0
                raw: list[float] = [0.0]
                for a0, a1 in zip(drives, drives[1:]):
                    for s_i in range(n_sub):
                        drv = a0 + (a1 - a0) * ((s_i + 0.5) / n_sub)
                        vel_ang += (drv - drag * vel_ang - (rate ** 2) * pos_ang) * sub_dt
                        pos_ang += vel_ang * sub_dt
                        # Inelastic body-rest stop: plates/aprons cannot swing inward through the body and rebound out
                        if pos_ang < 0.0:
                            pos_ang = 0.0
                            if vel_ang < 0.0:
                                vel_ang = 0.0
                    raw.append(pos_ang)
                lim = math.radians(min(h.max_release_deg, 24.0))
                inertial_traces[idx] = [bounded_travel(val, 0.0, lim) for val in raw]

        for f_idx, frame in enumerate(frames):
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            graph = bpy.context.evaluated_depsgraph_get()
            trees = {obj: BVHTree.FromObject(obj, graph) for obj in all_blockers}
            to_blocker = {obj: obj.evaluated_get(graph).matrix_world.inverted() for obj in all_blockers}

            for idx, (h, neutral, (verts, faces), rest_rel) in enumerate(
                zip(hinges, neutrals, shells, rest_driver_rels, strict=True),
            ):
                # 1. Partial limb-follow rotation + optional one-way outward pendulum inertia
                follow_q = Quaternion((1.0, 0.0, 0.0, 0.0))
                if h.driver_bone is not None and rest_rel is not None:
                    p_mat = rig.pose.bones[h.parent_bone].matrix.to_3x3().normalized()
                    d_mat = rig.pose.bones[h.driver_bone].matrix.to_3x3().normalized()
                    cur_rel = (p_mat.inverted() @ d_mat).to_quaternion()
                    follow_q = _clamped_relative_rotation(rest_rel, cur_rel, h.follow_ratio, h.driver_limit_deg)

                inertia_q = Quaternion(h.release_axis_local, inertial_traces[idx][f_idx])
                h.mount.rotation_quaternion = (neutral @ follow_q @ inertia_q).normalized()
                bpy.context.view_layer.update()

                # 2. BVH contact push-out along outward hinge release axis
                if h.blockers and h.max_release_deg > 0.0:
                    base_world = h.mount.matrix_world.copy()
                    targets = [(to_blocker[b] @ base_world, trees[b]) for b in h.blockers]

                    release = _contact_release(
                        h.release_axis_local, verts, faces, targets,
                        math.radians(h.max_release_deg), samples=8, margin_rad=math.radians(1.5),
                    )
                    if release:
                        h.mount.rotation_quaternion = (
                            h.mount.rotation_quaternion @ Quaternion(h.release_axis_local, release)
                        ).normalized()

                q_final = h.mount.rotation_quaternion.copy()
                if solved[idx] and solved[idx][-1].dot(q_final) < 0.0:
                    q_final = -q_final
                solved[idx].append(q_final)

        # Scope rate-limiting envelopes within each motion clip so inter-clip reset transitions
        # never leak anticipatory opening backward into the end of a preceding clip.
        raw_clips = json.loads(rig.get("assembly_clips", "{}")) if "assembly_clips" in rig else {}
        f_start = scene.frame_start
        clip_spans: list[tuple[int, int]] = [
            (max(0, int(c["start"]) - f_start), min(len(frames) - 1, int(c["end"]) - f_start))
            for c in raw_clips.values()
            if isinstance(c, dict) and "start" in c and "end" in c
        ]
        if not clip_spans:
            clip_spans = [(0, len(frames) - 1)]

        def _apply_release_envelope() -> None:
            for idx, hinge in enumerate(hinges):
                if hinge.release_speed_deg_s is None:
                    continue
                neutral = neutrals[idx]
                angles = [neutral.rotation_difference(q).angle for q in solved[idx]]
                step = math.radians(hinge.release_speed_deg_s) * dt
                for s0, s1 in clip_spans:
                    for i in range(s0 + 1, s1 + 1):
                        angles[i] = max(angles[i], angles[i - 1] - step)
                    for i in range(s1 - 1, s0 - 1, -1):
                        angles[i] = max(angles[i], angles[i + 1] - step)
                solved[idx] = [
                    (neutral @ Quaternion(hinge.release_axis_local, angle)).normalized()
                    for angle in angles
                ]

        # Capture Step-1 minimum required clearance angles for single-axis hinges so smoothing
        # never pulls a peak contact frame back into its underlying limb blocker.
        min_req_angles: list[list[float] | None] = [
            [neutrals[idx].rotation_difference(q).angle for q in solved[idx]]
            if hinge.driver_bone is None else None
            for idx, hinge in enumerate(hinges)
        ]

        # A single-axis plate opens smoothly before contact and settles gradually afterwards.
        _apply_release_envelope()

        # 3. Optional 3-frame Gaussian quaternion smoothing (clamped above min_req_angles),
        #    followed by rate-limited BVH verification so post-push adjustments never cause 1-frame pops.
        for _ in range(smooth_passes):
            for idx, hinge in enumerate(hinges):
                track = solved[idx]
                smoothed: list[Quaternion] = []
                n = len(track)
                req = min_req_angles[idx]
                neutral = neutrals[idx]
                for i in range(n):
                    q_prev = track[max(0, i - 1)]
                    q_cur = track[i]
                    q_next = track[min(n - 1, i + 1)]
                    q_avg = q_cur.slerp(q_prev.slerp(q_next, 0.5), 0.35).normalized()
                    if req is not None:
                        ang = max(req[i], neutral.rotation_difference(q_avg).angle)
                        q_avg = (neutral @ Quaternion(hinge.release_axis_local, ang)).normalized()
                    if smoothed and smoothed[-1].dot(q_avg) < 0.0:
                        q_avg = -q_avg
                    smoothed.append(q_avg)
                solved[idx] = smoothed

        if all_blockers:
            for pass_idx in range(3):
                pushed_any = False
                for f_idx, frame in enumerate(frames):
                    scene.frame_set(frame)
                    for h, q_track in zip(hinges, solved, strict=True):
                        h.mount.rotation_quaternion = q_track[f_idx]
                    bpy.context.view_layer.update()
                    graph = bpy.context.evaluated_depsgraph_get()
                    trees = {obj: BVHTree.FromObject(obj, graph) for obj in all_blockers}
                    to_blocker = {obj: obj.evaluated_get(graph).matrix_world.inverted() for obj in all_blockers}
                    for idx, (h, (verts, faces)) in enumerate(zip(hinges, shells, strict=True)):
                        if not h.blockers or h.max_release_deg <= 0.0:
                            continue
                        base_world = h.mount.matrix_world.copy()
                        targets = [(to_blocker[b] @ base_world, trees[b]) for b in h.blockers]

                        current_angle = neutrals[idx].rotation_difference(solved[idx][f_idx]).angle
                        remaining = math.radians(h.max_release_deg) - current_angle
                        push = _contact_release(
                            h.release_axis_local, verts, faces, targets,
                            remaining, samples=12, margin_rad=math.radians(1.8),
                        )
                        if push:
                            solved[idx][f_idx] = (
                                solved[idx][f_idx] @ Quaternion(h.release_axis_local, push)
                            ).normalized()
                            pushed_any = True
                if not pushed_any:
                    break
                if pass_idx < 2:
                    _apply_release_envelope()

        # 4. Write the solved rotations with consistent quaternion signs.
        for h, q_track in zip(hinges, solved, strict=True):
            prev_q: Quaternion | None = None
            for frame, q_val in zip(frames, q_track, strict=True):
                q_out = -q_val if (prev_q is not None and prev_q.dot(q_val) < 0.0) else q_val
                prev_q = q_out
                h.mount.rotation_quaternion = q_out
                h.mount.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    finally:
        scene.frame_set(original_frame)
        bpy.context.view_layer.update()
