"""Retain original morph keyframe values and timing after geometry simplification."""
from copy import deepcopy

from app.engine.gltf_binary import GlbParsedData


def skeletal_animations(animations):
    """Send only transform tracks through the geometry optimizer."""
    result = []
    for animation in animations:
        channels = [c for c in animation["channels"] if c["target"]["path"] != "weights"]
        if not channels:
            continue
        indices = sorted({c["sampler"] for c in channels})
        remap = {index: slot for slot, index in enumerate(indices)}
        result.append({**animation, "samplers": [animation["samplers"][i] for i in indices],
                       "channels": [{**c, "sampler": remap[c["sampler"]]} for c in channels]})
    return result


def restore_morph_playback(source: GlbParsedData, packed: GlbParsedData) -> None:
    original, output = source.gltf, packed.gltf
    node_indices = {node.get("name"): i for i, node in enumerate(output.get("nodes", []))}
    animations = {anim.get("name"): anim for anim in output.get("animations", [])}
    data = bytearray(packed.bin_chunk)
    views, accessors = {}, {}

    def copy_view(index):
        if index not in views:
            view = original["bufferViews"][index]
            start = view.get("byteOffset", 0)
            length = view["byteLength"]
            data.extend(b"\0" * (-len(data) % 4))
            views[index] = len(output["bufferViews"])
            output["bufferViews"].append({**view, "buffer": 0, "byteOffset": len(data)})
            data.extend(source.bin_chunk[start:start + length])
        return views[index]

    def copy_accessor(index):
        if index not in accessors:
            accessor = deepcopy(original["accessors"][index])
            if "bufferView" in accessor:
                accessor["bufferView"] = copy_view(accessor["bufferView"])
            for item in ("indices", "values"):
                if sparse := accessor.get("sparse", {}).get(item):
                    sparse["bufferView"] = copy_view(sparse["bufferView"])
            accessors[index] = len(output["accessors"])
            output["accessors"].append(accessor)
        return accessors[index]

    for animation in original.get("animations", []):
        for channel in animation["channels"]:
            target = channel["target"]
            if target["path"] != "weights":
                continue
            node = original["nodes"][target["node"]]
            out_index = node_indices[node["name"]]
            out_node = output["nodes"][out_index]
            old_mesh = original["meshes"][node["mesh"]]
            new_mesh = output["meshes"][out_node["mesh"]]
            if (old_mesh.get("extras", {}).get("targetNames") != new_mesh.get("extras", {}).get("targetNames")
                    or len(old_mesh["primitives"][0]["targets"]) != len(new_mesh["primitives"][0]["targets"])):
                raise ValueError(f"Morph target order changed on {node['name']}")
            for src, dest in ((node, out_node), (old_mesh, new_mesh)):
                if "weights" in src:
                    dest["weights"] = list(src["weights"])
            name = animation["name"]
            if name not in animations:
                animations[name] = {"name": name, "channels": [], "samplers": []}
                output.setdefault("animations", []).append(animations[name])
            dest_anim = animations[name]
            dest_target = {"node": out_index, "path": "weights"}
            dest_channel = next((c for c in dest_anim["channels"] if c["target"] == dest_target), None)
            sampler = animation["samplers"][channel["sampler"]]
            exact = {**sampler, "input": copy_accessor(sampler["input"]), "output": copy_accessor(sampler["output"])}
            if dest_channel is None:
                dest_channel = {"target": dest_target}
                dest_anim["channels"].append(dest_channel)
            dest_channel["sampler"] = len(dest_anim["samplers"])
            dest_anim["samplers"].append(exact)
    packed.bin_chunk = bytes(data)
    output["buffers"][0]["byteLength"] = len(data)
