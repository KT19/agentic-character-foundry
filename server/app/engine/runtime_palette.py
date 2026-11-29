"""Bake constant opaque surface parameters into shared nearest-sampled palette textures."""
from collections import defaultdict
from io import BytesIO
import struct

from PIL import Image


def _srgb(value):
    return 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def _byte(value):
    return round(255 * max(0.0, min(1.0, value)))


def _eligible(material):
    if material.get("alphaMode", "OPAQUE") != "OPAQUE":
        return False
    if set(material) - {"name", "doubleSided", "alphaMode", "extensions", "emissiveFactor", "pbrMetallicRoughness"}:
        return False
    extensions = material.get("extensions", {})
    return (
        not set(extensions) - {"KHR_materials_specular", "KHR_materials_emissive_strength"}
        and not set(extensions.get("KHR_materials_specular", {})) - {"specularFactor"}
        and not set(extensions.get("KHR_materials_emissive_strength", {})) - {"emissiveStrength"}
        and not set(material.get("pbrMetallicRoughness", {})) - {"baseColorFactor", "roughnessFactor", "metallicFactor"}
    )


def pack_constant_materials(gltf: dict, payload: bytes) -> bytes:
    """Preserve the original UV set and sample a second UV at each material's texel center."""
    if {"KHR_animation_pointer", "KHR_materials_variants", "KHR_draco_mesh_compression"}.intersection(gltf.get("extensionsUsed", [])):
        return payload
    materials = gltf.get("materials", [])
    groups = defaultdict(lambda: defaultdict(list))
    for mesh in gltf.get("meshes", []):
        for prim in mesh["primitives"]:
            index = prim.get("material")
            attrs = prim["attributes"]
            if index is None or "TEXCOORD_0" not in attrs or "TEXCOORD_1" in attrs or not _eligible(materials[index]):
                continue
            groups[materials[index].get("doubleSided", False)][index].append(prim)
    groups = {side: entries for side, entries in groups.items() if len(entries) >= 2}
    if not groups:
        return payload

    data = bytearray(payload)
    def add_view(chunk):
        data.extend(b"\0" * (-len(data) % 4))
        views = gltf.setdefault("bufferViews", [])
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(chunk)})
        data.extend(chunk)
        return len(views) - 1

    samplers = gltf.setdefault("samplers", [])
    sampler = len(samplers)
    samplers.append(dict(magFilter=9728, minFilter=9728, wrapS=33071, wrapT=33071))

    def texture(colors):
        image = Image.new("RGBA", (len(colors), 1))
        image.putdata(colors)
        stream = BytesIO()
        image.save(stream, format="PNG")
        images = gltf.setdefault("images", [])
        images.append({"bufferView": add_view(stream.getvalue()), "mimeType": "image/png"})
        textures = gltf.setdefault("textures", [])
        textures.append({"sampler": sampler, "source": len(images) - 1})
        return {"index": len(textures) - 1, "texCoord": 1}

    for double_sided, entries in groups.items():
        colors, parameters, emission = [], [], []
        for column, (index, primitives) in enumerate(entries.items()):
            material = materials[index]
            pbr = material.get("pbrMetallicRoughness", {})
            rgba = pbr.get("baseColorFactor", (1, 1, 1, 1))
            colors.append(tuple(_byte(_srgb(c)) for c in rgba[:3]) + (_byte(rgba[3]),))
            ext = material.get("extensions", {})
            spec = ext.get("KHR_materials_specular", {}).get("specularFactor", 1.0)
            parameters.append((255, _byte(pbr.get("roughnessFactor", 1)), _byte(pbr.get("metallicFactor", 1)), _byte(spec)))
            intensity = ext.get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1)
            emission.append(tuple(c * intensity for c in material.get("emissiveFactor", (0, 0, 0))))
            uv = struct.pack("<2f", (column + 0.5) / len(entries), 0.5)
            uv_by_count = {}
            for prim in primitives:
                attrs = prim["attributes"]
                count = gltf["accessors"][attrs["POSITION"]]["count"]
                if count not in uv_by_count:
                    uv_by_count[count] = len(gltf["accessors"])
                    gltf["accessors"].append(dict(bufferView=add_view(uv * count), componentType=5126,
                                                  count=count, type="VEC2"))
                attrs["TEXCOORD_1"] = uv_by_count[count]
                prim["material"] = len(materials)
        factors = texture(parameters)
        extensions = {"KHR_materials_specular": {"specularTexture": factors}}
        peak = max(1.0, max(max(rgb) for rgb in emission))
        combined = dict(name="Surface palette", doubleSided=double_sided, extensions=extensions,
                        pbrMetallicRoughness={"baseColorTexture": texture(colors), "metallicRoughnessTexture": factors})
        if any(any(rgb) for rgb in emission):
            combined["emissiveTexture"] = texture([tuple(_byte(_srgb(c / peak)) for c in rgb) + (255,) for rgb in emission])
            combined["emissiveFactor"] = [1, 1, 1]
            if peak > 1:
                extensions["KHR_materials_emissive_strength"] = {"emissiveStrength": peak}
        materials.append(combined)
        used = gltf.setdefault("extensionsUsed", [])
        used.extend(key for key in extensions if key not in used)
    gltf["buffers"][0]["byteLength"] = len(data)
    return bytes(data)
