# Hierarchical Character Modeling

Hierarchical builds assemble a registered character from the inside out—starting from the rigged parametric base body and layering the head, hair, fitted garments, outer cloth, accessories, and props. Default body, face, and garment values come from the character's `recipe.json`; any fields supplied in the build spec override recipe defaults on a per-field basis. See [New Character Checklist](character_development.md#new-character-checklist).

## Assembly Inputs

| Field | Scope |
| --- | --- |
| `body_parameters`, `face_parameters` | Body and facial dimensions/ratios, facial materials, and shading |
| `arm_offset_cm` | Lateral offset from left/right clavicles (consumed by poses that support it) |
| `skirt_hem_z` | Base skirt hem height (consumed by assemblies that support it) |
| `layer_overrides` | Per-layer hem, flare, thickness, bending stiffness, damping, tension, mass, and collision clearance |
| `component_settings` | Recipe-declared component and motion adjustments (omitted entries fall back to `recipe.json`) |

Keys in `layer_overrides` must match names registered in `layer_names` in `recipe.json` and use valid `ClothLayerOverride` fields—unknown layer names or unknown fields fail input validation. For layers listed in `fitted_layer_fields`, `recipe.json` declares which override fields each fitted layer consumes, and any other valid fields supplied for those layers are surfaced in `unused_overrides` in the build result (other registered cloth layers consume overrides directly in their own assembly/cloth builders). See [character_assembly.py](../server/app/models/character_assembly.py).

## Layering, Contact, and Baking

1. **Base body, rig, and inner attachments**: Build the base body and rig, then attach the head, hair, and body-fitted garments. Neck cross-sections, hair roots, and garment pin anchors are queried directly from their parent components. See [parametric_body/](../server/app/engine/blender/parametric_body/), [anime_face/](../server/app/engine/blender/anime_face/), and [anime_hair/](../server/app/engine/blender/anime_hair/).
2. **Inside-out cloth layering**: Configure pin rows, colliders, initial clearance, bending, and damping on outer cloth layers. Hierarchical cloth baking evaluates inner deformed surfaces first so outer layers collide against already-baked inner geometry. When adding Geometry Nodes contact correction or display thickness (`Solidify`), verify both the modifier/bake order and post-correction clearance. See [hierarchical_cloth.py](../server/app/engine/blender/layered_outfit/hierarchical_cloth.py) and [layer_contact.py](../server/app/engine/blender/layer_contact.py).
3. **Secondary motion & moving colliders**: Register attachment anchors and optional colliders for hanging accessories and hair. When an accessory pushes against cloth, solve the accessory motion first and register its moving collider with Cloth before baking. Bake constant-length tethers last, once both endpoints are finalized. See [secondary_attachments.py](../server/app/engine/blender/secondary_attachments.py) and [flexible_tether.py](../server/app/engine/blender/flexible_tether.py).
4. **Timeline baking & frame-by-frame inspection**: Bind motions and ground-contact surfaces, bake poses and secondary dynamics into a unified timeline, and inspect all registered targets across every frame of the saved `.blend`. See [assembly_motion.py](../server/app/engine/blender/assembly_motion.py) and [assembly_inspection.py](../server/app/engine/blender/assembly_inspection.py).

If deep intersections already exist in the rest/initial pose, fix the garment pattern, attachment placement, or collider registration before tuning simulation parameters. When multiple colliders interact, measure fit and clearance from the innermost layer outward to isolate the root cause. For a concrete layered garment setup, see [Example · Selene](examples/selene.md).

## Build, Inspection, and Rendering

1. **Inspect defaults & static fit**: Run `assembly-profile` (MCP: `get_hierarchical_character_profile`) to check preset defaults, then verify body, face, hair, and garment fit in the rest pose.
2. **Visual look-dev comparison (optional)**: Use `visual-gallery` to render a contact sheet comparing body, face, component, or expression candidates (optionally alongside cropped concept art). Apply the chosen candidate's body, face, and component parameters to `recipe.json` with `apply-candidate` (`expression` is preview-only). See [Production and Review Workflow](workflow.md).
3. **Bake and inspect every frame**: Pass `--no-walk --bake-motions ...` (MCP: `render_walk: false`, `bake_motions: [...]`) so Walk is not rendered before inspection, then inspect `idle` and every baked clip on the saved `.blend` via `inspect-motion`. The default `frame_step: 1` evaluates **every frame**. Review both quantitative reports and rendered videos.
4. **Render engine policy (EEVEE vs. Cycles) & delivery**:
   - Use the fast default **`eevee`** (`--engine eevee`) during iterative verification of geometry, motion, and physics. When re-rendering the same saved build, EEVEE and Cycles evaluate the exact same baked physics cache; starting a new build with a different `--engine` re-bakes physics.
   - Switch to **`cycles`** (`--engine cycles`) for final lighting, material, and shader verification and for final `deliverables/` output (always using a fresh build ID).
   - CLI `deliver` requires a generated GLB, baked `walk` and `jump` motions, and rendered MP4 videos for all baked non-idle clips.

Example workflow run from `server/` (replace `your_character` with your registered preset ID; omit `--engine cycles` for fast EEVEE iteration):

```bash
preset=your_character
uv run python -m app.interfaces.modeling assembly-profile "$preset"
uv run python -m app.interfaces.modeling build-assembly --id character-final \
  --preset "$preset" --no-walk --bake-motions walk jump --engine cycles

blend=../scratch/exports/modeling/assemblies/character-final/character.blend
for motion in idle walk jump; do
  uv run python -m app.interfaces.modeling inspect-motion "$blend" --motion "$motion"
done
```

After verifying inspection results and stills, render motion videos and package the approved build with `deliver character-final --id character-delivery`:

```bash
for motion in walk jump; do
  uv run python -m app.interfaces.modeling render-assembly-motion character-final "$motion" --engine cycles
done
```

Build outputs are written to `scratch/exports/modeling/assemblies/<build_id>/`:
- `spec.json` — resolved build inputs
- `assembly_report.json` — clip frame ranges, camera settings, and static audit
- `renders/` — still renders (additional renders reuse the saved `character.blend` and stored camera definitions)
- `character.blend` & `character.glb` — because GLB deformation playback depends on assembly and export settings, verify playback in your target GLB viewer as well.

## Reading Inspection Reports

| Report Section | What to Check |
| --- | --- |
| `contacts`, `surface_quality` | Registered mesh-pair intersections, cloth self-intersections, pre-correction intersections, max displacement, and `moving_cloth_colliders` |
| `grips`, `arm_diagnostics` | Palm/finger-to-shaft clearance during hold ranges, out-of-grip intersections, wrist twist and joint bend angles |
| `grounded_ankle_step_mm` | Peak horizontal ankle displacement in consecutive frames where both sole samples for that foot are within 2 mm of the ground |
| `foot_trace`, `jump_trace` | Foot sole height, horizontal ankle travel, pelvis height, takeoff and landing frames |
| `secondary_motion` | Hair bone swing angles, tether slack and length error, ornament swing rotation, cloth bending |

- If `missing_meshes` or `missing_surfaces` appears, check target registrations against the saved scene.
- Use `measure-motion-quality` to compare cloth dihedral angle (`p95_dihedral_deg`), hem ripple (`hem_radial_ripple_mm`), hair centerline kinks (`max_centerline_turn_deg`), tip chattering (`chatter_vertices`), and single-frame jumps (`max_step_mm`). Passing `"*"` as the prefix audits topology across all renderable meshes (face types, near-zero-area faces, vertex valence, weight counts, UVs, and shape keys). Use `--reference-bone head` to isolate hair motion from head motion. See [motion_quality.py](../server/app/engine/blender/motion_quality.py).
- Use `measure-face-profile` with `--underside-depths-mm` to measure underside midline Z along head-local Y coordinates (negative Y is forward; adjust head mesh name and Y samples per character). See [surface_profile.py](../server/app/engine/blender/surface_profile.py).
- For targeted contact checks (e.g. gloves), pass `first_material_region` (mesh name and material name) inside a `contacts` entry of the `inspect-motion --options FILE.json` payload (or MCP `inspect_character_motion` `options`).

## Real-Time Runtime Export

Generate a lightweight real-time GLB from any built or delivered GLB using MCP `build_runtime_character(glb_path, variant_id, triangle_ratio=0.25)` or the CLI. On first use, install the Node runtime tool dependencies from the repository root with `npm ci --prefix server/tools/runtime`:

```bash
cd server
uv run python -m app.interfaces.modeling build-runtime /absolute/path/to/character.glb --id runtime-v1
```

To simplify automatically during a hierarchical build, pass `--runtime-triangle-ratio 0.25` to `build-assembly` (or `options.runtime_triangle_ratio` in `build_hierarchical_character`). The build's `character.glb` is replaced with the simplified runtime variant and flows cleanly through `deliver`.

Key runtime export details:
- Standalone outputs are saved to `scratch/exports/modeling/runtime/<variant_id>/character.glb`.
- `primitive_instances` reports the number of primitives referenced by scene nodes (excluding render passes or engine-specific batching). Morph targets, joints, and animated node names are preserved.
- Solid opaque materials are packed into a shared 8-bit texture atlas (base color, emissive, roughness, metallic, specular) referenced via an additional UV set. Merged decorative meshes can no longer be selected individually by their original names.
- Cloth panels enabled for morph-mode export are decomposed into bone-local deformation modes and weights: `.blend` targets at most **0.5 mm** error against smoothed simulation vertices, while GLB re-measures post-contact/solidified vertices targeting **≤ 4 mm** error. Achieved max error and mode count are logged under `runtime_cloth` in `assembly_report.json`. These weights replay baked clips only; new motions require re-simulating cloth.
- After mesh simplification, morph animation timestamps, interpolation, and signed weights (including negative cloth weights) are remapped at full precision. Note that mesh decimation error is separate from `runtime_cloth` mode approximation error.

## Development Checks

Run unit tests and type checks from `server/`:

```bash
uv run --extra mcp pytest
uvx pyrefly check
```

Point your IDE to `server/.venv`. Only Blender's runtime-injected modules (`bpy`, `bmesh`, `mathutils`, `bpy_extras`) are excluded from Pyrefly's missing-import diagnostics.

Run Blender integration tests (minimal rig GLB round-trip, cloth key persistence/playback, and saved inspection registration) with:

```bash
CHARACTER_FACTORY_TEST_BLENDER=1 uv run --extra mcp pytest
```
