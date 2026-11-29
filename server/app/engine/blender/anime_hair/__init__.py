"""Reusable procedural ribbon hair engine (cupped strands, UV fiber shading, BVH draping & scalp conforming)."""
from .drape import (
    clamp_strands_to_crown_dome,
    conform_strands_to_head,
    enforce_hair_mesh_clearance,
    relax_hair_strands_with_bvh,
)
from .physics import (
    BuiltHairChain,
    HairBoneColliderSpec,
    HairChainSpec,
    bake_hair_spring_chains,
    setup_hair_spring_chains,
)
from .ribbon import (
    HairStrandSpec,
    apply_hair_normal_transfer,
    build_anime_hair_material,
    build_hair_ribbon,
    build_scalp_crown_cap,
    map_hair_color_uv,
    sample_bezier_hair_ribbon,
)

__all__ = [
    "BuiltHairChain",
    "HairBoneColliderSpec",
    "HairChainSpec",
    "HairStrandSpec",
    "apply_hair_normal_transfer",
    "bake_hair_spring_chains",
    "build_anime_hair_material",
    "build_hair_ribbon",
    "build_scalp_crown_cap",
    "clamp_strands_to_crown_dome",
    "conform_strands_to_head",
    "enforce_hair_mesh_clearance",
    "map_hair_color_uv",
    "relax_hair_strands_with_bvh",
    "sample_bezier_hair_ribbon",
    "setup_hair_spring_chains",
]
