"""Build facial loops, a connected neck, and expression targets on the final mesh."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping

import bmesh
import bpy
from mathutils import Vector

from .neck import loft_neck

CANONICAL_HEAD_CENTER_Z = 1.545


@dataclass
class HeadMetrics:
    """Key 3D landmarks on the built head so eyes, lashes, brows, and hair align accurately."""

    center_z: float
    head_rx: float
    head_ry: float
    head_rz: float
    eye_center_x: float
    eye_center_z: float
    eye_rx: float
    eye_rz: float
    mouth_z: float
    mouth_rx: float
    chin_z: float
    top_z: float
    eye_contour_l: list[tuple[float, float, float]]  # 16 eyelid aperture pts on +X side (anatomical left)
    eye_contour_r: list[tuple[float, float, float]]  # 16 eyelid aperture pts on -X side (anatomical right)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / max(1e-8, edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _eval_anime_head_surface(
    nx: float,
    nz: float,
    p: Mapping[str, float],
) -> Vector:
    """Map normalized front-face coordinates (nx in [-1, 1], nz in [-1, 1]) to 3D anime head surface.

    Blender anatomical coords: +X left (.L), -X right (.R), -Y forward, +Z up. Head centered at (0, 0, 1.545).
    """
    cz = CANONICAL_HEAD_CENTER_Z
    rx = 0.086 * p["head_width_scale"]
    rz = 0.106 * p["head_height_scale"]
    ry = 0.094 * p["head_width_scale"]

    # Map (nx, nz) onto front hemisphere with superellipse anime flatness
    r2 = nx * nx + nz * nz
    # Clamp inside unit disc smoothly for outer perimeter
    if r2 > 0.96:
        sc = math.sqrt(0.96 / r2)
        nx_c, nz_c = nx * sc, nz * sc
    else:
        nx_c, nz_c = nx, nz
    ny_front = math.sqrt(max(0.02, 1.0 - nx_c * nx_c - nz_c * nz_c))

    # Anime V-line jaw taper below eye line (nz < 0) with crisp anime cheek-to-chin angle (less round/puffy)
    t_low = max(0.0, -nz_c)
    chin_sharp = float(p.get("chin_sharpness", 0.55))
    taper_base = 0.44 + 0.14 * chin_sharp - 0.18 * (p["jaw_width_scale"] - 0.90)
    # Sharper transition below cheek (t_low > 0.30) creates an authentic anime V-jaw instead of an oval egg
    jaw_taper = 1.0 - taper_base * (t_low ** (1.28 - 0.12 * chin_sharp))
    chin_pinch = _smoothstep(0.68, 0.98, t_low) * 0.11 * chin_sharp
    jaw_taper = max(0.26, jaw_taper - chin_pinch)
    # Subtle high cheekbone contour (kept compact so face doesn't look puffy/round)
    cheek_w = math.exp(-((abs(nx_c) - 0.56) / 0.22) ** 2 - ((nz_c + 0.18) / 0.18) ** 2)
    jaw_taper += 0.040 * p["cheek_fullness"] * cheek_w

    x = nx_c * rx * jaw_taper
    z = cz + nz_c * rz * (1.0 + (p["chin_length_scale"] - 1.0) * (t_low ** 1.5))

    # Anime-flat front plane with subtle sculptural cheekbone, brow-ridge, & orbital relief
    flat_ny = ny_front ** 0.88
    y = -flat_ny * ry
    # Gentle brow-ridge forward plane above eyes for 3/4 & profile depth
    brow_w = math.exp(-((abs(nx_c) - 0.30) / 0.28) ** 2 - ((nz_c - 0.14) / 0.12) ** 2)
    y -= 0.0022 * brow_w
    cheek_plane = math.exp(-((abs(nx_c) - 0.46) / 0.24) ** 2 - ((nz_c + 0.24) / 0.20) ** 2)
    y -= 0.0038 * p["cheek_fullness"] * cheek_plane
    orbital_dip = math.exp(-((abs(nx_c) - 0.35) / 0.18) ** 2 - ((nz_c + 0.06) / 0.12) ** 2)
    y += 0.0014 * orbital_dip

    # A sagittal section through the dental arch and mental prominence.
    # Keep the lower face petite so lips sit softly ahead of a delicate recessed anime chin (true E-line).
    arch = math.exp(-(nx_c / 0.44) ** 2)
    weight = _smoothstep(0.18, 0.82, t_low) * arch
    dental_plane = -ry * (0.915 - 0.205 * t_low)
    y += weight * (dental_plane - y)
    chin_w = math.exp(-(nx_c / 0.20) ** 2 - ((nz_c + 0.855) / 0.088) ** 2)
    y -= 0.0018 * chin_w

    # Crisp anime E-line nose: gentle glabella -> straight narrow bridge -> dainty sharp tip -> clean columella undercut
    nz_nose = -0.245 + (p["nose_height_offset_mm"] * 0.001) / rz
    bridge_smooth = float(p.get("nose_bridge_smoothness", 0.65))
    glabella_dip = math.exp(-(nx_c / 0.12) ** 2 - ((nz_c - 0.04) / 0.080) ** 2)
    dz_n = nz_c - nz_nose
    # Straighter linear-to-smooth nose bridge above tip, sharp crisp undercut below tip (no rounded beak!)
    if dz_n >= 0.0:
        bridge_len = 0.22 + 0.04 * bridge_smooth
        t_br = max(0.0, 1.0 - dz_n / bridge_len)
        nose_v = t_br ** 1.35
    else:
        under_len = 0.036 + 0.008 * bridge_smooth
        nose_v = math.exp(-((dz_n / under_len) ** 2))
    # Narrow sculpted lateral ridge (crisp anime nose tip in 3/4 & profile, subtle in front)
    lat_w = 0.060 + 0.008 * bridge_smooth + 0.010 * max(0.0, min(1.0, dz_n / 0.18))
    nose_tip = math.exp(-((nx_c / lat_w) ** 2)) * nose_v
    philtrum_dip = math.exp(-(nx_c / 0.095) ** 2 - ((nz_c - (nz_nose - 0.095)) / 0.055) ** 2)
    nose_proj = p["nose_projection_mm"] * 0.00084
    front_mask = _smoothstep(0.32, 0.72, ny_front)
    y -= (nose_proj * nose_tip - 0.0020 * glabella_dip - 0.0022 * philtrum_dip) * front_mask

    # Crisp anime upper/lower lip silhouette on the E-line + subtle mentolabial dip above chin
    nz_mouth = -0.525
    lip_w = math.exp(-(abs(nx_c) / 0.14) ** 2.6)
    u_lip = math.exp(-((nz_c - (nz_mouth + 0.046)) / 0.034) ** 2)
    lip_cleft = math.exp(-((nz_c - nz_mouth) / 0.016) ** 2)
    l_lip = math.exp(-((nz_c - (nz_mouth - 0.046)) / 0.038) ** 2)
    mentolabial = math.exp(-((nz_c - (nz_mouth - 0.155)) / 0.052) ** 2)
    y -= (0.0033 * u_lip - 0.0014 * lip_cleft + 0.0030 * l_lip - 0.0020 * mentolabial) * lip_w * front_mask

    return Vector((x, y, z))


def _eye_ring_point(
    angle_idx: int,
    ring_scale: float,
    ex: float,
    ez: float,
    erx: float,
    erz: float,
    outer_lift: float,
) -> tuple[float, float]:
    """Return 2D normalized (nx, nz) point on a 16-vertex almond-shaped anime eye ring.

    angle_idx 0..15 starts at inner corner (left of right-eye), goes over upper lid to outer
    corner (idx=8), then under lower lid back to inner corner.
    """
    # Map 0..15 smoothly around almond contour:
    # 0 = inner corner (-1, -0.10), 4 = upper peak (+0.05, +1.0), 8 = outer corner (+1, +outer_lift), 12 = lower mid (0, -0.92)
    theta = math.pi - (2.0 * math.pi * angle_idx / 16.0)  # pi (inner) -> pi/2 (top) -> 0 (outer) -> -pi/2 (bot)
    ct = math.cos(theta)
    st = math.sin(theta)
    # Crisp composed anime eye contour: clean lifted outer corner (no droop, no wide outer pocket).
    # Lower lid sweeps steadily upward toward the outer corner so the outer end tapers cleanly.
    outer_t = max(0.0, ct)
    inner_t = max(0.0, -ct)
    corner_lift = outer_lift * (outer_t ** 1.15) * 0.92
    if st >= 0.0:
        lx = ct
        # Smooth arched upper lid that peaks slightly inward-center and sweeps cleanly to lifted outer corner
        lz = (st ** 0.72) * 0.96 + corner_lift - 0.18 * (inner_t ** 1.3)
    else:
        lx = ct
        # Taut lower lid that pinches upward on the outer half so the outer eye corner is crisp & lifted
        outer_pinch = 1.0 - 0.42 * (outer_t ** 1.2)
        lz = -((-st) ** 1.18) * 0.68 * outer_pinch + corner_lift * 0.85 - 0.10 * inner_t
    return ex + lx * erx * ring_scale, ez + lz * erz * ring_scale


def _mouth_half_point(
    idx: int,
    ring_scale: float,
    mz: float,
    mrx: float,
    mrz: float,
    mouth_smile: float = 0.0,
) -> tuple[float, float]:
    """Return 2D (nx, nz) on the right half (nx >= 0) of a 12-vertex mouth loop (7 verts: idx 0..6).

    idx=0: top center (nx=0, +mrz), idx=3: right corner (+mrx, 0), idx=6: bottom center (nx=0, -mrz).
    """
    # Angle from +pi/2 (top center) to -pi/2 (bottom center) through 0 (right corner)
    theta = (math.pi / 2.0) - (math.pi * idx / 6.0)
    lx = math.cos(theta)
    lz = math.sin(theta)
    smile_weight = 0.55 if ring_scale > 1.0 else 1.0
    smile_lift = mouth_smile * 0.026 * (lx * lx) * smile_weight
    return lx * mrx * ring_scale, mz + lz * mrz * ring_scale + smile_lift


def build_anime_head_mesh(
    params: Mapping[str, float],
    name: str = "AnimeHead",
    neck_base: list[Vector] | None = None,
    materials: tuple[bpy.types.Material, ...] = (),
) -> tuple[bpy.types.Object, HeadMetrics]:
    """Build an all-quad anime head with concentric eye/mouth loops, mouth cavity, cranium, neck, and normal transfer."""
    bm = bmesh.new()

    # Normalized face-plane layout for right half (nx in [0, 0.96], nz in [-0.96, 0.92])
    ex = 0.355 * params["eye_spacing_scale"]
    ez = -0.072 + (float(params.get("eye_height_offset_mm", 0.0)) * 0.001) / (0.106 * params["head_height_scale"])
    erx = 0.205 * params["eye_width_scale"]
    erz = 0.104 * params["eye_height_scale"]
    outer_lift = params["eye_outer_lift"]

    mz = -0.525
    mrx = 0.128 * params["mouth_width_scale"]
    mrz = 0.0022  # delicately closed neutral anime mouth (soft line, opens cleanly on expression keys)

    # --- 1. Right-half structured 2D face grid (9 cols x 11 rows) ---
    # Eye hole occupies grid cols 2..6 (4 edges wide) x rows 4..8 (4 edges tall) -> 16 boundary edges!
    # Mouth hole occupies grid cols 0..2 (2 edges wide) x rows 1..3 (2 edges tall) -> 6 boundary edges (open on col 0)!
    # Strictly monotonically increasing X columns so face grid never folds or self-intersects
    c2 = max(0.035, ex - erx * 1.48)
    c1 = c2 * 0.52
    c6 = min(0.74, ex + erx * 1.48)
    cols_x = [
        0.00,
        c1,
        c2,
        ex - erx * 0.42,
        ex,
        ex + erx * 0.50,
        c6,
        0.82,
        0.95,
    ]
    rows_z = [
        -0.94,                # 0: chin / jaw bottom
        mz - 0.145,           # 1: below mouth
        mz,                   # 2: mouth mid
        mz + 0.135,           # 3: above mouth / nose base
        ez - erz * 1.72,      # 4: under eye / cheek
        ez - erz * 0.85,      # 5: eye lower mid
        ez,                   # 6: eye mid
        ez + erz * 0.85,      # 7: eye upper mid
        ez + erz * 1.72,      # 8: brow line
        0.58,                 # 9: forehead
        0.88,                 # 10: upper forehead / hairline
    ]

    # Intermediate full-width rings sample the chin and nose before subdivision.
    # Fractional row numbers retain the eye and mouth boundary indices below.
    mouth_border = mrx * 1.62
    lower_cols = cols_x.copy()
    lower_cols[1:4] = [mouth_border * 0.53, mouth_border, max(cols_x[3], mouth_border + 0.055)]
    rows = dict(enumerate(rows_z))
    nose_z = -0.245 + params["nose_height_offset_mm"] * 0.001 / (0.106 * params["head_height_scale"])
    rows.update({0.33: -0.85, 0.67: -0.765, 3.34: -0.32, 3.68: -0.285})
    grid = {}
    for r, gz in sorted(rows.items()):
        row = []
        for c, gx in enumerate(cols_x):
            if (2 < c < 6 and 4 < r < 8) or (c < 2 and r == 2):
                row.append(None)
                continue
            # At the nose the rows follow its height control. Toward the eyes
            # the same rows follow the lower orbital margin.
            medial = max(0.0, 1.0 - c / 2)
            if 3 < r <= 4:
                t = r - 3
                gz_local = (1 - medial) * (rows_z[3] + t * (rows_z[4] - rows_z[3])) + medial * (
                    rows_z[3] + t * (nose_z - rows_z[3])
                )
            else:
                gz_local = gz
            t = min(1.0, max(0.0, r - 3))
            gx = (1 - t) * lower_cols[c] + t * gx
            # The mouth rows turn toward the cheek rather than crossing it horizontally.
            cheek = math.sin(math.pi * _smoothstep(0.19, 0.87, gx))
            gz_local += 0.09 * cheek * _smoothstep(0, 3, r) * (1 - _smoothstep(3, 4, r))
            scale = min(1.0, 0.95 / max(1e-8, math.hypot(gx, gz_local)))
            row.append(bm.verts.new(_eval_anime_head_surface(gx * scale, gz_local * scale, params)))
        grid[r] = row

    ordered_rows = sorted(grid)
    for r, following in zip(ordered_rows, ordered_rows[1:]):
        for c in range(len(cols_x) - 1):
            if (2 <= c < 6 and 4 <= r < 8) or (c < 2 and 1 <= r < 3):
                continue
            bm.faces.new([grid[r][c], grid[r][c + 1], grid[following][c + 1], grid[following][c]])

    # --- 2. Eye concentric loops (16 vertices x 3 rings + socket recess) ---
    # Perimeter of eye hole in grid (16 vertices, starting at inner corner (r=6,c=2), going UP -> RIGHT -> DOWN -> LEFT):
    eye_grid_ring = [
        grid[6][2], grid[7][2], grid[8][2], grid[8][3],
        grid[8][4], grid[8][5], grid[8][6], grid[7][6],
        grid[6][6], grid[5][6], grid[4][6], grid[4][5],
        grid[4][4], grid[4][3], grid[4][2], grid[5][2],
    ]

    # Turn the outer orbit into a rounded transition. The upper arc flows into
    # the brow, the lateral arc into the temple and the lower arc into the cheek.
    for index, vertex in enumerate(eye_grid_ring):
        nx, nz = _eye_ring_point(index, 1.61, ex, ez, erx, erz, outer_lift)
        theta = math.pi - math.tau * index / 16
        nz -= 0.055 * max(0, -math.sin(theta))
        nx = max(0.006, min(0.81, nx))
        vertex.co = vertex.co.lerp(_eval_anime_head_surface(nx, nz, params), 0.42)

    eye_rings: list[list[bmesh.types.BMVert]] = [eye_grid_ring]
    eye_ring_specs = [
        (min(1.38, (ex - c2) / erx * 0.97, (c6 - ex) / erx * 0.97), 0.0000),  # outer orbital loop
        (1.12, -0.0003), # slight upper/lower eyelid fullness
        (1.00, 0.0000),  # flush eyelid aperture rim
        (0.96, 0.0007),  # tight socket lip so 3/4 view never reveals an exposed inner skin wall
    ]
    for r_scale, y_recess in eye_ring_specs:
        ring = []
        for idx in range(16):
            nx, nz = _eye_ring_point(idx, r_scale, ex, ez, erx, erz, outer_lift)
            co = _eval_anime_head_surface(nx, nz, params)
            # Keep inner-corner recess nearly flush so 3/4 view never exposes inner skin wall
            inner_fade = 0.15 if idx in (0, 1, 15) else 1.0
            co.y += y_recess * inner_fade
            ring.append(bm.verts.new(co))
        eye_rings.append(ring)

    for k in range(len(eye_rings) - 1):
        ra, rb = eye_rings[k], eye_rings[k + 1]
        for i in range(16):
            j = (i + 1) % 16
            bm.faces.new([ra[i], ra[j], rb[j], rb[i]])

    # --- 3. Mouth concentric loops (7 vertices half-loop x 2 rings + interior mouth cavity) ---
    # Perimeter of mouth hole in grid (7 vertices: top-center -> right -> bottom-center):
    mouth_grid_half = [
        grid[3][0], grid[3][1], grid[3][2],
        grid[2][2],
        grid[1][2], grid[1][1], grid[1][0],
    ]
    mouth_rings: list[list[bmesh.types.BMVert]] = [mouth_grid_half]
    mouth_ring_specs = [
        (1.48, 0.045, 0.0000),  # outer lip bed
        (1.14, 0.029, -0.0011),  # rounded volume of both lips
        (1.00, mrz, -0.0003),  # lip opening
        (0.90, mrz * 0.85, 0.0009),  # wet edge
        (0.76, mrz * 0.80, 0.0032),  # mouth cavity
    ]
    mouth_smile = float(params.get("mouth_smile", 0.0))
    for r_scale, lip_height, y_recess in mouth_ring_specs:
        ring = []
        for idx in range(7):
            nx, nz = _mouth_half_point(idx, r_scale, mz, mrx, lip_height, mouth_smile=mouth_smile)
            corner_fade = 0.0 if idx == 3 else (0.35 if idx in (2, 4) else (0.80 if idx in (1, 5) else 1.0))
            co = _eval_anime_head_surface(nx, nz, params)
            if idx in (0, 6):
                co.x = 0.0
            co.y += y_recess * corner_fade
            ring.append(bm.verts.new(co))
        mouth_rings.append(ring)

    for k in range(len(mouth_rings) - 1):
        ra, rb = mouth_rings[k], mouth_rings[k + 1]
        for i in range(6):
            f = bm.faces.new([ra[i], ra[i + 1], rb[i + 1], rb[i]])
            if k >= 3 and len(materials) > 1:
                f.material_index = 1

    # Close back of mouth cavity (3 quads connecting upper half [0..3] to lower half [6..3] via midpoint)
    mc = mouth_rings[-1]
    mc_mid = [
        bm.verts.new(Vector((0.0, mc[0].co.y + 0.004, (mc[0].co.z + mc[6].co.z) * 0.5))),
        bm.verts.new(Vector((mc[1].co.x * 0.65, mc[1].co.y + 0.003, (mc[1].co.z + mc[5].co.z) * 0.5))),
        bm.verts.new(Vector((mc[2].co.x * 0.75, mc[2].co.y + 0.002, (mc[2].co.z + mc[4].co.z) * 0.5))),
    ]
    for verts in (
        [mc[0], mc[1], mc_mid[1], mc_mid[0]], [mc[1], mc[2], mc_mid[2], mc_mid[1]],
        [mc[2], mc[3], mc[4], mc_mid[2]], [mc_mid[0], mc_mid[1], mc[5], mc[6]],
        [mc_mid[1], mc_mid[2], mc[4], mc[5]],
    ):
        face = bm.faces.new(verts)
        face.material_index = 1 if len(materials) > 1 else 0

    # --- 4. Wrap front face perimeter into smooth cranium & back of head (right half) ---
    # Outer perimeter of front grid (from top-center (r=10,c=0) -> right edge -> chin (r=0,c=0)):
    # Top edge: (10,0)..(10,8) [9 verts]; Right edge: (9,8)..(0,8) [10 verts]; Bottom edge: (0,7)..(0,0) [8 verts]
    front_perim: list[bmesh.types.BMVert] = (
        [grid[10][c] for c in range(0, 9)]
        + [grid[r][8] for r in reversed(ordered_rows[:-1])]
        + [grid[0][c] for c in range(7, -1, -1)]
    )
    n_p = len(front_perim)
    perimeter_steps = [*range(9), *(18 - r for r in reversed(ordered_rows[:-1])), *range(19, 27)]

    cz = CANONICAL_HEAD_CENTER_Z
    rx = 0.086 * params["head_width_scale"]
    rz = 0.106 * params["head_height_scale"]
    ry = 0.094 * params["head_width_scale"]

    # Extrude 4 cranium rings from front perimeter around to back-centerline (X = 0, Y > 0)
    cranium_rings: list[list[bmesh.types.BMVert]] = [front_perim]
    sweep_steps = [0.25, 0.52, 0.78, 1.00]
    chin_z_ref = front_perim[-1].co.z
    for step_t in sweep_steps:
        ring = []
        for idx, pv in enumerate(front_perim):
            u = perimeter_steps[idx] / 26
            if u <= 0.74:
                # Top forehead -> occiput -> base of skull
                merid_angle = math.pi * (0.10 + 0.72 * (u / 0.74))
                by = ry * 1.05 * math.sin(merid_angle)
                bz = cz + rz * 1.02 * math.cos(merid_angle)
            else:
                # Jawline -> smoothly tucks UP & BACK into neck underside (never drops below chin!)
                t_jaw = (u - 0.74) / 0.26
                by = ry * 0.55 * (1.0 - t_jaw) + 0.012 * t_jaw
                bz = (cz - rz * 0.84) * (1.0 - t_jaw) + (chin_z_ref + 0.010) * t_jaw

            ang = step_t * (math.pi * 0.5)
            cx = pv.co.x * math.cos(ang)
            cy = pv.co.y * (1.0 - step_t) + by * step_t + 0.010 * math.sin(step_t * math.pi) * (1.0 - abs(2 * u - 1))
            cz_p = pv.co.z * (1.0 - step_t) + bz * step_t + 0.006 * math.sin(step_t * math.pi) * max(0.0, 1.0 - u * 1.3)
            if step_t >= 0.999 or idx in (0, n_p - 1):
                cx = 0.0
            jaw_lift = _smoothstep(0.66, 0.84, u) * (1.0 - _smoothstep(0.90, 1.0, u))
            cz_p += 0.012 * jaw_lift * math.sin(ang)
            ring.append(bm.verts.new((cx, cy, cz_p)))
        cranium_rings.append(ring)

    neck_junction = 18
    for k in range(len(cranium_rings) - 1):
        ra, rb = cranium_rings[k], cranium_rings[k + 1]
        for i in range(n_p - 1):
            if neck_base and perimeter_steps[i] >= neck_junction:
                continue
            bm.faces.new([ra[i], rb[i], rb[i + 1], ra[i + 1]])
    unused = [vertex for vertex in bm.verts if not vertex.link_edges]
    if unused:
        bmesh.ops.delete(bm, geom=unused, context="VERTS")
    neck_boundary = bm.edges.layers.int.new("NeckBoundary")
    if neck_base:
        guides = [*front_perim[perimeter_steps.index(neck_junction):],
                  *(ring[perimeter_steps.index(neck_junction)] for ring in cranium_rings[1:])]
        guide_set = set(guides)
        for edge in bm.edges:
            if edge.is_boundary and all(vertex in guide_set for vertex in edge.verts):
                edge[neck_boundary] = 1

    # Record canonical eye aperture contours (+X = anatomical left .L, -X = anatomical right .R)
    eye_rim_l_coords = [v.co.copy() for v in eye_rings[3]]
    eye_rim_r_coords = [Vector((-co.x, co.y, co.z)) for co in eye_rim_l_coords]

    # --- 5. Mirror right half -> full symmetric head & weld X=0 seam cleanly ---
    for v in bm.verts:
        if abs(v.co.x) < 1e-8:
            v.co.x = 0.0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    geom_all = list(bm.verts) + list(bm.edges) + list(bm.faces)
    dup = bmesh.ops.duplicate(bm, geom=geom_all)
    dup_verts = [g for g in dup["geom"] if isinstance(g, bmesh.types.BMVert)]
    for v in dup_verts:
        v.co.x = -v.co.x
    bmesh.ops.remove_doubles(bm, verts=[v for v in bm.verts if v.co.x == 0.0], dist=1e-7)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    chin_z = min(v.co.z for v in bm.verts)
    if neck_base:
        loft_neck(
            bm, [edge for edge in bm.edges if edge[neck_boundary] and edge.is_boundary], neck_base,
            jaw_recess=params.get("jaw_recess", 0.85), jaw_throat_rise_deg=params.get("jaw_throat_rise_deg", 8.0),
        )
    bm.edges.layers.int.remove(neck_boundary)

    # Assign clean front-projected UV map (u in [0,1], v in [0,1]) for face texture & SDF shadow map
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for face in bm.faces:
        for loop in face.loops:
            co = loop.vert.co
            # Project front hemisphere cleanly into [0,1]^2; back hemisphere clamps near edges
            u = 0.5 + (co.x / (rx * 2.15))
            v = 0.5 + ((co.z - cz) / (rz * 2.15))
            if co.y > 0.02 or co.z < chin_z - 0.002:
                # Push back-of-head UVs to clean skin margin at bottom-left
                u, v = 0.03, 0.03
            loop[uv_layer].uv = (max(0.0, min(1.0, u)), max(0.0, min(1.0, v)))

    mesh = bpy.data.meshes.new(name)
    for material in materials:
        mesh.materials.append(material)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    for poly in obj.data.polygons:
        poly.use_smooth = True

    # Realize a single refinement step before creating expression targets. The
    # resulting facial topology is the editable mesh and is exported directly.
    subdiv = obj.modifiers.new("Refine facial cage", "SUBSURF")
    subdiv.levels = 1
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=subdiv.name)

    # --- 6. Expression Shape Keys on head mesh ---
    _add_head_expression_keys(obj, params, cz, rx, rz, ex, ez, erx, erz, mz, mrx)

    # --- 7. Ellipsoid Normal Transfer (smooth stylized facial shading) ---
    if params.get("normal_transfer_strength", 0.92) > 0.0:
        _apply_ellipsoid_normal_transfer(obj, cz, rx, ry, rz, float(params.get("normal_transfer_strength", 0.92)))

    zs = [v.co.z for v in obj.data.vertices]
    metrics = HeadMetrics(
        center_z=cz,
        head_rx=rx,
        head_ry=ry,
        head_rz=rz,
        eye_center_x=ex * rx,
        eye_center_z=cz + ez * rz,
        eye_rx=erx * rx,
        eye_rz=erz * rz,
        mouth_z=cz + mz * rz,
        mouth_rx=mrx * rx,
        chin_z=chin_z if neck_base else min(zs),
        top_z=max(zs),
        eye_contour_l=[(c.x, c.y, c.z) for c in eye_rim_l_coords],
        eye_contour_r=[(c.x, c.y, c.z) for c in eye_rim_r_coords],
    )
    return obj, metrics


def _add_head_expression_keys(
    obj: bpy.types.Object,
    params: Mapping[str, float],
    cz: float,
    rx: float,
    rz: float,
    ex: float,
    ez: float,
    erx: float,
    erz: float,
    mz: float,
    mrx: float,
) -> None:
    """Create Basis + smile, surprised, serious, blink shape keys on the editable control cage."""
    obj.shape_key_clear()
    obj.shape_key_add(name="Basis", from_mix=False)
    base_cos = [v.co.copy() for v in obj.data.vertices]

    eye_cx = ex * rx
    eye_cz = cz + ez * rz
    eye_w = erx * rx
    eye_h = erz * rz
    mouth_cz = _eval_anime_head_surface(0.0, mz, params).z
    mouth_w = mrx * rx

    for expr in ("smile", "surprised", "serious", "blink"):
        sk = obj.shape_key_add(name=expr, from_mix=False)
        for v_sk, co in zip(sk.data, base_cos):
            x, y, z = co.x, co.y, co.z
            if y > 0.0:
                v_sk.co = co
                continue
            ax = abs(x)
            # Distance in eye-local normalized coords
            ex_n = (ax - eye_cx) / max(1e-5, eye_w)
            ez_n = (z - eye_cz) / max(1e-5, eye_h)
            w_eye_x = math.exp(-(ex_n / 1.15) ** 2)
            w_upper_lid = w_eye_x * math.exp(-((ez_n - 0.85) / 0.65) ** 2)
            w_lower_lid = w_eye_x * math.exp(-((ez_n + 0.85) / 0.65) ** 2)

            # Distance in mouth-local normalized coords
            mx_n = ax / max(1e-5, mouth_w)
            mz_n = (z - mouth_cz) / 0.012
            w_mouth_x = math.exp(-(mx_n / 1.25) ** 2)
            w_mouth_corner = math.exp(-((mx_n - 0.95) / 0.45) ** 2) * math.exp(-(mz_n / 1.2) ** 2)
            w_upper_lip = w_mouth_x * math.exp(-((mz_n - 0.6) / 1.0) ** 2)
            w_lower_lip = w_mouth_x * math.exp(-((mz_n + 0.6) / 1.0) ** 2)

            dz, dy = 0.0, 0.0
            if expr == "blink":
                dz -= eye_h * 1.48 * w_upper_lid
                dz += eye_h * 0.12 * w_lower_lid
            elif expr == "smile":
                dz += eye_h * 0.28 * w_lower_lid
                dz += 0.0042 * w_mouth_corner
                dy += 0.0020 * w_mouth_corner
                dz += 0.0012 * w_upper_lip
                dz -= 0.0018 * w_lower_lip
            elif expr == "surprised":
                dz += eye_h * 0.22 * w_upper_lid
                dz -= eye_h * 0.14 * w_lower_lid
                lip_side = math.tanh((z - mouth_cz) / 0.00032)
                opening = math.exp(-(mx_n / 0.76) ** 4 - mz_n ** 2)
                dz += opening * (0.0058 * lip_side - 0.0022)
            elif expr == "serious":
                dz -= eye_h * 0.24 * w_upper_lid
                dz -= 0.0018 * w_mouth_corner

            v_sk.co = Vector((x, y + dy, z + dz))

    obj.active_shape_key_index = 0
    for kb in obj.data.shape_keys.key_blocks:
        if kb.name != "Basis":
            kb.value = 0.0


def _apply_ellipsoid_normal_transfer(
    head_obj: bpy.types.Object,
    cz: float,
    rx: float,
    ry: float,
    rz: float,
    strength: float,
) -> None:
    """Transfer clean outward ellipsoid normals onto cheeks/forehead while keeping nose & lip shading crisp."""
    vg = head_obj.vertex_groups.new(name="SmoothNormalMask")
    for idx, v in enumerate(head_obj.data.vertices):
        x, y, z = v.co.x, v.co.y, v.co.z
        w = 1.0
        if y < -0.03:
            nose_w = math.exp(-(x / 0.011) ** 2 - ((z - (cz - 0.024)) / 0.020) ** 2)
            # Keep mouth corners fully smooth-normal blended (only preserve subtle central lip contour)
            lip_w = math.exp(-(x / 0.009) ** 2 - ((z - (cz - 0.055)) / 0.010) ** 2) * 0.45
            w = max(0.28, 1.0 - 0.72 * max(nose_w, lip_w))
        # The ellipsoid ends at the chin. Neck normals follow the loft.
        w *= _smoothstep(cz - rz * 0.86, cz - rz * 0.55, z)
        vg.add([idx], w, "REPLACE")

    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32, radius=1.0, location=(0.0, 0.0, cz))
    proxy = bpy.context.active_object
    proxy.name = f"{head_obj.name}_NormalProxy"
    proxy.scale = (rx * 1.15, ry * 1.15, rz * 1.15)
    bpy.ops.object.transform_apply(scale=True)
    for p in proxy.data.polygons:
        p.use_smooth = True

    mod = head_obj.modifiers.new("AnimeNormalTransfer", "DATA_TRANSFER")
    mod.object = proxy
    mod.use_loop_data = True
    mod.data_types_loops = {"CUSTOM_NORMAL"}
    mod.loop_mapping = "NEAREST_POLYNOR"
    mod.mix_factor = strength
    mod.vertex_group = "SmoothNormalMask"

    bpy.ops.object.select_all(action="DESELECT")
    head_obj.select_set(True)
    bpy.context.view_layer.objects.active = head_obj
    bpy.ops.object.modifier_apply(modifier=mod.name)

    bpy.data.objects.remove(proxy, do_unlink=True)
