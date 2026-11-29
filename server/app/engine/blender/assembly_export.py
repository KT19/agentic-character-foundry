"""Export the rest surface and skin of a baked character to glTF."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import bpy
import numpy as np
from mathutils import Matrix

from .cloth_shapes import write_cloth_modes


@dataclass
class AssemblyScene:
    cloth_layers: dict[int, list[bpy.types.Object]]
    review_frame: int
    animation_name: str
    renders: dict[str, str]
    report: dict[str, Any]
    render_only_objects: tuple[bpy.types.Object, ...] = ()


def _panel_bind_transform(
    panel: bpy.types.Object, armature: bpy.types.ArmatureModifier, graph: bpy.types.Depsgraph,
) -> Matrix:
    """Undo the current skin deformation for a panel fully attached to one bone."""
    evaluated = panel.evaluated_get(graph)
    rig = armature.object.evaluated_get(graph)
    deform_groups = {
        group.index: bone for group in panel.vertex_groups
        if (bone := rig.pose.bones.get(group.name)) is not None and bone.bone.use_deform
    }
    if len(deform_groups) != 1:
        raise ValueError(f"{panel.name} needs one deform bone to export its fitted surface.")
    index, bone = next(iter(deform_groups.items()))
    if not evaluated.data.vertices or any(
        not any(group.group == index and abs(group.weight - 1.0) < 1e-5 for group in vertex.groups)
        for vertex in evaluated.data.vertices
    ):
        raise ValueError(f"{panel.name} needs full weights on {bone.name} after cloth evaluation.")
    return _undo_bone_pose(evaluated, rig, bone)


def _undo_bone_pose(evaluated, rig, bone):
    local = rig.matrix_world.inverted() @ evaluated.matrix_world
    return local.inverted() @ bone.bone.matrix_local @ bone.matrix.inverted() @ local


def _animate_panel_snapshots(pairs, graph):
    """Sample the final contact-corrected surface in bind space before GLB serialization."""
    if not pairs:
        return {}
    scene = bpy.context.scene
    current = scene.frame_current
    frames = range(scene.frame_start, scene.frame_end + 1)
    reports = {}
    samples = {source: np.empty((len(frames), len(snapshot.data.vertices), 3), dtype=np.float32)
               for source, snapshot, _ in pairs}
    bone_names = {
        source: next(group.name for group in source.vertex_groups
                     if (bone := armature.object.data.bones.get(group.name)) and bone.use_deform)
        for source, _, armature in pairs
    }
    try:
        for index, frame in enumerate(frames):
            scene.frame_set(frame)
            for source, _, armature in pairs:
                evaluated = source.evaluated_get(graph)
                coords = samples[source][index]
                evaluated.data.vertices.foreach_get("co", coords.ravel())
                rig = armature.object.evaluated_get(graph)
                transform = np.asarray(_undo_bone_pose(evaluated, rig, rig.pose.bones[bone_names[source]]))
                coords[:] = coords @ transform[:3, :3].T + transform[:3, 3]
        for source, snapshot, _ in pairs:
            write_cloth_modes(snapshot, frames, samples.pop(source), tolerance_m=0.004)
            reports[snapshot.name] = {"modes": snapshot["cloth_mode_count"],
                                      "max_vertex_error_mm": snapshot["cloth_mode_max_error_mm"]}
    finally:
        scene.frame_set(current)
    return reports


def export_assembly_glb(
    path: Path,
    panels: list[bpy.types.Object],
    *,
    animation_name: str,
    render_only_objects: tuple[bpy.types.Object, ...] = (),
) -> dict:
    """Export baked panel shapes at bind coordinates, preserving the working scene."""
    original_selection = tuple(bpy.context.selected_objects)
    graph = bpy.context.evaluated_depsgraph_get()
    meshes = []
    copies = []
    renamed = []
    try:
        # The glTF rig applies the pose again at playback, so remove it from these snapshots.
        for source in panels:
            armature = next((mod for mod in source.modifiers if mod.type == "ARMATURE"), None)
            if armature is None or armature.object is None:
                raise ValueError(f"{source.name} needs an armature to export its fitted surface.")
            to_bind = _panel_bind_transform(source, armature, graph)
            mesh = bpy.data.meshes.new_from_object(
                source.evaluated_get(graph), preserve_all_data_layers=True, depsgraph=graph,
            )
            meshes.append((source, armature, mesh))
            mesh.transform(to_bind)

        excluded = set(panels).union(render_only_objects)
        bpy.ops.object.select_all(action="DESELECT")
        for obj in bpy.context.scene.objects:
            exportable = obj.type in {"MESH", "ARMATURE"} or obj.get("handheld_prop") or obj.get("assembly_attachment")
            if exportable and obj not in excluded and not obj.hide_render:
                obj.select_set(True)
        for source, armature, mesh in meshes:
            snapshot = source.copy()
            copies.append(snapshot)
            snapshot.data = mesh
            snapshot.modifiers.clear()
            skin = snapshot.modifiers.new("Armature", "ARMATURE")
            skin.object = armature.object
            skin.use_deform_preserve_volume = armature.use_deform_preserve_volume
            name = source.name
            renamed.append((source, name))
            source.name = f"{name}_BlenderSource"
            snapshot.name = name
            bpy.context.collection.objects.link(snapshot)
            snapshot.select_set(True)
        animated = [(source, snapshot, armature) for (source, armature, _), snapshot in zip(meshes, copies)
                    if source.get("cloth_mode_count") is not None]
        report = _animate_panel_snapshots(animated, graph)
        result = bpy.ops.export_scene.gltf(
            filepath=str(path),
            export_format="GLB",
            use_selection=True,
            export_apply=False,
            export_skins=True,
            export_all_influences=False,
            export_def_bones=True,
            export_animations=True,
            export_animation_mode="ACTIVE_ACTIONS",
            export_nla_strips_merged_animation_name=animation_name,
        )
        if "FINISHED" not in result:
            raise RuntimeError(f"GLB export did not finish for {path}.")
        return report
    finally:
        for snapshot in copies:
            bpy.data.objects.remove(snapshot, do_unlink=True)
        for source, name in renamed:
            source.name = name
        for _, _, mesh in meshes:
            bpy.data.meshes.remove(mesh)
        bpy.ops.object.select_all(action="DESELECT")
        for obj in original_selection:
            obj.select_set(True)
