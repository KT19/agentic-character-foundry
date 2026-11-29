"""Read, write and measure embedded character GLB assets."""
from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GLB_MAGIC = 0x46546C67  # 'glTF'
CHUNK_JSON = 0x4E4F534A  # 'JSON'
CHUNK_BIN = 0x004E4942   # 'BIN\0'


@dataclass
class GlbParsedData:
    """Parsed glTF JSON dictionary and optional BIN payload bytes."""

    gltf: dict[str, Any]
    bin_chunk: bytes


def read_glb(path: Path) -> GlbParsedData:
    """Read and validate a glTF 2.0 binary (.glb) file."""
    data = path.read_bytes()
    if len(data) < 20:
        raise ValueError(f"Invalid GLB file (too small): {path}")

    magic, version, total_len = struct.unpack_from("<3I", data, 0)
    if magic != GLB_MAGIC or version != 2:
        raise ValueError(f"Unsupported GLB header in {path}: magic={hex(magic)}, version={version}")

    offset = 12
    gltf_json: dict[str, Any] = {}
    bin_bytes = b""

    while offset + 8 <= min(len(data), total_len):
        chunk_len, chunk_type = struct.unpack_from("<2I", data, offset)
        offset += 8
        payload = data[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == CHUNK_JSON:
            gltf_json = json.loads(payload.decode("utf-8").rstrip("\x00 "))
        elif chunk_type == CHUNK_BIN:
            bin_bytes = payload

    return GlbParsedData(gltf=gltf_json, bin_chunk=bin_bytes)


def write_glb(path: Path, gltf: dict[str, Any], bin_chunk: bytes) -> None:
    """Serialize glTF JSON + BIN chunk into a valid 4-byte aligned .glb file."""
    json_raw = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    json_pad = (4 - (len(json_raw) % 4)) % 4
    json_padded = json_raw + (b" " * json_pad)

    bin_pad = (4 - (len(bin_chunk) % 4)) % 4
    bin_padded = bin_chunk + (b"\x00" * bin_pad)

    has_bin = len(bin_padded) > 0
    total_length = 12 + 8 + len(json_padded) + ((8 + len(bin_padded)) if has_bin else 0)

    header = struct.pack("<3I", GLB_MAGIC, 2, total_length)
    json_header = struct.pack("<2I", len(json_padded), CHUNK_JSON)
    parts = [header, json_header, json_padded]
    if has_bin:
        parts.append(struct.pack("<2I", len(bin_padded), CHUNK_BIN))
        parts.append(bin_padded)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(parts))


def mesh_budget(gltf: dict) -> dict:
    meshes = gltf.get("meshes", [])
    accessors = gltf.get("accessors", [])
    draws = triangles = missing_uv = 0
    for node in gltf.get("nodes", []):
        if "mesh" not in node:
            continue
        for prim in meshes[node["mesh"]]["primitives"]:
            draws += 1
            attrs = prim["attributes"]
            missing_uv += "TEXCOORD_0" not in attrs
            count = accessors[prim.get("indices", attrs["POSITION"])]["count"]
            mode = prim.get("mode", 4)
            if mode == 4:
                triangles += count // 3
            elif mode in (5, 6):
                triangles += max(0, count - 2)
    return dict(triangles=triangles, primitive_instances=draws, meshes=len(meshes),
                materials=len(gltf.get("materials", [])), primitives_without_uv=missing_uv)
