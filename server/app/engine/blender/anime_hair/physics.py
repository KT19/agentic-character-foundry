"""Reusable continuous sub-stepped spring-bone hair physics with bone-local BVH, one-way torso backstop & capsule collision."""
from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

from ..mesh_utils import EXTERIOR_MATERIAL_INDEX


@dataclass(frozen=True)
class HairChainSpec:
    """Declarative specification for one multi-segment spring bone chain driving hair strands."""

    name: str
    meshes: tuple[bpy.types.Object, ...]
    segments: int = 3
    parent_bone: str = "head"
    torso_bone: str = "spine_02"
    root_z_m: float | None = None
    stiffness_hz: float = 2.0
    damping_ratio: float = 0.30
    air_drag: float = 1.15
    gravity_scale: float = 1.0
    limit_deg: float = 22.0
    outward_dir: tuple[float, float, float] = (0.0, 1.0, 0.0)
    collider_clearance_m: float = 0.010
    torso_follow: float = 0.25
    axial_bounce: float = 0.0
    max_joint_speed_deg_s: float | None = None

    def __post_init__(self) -> None:
        if self.max_joint_speed_deg_s is not None and self.max_joint_speed_deg_s <= 0:
            raise ValueError("Maximum joint speed must be positive.")


@dataclass(frozen=True)
class HairBoneColliderSpec:
    """Bone-attached capsule collider fitted from one or more character meshes."""

    bone_name: str
    meshes: tuple[bpy.types.Object, ...]
    margin_m: float = 0.015


@dataclass(frozen=True)
class BuiltHairChain:
    """Runtime handle linking a HairChainSpec to its created armature deform bones."""

    spec: HairChainSpec
    bone_names: tuple[str, ...]
    bone_lengths: tuple[float, ...]
    z_knots: tuple[float, ...]


def _cluster_z_stations(
    meshes: Sequence[bpy.types.Object],
    rig_inv: Matrix,
    segments: int,
    root_z_m: float | None,
) -> tuple[list[Vector], tuple[float, ...]]:
    """Compute rig-local bone joint positions along the vertical span of a hair cluster."""
    world_pts = [obj.matrix_world @ v.co for obj in meshes for v in obj.data.vertices]
    if not world_pts:
        raise ValueError("Hair chain has no vertices to fit bone stations.")
    z_min = min(p.z for p in world_pts)
    z_max = max(p.z for p in world_pts)
    span = max(0.03, z_max - z_min)
    z_root = root_z_m if root_z_m is not None else (z_max - span * 0.14)
    z_root = min(z_max - 0.005, max(z_min + 0.025, z_root))

    z_knots = tuple(z_root - (z_root - z_min) * (k / segments) for k in range(segments + 1))
    rig_pts = [rig_inv @ p for p in world_pts]
    stations: list[Vector] = []
    band = max(0.018, (z_root - z_min) / (segments * 1.4))
    for zk in z_knots:
        near = [rp for wp, rp in zip(world_pts, rig_pts) if abs(wp.z - zk) <= band]
        if not near:
            near = sorted(zip(world_pts, rig_pts), key=lambda item: abs(item[0].z - zk))[:12]
            near = [rp for _, rp in near]
        centroid = sum(near, Vector()) / len(near)
        stations.append(centroid)

    for k in range(segments):
        delta = stations[k + 1] - stations[k]
        if delta.length < 0.012:
            stations[k + 1] = stations[k] + Vector((0.0, 0.0, -0.025))
    return stations, z_knots


def _assign_chain_weights(
    mesh_obj: bpy.types.Object,
    rig: bpy.types.Object,
    parent_bone: str,
    bone_names: tuple[str, ...],
    z_knots: tuple[float, ...],
) -> None:
    """Bind a hair mesh to the rig with smooth C1 weights from parent_bone down the chain."""
    world = mesh_obj.matrix_world.copy()
    mesh_obj.modifiers.clear()
    mesh_obj.vertex_groups.clear()
    mesh_obj.parent = rig
    mesh_obj.matrix_parent_inverse = Matrix.Identity(4)
    mesh_obj.matrix_world = world

    chain_bones = (parent_bone, *bone_names)
    groups = [mesh_obj.vertex_groups.new(name=bname) for bname in chain_bones]
    z_root = z_knots[0]
    z_tip = z_knots[-1]
    span = max(1e-4, z_root - z_tip)
    n_segs = len(bone_names)

    for v in mesh_obj.data.vertices:
        wz = (world @ v.co).z
        if wz >= z_root:
            groups[0].add([v.index], 1.0, "REPLACE")
            continue
        # Ramp out of parent_bone quickly in top 35% of segment 0 so shoulder-level hair receives 100% chain push-out!
        if wz >= z_knots[1]:
            seg0_span = max(1e-4, z_root - z_knots[1])
            f0 = min(1.0, max(0.0, (z_root - wz) / (seg0_span * 0.45)))
            s0 = f0 * f0 * (3.0 - 2.0 * f0)
            if 1.0 - s0 > 1e-4:
                groups[0].add([v.index], 1.0 - s0, "REPLACE")
            if s0 > 1e-4:
                groups[1].add([v.index], s0, "REPLACE")
            continue
        # Below z_knots[1]: blend smoothly between chain bone idx (1..n_segs-1) and idx+1
        sub_span = max(1e-4, z_knots[1] - z_tip)
        u_sub = max(0.0, min(float(max(1, n_segs - 1)), (z_knots[1] - wz) / sub_span * max(1, n_segs - 1)))
        if n_segs == 1:
            groups[1].add([v.index], 1.0, "REPLACE")
            continue
        idx = 1 + min(n_segs - 2, int(math.floor(u_sub)))
        frac = u_sub - (idx - 1)
        s = frac * frac * (3.0 - 2.0 * frac)
        w_prev = 1.0 - s
        w_next = s
        if w_prev > 1e-4:
            groups[idx].add([v.index], w_prev, "REPLACE")
        if w_next > 1e-4:
            groups[idx + 1].add([v.index], w_next, "REPLACE")

    arm_mod = mesh_obj.modifiers.new("Armature", "ARMATURE")
    arm_mod.object = rig
    arm_mod.use_deform_preserve_volume = True


def setup_hair_spring_chains(
    rig: bpy.types.Object,
    chains: Sequence[HairChainSpec],
) -> list[BuiltHairChain]:
    """Create multi-segment deform bone chains on the rig and skin each hair cluster to them."""
    if not chains:
        return []
    bpy.context.view_layer.update()
    rig_inv = rig.matrix_world.inverted()

    chain_geometry: list[tuple[HairChainSpec, list[Vector], tuple[float, ...]]] = []
    for spec in chains:
        if not spec.meshes:
            continue
        if spec.segments < 1:
            raise ValueError(f"Hair chain '{spec.name}' must have at least 1 segment.")
        stations, z_knots = _cluster_z_stations(spec.meshes, rig_inv, spec.segments, spec.root_z_m)
        chain_geometry.append((spec, stations, z_knots))

    if not chain_geometry:
        return []

    prev_active = bpy.context.view_layer.objects.active
    prev_selected = list(bpy.context.selected_objects)
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")

    built: list[BuiltHairChain] = []
    try:
        ebones = rig.data.edit_bones
        for spec, stations, z_knots in chain_geometry:
            parent_eb = ebones.get(spec.parent_bone)
            if parent_eb is None:
                raise ValueError(f"Parent bone '{spec.parent_bone}' not found in rig '{rig.name}'.")
            names: list[str] = []
            lengths: list[float] = []
            prev_eb = parent_eb
            for k in range(spec.segments):
                bname = f"HairChain_{spec.name}_{k}"
                eb = ebones.new(bname)
                eb.head = stations[k]
                eb.tail = stations[k + 1]
                eb.use_deform = True
                eb.parent = prev_eb
                eb.use_connect = k > 0
                eb.align_roll(Vector((0.0, 1.0, 0.0)))
                names.append(bname)
                lengths.append(float((eb.tail - eb.head).length))
                prev_eb = eb
            built.append(BuiltHairChain(spec=spec, bone_names=tuple(names), bone_lengths=tuple(lengths), z_knots=z_knots))
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.ops.object.select_all(action="DESELECT")
        for obj in prev_selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = prev_active

    for item in built:
        for bname in item.bone_names:
            pb = rig.pose.bones[bname]
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
        for mesh_obj in item.spec.meshes:
            _assign_chain_weights(mesh_obj, rig, item.spec.parent_bone, item.bone_names, item.z_knots)

    existing = json.loads(rig.get("assembly_hair_chains", "{}"))
    for item in built:
        existing[item.spec.name] = list(item.bone_names)
    rig["assembly_hair_chains"] = json.dumps(existing)
    return built


class _BoneLocalBVHCollider:
    """Exact bone-local exterior BVH collider for upper body and garments (zero convex-hull inflation)."""

    def __init__(
        self,
        bone_world_inv: Matrix,
        collider_objs: Sequence[bpy.types.Object],
        graph: bpy.context.Depsgraph,
    ) -> None:
        bm = bmesh.new()
        try:
            for obj in collider_objs:
                ev = obj.evaluated_get(graph)
                mesh = ev.data
                if not mesh.polygons:
                    continue
                xform = bone_world_inv @ ev.matrix_world
                exterior = obj.get(EXTERIOR_MATERIAL_INDEX)
                v_map: dict[int, bmesh.types.BMVert] = {}
                for poly in mesh.polygons:
                    if exterior is not None and poly.material_index != exterior:
                        continue
                    if len(poly.vertices) < 3:
                        continue
                    face_verts: list[bmesh.types.BMVert] = []
                    for vi in poly.vertices:
                        bm_v = v_map.get(vi)
                        if bm_v is None:
                            bm_v = bm.verts.new(xform @ mesh.vertices[vi].co)
                            v_map[vi] = bm_v
                        face_verts.append(bm_v)
                    try:
                        bm.faces.new(face_verts)
                    except ValueError:
                        pass
            if len(bm.faces) > 0:
                bm.normal_update()
                self.bvh: BVHTree | None = BVHTree.FromBMesh(bm)
                self.valid = True
            else:
                self.bvh = None
                self.valid = False
        finally:
            bm.free()

    def signed_clearance(self, pt_local: Vector) -> tuple[float, Vector, Vector] | None:
        if not self.valid or self.bvh is None:
            return None
        loc, nrm, _, dist = self.bvh.find_nearest(pt_local)
        if loc is None or dist > 0.08 or nrm.length < 1e-6:
            return None
        n_unit = nrm.normalized()
        return ((pt_local - loc).dot(n_unit), loc, n_unit)

    def contact_offset(self, point: Vector, clearance: float) -> Vector:
        """Resolve nearby one-sided surface contact, fading outside its capture shell."""
        result = self.signed_clearance(point)
        if result is None:
            return Vector()
        signed, surface, normal = result
        # Open panels have no meaningful inside far from their surface.
        # A smooth falloff prevents the nearest face entering or leaving
        # the search radius from producing a discontinuous correction.
        shell = clearance + 0.022
        fade = max(0.0, min(1.0, (shell - (point - surface).length) / 0.018))
        return normal * (max(0.0, clearance - signed) * fade * fade * (3 - 2 * fade))


@dataclass(frozen=True)
class _BoneCapsule:
    bone_name: str
    p0_local: Vector
    p1_local: Vector
    radius: float


def _fit_bone_capsule(
    rig: bpy.types.Object,
    bone_name: str,
    meshes: Sequence[bpy.types.Object],
    graph: bpy.context.Depsgraph,
    margin: float,
) -> _BoneCapsule | None:
    pb = rig.pose.bones.get(bone_name)
    if pb is None or not meshes:
        return None
    bw_inv = (rig.matrix_world @ pb.matrix).inverted()
    pts = [
        bw_inv @ (m.evaluated_get(graph).matrix_world @ v.co)
        for m in meshes
        for v in m.evaluated_get(graph).data.vertices
    ]
    if not pts:
        return None
    ys = [p.y for p in pts]
    y0, y1 = min(ys) + 0.01, max(ys) - 0.01
    if y1 < y0:
        y0 = y1 = 0.5 * (min(ys) + max(ys))
    # Average axis offset in XZ and 90th-percentile radius so capsule tightly wraps sleeve/head
    avg_x = sum(p.x for p in pts) / len(pts)
    avg_z = sum(p.z for p in pts) / len(pts)
    rads = sorted(math.hypot(p.x - avg_x, p.z - avg_z) for p in pts)
    r92 = rads[min(len(rads) - 1, int(len(rads) * 0.92))] + margin
    return _BoneCapsule(bone_name, Vector((avg_x, y0, avg_z)), Vector((avg_x, y1, avg_z)), r92)


def _push_outside_capsule(pt_w: Vector, vel_w: Vector, a_w: Vector, b_w: Vector, rad: float) -> tuple[Vector, Vector]:
    ab = b_w - a_w
    ab_len2 = ab.length_squared
    if ab_len2 < 1e-8:
        closest = a_w
    else:
        t = max(0.0, min(1.0, (pt_w - a_w).dot(ab) / ab_len2))
        closest = a_w + ab * t
    diff = pt_w - closest
    dist = diff.length
    if dist < rad:
        nrm = diff / dist if dist > 1e-6 else Vector((0.0, 1.0, 0.0))
        pt_w = closest + nrm * rad
        vn = vel_w.dot(nrm)
        if vn < 0.0:
            vel_w = vel_w - nrm * vn
            vel_w *= 0.82
    return pt_w, vel_w


def _lerp_matrix(m0: Matrix, m1: Matrix, alpha: float) -> Matrix:
    t = m0.to_translation().lerp(m1.to_translation(), alpha)
    q0 = m0.to_quaternion()
    q1 = m1.to_quaternion()
    if q0.dot(q1) < 0.0:
        q1 = -q1
    q = q0.slerp(q1, alpha)
    return Matrix.LocRotScale(t, q, Vector((1.0, 1.0, 1.0)))


def bake_hair_spring_chains(
    rig: bpy.types.Object,
    built_chains: Sequence[BuiltHairChain],
    *,
    torso_colliders: Sequence[bpy.types.Object] = (),
    deforming_torso_colliders: Sequence[bpy.types.Object] = (),
    bone_colliders: Sequence[HairBoneColliderSpec] = (),
    torso_margin_m: float = 0.010,
    substeps: int = 8,
) -> None:
    """Bake continuous sub-stepped spring-chain dynamics with bone-local BVH & explicit bone-capsule collision."""
    if not built_chains:
        return
    if substeps < 1:
        raise ValueError("Hair simulation requires at least one substep.")
    scene = bpy.context.scene
    frames = list(range(scene.frame_start, scene.frame_end + 1))
    if not frames:
        return
    current = scene.frame_current
    dt_frame = scene.render.fps_base / scene.render.fps
    dt_sub = dt_frame / substeps
    contact_relaxation = 1 - math.exp(-70 * dt_sub)

    try:
        # Fit exact bone-local BVH & capsule colliders at the reference rest frame (`current`, e.g. Frame 12)
        scene.frame_set(current)
        bpy.context.view_layer.update()
        graph_rest = bpy.context.evaluated_depsgraph_get()
        rig_w_rest = rig.matrix_world.copy()

        torso_frames = {
            name: (rig_w_rest @ bone.matrix).inverted()
            for name in sorted({item.spec.torso_bone for item in built_chains})
            if (bone := rig.pose.bones.get(name)) is not None
        }
        rest_blockers = (*torso_colliders, *deforming_torso_colliders)
        rest_surfaces = {
            name: _BoneLocalBVHCollider(inverse, rest_blockers, graph_rest)
            for name, inverse in torso_frames.items() if rest_blockers
        }
        static_surfaces = rest_surfaces
        if deforming_torso_colliders:
            static_surfaces = {
                name: _BoneLocalBVHCollider(inverse, torso_colliders, graph_rest)
                for name, inverse in torso_frames.items() if torso_colliders
            }

        capsules: list[_BoneCapsule] = []
        for col_spec in bone_colliders:
            cap = _fit_bone_capsule(rig, col_spec.bone_name, col_spec.meshes, graph_rest, col_spec.margin_m)
            if cap is not None:
                capsules.append(cap)

        # Capture rest-frame joint positions in parent_bone space AND torso_bone space
        rest_parent_pts: list[list[Vector]] = []
        rest_torso_pts: list[list[Vector]] = []
        rest_joint_clear: list[list[float]] = []
        rest_mid_clear: list[list[float]] = []
        rest_out_torso: list[Vector | None] = []
        rest_backstop_min: list[list[float]] = []
        rest_capsule_caps: list[list[list[float]]] = []
        rest_bone_local_axes: list[list[Matrix]] = []
        rest_grav_bias_parent: list[list[Vector]] = []
        gravity_w = Vector(scene.gravity) if scene.use_gravity else Vector((0.0, 0.0, -9.81))

        for item in built_chains:
            parent_pb = rig.pose.bones[item.spec.parent_bone]
            parent_w_mat = rig_w_rest @ parent_pb.matrix
            parent_w_inv = parent_w_mat.inverted()
            parent_rot_inv = parent_w_mat.to_3x3().normalized().inverted()
            t_pb = rig.pose.bones.get(item.spec.torso_bone)
            torso_w_inv = torso_frames.get(item.spec.torso_bone, parent_w_inv)
            torso_bvh = rest_surfaces.get(item.spec.torso_bone)

            world_joints: list[Vector] = []
            local_axes: list[Matrix] = []
            for k, bname in enumerate(item.bone_names):
                pb = rig.pose.bones[bname]
                pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
            bpy.context.view_layer.update()
            for k, bname in enumerate(item.bone_names):
                pb = rig.pose.bones[bname]
                bw = rig_w_rest @ pb.matrix
                if k == 0:
                    world_joints.append(bw.to_translation())
                world_joints.append(rig_w_rest @ pb.tail)
                local_axes.append(pb.bone.matrix_local.to_3x3())

            rest_parent_pts.append([parent_w_inv @ p for p in world_joints])
            rest_torso_pts.append([torso_w_inv @ p for p in world_joints])
            rest_bone_local_axes.append(local_axes)

            # Static rest-pose gravity equilibrium bias perpendicular to each rest segment:
            # At Idle/Rest this guarantees exact 0.0 deg deflection, while any lifted/swung hair
            # experiences full real downward gravitational restoring torque (-9.81 m/s^2)!
            gbias: list[Vector] = [Vector((0.0, 0.0, 0.0))]
            for k in range(1, len(world_joints)):
                seg_d = (world_joints[k] - world_joints[k - 1]).normalized()
                g_perp = gravity_w - seg_d * gravity_w.dot(seg_d)
                gbias.append(parent_rot_inv @ g_perp)
            rest_grav_bias_parent.append(gbias)

            # Record rest-frame BVH clearances per joint & midpoint so idle pose starts strictly un-perturbed
            j_clear: list[float] = [0.0]
            m_clear: list[float] = [0.0]
            chain_margin = min(torso_margin_m, max(0.004, item.spec.collider_clearance_m))
            if torso_bvh is not None and torso_bvh.valid and t_pb is not None:
                tw_inv = torso_w_inv
                for k in range(1, len(world_joints)):
                    res_j = torso_bvh.signed_clearance(tw_inv @ world_joints[k])
                    j_clear.append(min(chain_margin, max(0.004, res_j[0] - 0.0005)) if res_j is not None else chain_margin)

                    res_m = torso_bvh.signed_clearance(tw_inv @ (0.5 * (world_joints[k - 1] + world_joints[k])))
                    m_clear.append(min(chain_margin, max(0.004, res_m[0] - 0.0005)) if res_m is not None else chain_margin)
            else:
                j_clear = [0.0] * len(world_joints)
                m_clear = [0.0] * len(world_joints)
            rest_joint_clear.append(j_clear)
            rest_mid_clear.append(m_clear)

            out_w = Vector(item.spec.outward_dir)
            if out_w.length > 1e-4 and t_pb is not None:
                tw_inv = torso_w_inv
                out_torso = (tw_inv.to_3x3().normalized() @ out_w.normalized()).normalized()
                bs_min = [0.0] + [(tw_inv @ world_joints[k]).dot(out_torso) - 0.004 for k in range(1, len(world_joints))]
            else:
                out_torso = None
                bs_min = []
            rest_out_torso.append(out_torso)
            rest_backstop_min.append(bs_min)

            cap_r_per_joint: list[list[float]] = [[] for _ in world_joints]
            for j_idx, pj in enumerate(world_joints):
                for cap in capsules:
                    mc_rest = rig_w_rest @ rig.pose.bones[cap.bone_name].matrix
                    aw = mc_rest @ cap.p0_local
                    bw_c = mc_rest @ cap.p1_local
                    ab = bw_c - aw
                    t_c = max(0.0, min(1.0, (pj - aw).dot(ab) / max(1e-8, ab.length_squared)))
                    d_rest = (pj - (aw + ab * t_c)).length
                    cap_r_per_joint[j_idx].append(min(cap.radius, max(0.0, d_rest - 0.0005)))
            rest_capsule_caps.append(cap_r_per_joint)

        # Sample all needed bone world matrices across frames in ONE single pass
        needed_bones = {item.spec.parent_bone for item in built_chains}
        needed_bones.update(item.spec.torso_bone for item in built_chains if rig.pose.bones.get(item.spec.torso_bone))
        needed_bones.update(cap.bone_name for cap in capsules)
        bone_tracks: dict[str, list[Matrix]] = {b: [] for b in needed_bones}
        deforming_tracks: dict[str, list[_BoneLocalBVHCollider]] = {
            name: [] for name in torso_frames if deforming_torso_colliders
        }

        for f in frames:
            scene.frame_set(f)
            rw = rig.matrix_world
            for b in needed_bones:
                bone_tracks[b].append(rw @ rig.pose.bones[b].matrix)
            if deforming_tracks:
                graph = bpy.context.evaluated_depsgraph_get()
                for name, track in deforming_tracks.items():
                    track.append(_BoneLocalBVHCollider(
                        bone_tracks[name][-1].inverted(), deforming_torso_colliders, graph,
                    ))

        # Continuous sub-stepped spring-chain integration per chain
        solved_quats: list[list[list[Quaternion]]] = []
        solved_axial_scales: list[list[list[float]] | None] = []
        for c_idx, item in enumerate(built_chains):
            spec = item.spec
            n_segs = len(item.bone_names)
            lengths = item.bone_lengths
            p_track = bone_tracks[spec.parent_bone]
            t_track = bone_tracks.get(spec.torso_bone, p_track)
            static_bvh = static_surfaces.get(spec.torso_bone)
            deforming_track = deforming_tracks.get(spec.torso_bone)
            p_rest = rest_parent_pts[c_idx]
            t_rest = rest_torso_pts[c_idx]
            joint_clear_c = rest_joint_clear[c_idx]
            mid_clear_c = rest_mid_clear[c_idx]
            out_torso_c = rest_out_torso[c_idx]
            backstop_min_c = rest_backstop_min[c_idx]

            # Initialize joints cleanly at frame 0 target
            pos = [p_track[0] @ p_rest[k] for k in range(n_segs + 1)]
            vel = [Vector((0.0, 0.0, 0.0)) for _ in range(n_segs + 1)]
            axial_disp = [0.0] * n_segs
            axial_vel = [0.0] * n_segs
            prev_root_vel_z = 0.0

            frame_positions: list[list[Vector]] = []
            frame_axial: list[list[float]] | None = [] if spec.axial_bounce > 0.0 else None

            for fi in range(len(frames)):
                collision_surfaces = (static_bvh, deforming_track[fi] if deforming_track else None)
                m_p0 = p_track[max(0, fi - 1)]
                m_p1 = p_track[fi]
                m_t0 = t_track[max(0, fi - 1)]
                m_t1 = t_track[fi]

                caps_f0 = [(bone_tracks[cap.bone_name][max(0, fi - 1)], cap) for cap in capsules]
                caps_f1 = [(bone_tracks[cap.bone_name][fi], cap) for cap in capsules]

                if frame_axial is not None:
                    root_vel_z = ((m_p1 @ p_rest[0]).z - (m_p0 @ p_rest[0]).z) / dt_frame if fi > 0 else 0.0
                    root_acc_z = (root_vel_z - prev_root_vel_z) / dt_frame if fi > 1 else 0.0
                    prev_root_vel_z = root_vel_z

                n_sub = 1 if fi == 0 else substeps
                for si in range(1, n_sub + 1):
                    alpha = si / n_sub
                    mp = _lerp_matrix(m_p0, m_p1, alpha)
                    mt = _lerp_matrix(m_t0, m_t1, alpha)
                    mt_inv = mt.inverted()

                    # Root is locked strictly to parent_bone
                    pos[0] = mp @ p_rest[0]
                    vel[0] = (m_p1 @ p_rest[0] - m_p0 @ p_rest[0]) / dt_frame
                    mp_rot3 = mp.to_3x3().normalized()
                    gbias_chain = rest_grav_bias_parent[c_idx]

                    if frame_axial is not None:
                        for seg_i in range(n_segs):
                            omega_ax = math.tau * (spec.stiffness_hz * 1.65)
                            zeta_ax = max(0.22, spec.damping_ratio)
                            weight_fac = 0.55 + 0.45 * ((seg_i + 1) / n_segs)
                            # Downward stomp deceleration (positive root_acc_z on landing) stretches/bounces heavy braid
                            drive = -root_acc_z * spec.axial_bounce * 0.012 * weight_fac
                            a_ax = drive - (omega_ax ** 2) * axial_disp[seg_i] - 2.0 * zeta_ax * omega_ax * axial_vel[seg_i]
                            axial_vel[seg_i] += a_ax * dt_sub
                            axial_disp[seg_i] = max(-0.08, min(0.11, axial_disp[seg_i] + axial_vel[seg_i] * dt_sub))

                    for k in range(1, n_segs + 1):
                        prev_pk = pos[k].copy()
                        w_torso = spec.torso_follow * ((k / n_segs) ** 1.15)
                        w_torso_prev = spec.torso_follow * (((k - 1) / n_segs) ** 1.15)
                        seg_len = lengths[k - 1]

                        tgt = (mp @ p_rest[k]).lerp(mt @ t_rest[k], w_torso)
                        tgt_prev = (mp @ p_rest[k - 1]).lerp(mt @ t_rest[k - 1], w_torso_prev)
                        seg_tgt = tgt - tgt_prev
                        tgt_dir = seg_tgt.normalized() if seg_tgt.length > 1e-6 else Vector((0.0, 0.0, -1.0))

                        # Hierarchical rest target cascaded from the simulated parent joint so waves flow to the tips
                        tgt_hier = pos[k - 1] + tgt_dir * seg_len

                        # Parent joint velocity + relative target rotation velocity
                        tgt_f0 = (m_p0 @ p_rest[k]).lerp(m_t0 @ t_rest[k], w_torso)
                        tgt_f1 = (m_p1 @ p_rest[k]).lerp(m_t1 @ t_rest[k], w_torso)
                        tgt_prev_f0 = (m_p0 @ p_rest[k - 1]).lerp(m_t0 @ t_rest[k - 1], w_torso_prev)
                        tgt_prev_f1 = (m_p1 @ p_rest[k - 1]).lerp(m_t1 @ t_rest[k - 1], w_torso_prev)
                        vel_tgt = vel[k - 1] + ((tgt_f1 - tgt_f0) - (tgt_prev_f1 - tgt_prev_f0)) / dt_frame

                        freq = spec.stiffness_hz * (0.82 ** (k - 1))
                        omega = math.tau * freq
                        zeta = spec.damping_ratio

                        # Real Newtonian forces:
                        # 1) Gravity (full -9.81 m/s^2 restoring torque when lifted, 0 torque at sculpted rest)
                        # 2) Elastic shape-memory spring toward cascaded hierarchical rest direction
                        # 3) Internal relative-velocity damping (allows crisp walk/run bounce & whip!)
                        # 4) Light realistic aerodynamic air drag (subtle breeze trail, never pins flat!)
                        acc_grav = (gravity_w - (mp_rot3 @ gbias_chain[k])) * spec.gravity_scale
                        acc_spring = (tgt_hier - pos[k]) * (omega * omega)
                        acc_rel_damp = -(vel[k] - vel_tgt) * (2.0 * zeta * omega)
                        acc_air_drag = -vel[k] * spec.air_drag
                        acc = acc_grav + acc_spring + acc_rel_damp + acc_air_drag

                        vel_pred = vel[k] + acc * dt_sub
                        pos_pred = pos[k] + vel_pred * dt_sub

                        # Enforce inextensible segment length from pos[k-1] + continuous curvature cone clamp
                        seg_cur = pos_pred - pos[k - 1]
                        seg_dir = seg_cur.normalized() if seg_cur.length >= 1e-6 else tgt_dir

                        if k >= 2:
                            prev_dir = (pos[k - 1] - pos[k - 2]).normalized()
                            ref_dir = prev_dir.lerp(tgt_dir, 0.72).normalized()
                        else:
                            ref_dir = tgt_dir
                        max_rad = math.radians(spec.limit_deg * (0.85 + 0.16 * (k - 1)))
                        ang = ref_dir.angle(seg_dir, 0.0)
                        if ang > max_rad and ang > 1e-5:
                            q_clamp = ref_dir.rotation_difference(seg_dir)
                            axis_c, _ = q_clamp.to_axis_angle()
                            seg_dir = (Quaternion(axis_c, max_rad) @ ref_dir).normalized()

                        new_pk = pos[k - 1] + seg_dir * seg_len
                        free_pk = new_pk.copy()
                        collided = False

                        # Exact bone-local BVH push-out against torso and upper garments (midpoint & joint, zero kink!)
                        for surface in collision_surfaces:
                            if surface is None or not surface.valid:
                                continue
                            offset = surface.contact_offset(mt_inv @ (0.5 * (pos[k - 1] + new_pk)), mid_clear_c[k])
                            if offset.length_squared > 0:
                                pl_tmp = (mt_inv @ new_pk) + offset * contact_relaxation
                                new_pk = pos[k - 1] + ((mt @ pl_tmp) - pos[k - 1]).normalized() * seg_len
                                collided = True

                            offset = surface.contact_offset(mt_inv @ new_pk, joint_clear_c[k])
                            if offset.length_squared > 0:
                                pl_pushed = (mt_inv @ new_pk) + offset * contact_relaxation
                                new_pk = pos[k - 1] + ((mt @ pl_pushed) - pos[k - 1]).normalized() * seg_len
                                collided = True

                        # Character-agnostic one-way torso backstop (prevents posterior hair from crossing torso forward)
                        if out_torso_c is not None:
                            pl_bs = mt_inv @ new_pk
                            proj = pl_bs.dot(out_torso_c)
                            if proj < backstop_min_c[k]:
                                pl_pushed = pl_bs + out_torso_c * (backstop_min_c[k] - proj)
                                new_pk = pos[k - 1] + ((mt @ pl_pushed) - pos[k - 1]).normalized() * seg_len
                                collided = True

                        # Smooth analytic capsule push-out (head + left/right puff sleeves, bounded by rest clearance)
                        cap_r_list = rest_capsule_caps[c_idx][k]
                        for cap_i, ((m_c0, cap), (m_c1, _)) in enumerate(zip(caps_f0, caps_f1)):
                            eff_r = cap_r_list[cap_i]
                            if eff_r <= 1e-4:
                                continue
                            mc = _lerp_matrix(m_c0, m_c1, alpha)
                            pushed_pk, _ = _push_outside_capsule(
                                new_pk, vel_pred, mc @ cap.p0_local, mc @ cap.p1_local, eff_r,
                            )
                            if (pushed_pk - new_pk).length > 1e-6:
                                new_pk = pos[k - 1] + (pushed_pk - pos[k - 1]).normalized() * seg_len
                                collided = True

                        # Treat contact recovery as a position constraint. Transfer only
                        # tangent velocity so recovery cannot launch a strand off the surface.
                        new_vel = (new_pk - prev_pk) / dt_sub
                        if collided:
                            normal = (new_pk - free_pk).normalized()
                            sliding = (free_pk - prev_pk) / dt_sub - vel_tgt
                            sliding -= normal * min(0, sliding.dot(normal))
                            new_vel = vel_tgt + sliding * 0.85
                        vel[k] = new_vel
                        pos[k] = new_pk

                frame_positions.append([p.copy() for p in pos])
                if frame_axial is not None:
                    frame_axial.append([1.0 + displacement for displacement in axial_disp])

            # Light 3-frame Gaussian temporal smoothing on solved joint positions to guarantee zero micro-jitter
            smoothed_pos: list[list[Vector]] = []
            for fi in range(len(frames)):
                f_prev = max(0, fi - 1)
                f_next = min(len(frames) - 1, fi + 1)
                row_s = [frame_positions[fi][0].copy()]
                for k in range(1, n_segs + 1):
                    p_avg = (
                        frame_positions[f_prev][k] * 0.20
                        + frame_positions[fi][k] * 0.60
                        + frame_positions[f_next][k] * 0.20
                    )
                    p_fixed = row_s[k - 1] + (p_avg - row_s[k - 1]).normalized() * lengths[k - 1]
                    row_s.append(p_fixed)
                smoothed_pos.append(row_s)
            solved_axial_scales.append(frame_axial)

            # Convert continuous joint positions into local pose bone rotations.
            chain_q_frames: list[list[Quaternion]] = [[] for _ in range(n_segs)]
            for fi, mp in enumerate(p_track):
                # Track cumulative world rotation of parent bone down the chain (pure math, zero scene updates!)
                parent_rot_3 = mp.to_3x3().normalized()
                # Parent bone's edit-mode local 3x3:
                parent_rest_3 = rig.data.bones[spec.parent_bone].matrix_local.to_3x3()
                cur_arm_rot = parent_rot_3 @ parent_rest_3.inverted()

                for k in range(n_segs):
                    bone_rest_3 = rest_bone_local_axes[c_idx][k]
                    zero_pose_world_3 = cur_arm_rot @ bone_rest_3
                    rest_y_world = zero_pose_world_3.col[1].normalized()
                    target_y_world = (smoothed_pos[fi][k + 1] - smoothed_pos[fi][k]).normalized()

                    # Swing rotation in world space, mapped into bone-local space (zero twist!)
                    q_world = rest_y_world.rotation_difference(target_y_world)
                    rot_world_3 = q_world.to_matrix()
                    rot_local_3 = zero_pose_world_3.inverted() @ rot_world_3 @ zero_pose_world_3
                    q_local = rot_local_3.to_quaternion().normalized()
                    if chain_q_frames[k] and chain_q_frames[k][-1].dot(q_local) < 0.0:
                        q_local = -q_local
                    if chain_q_frames[k] and spec.max_joint_speed_deg_s is not None:
                        previous = chain_q_frames[k][-1]
                        angle = previous.rotation_difference(q_local).angle
                        max_step = math.radians(spec.max_joint_speed_deg_s) * dt_frame
                        if angle > max_step:
                            q_local = previous.slerp(q_local, max_step / angle)
                            rot_world_3 = zero_pose_world_3 @ q_local.to_matrix() @ zero_pose_world_3.inverted()
                    chain_q_frames[k].append(q_local)
                    cur_arm_rot = rot_world_3 @ cur_arm_rot

            solved_quats.append(chain_q_frames)

        # Write all keyframes cleanly
        for item, chain_q_frames, chain_ax_frames in zip(built_chains, solved_quats, solved_axial_scales, strict=True):
            for seg_i, (bname, q_list) in enumerate(zip(item.bone_names, chain_q_frames, strict=True)):
                pb = rig.pose.bones[bname]
                pb.rotation_mode = "QUATERNION"
                for fi, (f, q_val) in enumerate(zip(frames, q_list, strict=True)):
                    pb.rotation_quaternion = q_val
                    pb.keyframe_insert(data_path="rotation_quaternion", frame=f)
                    if chain_ax_frames is not None:
                        sy = chain_ax_frames[fi][seg_i]
                        # Volume-preserving squash & stretch along bone Y axis
                        s_rad = 1.0 / math.sqrt(max(0.5, sy))
                        pb.scale = (s_rad, sy, s_rad)
                        pb.keyframe_insert(data_path="scale", frame=f)
    finally:
        scene.frame_set(current)
