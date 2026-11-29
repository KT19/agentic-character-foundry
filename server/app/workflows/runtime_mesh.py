"""Prepare and measure a real-time variant of an embedded assembly GLB."""
from collections import defaultdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import shutil

from app.config import SERVER_DIR
from app.engine.gltf_binary import mesh_budget, read_glb, write_glb
from app.engine.morph_playback import restore_morph_playback, skeletal_animations
from app.engine.runtime_palette import pack_constant_materials
from app.workflows.artifact_storage import staged_export
from app.workflows.blender_runner import run_local_command


def _batch_rigid_siblings(gltf, candidates):
    """Collect primitives that share a parent, bind transform and skin into a single mesh."""
    nodes = gltf["nodes"]
    meshes = gltf["meshes"]
    parents = {child: parent for parent, node in enumerate(nodes) for child in node.get("children", [])}
    groups = defaultdict(list)
    for index in candidates:
        if index not in parents:
            continue
        node = nodes[index]
        if set(node) - {"mesh", "skin", "matrix", "rotation", "translation", "scale"}:
            continue
        mesh = meshes[node["mesh"]]
        if set(mesh) - {"name", "primitives"}:
            continue
        transform = {key: value for key, value in node.items() if key != "mesh"}
        groups[parents[index], json.dumps(transform, sort_keys=True)].append(node)
    for siblings in groups.values():
        if len(siblings) < 2:
            continue
        primitives = [p for node in siblings for p in meshes[node.pop("mesh")]["primitives"]]
        siblings[0]["mesh"] = len(meshes)
        meshes.append({"primitives": primitives})


async def simplify_runtime_glb(source: Path, target: Path, ratio: float) -> dict:
    if not 0 < ratio <= 1:
        raise ValueError("Triangle ratio must be in (0, 1].")
    bundled = SERVER_DIR / "tools/runtime/node_modules/.bin/gltfpack"
    default = str(bundled) if bundled.is_file() else "gltfpack"
    executable = shutil.which(os.environ.get("CHARACTER_FACTORY_GLTFPACK", default))
    if not executable:
        raise FileNotFoundError("Run npm ci --prefix server/tools/runtime from the repository root or set CHARACTER_FACTORY_GLTFPACK.")
    parsed = read_glb(source)
    gltf = parsed.gltf
    if any(x.get("uri") and not x["uri"].startswith("data:") for k in ("buffers", "images") for x in gltf.get(k, [])):
        raise ValueError("Runtime export requires embedded resources.")
    before = mesh_budget(gltf)
    protected = {i for skin in gltf.get("skins", []) for i in skin["joints"]}
    protected.update(c["target"].get("node") for a in gltf.get("animations", []) for c in a["channels"])
    # Morph channels must survive packing with their signed floating-point weights.
    for collection in ("nodes", "animations"):
        used = set()
        for i, item in enumerate(gltf.get(collection, [])):
            name = item.get("name") or f"{collection}_{i}"
            while name in used:
                name += "_"
            used.add(name)
            item["name"] = name
    candidates = []
    for index, node in enumerate(gltf["nodes"]):
        if "mesh" not in node or index in protected or node.get("children") or node.get("extras"):
            continue
        mesh = gltf["meshes"][node["mesh"]]
        if not any(p.get("targets") for p in mesh["primitives"]):
            node.pop("name", None)
            candidates.append(index)
    with TemporaryDirectory(dir=target.parent) as work:
        prepared = Path(work) / "input.glb"
        output = Path(work) / "output.glb"
        payload = pack_constant_materials(gltf, parsed.bin_chunk)
        _batch_rigid_siblings(gltf, candidates)
        prepared_scene = dict(gltf)
        animations = skeletal_animations(gltf.get("animations", []))
        if animations:
            prepared_scene["animations"] = animations
        else:
            prepared_scene.pop("animations", None)
        write_glb(prepared, prepared_scene, payload)
        await run_local_command([executable, "-i", str(prepared), "-o", str(output), "-si", str(ratio),
                                 "-se", "0.006", "-slb", "-kv", "-ke", "-kn", "-af", "0", "-noq"])
        optimized = read_glb(output)
        restore_morph_playback(parsed, optimized)
        after = mesh_budget(optimized.gltf)
        write_glb(target, optimized.gltf, optimized.bin_chunk)
    return {"before": before, "after": after}


async def build_runtime_variant(source: Path, variant_id: str, ratio: float) -> dict:
    if source.suffix.lower() != ".glb":
        raise ValueError("Expected a local .glb file.")
    with staged_export("runtime", variant_id) as (stage, final):
        report = await simplify_runtime_glb(source, stage / "character.glb", ratio)
    return {"glb_path": str(final / "character.glb"), **report}
