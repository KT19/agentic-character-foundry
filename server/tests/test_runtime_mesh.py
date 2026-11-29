from io import BytesIO

from PIL import Image

from app.engine.runtime_palette import pack_constant_materials
from app.engine.gltf_binary import mesh_budget
from app.workflows.runtime_mesh import _batch_rigid_siblings


def test_palette_preserves_uvs_and_pbr_parameters():
    primitives = [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "material": i} for i in range(2)]
    scene = {"meshes": [{"primitives": primitives}], "buffers": [{}],
             "accessors": [{"count": 3}, {"count": 3}],
             "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [0.5, 0, 0, 1]}},
                           {"pbrMetallicRoughness": {"roughnessFactor": 0.25, "metallicFactor": 0.5}}]}
    data = pack_constant_materials(scene, b"")
    material = scene["materials"][2]
    assert all(p["material"] == 2 and p["attributes"]["TEXCOORD_0"] == 1 for p in primitives)
    assert primitives[0]["attributes"]["TEXCOORD_1"] != primitives[1]["attributes"]["TEXCOORD_1"]
    for key, expected in (("baseColorTexture", [(188, 0, 0, 255), (255, 255, 255, 255)]),
                          ("metallicRoughnessTexture", [(255, 255, 255, 255), (255, 64, 128, 255)])):
        tex = material["pbrMetallicRoughness"][key]
        view = scene["bufferViews"][scene["images"][scene["textures"][tex["index"]]["source"]]["bufferView"]]
        offset = view["byteOffset"]
        image = Image.open(BytesIO(data[offset:offset + view["byteLength"]]))
        assert tex["texCoord"] == 1
        assert [image.getpixel((i, 0)) for i in range(2)] == expected


def test_batching_keeps_instances_with_distinct_transforms():
    scene = {"nodes": [{"children": [1, 2, 3]}, {"mesh": 0}, {"mesh": 0}, {"mesh": 0, "scale": [2, 2, 2]}],
             "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
             "accessors": [{"count": 4}, {"count": 6}]}
    before = mesh_budget(scene)
    _batch_rigid_siblings(scene, [1, 2, 3])
    assert scene["nodes"][3]["mesh"] == 0
    assert len(scene["meshes"][scene["nodes"][1]["mesh"]]["primitives"]) == 2
    assert before["triangles"] == mesh_budget(scene)["triangles"] == 6


def test_signed_morph_playback_survives_unsigned_optimizer_output():
    from copy import deepcopy
    import struct

    from app.engine.gltf_binary import GlbParsedData
    from app.engine.morph_playback import restore_morph_playback

    mesh = {"primitives": [{"targets": [{}]}], "extras": {"targetNames": ["Fold"]}}
    source = GlbParsedData({
        "nodes": [{"name": "Panel", "mesh": 0}], "meshes": [mesh], "buffers": [{"byteLength": 16}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 8},
                        {"buffer": 0, "byteOffset": 8, "byteLength": 8}],
        "accessors": [{"bufferView": i, "componentType": 5126, "count": 2, "type": "SCALAR"} for i in range(2)],
        "animations": [{"name": "Motion", "samplers": [{"input": 0, "output": 1}],
                        "channels": [{"sampler": 0, "target": {"node": 0, "path": "weights"}}]}],
    }, struct.pack("<4f", 0, 1, -0.5, 0.75))
    packed = deepcopy(source)
    packed.bin_chunk = bytes(16)
    restore_morph_playback(source, packed)
    animation = packed.gltf["animations"][0]
    sampler = animation["samplers"][animation["channels"][0]["sampler"]]
    accessor = packed.gltf["accessors"][sampler["output"]]
    view = packed.gltf["bufferViews"][accessor["bufferView"]]
    assert struct.unpack_from("<2f", packed.bin_chunk, view["byteOffset"]) == (-0.5, 0.75)
