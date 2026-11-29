"""Generate packed UV islands for small generated meshes without authored coordinates."""
import bpy


def unwrap_missing_uvs(objects):
    active = bpy.context.view_layer.objects.active
    selected = list(bpy.context.selected_objects)
    bpy.ops.object.select_all(action="DESELECT")
    try:
        for obj in objects:
            if obj.type != "MESH" or obj.hide_render or obj.data.uv_layers or not obj.data.polygons:
                continue
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.mode_set(mode="EDIT")
            try:
                bpy.ops.mesh.select_all(action="SELECT")
                bpy.ops.uv.smart_project(island_margin=0.02)
            finally:
                bpy.ops.object.mode_set(mode="OBJECT")
            obj.select_set(False)
    finally:
        bpy.ops.object.select_all(action="DESELECT")
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active
